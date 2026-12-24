"""Preview preparation, rotation / polarity calibration, and memory-bounded caching."""
from __future__ import annotations

from dataclasses import dataclass, replace
from pathlib import Path
import math

import numpy as np
from scipy.ndimage import gaussian_filter, median_filter, distance_transform_edt

from icom_core import (Parameters, check, compute_com, spatial_curl,
                       integrate, rotate, sample_disk)
from icom_focus import FocusFit, fit_focus, fit_nbed
from icom_nbed import refine_disk, virtual_masks
from icom_orientation import MirrorReport, assess_mirror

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


def resolve(gx, gy, p, references, *, nbed=False):
    """Estimate the angle from curl, then choose the sign by independent ADF contrast."""
    try:
        theta, contrast = spatial_curl(gx, gy, p)
        if nbed and contrast < .12:
            return p.rotation_deg, '方向性不足，角度未定', False
    except ValueError as exc:
        return p.rotation_deg, str(exc), False
    image = integrate(*rotate(gx, gy, theta, p.flip_y), p)
    scores = [(name, band_correlation(image, ref)) for name, ref in references]
    limit = max(.25 if nbed else .12, 4 / math.sqrt(max(1, image.size/16)))
    strong = [(name, r) for name, r in scores if abs(r) >= limit]
    if len(strong) >= (2 if nbed else 1) and all(np.sign(r) == np.sign(strong[0][1]) for _, r in strong):
        if strong[0][1] < 0:
            theta = reverse(theta)
        return theta, '  ·  '.join(f'{name}  r={abs(r):.2f}' for name, r in strong), True
    why = '参考方向冲突' if len(strong) >= 2 else '参考信号不足'
    return theta, why + '，方向与离焦符号未定', False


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
    mode: str = "auto"
    nbed: bool = False
    detected: tuple = ()

    @property
    def direction_refs(self):
        if not self.nbed:
            return self.refs
        # The broad ADF overlaps both rings. Never count that same signal twice.
        return [(name, ref) for name, ref in self.refs if name in ('ADF 内环', 'ADF 外环')]

    @property
    def fallback(self):
        # A constant (or absent) detector image is no help for choosing a crop.
        for target in ('虚拟 ADF', 'Bragg 暗场', '虚拟 BF', 'ADF 内环', 'ADF 外环'):
            for name, image in self.refs:
                if name == target and np.ptp(image) > 0:
                    return name
        return '未补偿 iCOM'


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
    mirror: MirrorReport | None = None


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


