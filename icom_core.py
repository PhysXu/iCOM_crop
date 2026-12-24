"""Real-space previews for a 4D-STEM scan. The input is always read-only."""
from __future__ import annotations

from dataclasses import dataclass, astuple
import math

import numpy as np
from scipy import ndimage, sparse, fft


@dataclass(frozen=True)
class Parameters:
    center_x: float
    center_y: float
    radius_px: float = 0.0       # 0 uses all detector pixels
    scan_x_A: float = 0.0       # both 0 means uncalibrated square pixels
    scan_y_A: float = 0.0
    angle_mrad_per_px: float = 0.0
    rotation_deg: float = 0.0    # detector to scan, clockwise on screen
    defocus_nm: float = 0.0      # Δf = -C10
    flip_y: bool = False

    def validate(self, shape):
        if not all(map(math.isfinite, astuple(self))):
            raise ValueError("请输入有限数值。")
        if not (0 <= self.center_x <= shape[3]-1 and 0 <= self.center_y <= shape[2]-1):
            raise ValueError("衍射中心必须在探测器范围内。")
        if min(self.radius_px, self.scan_x_A, self.scan_y_A, self.angle_mrad_per_px) < 0:
            raise ValueError("步长、角标定和积分半径不能为负。")
        if bool(self.scan_x_A) != bool(self.scan_y_A):
            raise ValueError("请同时填写 X 和 Y 的扫描步长，或均保留为未标定。")
        if self.defocus_nm and not (self.scan_x_A and self.angle_mrad_per_px):
            raise ValueError("补偿离焦需要实际的扫描步长 (Å) 和衍射角标定 (mrad/px)。")


def check(cancel):
    if cancel is not None and cancel():
        raise InterruptedError("计算已取消。")


def _intensity(data):
    # Never sanitize the backing array in-place, even on a float64 input.
    a = np.array(data, dtype=np.float64, order="C", copy=True)
    if not np.isfinite(a).all():
        np.nan_to_num(a, copy=False, posinf=0, neginf=0)
    return np.maximum(a, 0, out=a)


def sample_disk(source, cancel=None):
    """Sample the mean DP across the field and estimate a BF disk by area."""
    h, w, ny, nx = source.shape
    n = max(1, min(12, int(math.sqrt(8_000_000 / (ny * nx)))))
    avg = np.zeros((ny, nx), float)
    for y in np.linspace(0, h-1, min(h, n), dtype=int):
        check(cancel)
        for x in np.linspace(0, w-1, min(w, n), dtype=int):
            avg += _intensity(source.read(y, y+1, x, x+1)[0, 0])
    avg /= min(h, n)*min(w, n)
    cy, cx = (ny-1)/2, (nx-1)/2
    radius = 0.
    # Suppress hot pixels; the threshold and disk fit are only suggestions.
    blurred = ndimage.gaussian_filter(ndimage.median_filter(avg, 3), 0.7)
    low, high = np.percentile(blurred, (5, 99.5))
    if high > low:
        regions, count = ndimage.label(blurred > low + 0.50*(high-low))
        if count:
            largest = np.bincount(regions.ravel())[1:].argmax() + 1
            disk = ndimage.binary_fill_holes(regions == largest)
            area = int(disk.sum())
            if 5 <= area < 0.92*disk.size:
                cy, cx = map(float, ndimage.center_of_mass(disk))
                radius = math.sqrt(area/math.pi)
    return avg, (cx, cy, radius)


def rotate(gx, gy, degrees, flip_y=False):
    theta = math.radians(degrees)
    c, s = math.cos(theta), math.sin(theta)
    if flip_y:
        gy = -gy
    return c*gx - s*gy, s*gx + c*gy


