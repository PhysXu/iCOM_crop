"""Direct parallax fit and curl-minimizing rotation for defocused 4D-STEM.

All grids are finite and predetermined. No iterative object/probe updates.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
import math

import numpy as np
from scipy import fft
from scipy.ndimage import gaussian_filter

from icom_core import check, integrate, rotate, spatial_curl


@dataclass(frozen=True)
class FocusFit:
    angle: float
    shear: float
    initial_shear: float
    agreement: float
    curl_contrast: float
    grid: tuple
    scores: tuple
    direction: str
    resolved: bool
    n_frequencies: int
    n_views: int
    scan_region: tuple
    near_focus: bool

    def opposite(self):
        """The simultaneous (θ+π, −b) branch preserves every image shift."""
        return replace(self, angle=opposite_angle(self.angle), shear=-self.shear,
                       initial_shear=-self.initial_shear, grid=tuple(-d for d in self.grid[::-1]),
                       scores=self.scores[::-1], resolved=False, direction='已手动选择另一支')


def opposite_angle(theta):
    return theta-180 if theta >= 0 else theta+180


def _window(n):
    # Tukey window with an alpha of 0.30.
    t = np.linspace(0, 1, n)
    return np.sin(.5*np.pi*np.minimum(1., np.minimum(t, 1-t)/.15))**2


def _pairs(mask):
    """Horizontal and vertical detector neighbours on a common, bounded subset."""
    h, w = mask.shape
    indices = np.arange(h*w).reshape(h, w)
    pairs = []
    for dim in (1, 0):
        a = np.moveaxis(indices, dim, -1)
        b = np.moveaxis(mask, dim, -1)
        good = b[..., :-1] & b[..., 1:]
        left, right = a[..., :-1][good], a[..., 1:][good]
        if len(left) < 12:
            raise ValueError('明场盘内相邻探测像素不足，请检查中心、盘半径和积分区。')
        if mask.sum() > 900:
            # Select distributed adjacent pairs, never changing the known angular pitch.
            keep = np.linspace(0, len(left)-1, min(240, len(left)), dtype=int)
            left, right = left[keep], right[keep]
        pairs.append((left, right))
    views = np.unique(np.concatenate([v for pair in pairs for v in pair]))
    return np.unravel_index(views, mask.shape), [
        (np.searchsorted(views, a), np.searchsorted(views, b)) for a, b in pairs]


def _spectra(source, p, radius, flux, replacements, report, cancel, *, with_pairs=False):
    h, w, ny, nx = source.shape
    if min(h, w) < 32:
        raise ValueError('联合拟合需要至少 32 × 32 个扫描点。')
    if not radius:
        raise ValueError('未识别明场盘，请先指定有效积分半径。')
    y, x = np.indices((ny, nx))
    mask = np.hypot(x-p.center_x, y-p.center_y) <= radius
    (qy, qx), pairs = _pairs(mask)
    bh, bw = min(h, 256), min(w, 256)
    y0, x0 = (h-bh)//2, (w-bw)//2
    buf = np.empty((bh, bw, len(qx)), np.float32)
    frames = max(1, (24*1024**2)//(ny*nx*max(4, source.dtype.itemsize)))
    rows = max(1, frames//bw)
    for i in range(0, bh, rows):
        for j in range(0, bw, frames):
            check(cancel)
            end, right = min(i+rows, bh), min(j+frames, bw)
            tile = source.read(y0+i, y0+end, x0+j, x0+right)
            buf[i:end, j:right] = tile[..., qy, qx]
        report(.15*end/bh)
    np.nan_to_num(buf, copy=False, posinf=0., neginf=0.)
    np.maximum(buf, 0., out=buf)
    dose = flux[y0:y0+bh, x0:x0+bw]
    np.divide(buf, dose[..., None], where=(dose > 0)[..., None], out=buf)
    buf[dose <= 0] = 0
    for (iy, ix), (u, v) in replacements.items():
        if y0 <= iy < y0+bh and x0 <= ix < x0+bw and y0 <= u < y0+bh and x0 <= v < x0+bw:
            buf[iy-y0, ix-x0] = buf[u-y0, v-x0]
    win = np.asarray(_window(bh)[:, None]*_window(bw), dtype=np.float32)
    fy, fx = np.broadcast_arrays(fft.fftfreq(bh)[:, None], fft.rfftfreq(bw))
    radial = np.hypot(fx, fy)
    # Exclude the scan-row stripe near kx=0 and high spatial frequencies
    # that are particularly sensitive to neighbouring-view phase wrapping.
    sel = (radial >= .02) & (radial <= .20) & (np.abs(fx) > 2/bw)
    if sel.sum() < 20:
        raise ValueError('可用扫描频率太少。')
    freq = np.empty((len(qx), int(sel.sum())), np.complex64)
    for i in range(0, len(qx), 24):
        check(cancel)
        view = np.ascontiguousarray(buf[..., i:i+24].transpose(2, 0, 1))
        mean = view.mean(axis=(1, 2), keepdims=True)
        view -= mean
        np.divide(view, mean, where=mean > 0, out=view)
        freq[i:i+24] = fft.rfft2(view*win)[:, sel]
        report(.15+.33*min(1., (i+24)/len(qx)))
    del buf
    crosses = []
    for a, b in pairs:
        total = np.zeros(freq.shape[1], complex)
        for i in range(0, len(a), 32):
            check(cancel)
            total += (freq[a[i:i+32]].conj()*freq[b[i:i+32]]).sum(axis=0)
        crosses.append(total)
    k = np.stack((fx[sel], fy[sel]/p.aspect))
    coords = (qx-p.center_x, qy-p.center_y)
    result = freq, np.array(crosses), k, coords, win, sel, (x0, y0, bw, bh)
    return result + (pairs,) if with_pairs else result


def _curl_angle(pair, p, k, strength, keep, window, sel, region):
    """Minimize the weighted squared Fourier curl of the measured COM."""
    x, y, w, h = region
    spectra = []
    for field in pair:
        v = field[y:y+h, x:x+w]
        v = v-v.mean(axis=1, keepdims=True)
        spectra.append(fft.rfft2(v*window)[sel][keep])
    mx, my = spectra
    if p.flip_y:
        my = -my
    kx, ky = k[:, keep]
    curl, div = kx*my-ky*mx, kx*mx+ky*my
    terms = np.stack((curl, div))
    weights = np.sqrt(strength[keep])
    gram = ((terms*weights) @ terms.conj().T).real
    vals, vec = np.linalg.eigh(gram)
    if vals[1] <= 0 or 1-vals[0]/vals[1] < .12:
        raise ValueError('COM 旋度对角度不敏感，无法可靠拟合。请检查积分范围及镜像。')
    theta = np.degrees(np.arctan2(vec[1, 0], vec[0, 0]))
    return float((theta+90) % 180-90), float(1-vals[0]/vals[1])


def _slope(crosses, k, strength, theta, flip):
    # arg(C) = -2π b R(θ)^T k, k in cycles per scan pixel.
    dx, dy = -np.angle(crosses)/(2*np.pi)
    rx, ry = rotate(dx, dy, theta, flip)
    weights = strength**1.5
    sxx = np.sum(weights*(k[0]**2+k[1]**2))
    syy = np.sum(weights*(rx**2+ry**2))
    if sxx <= 0:
        raise ValueError('无法检测到稳定的邻像素视差。')
    if syy == 0:
        return 0., 0., 0.
    slope = np.sum(weights*(rx*k[0]+ry*k[1]))/sxx
    agreement = slope*slope*sxx/syy
    phase = math.sqrt(syy/weights.sum())*2*np.pi
    return float(slope), float(agreement), float(phase)


def _corr(im, reference, blur):
    """Compare specimen support at a scale relevant to a defocused probe."""
    margin = min(5, min(im.shape)//8)
    def standardized(v):
        a = np.asarray(v, float)
        if a.shape != im.shape or not np.isfinite(a).all():
            return None
        d = gaussian_filter(a, blur)-gaussian_filter(a, blur*6)
        d = d[margin:-margin, margin:-margin]
        d -= d.mean(axis=1, keepdims=True)
        rms = d.std()
        if rms > np.finfo(float).eps*np.abs(a).max():
            return d/rms
        return None
    x, y = standardized(im), standardized(reference)
    return float(np.mean(x*y)) if x is not None and y is not None else 0.


def _direction(pair, p, theta, df, radius, references, *, dual=False):
    im = integrate(*rotate(*pair, theta, p.flip_y), p)
    extent = abs(df)*radius/min(1., p.aspect)
    blur = max(.5, min(extent/4, min(im.shape)/32))
    scores = [(name, _corr(im, ref, blur)) for name, ref in references]
    valid = [(name, score) for name, score in scores if abs(score) >= .25]
    if dual and len(valid) < 2:
        return theta, df, '虚拟 ADF 双环证据不足，方向与离焦符号未定', False
    if valid and all(v*valid[0][1] > 0 for _, v in valid):
        if valid[0][1] < 0:
            theta, df = opposite_angle(theta), -df
        text = '  ·  '.join(f'{name}  r={abs(value):.2f}' for name, value in valid)
        return theta, df, text, True
    if dual:
        return theta, df, '虚拟 ADF 双环方向冲突，方向与离焦符号未定', False
    return theta, df, '虚拟 ADF 证据不足，方向与离焦符号未定', False


def _profile(freq, coords, k, theta, initial, p, progress, cancel, near=False):
    """Analytically de-shear each Fourier component at a fixed set of focus planes."""
    qx, qy = rotate(*coords, theta, p.flip_y)
    kx, ky = k
    parallel = qx[:, None]*kx + qy[:, None]*ky
    transverse = qy[:, None]*kx - qx[:, None]*ky
    spatial2 = kx*kx+ky*ky
    phase = 2j*np.pi*parallel
    # A local interval around the measured phase slope avoids fitting other CTF lobes.
    half_width = max(abs(initial)*.22, .65/max(np.max(np.abs(phase)), 1.e-12))
    if near:
        # At focus the initial phase slope loses its sign in the noise.
        # Limit the direct profile to the central lobe (± half a cycle).
        initial = 0.
        half_width = np.pi / max(np.max(np.abs(phase)), 1.e-12)
    grid = np.linspace(initial-half_width, initial+half_width, 65)
    scores = []
    for j, df in enumerate(grid):
        check(cancel)
        shifted = freq*np.exp(df*phase)
        along = np.abs((shifted*parallel).sum(axis=0))**2
        across = np.abs((shifted*transverse).sum(axis=0))**2
        # Power in integrated longitudinal COM minus transverse leakage.
        scores.append(float(np.sum((along-across)/(spatial2**2))))
        progress(.58+.42*(j+1)/len(grid))
    scores = np.asarray(scores)
    top = int(scores.argmax())
    if (top == 0 or top == len(scores)-1 or scores[top] <= 0 or
            np.ptp(scores) < .015*abs(scores[top])):
        raise ValueError('重构曲线无明确内部峰值，结果未应用。请检查明场盘和扫描轴序。')
    if near and (abs(grid[top]) > .7*half_width or
                 min(scores[top]-scores[0], scores[top]-scores[-1]) < .08*scores[top]):
        raise ValueError('视差过弱，近焦曲线也没有稳定的中心峰，请核对积分区域。')
    maxima = (scores[1:-1] >= scores[:-2]) & (scores[1:-1] >= scores[2:])
    if np.count_nonzero(maxima & (scores[1:-1] >= .985*scores[top])) > 1:
        raise ValueError('重构曲线存在相近的多个峰，无法可靠确定离焦补偿。')
    a, b, c = scores[top-1:top+2]
    shift = .5*(a-c)/(a-2*b+c)
    focus = grid[top]+shift*(grid[1]-grid[0])
    return float(focus), tuple(grid.tolist()), tuple((scores/b).tolist())


def fit_focus(source, p, disk_radius, raw, flux, refs=(), replacements=None,
              report=lambda v: None, cancel=None):
    """Joint, non-iterative Defocus / COM curl fit, independent of any Δf input."""
    p.validate(source.shape)
    radius = min(disk_radius or p.radius_px, p.radius_px or disk_radius)
    data = _spectra(source, p, radius, flux, replacements or {}, report, cancel)
    f, crosses, k, coords, window, sel, region = data
    strength = np.abs(crosses).sum(axis=0)
    if not np.all(np.isfinite(strength)) or strength.max() <= 0:
        raise ValueError('衍射数据中没有可用于拟合的结构信号。')
    strength /= strength.max()
    keep = np.argsort(-strength)[:128]
    theta, contrast = _curl_angle(raw, p, k, strength, keep, window, sel, region)
    estimate, agreement, phase = _slope(crosses, k, strength, theta, p.flip_y)
    near = agreement < .58 or phase < .095
    if phase > 2.8 or (near and phase > .38):
        raise ValueError('相邻视图相位可能缠绕或不符合单一离焦模型。')
    if near:
        # With little parallax use the full spatial COM, so that a small
        # number of strong diffraction peaks does not dominate the angle.
        theta, contrast = spatial_curl(*raw, p)
        if contrast < .35:
            raise ValueError('视差弱且 COM 方向性不足，未应用离焦补偿。')
        estimate, agreement, _ = _slope(crosses, k, strength, theta, p.flip_y)
    theta, estimate, reason, resolved = _direction(
        raw, p, theta, estimate, radius, refs)
    report(.58)
    df, grid, scores = _profile(f[:, keep], coords, k[:, keep], theta, estimate,
                                p, report, cancel, near)
    return FocusFit(theta, df, estimate, agreement, contrast, grid, scores,
                    reason, resolved, len(keep), len(coords[0]), region, near)


class _ScanWindow:
    """Read a rectangular scan subset without copying the diffraction cube."""

    def __init__(self, source, region):
        self.source = source
        self.dtype = source.dtype
        self.x, self.y, w, h = region
        self.shape = (h, w, *source.shape[-2:])

    def read(self, y, yy, x, xx):
        return self.source.read(self.y+y, self.y+yy, self.x+x, self.x+xx)


def _nbed_support(freq, pairs, crosses, k, strength, keep):
    """Check that two independent spatial directions support coherent shifts."""
    weights = strength[keep]**1.5
    ks = k[:, keep]
    eig = np.linalg.eigvalsh((ks*weights) @ ks.T)
    if eig[1] <= 0 or eig[0] < .08*eig[1]:
        raise ValueError('有效结构近似单向，无法同时区分旋转与镜像。')
    # Bound the cross power by the corresponding neighbour auto powers.
    # Use the exact pairs, including on large, subsampled detectors.
    power = np.abs(freq[:, keep].astype(np.complex128))**2
    for cross, (a, b) in zip(crosses, pairs):
        energy = (power[a]+power[b]).sum(axis=0) * .5
        coherent = np.sum(abs(cross[keep])*weights)
        if coherent <= .32*np.sum(energy*weights):
            raise ValueError('相邻明场视图的相干信号不足，离焦不可辨。')


def _nbed_trial(source, p, radius, raw, flux, replacements, region, report, cancel):
    """Independent angular support / scan region trial. No near-focus fallback."""
    check(cancel)
    x, y, w, h = region
    sub = _ScanWindow(source, region)
    dose = flux[y:y+h, x:x+w]
    fields = tuple(v[y:y+h, x:x+w] for v in raw)
    fixes = {(i-y, j-x): (u-y, v-x) for (i, j), (u, v) in replacements.items()
             if y <= i < y+h and x <= j < x+w}
    f, crosses, k, coords, win, sel, local, pairs = _spectra(
        sub, p, radius, dose, fixes, report, cancel, with_pairs=True)
    strength = np.abs(crosses).sum(axis=0)
    if not np.isfinite(strength).all() or strength.max() <= 0:
        raise ValueError('明场盘内缺少随扫描变化的结构信号。')
    strength /= strength.max()
    keep = np.argsort(-strength)[:128]
    _nbed_support(f, pairs, crosses, k, strength, keep)
    theta, contrast = _curl_angle(fields, p, k, strength, keep, win, sel, local)
    if contrast < .4:
        raise ValueError('最小旋度角不稳定，请检查镜像与扫描轴序。')
    estimate, agreement, phase = _slope(crosses, k, strength, theta, p.flip_y)
    if phase < .12 or abs(estimate)*radius < .75:
        raise ValueError('未检出足够视差，无法区分近焦与弱信号。')
    if phase > 2.5 or abs(estimate)*radius >= .4*min(w, h*p.aspect):
        raise ValueError('相邻相位可能缠绕或补偿位移过大。')
    if agreement < .75:
        raise ValueError('相邻视图的相位差与单一离焦模型不一致。')
    # Fit the best possible reflected orientation analytically. An equivalent
    # handedness must not be silently accepted on nearly 1-D structure.
    mirror = sum(_slope(crosses, k, strength, t, not p.flip_y)[1] for t in (0., 90.))
    if agreement - mirror < .08:
        raise ValueError('正反镜像拟合同样显著，无法可靠定角。')
    focus, grid, scores = _profile(f[:, keep], coords, k[:, keep], theta, estimate,
                                   p, report, cancel)
    if abs(focus)*radius < .75:
        raise ValueError('补偿峰接近零位移，未检出可分辨的离焦。')
    if max(scores[0], scores[-1]) > .96 or abs(focus-estimate) > .18*abs(estimate):
        raise ValueError('离焦曲线缺少稳定的内部峰，或峰位与相位斜率不符。')
    return FocusFit(theta, focus, estimate, agreement, contrast, grid, scores,
                    '', False, len(keep), len(coords[0]), region, False)


def _nbed_consistent(main, trial):
    # Compare the two coupled representations (θ, b) and (θ+180°, −b).
    delta = math.radians(main.angle - trial.angle)
    cosine = math.cos(delta)
    b = trial.shear if cosine >= 0 else -trial.shear
    return (abs(cosine) >= math.cos(math.radians(12.)) and
            abs(main.shear-b) <= .20*abs(main.shear))


def fit_nbed(source, p, disk_radius, raw, flux, refs=(), replacements=None,
             report=lambda v: None, cancel=None):
    """Conservative NBED fit using repeated, independent parallax measurements.

    The cutoffs are rejection heuristics, not confidence probabilities. In
    particular a near-zero shift never establishes that the probe was focused.
    The optional references are disjoint virtual annuli of this same scan.
    """
    check(cancel)
    p.validate(source.shape)
    radius = min(disk_radius or p.radius_px, p.radius_px or disk_radius)
    if not math.isfinite(radius) or radius <= 0:
        raise ValueError('请先指定明场盘半径。')
    # Limit the working set. Only one spectra buffer is alive at a time.
    h, w = source.shape[:2]
    bh, bw = min(h, 192), min(w, 192)
    y, x = (h-bh)//2, (w-bw)//2
    if min(bh, bw) < 32 or max(bh, bw) < 64:
        raise ValueError('分区验证至少需要两个 32 × 32 的扫描区域。')
    full = (x, y, bw, bh)
    regions = [('主拟合', full, radius), ('缩小积分半径', full, .80*radius)]
    # Use disjoint halves for small scans and four quadrants for larger ones.
    nx = 2 if bw >= 96 or (bw >= bh and bw >= 64) else 1
    ny = 2 if bh >= 96 or (bh > bw and bh >= 64) else 1
    for j in range(ny):
        for i in range(nx):
            region = (x+i*bw//nx, y+j*bh//ny, bw//nx, bh//ny)
            regions.append((f'扫描分区 {j*nx+i+1}', region, radius))

    for index, (label, region, r) in enumerate(regions):
        try:
            trial = _nbed_trial(source, p, r, raw, flux, replacements or {}, region,
                                lambda v: report((index+v)/len(regions)), cancel)
        except ValueError as exc:
            raise ValueError(f'{label}未通过。{exc}') from exc
        if index == 0:
            main = trial
        elif not _nbed_consistent(main, trial):
            raise ValueError(f'{label}与主拟合的夹角或离焦不一致。')
    check(cancel)
    # A single bright Bragg ring can invert with diffraction conditions.
    # Require independent annuli to support the same polarity.
    theta, _, reason, resolved = _direction(raw, p, main.angle, main.shear, radius,
                                             refs, dual=True)
    if theta != main.angle:
        main = main.opposite()
    return replace(main, direction=reason, resolved=resolved)