def _read_tiles(source, frames):
    """Match compressed HDF5 scan chunks when they fit the read budget."""
    h, w = source.shape[:2]
    cy, cx = getattr(source, 'scan_chunks', (1, 1))
    if cy*cx > frames:
        cy, cx = 1, 1
    cols = min(w, max(cx, frames//(cy*cx)*cx))
    rows = max(cy, frames//(cols*cy)*cy)
    for y in range(0, h, rows):
        for x in range(0, w, cols):
            yield y, min(h, y+rows), x, min(w, x+cols)


def prepare(source, spec, progress, cancel, mode='auto', disk_override=None):
    """Classify the sampled pattern and integrate all virtual detectors in one pass."""
    if mode not in ('auto', 'stem', 'nbed'):
        raise ValueError('未知的处理模式。')
    check(cancel)
    h, w, ny, nx = source.shape
    avg, original = sample_disk(source, cancel)
    detected, masks = original, []
    nbed = mode == 'nbed' or disk_override is not None
    if mode != 'stem':
        refined = refine_disk(avg, original)
        # Geometry is only a hint. A small BF disk alone is not proof of NBED.
        if nbed or 0 < refined[2] <= .15*min(ny, nx):
            masks = virtual_masks(avg, disk_override or refined)
            if nbed or any(name == 'Bragg 暗场' for name, _ in masks):
                detected, nbed = refined, True
            else:
                masks = []
    cx, cy, r = disk_override or detected
    p = Parameters(round(cx, 3), round(cy, 3), round(1.12*r, 3))
    if not nbed:
        radial = np.hypot(np.arange(ny)[:, None]-cy, np.arange(nx)-cx)
        outer = min(cx+.5, cy+.5, nx-cx-.5, ny-cy-.5)
        annulus = (radial >= 1.35*r) & (radial <= outer)
        if r > 0 and outer > 1.6*r and annulus.sum() >= 8:
            masks = [('虚拟 ADF', annulus)]
    # Only the disk neighbourhood is cached. Export always reopens the source.
    margin = p.radius_px + .75 if p.radius_px else max(ny, nx)
    y0, y1 = max(0, math.ceil(p.center_y-margin)), min(ny, math.floor(p.center_y+margin)+1)
    x0, x1 = max(0, math.ceil(p.center_x-margin)), min(nx, math.floor(p.center_x+margin)+1)
    shape = (h, w, y1-y0, x1-x0)
    cache = None
    if math.prod(shape)*source.dtype.itemsize <= CACHE_LIMIT:
        cache = _Buffer(np.empty(shape, source.dtype))
    refs = [(name, np.zeros((h, w), float)) for name, _ in masks]
    if masks:
        matrix = np.stack([mask.ravel() for _, mask in masks], axis=1).astype('f')
    if cache or masks:
        frames = max(1, 32*1024**2//(ny*nx*max(4, source.dtype.itemsize)))
        done = 0
        for y, yy, x, xx in _read_tiles(source, frames):
            check(cancel)
            a = source.read(y, yy, x, xx)
            if cache:
                cache.data[y:yy, x:xx] = a[..., y0:y1, x0:x1]
            if masks:
                v = np.asarray(a, dtype=np.float32, order='C')
                if not (v.min() >= 0 and np.isfinite(v.max())):
                    v = np.nan_to_num(np.maximum(v, 0.), copy=False, posinf=0)
                signal = (v.reshape(-1, ny*nx) @ matrix).reshape(yy-y, xx-x, -1)
                dose = v.sum(axis=(2, 3), dtype=np.float64)
                for i, (_, out) in enumerate(refs):
                    np.divide(signal[..., i], dose, where=dose > 0, out=out[y:yy, x:xx])
            done += (yy-y)*(xx-x)
            progress(done/(h*w))
    return Analysis(spec, source.shape, source.dtype, avg, (cx, cy, r), p, refs, cache,
                    (x0, y0), file_stamp(source.path), mode, nbed, detected)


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
                focus=False, strict=False, swap=False, detect_mirror=False):
    """Cache the unrotated COM field for fast estimates and focus comparison."""
    p.validate(info.shape)
    src, local = _choose_buffer(source, info, p)
    def key(t):
        return t.center_x, t.center_y, t.radius_px
    reuse = previous and key(p) == key(previous.p)
    if reuse:
        raw, flux = previous.raw, previous.flux
    else:
        plain_p = replace(local, shear=0., rotation_deg=0., flip_y=False)
        flux = np.empty(info.shape[:2])
        raw = compute_com(src, plain_p, lambda v: progress(.45*v), cancel, frame_flux=flux)
    check(cancel)
    gx, gy = suppress_spikes(raw) if clean else raw
    reason, resolved = '手动设置方向', False
    fit, notice = None, ''
    mirror = None
    start_fit = .45
    if detect_mirror:
        mirror = assess_mirror(src, local, info.disk[2], (gx, gy), flux,
                               _dropouts(flux) if clean else {},
                               lambda v: progress(.45+.10*v), cancel, info.nbed)
        p = replace(p, flip_y=bool(mirror.choice))
        local = replace(local, flip_y=p.flip_y)
        start_fit = .55
    if focus:
        try:
            fitter = fit_nbed if info.nbed else fit_focus
            if info.nbed and not info.disk[2]:
                raise ValueError('未识别明场盘，请指定中心和盘半径后重新拟合。')
            candidate = fitter(src, local, info.disk[2], (gx, gy), flux, info.direction_refs,
                               _dropouts(flux) if clean else {},
                               lambda v: progress(start_fit+(.70-start_fit)*v), cancel)
            if info.nbed and not candidate.resolved:
                raise ValueError('两个 ADF 环未能一致确定方向，离焦符号未定。')
            fit = candidate
        except ValueError as error:
            if strict and not info.nbed:
                raise
            notice = str(error)
    elif swap and previous and previous.fit:
        fit = previous.fit.opposite()
    elif reuse and p == previous.p and previous.filtered == clean and not auto:
        fit = previous.fit
    if fit is not None:
        p = replace(p, rotation_deg=round(fit.angle, 3), shear=round(fit.shear, 6))
        reason, resolved = fit.direction, fit.resolved
    elif auto or (info.nbed and focus):
        if focus:
            p = replace(p, shear=0.)
        theta, reason, resolved = resolve(gx, gy, p, info.direction_refs, nbed=info.nbed)
        p = replace(p, rotation_deg=round(theta, 3))
    elif (reuse and previous.filtered == clean and previous.p.rotation_deg == p.rotation_deg
          and previous.p.flip_y == p.flip_y and previous.p.aspect == p.aspect):
        reason, resolved = previous.direction, previous.resolved
    if info.nbed and previous and previous.notice and not focus and not p.shear:
        # Re-estimating the angle does not turn an inconclusive fit into 0 nm.
        notice = previous.notice
    plain = integrate(*rotate(gx, gy, p.rotation_deg, p.flip_y), p)
    corrected = plain
    if p.shear:
        local = replace(local, rotation_deg=p.rotation_deg, shear=p.shear)
        start = .70 if focus else (0. if reuse else .45)
        pair = compute_com(src, local, lambda v: progress(start + (1-start)*v),
                           cancel, normalize_frames=clean, replacements=_dropouts(flux) if clean else None)
        corrected = integrate(*(suppress_spikes(pair) if clean else pair), p)
    check(cancel)
    progress(1.)
    return Preview(p, raw, flux, clean, corrected, plain, reason, resolved, fit, notice, mirror)