def _projection(qx, qy, p):
    """Linear weights for a bilinear de-shift followed by the three moments.

    Each detector pixel samples I_q(r + Δf Θ) at four neighbouring integer
    offsets. Combine weights that use the same offset before shifting. This
    avoids loading the whole cube or forming a shifted 4D array.
    """
    # nm × mrad -> 0.01 Å. Translations follow the *rotated* detector axes.
    dx = 0.01*p.defocus_nm*p.angle_mrad_per_px*qx/p.scan_x_A
    dy = 0.01*p.defocus_nm*p.angle_mrad_per_px*qy/p.scan_y_A
    ix, iy = np.floor(dx).astype(np.int64), np.floor(dy).astype(np.int64)
    x, y = dx-ix, dy-iy
    weights = np.stack(((1-y)*(1-x), (1-y)*x, y*(1-x), y*x))
    part, pixel = np.nonzero(weights > 1e-14)
    offsets, group = np.unique(np.column_stack((iy[pixel]+part//2, ix[pixel]+part%2)),
                               axis=0, return_inverse=True)
    group = group.reshape(-1)
    moment = np.stack([np.ones_like(qx), qx, qy])
    values = moment[:, pixel] * weights[part, pixel]
    rows = 3*group + np.arange(3)[:, None]
    cols = np.broadcast_to(pixel, rows.shape)
    matrix = sparse.csr_matrix((values.ravel(), (rows.ravel(), cols.ravel())),
                               shape=(3*len(offsets), len(qx)))
    return offsets.tolist(), matrix


def _overlap(start, end, size, shift):
    # Source tile [start, end) contributes where clip(i+shift, 0, size-1)
    # lies inside the tile. Extend only the outermost data, never tile seams.
    lo = 0 if start == 0 else max(0, start-shift)
    hi = size if end == size else min(size, end-shift)
    if lo >= hi:
        return None
    first, last = lo+shift-start, hi+shift-start
    length = end-start
    if first >= 0 and last <= length:
        return slice(lo, hi), slice(first, last)
    return slice(lo, hi), np.clip(np.arange(first, last), 0, length-1)


def _accumulate(out, block, offsets, y0, x0, cancel):
    _, h, w = out.shape
    bh, bw = block.shape[-2:]
    ys, xs = {}, {}
    for k, (dy, dx) in enumerate(offsets):
        if not (k % 512):
            check(cancel)
        if dy not in ys:
            ys[dy] = _overlap(y0, y0+bh, h, dy)
        if dx not in xs:
            xs[dx] = _overlap(x0, x0+bw, w, dx)
        if ys[dy] is None or xs[dx] is None:
            continue
        ry, sy = ys[dy]
        rx, sx = xs[dx]
        out[:, ry, rx] += block[k][:, sy, :][:, :, sx]


def compute_com(source, params, progress=None, cancel=None, block_bytes=48*1024**2,
                normalize_frames=False, frame_flux=None, replacements=None):
    """Return normalized COM in scan coordinates, in detector pixels."""
    p = params
    h, w, ny, nx = source.shape
    p.validate(source.shape)
    y, x = np.indices((ny, nx), dtype=float)
    x -= p.center_x
    y -= p.center_y
    mask = (x*x + y*y <= p.radius_px**2) if p.radius_px else np.ones_like(x, bool)
    if not mask.any():
        raise ValueError("积分区域内没有衍射像素，请增大半径。")
    qx, qy = rotate(x[mask], y[mask], p.rotation_deg, p.flip_y)
    all_pixels = mask.all()
    offsets = None
    if p.defocus_nm:
        if 0.01*abs(p.defocus_nm)*p.angle_mrad_per_px * max(
                np.max(abs(qx))/(w*p.scan_x_A), np.max(abs(qy))/(h*p.scan_y_A)) >= 1:
            raise ValueError("最大补偿位移达到或超过扫描视场。请检查单位、离焦量或缩小积分半径。")
        offsets, matrix = _projection(qx, qy, p)
    else:
        matrix = np.stack((np.ones_like(qx), qx, qy))
    total = np.zeros((3, h, w), dtype=float)
    frames = max(1, block_bytes // (8*(ny*nx + matrix.shape[0] + len(qx))))
    rows, cols = max(1, frames//w), min(frames, w)
    done = 0
    for y0 in range(0, h, rows):
        y1 = min(h, y0+rows)
        for x0 in range(0, w, cols):
            check(cancel)
            x1 = min(w, x0+cols)
            a = _intensity(source.read(y0, y1, x0, x1)).reshape(-1, ny*nx)
            if not all_pixels:
                a = a[:, mask.ravel()]
            if replacements:
                # Only sparse detector dropouts are replaced, in this preview tile.
                for (iy, ix), (j, i) in replacements.items():
                    if y0 <= iy < y1 and x0 <= ix < x1:
                        good = _intensity(source.read(j, j+1, i, i+1))[0, 0]
                        a[(iy-y0)*(x1-x0) + ix-x0] = good[mask]
            if normalize_frames and offsets is not None:
                flux = a.sum(axis=1, keepdims=True)
                np.divide(a, flux, out=a, where=flux > 0)
            if offsets is None:
                total[:, y0:y1, x0:x1] = (a @ matrix.T).T.reshape(3, y1-y0, x1-x0)
            else:
                projected = matrix @ a.T
                _accumulate(total, projected.reshape(-1, 3, y1-y0, x1-x0),
                            offsets, y0, x0, cancel)
                del projected
            del a
            done += (y1-y0)*(x1-x0)
            if progress:
                progress(done/(h*w))
    mass, mx, my = total
    if frame_flux is not None:
        frame_flux[:] = mass
    valid = mass > 0
    if not valid.any():
        raise ValueError("所选衍射范围没有正强度信号。请核对轴顺序、中心和积分半径。")
    for component in (mx, my):
        np.divide(component, mass, out=component, where=valid)
        if not valid.all():
            component[~valid] = component[valid].mean()
    return mx, my


def integrate(gx, gy, params):
    """Least-squares integration in Fourier space, zero mean, periodic BC."""
    h, w = gx.shape
    kx = fft.rfftfreq(w, params.scan_x_A or 1)[None, :]
    ky = fft.fftfreq(h, params.scan_y_A or 1)[:, None]
    denom = kx*kx + ky*ky
    denom[0, 0] = 1.
    spectrum = (kx*fft.rfft2(gx-gx.mean()) + ky*fft.rfft2(gy-gy.mean())) / (2j*np.pi*denom)
    spectrum[0, 0] = 0
    return fft.irfft2(spectrum, s=(h, w))


def estimate_rotation(gx, gy, params):
    """Angle minimizing smoothed curl, modulo 180°, closest to current value."""
    if min(gx.shape) < 4:
        raise ValueError("估角至少需要 4 × 4 个扫描点。")
    sx, sy = params.scan_x_A or 1, params.scan_y_A or 1
    if params.flip_y:
        gy = -gy
    yx, xx = np.gradient(ndimage.gaussian_filter(gx, 1), sy, sx)
    yy, xy = np.gradient(ndimage.gaussian_filter(gy, 1), sy, sx)
    pair = np.stack([xy-yx, xx+yy])[:, 1:-1, 1:-1].reshape(2, -1)
    vals, vecs = np.linalg.eigh(pair @ pair.T)
    if vals[1] <= 0 or vals[1]-vals[0] < 0.025*vals[1]:
        raise ValueError("方向性太弱，无法稳定估角。请使用仪器标定值。")
    angle = math.degrees(math.atan2(*vecs[::-1, 0]))
    angle += 180 * round((params.rotation_deg-angle)/180)
    return (angle+180) % 360 - 180
