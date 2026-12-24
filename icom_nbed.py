"""NBED bright-field edge and virtual detectors from a single mean pattern."""
from __future__ import annotations

import math

import numpy as np
from scipy import ndimage as ndi


def _positive_image(avg):
    a = np.asarray(avg, dtype=float)
    if a.ndim != 2 or not a.size:
        raise ValueError("需要非空的二维平均衍射图。")
    return np.where(np.isfinite(a) & (a > 0), a, 0.)


def _circle(x, y):
    """Fit a circle, trimming rays inconsistent with the majority edge."""
    keep = np.ones(len(x), bool)
    for _ in range(3):
        u, v = x[keep], y[keep]
        if len(u) < .72 * len(x):
            return None
        matrix = np.column_stack((2*u, 2*v, np.ones_like(u)))
        dx, dy, offset = np.linalg.lstsq(matrix, u*u + v*v, rcond=None)[0]
        radius = math.sqrt(max(0., offset + dx*dx + dy*dy))
        error = np.abs(np.hypot(x-dx, y-dy) - radius)
        keep = error < max(.5, 3.5*np.median(error))
    if np.percentile(error, 75) > max(.45, .06*radius):
        return None
    return dx, dy, radius


def refine_disk(avg, initial):
    """Return (cx, cy, radius) in detector px, or a fallback center and radius 0.

    Use the coarse center to select a component, not its percentile radius:
    a small direct disk may occupy much less than 0.5% of the detector.
    """
    a = _positive_image(avg)
    h, w = a.shape
    mx, my = (w-1)/2, (h-1)/2
    cx, cy, _ = initial
    reach = .22 * min(h, w)
    if not (math.isfinite(cx) and math.isfinite(cy)) or math.hypot(cx-mx, cy-my) > reach:
        cx, cy = mx, my
    failed = (float(cx), float(cy), 0.)
    if min(h, w) < 8:
        return failed

    # Median filtering protects the peak estimate from isolated hot pixels.
    smooth = ndi.median_filter(a, 3)
    y0, x0 = max(0, int(my-reach)), max(0, int(mx-reach))
    core = smooth[y0:int(my+reach)+1, x0:int(mx+reach)+1]
    bg = np.percentile(smooth, 10)
    peak = core.max()
    if peak <= bg:
        return failed
    labels, count = ndi.label(smooth > (bg+peak)*.5)
    if not count:
        return failed
    label = labels[round(cy), round(cx)]
    if not label:
        i, j = np.unravel_index(core.argmax(), core.shape)
        label = labels[y0+i, x0+j]
    rows, cols = np.nonzero(labels == label)
    if len(cols) < 13:
        return failed
    cx, cy = float(cols.mean()), float(rows.mean())
    r0 = math.sqrt(len(cols)/math.pi)
    margin = min(cx+.5, cy+.5, w-cx-.5, h-cy-.5)
    if math.hypot(cx-mx, cy-my) > reach or margin < 1.08*r0:
        return failed

    # Interpolate half-height crossings along rays in the original pattern.
    # Local outer levels remove the smoothly varying diffuse background.
    n = int(np.clip(4*math.pi*r0, 96, 512))
    phi = np.arange(n)*(2*math.pi/n)
    ux, uy = np.cos(phi), np.sin(phi)
    radii = np.linspace(.25*r0, 1.4*r0, int(np.clip(10*r0, 64, 1024)))
    rays = ndi.map_coordinates(a, (cy+uy[:, None]*radii, cx+ux[:, None]*radii),
                               order=1, mode="nearest")
    high = np.median(rays[:, radii < .65*r0], axis=1)
    low = np.median(rays[:, radii > 1.22*r0], axis=1)
    # A smooth central hump has a half-maximum contour but no aperture edge.
    left, right = np.searchsorted(radii, [.85*r0, 1.15*r0])
    if np.median(rays[:, left] - rays[:, right]) < .33*(peak-bg):
        return failed
    level = .5*(low + peak)
    good = (high > level) & (high-low > .4*(peak-bg))
    # Select the steepest descending crossing to suppress interior texture.
    drop = rays[:, :-1] - rays[:, 1:]
    crossed = (rays[:, :-1] >= level[:, None]) & (rays[:, 1:] < level[:, None])
    crossed &= radii[1:] > .63*r0
    good &= crossed.any(axis=1)
    if good.sum() < .75*n:
        return failed
    i = np.flatnonzero(good)
    j = np.argmax(np.where(crossed, drop, 0.), axis=1)[i]
    edge = radii[j] + (radii[1]-radii[0])*(rays[i, j]-level[i])/drop[i, j]
    fit = _circle(edge*ux[i], edge*uy[i])
    if fit is None:
        return failed
    dx, dy, r = fit
    if r < 2 or not .8*r0 <= r <= 1.25*r0 or math.hypot(dx, dy) > .3*r0:
        return failed
    return float(cx+dx), float(cy+dy), float(r)


