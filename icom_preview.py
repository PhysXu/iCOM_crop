"""Preview preparation, rotation / polarity calibration, and memory-bounded caching."""
from __future__ import annotations

from dataclasses import dataclass, replace
from pathlib import Path
import math

import numpy as np
from scipy.ndimage import gaussian_filter, median_filter, distance_transform_edt

from icom_core import (Parameters, check, compute_com, estimate_rotation,
                       integrate, rotate, sample_disk)
import icom_io as io
from icom_focus import FocusFit, fit_focus

CACHE_LIMIT = 240 * 1024**2


def band_correlation(a, b):
    """Compare local contrast; omit the outer border affected by FFT integration."""
    if a.shape != b.shape or min(a.shape) < 8:
        return 0.
    m = min(8, min(a.shape)//8)
    def standardized(v):
        v = np.array(v, dtype=float, copy=True)
        valid = np.isfinite(v)
        if not valid.any():
            return None
        v[~valid] = np.median(v[valid])
        d = (gaussian_filter(v, 0.5) - gaussian_filter(v, 3))[m:-m, m:-m]
        d -= d.mean()
        std = d.std()
        return d/std if std > np.finfo(float).eps*np.max(abs(v)) else None
    x, y = standardized(a), standardized(b)
    return float((x*y).mean()) if x is not None and y is not None else 0.


def reverse(angle):
    return angle - 180 if angle >= 0 else angle + 180


def resolve(gx, gy, p, references):
    """Estimate the angle from curl, then choose the sign by independent ADF contrast."""
    try:
        theta = estimate_rotation(gx, gy, p)
    except ValueError as exc:
        return p.rotation_deg, str(exc), False
    image = integrate(*rotate(gx, gy, theta, p.flip_y), p)
    scores = [(name, band_correlation(image, ref)) for name, ref in references]
    limit = max(0.12, 4 / math.sqrt(max(1, image.size/16)))
    strong = [(name, r) for name, r in scores if abs(r) >= limit]
    if strong and all(np.sign(r) == np.sign(strong[0][1]) for _, r in strong):
        if strong[0][1] < 0:
            theta = reverse(theta)
        return theta, '  ·  '.join(f'{name}  r={abs(r):.2f}' for name, r in strong), True
    why = '参考方向冲突' if strong else '参考信号不足'
    return theta, why + '，请核对 180° 方向', False


def suppress_spikes(pair):
    """Suppress only sparse, extreme local outliers, keeping physical edges."""
    result = []
    for a in pair:
        med = median_filter(a, 5)
        residual = np.abs(a-med)
        scale = np.median(residual)*1.4826
        bad = residual > 8*scale
        if scale > 0 and bad.mean() < .005:
            a = np.where(bad, med, a)
        result.append(a)
    return tuple(result)


@dataclass
class Analysis:
    spec: dict
    shape: tuple
    dtype: np.dtype
    avg: np.ndarray
    disk: tuple
    initial: Parameters
    refs: list
    cache: object
    origin: tuple
    stamp: tuple
    meta: dict


@dataclass
class Preview:
    p: Parameters
    raw: tuple
    flux: np.ndarray
    filtered: bool
    corrected: np.ndarray
    plain: np.ndarray
    direction: str
    resolved: bool
    fit: FocusFit | None = None
    notice: str = ""


def file_stamp(path):
    st = Path(path).stat()
    return st.st_size, st.st_mtime_ns, st.st_ino


class _Buffer:
    def __init__(self, data):
        self.data = data
        self.shape = data.shape
        self.dtype = data.dtype

    def read(self, y, yy, x, xx):
        return self.data[y:yy, x:xx]


def prepare(source, spec, progress, cancel, demo=None):
    check(cancel)
    h, w, ny, nx = source.shape
    avg, (cx, cy, r) = sample_disk(source, cancel)
    meta = source.calibration.copy()
    if demo is not None:
        p = Parameters(**demo)
    else:
        ax, ay = (meta.get(k, 0.) for k in ('scan_x_A', 'scan_y_A'))
        if not ax or not ay:
            ax = ay = 0.
        da = meta.get('angle_mrad_per_px', 0.) or (meta.get('semiangle_mrad', 0.)/r if r else 0.)
        df = meta.get('defocus_nm', 0.) if da and ax else 0.
        # Include the rim rather than cutting through the edge of the BF disk.
        p = Parameters(round(cx, 3), round(cy, 3), round(1.12*r, 3),
                       round(ax, 6), round(ay, 6), round(da, 6), 0., round(df, 3))
    refs = []
    haadf = io.find_haadf(source)
    if haadf:
        refs.append(('HAADF', np.load(haadf, allow_pickle=False)))
    radial = np.hypot(np.arange(ny)[:, None]-cy, np.arange(nx)-cx)
    outer = min(cx+.5, cy+.5, nx-cx-.5, ny-cy-.5)
    annulus = (radial >= 1.35*r) & (radial <= outer)
    make_adf = r > 0 and outer > 1.6*r and annulus.sum() >= 8
    # The optional cache is the small detector box needed by the preview only.
    # Export never uses this buffer.
    margin = p.radius_px + .75 if p.radius_px else max(ny, nx)
    y0, y1 = max(0, math.ceil(p.center_y-margin)), min(ny, math.floor(p.center_y+margin)+1)
    x0, x1 = max(0, math.ceil(p.center_x-margin)), min(nx, math.floor(p.center_x+margin)+1)
    shape = (h, w, y1-y0, x1-x0)
    cache = None
    if math.prod(shape)*source.dtype.itemsize <= CACHE_LIMIT:
        cache = _Buffer(np.empty(shape, source.dtype))
    if make_adf:
        adf = np.zeros((h, w), float)
    if cache or make_adf:
        frames = max(1, 24*1024**2//(ny*nx*max(4, source.dtype.itemsize)))
        rows = max(1, frames//w)
        done = 0
        for y in range(0, h, rows):
            yy = min(h, y+rows)
            for x in range(0, w, frames):
                check(cancel)
                xx = min(w, x+frames)
                a = source.read(y, yy, x, xx)
                if cache:
                    cache.data[y:yy, x:xx] = a[..., y0:y1, x0:x1]
                if make_adf:
                    v = np.asarray(a, dtype=np.float32, order='C')
                    if not (v.min() >= 0 and np.isfinite(v.max())):
                        v = np.nan_to_num(np.maximum(v, 0.), copy=False, posinf=0)
                    adf[y:yy, x:xx] = (v.reshape(-1, ny*nx) @ annulus.ravel().astype('f')).reshape(yy-y, xx-x)
                done += (yy-y)*(xx-x)
                progress(done/(h*w))
    if make_adf:
        refs.append(('虚拟 ADF', adf))
    return Analysis(spec, source.shape, source.dtype, avg, (cx, cy, r), p, refs, cache,
                    (x0, y0), file_stamp(source.path), meta)


def _choose_buffer(source, info, p):
    if info.cache is not None:
        h, w = source.shape[2:]
        ox, oy = info.origin
        ny, nx = info.cache.shape[2:]
        r = p.radius_px or max(w, h)
        if ((ox == 0 or p.center_x-r > ox-1) and (oy == 0 or p.center_y-r > oy-1)
                and (ox+nx == w or p.center_x+r < ox+nx)
                and (oy+ny == h or p.center_y+r < oy+ny)):
            return info.cache, replace(p, center_x=p.center_x-ox, center_y=p.center_y-oy)
    return source, p


def _dropouts(flux):
    """Select rare local dose failures. Skip the operation in heterogeneous fields."""
    med = median_filter(flux, 5)
    delta = np.abs(flux-med)
    bad = delta > np.maximum(med*.05, 12*1.4826*np.median(delta))
    if not bad.any() or bad.mean() > .005:
        return {}
    nearest = distance_transform_edt(bad, return_indices=True, return_distances=False)
    return {(y, x): tuple(nearest[:, y, x]) for y, x in zip(*np.nonzero(bad))}


def reconstruct(source, info, p, progress, cancel, previous=None, auto=False, clean=True,
                focus=False, strict=False, swap=False):
    """Cache the unrotated COM field for fast estimates and focus comparison."""
    p.validate(info.shape)
    src, local = _choose_buffer(source, info, p)
    def key(t):
        return t.center_x, t.center_y, t.radius_px
    reuse = previous and key(p) == key(previous.p)
    if reuse:
        raw, flux = previous.raw, previous.flux
    else:
        plain_p = replace(local, defocus_nm=0., rotation_deg=0., flip_y=False)
        flux = np.empty(info.shape[:2])
        raw = compute_com(src, plain_p, lambda v: progress(.45*v), cancel, frame_flux=flux)
    check(cancel)
    gx, gy = suppress_spikes(raw) if clean else raw
    reason, resolved = '手动设置方向', False
    fit, notice = None, ''
    if focus:
        try:
            fit = fit_focus(src, local, info.disk[2], (gx, gy), flux, info.refs,
                            _dropouts(flux) if clean else {},
                            lambda v: progress(.45+.25*v), cancel)
        except ValueError as error:
            if strict:
                raise
            notice = str(error)
    elif swap and previous and previous.fit:
        fit = previous.fit.opposite()
    elif reuse and p == previous.p and previous.filtered == clean and not auto:
        fit = previous.fit
    if fit is not None:
        p = replace(p, rotation_deg=round(fit.angle, 3), defocus_nm=round(fit.defocus, 3))
        reason, resolved = fit.direction, fit.resolved
    elif auto:
        theta, reason, resolved = resolve(gx, gy, p, info.refs)
        p = replace(p, rotation_deg=round(theta, 3))
    elif (reuse and previous.filtered == clean and previous.p.rotation_deg == p.rotation_deg
          and previous.p.flip_y == p.flip_y and previous.p.scan_x_A == p.scan_x_A
          and previous.p.scan_y_A == p.scan_y_A):
        reason, resolved = previous.direction, previous.resolved
    plain = integrate(*rotate(gx, gy, p.rotation_deg, p.flip_y), p)
    corrected = plain
    if p.defocus_nm:
        local = replace(local, rotation_deg=p.rotation_deg, defocus_nm=p.defocus_nm)
        start = .70 if focus else (0. if reuse else .45)
        pair = compute_com(src, local, lambda v: progress(start + (1-start)*v),
                           cancel, normalize_frames=clean, replacements=_dropouts(flux) if clean else None)
        corrected = integrate(*(suppress_spikes(pair) if clean else pair), p)
    check(cancel)
    progress(1.)
    return Preview(p, raw, flux, clean, corrected, plain, reason, resolved, fit, notice)