def _bragg(a, distance, radius, outer):
    """Union of compact, isolated satellite disks, without lattice assumptions."""
    mask = np.zeros(a.shape, bool)
    if radius < 2 or outer < 3.5*radius:
        return mask
    clean = ndi.median_filter(a, 3)
    blur = ndi.gaussian_filter(clean, min(4., .32*radius))
    width = 2*round(radius)+1
    local_max = ndi.maximum_filter(blur, width)
    peaks = ((blur == local_max) & (blur > 1.05*ndi.minimum_filter(blur, width)) &
             (distance >= 2.6*radius) & (distance+radius <= outer))
    ys, xs = np.nonzero(peaks)
    half = math.ceil(2.*radius)
    h, w = a.shape
    # Bound work even in a noisy, wide-angle detector.
    for k in np.argsort(blur[peaks])[::-1][:80]:
        y, x = ys[k], xs[k]
        sl = np.s_[max(0, y-half):min(h, y+half+1), max(0, x-half):min(w, x+half+1)]
        patch = clean[sl]
        yy, xx = np.ogrid[sl]
        rho = np.hypot(xx-x, yy-y)
        ring_mask = (rho >= 1.35*radius) & (rho <= 1.9*radius)
        ring = patch[ring_mask]
        base = np.median(ring)
        noise = 1.4826*np.median(np.abs(ring-base))
        # At low dose, a median-filtered ring often has zero MAD. Also check
        # the unfiltered fluctuations so isolated Poisson clusters do not pass.
        raw_ring = a[sl][ring_mask]
        lo, hi = np.percentile(raw_ring, [5, 95])
        raw_noise = np.std(np.clip(raw_ring, lo, hi))
        height = np.median(patch[rho < .55*radius]) - base
        if height <= max(4*noise, 3*raw_noise, .35*base):
            continue
        labels, _ = ndi.label(patch > base+.5*height)
        label = labels[y-sl[0].start, x-sl[1].start]
        if not label:
            continue
        region = labels == label
        if not .48 <= region.sum()/(math.pi*radius**2) <= 1.55:
            continue
        if np.min(distance[sl][region]) < 1.35*radius or np.max(distance[sl][region]) > outer:
            continue
        iy, ix = np.nonzero(region)
        # Reject truncated spots, streaks, and adjacent disks joined at threshold.
        if (iy.min() == 0 or ix.min() == 0 or iy.max() == patch.shape[0]-1
                or ix.max() == patch.shape[1]-1):
            continue
        moments = np.linalg.eigvalsh(np.cov((ix, iy)))
        if moments[0] < .45*moments[1]:
            continue
        mask[sl] |= region
    return mask


def virtual_masks(avg, disk):
    """Ordered boolean masks. The caller divides each integrated signal by dose."""
    a = _positive_image(avg)
    h, w = a.shape
    cx, cy, radius = disk
    outer = min(cx+.5, cy+.5, w-cx-.5, h-cy-.5)
    if not all(map(math.isfinite, disk)) or radius <= 0 or outer < radius:
        return []
    rho = np.hypot(np.arange(h)[:, None]-cy, np.arange(w)-cx)
    detectors = []
    annulus = (rho >= 1.35*radius) & (rho <= outer)
    if outer > 1.6*radius and annulus.sum() >= 8:
        detectors.append(("虚拟 ADF", annulus))
        split = min(4*radius, (1.35*radius+outer)/2)
        inner, far = annulus & (rho < split), annulus & (rho >= split)
        if min(inner.sum(), far.sum()) >= 8:
            detectors.extend([("ADF 内环", inner), ("ADF 外环", far)])
    bf = rho <= radius
    if bf.any():
        detectors.append(("虚拟 BF", bf))
    bragg = _bragg(a, rho, radius, outer)
    if bragg.any():
        detectors.append(("Bragg 暗场", bragg))
    return detectors
