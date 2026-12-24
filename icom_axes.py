"""Estimate the scan and diffraction planes from intensities in stored order.

Only a grouping is inferred. The two axes of each plane retain their file
order, independently of the optional hint about scan-line noise.
"""
from __future__ import annotations

from dataclasses import dataclass
from itertools import combinations, product
import math

import numpy as np

from icom_io import Source
from icom_nbed import refine_disk


@dataclass(frozen=True)
class AxisCandidate:
    scan: tuple[int, int]
    detector: tuple[int, int]
    cv: float
    radius: float


@dataclass(frozen=True)
class AxisDetection:
    axes: str
    confident: bool
    fast_axis: int | None
    candidates: tuple[AxisCandidate, ...]


_PAIRS = tuple(combinations(range(4), 2))
_OTHER = {p: tuple(i for i in range(4) if i not in p) for p in _PAIRS}
_WINDOW = 12
_MAX_SIDE = 256
_TILE_BYTES = 16 * 1024**2


def _check(cancel):
    if cancel is not None and cancel():
        raise InterruptedError("计算已取消。")


def _first_pass(array):
    """Choose inexpensive axes to subsample, using storage only for I/O."""
    chunks = getattr(array, "chunks", None)
    if chunks:
        # Prefer whole HDF5 chunks, e.g. (2, 2, 200, 200).
        order = sorted(range(4), key=lambda i: chunks[i] / array.shape[i])
    else:
        strides = getattr(array, "strides", (4, 3, 2, 1))
        order = sorted(range(4), key=lambda i: -abs(strides[i]))
    return tuple(sorted(order[:2]))


def _sampling(shape, scan):
    """Return actual pixel indices. Preserve adjacent samples within each patch."""
    detector = _OTHER[scan]
    step = math.ceil(max(shape[i] for i in detector) / _MAX_SIDE)
    small = max(shape) <= _MAX_SIDE and math.prod(shape) <= 8 * 1024**2
    indices = []
    for i, n in enumerate(shape):
        if i in scan and not small and n > 3 * _WINDOW:
            starts = [(k*n//6 - _WINDOW//2) for k in (1, 3, 5)]
            indices.append(np.concatenate([np.arange(s, s + _WINDOW) for s in starts]))
        elif i in detector:
            # A common stride keeps circles circular and radii in detector px.
            indices.append(np.arange(((n-1) % step)//2, n, step))
        else:
            indices.append(np.arange(n))
    return indices


def _tiles(array, indices):
    """Convert sampled coordinates into bounded, regular HDF5/NumPy slices."""
    widths = [len(v) for v in indices]
    item = max(4, array.dtype.itemsize)
    while math.prod(widths)*item > _TILE_BYTES:
        # Split a sampled dimension first, keeping detector patches intact.
        i = max(range(4), key=lambda k: (widths[k] > 1 and len(indices[k]) < array.shape[k],
                                         widths[k]))
        widths[i] = (widths[i] + 1)//2
    parts = []
    for v, limit in zip(indices, widths):
        step = int(v[1] - v[0]) if len(v) > 1 else 1
        boundaries = [0, *(np.flatnonzero(np.diff(v) != step) + 1), len(v)]
        ranges = []
        for start, end in zip(boundaries, boundaries[1:]):
            for a in range(start, end, limit):
                b = min(a + limit, end)
                ranges.append((slice(int(v[a]), int(v[b-1])+1, step), slice(a, b)))
        parts.append(ranges)
    return product(*parts)


def _projections(array, indices, report, cancel):
    sizes = tuple(map(len, indices))
    maps = {p: np.zeros((sizes[p[0]], sizes[p[1]]), float) for p in _PAIRS}
    done = 0
    for tile in _tiles(array, indices):
        _check(cancel)
        read, write = zip(*tile)
        # np.maximum allocates a fresh tile, never modifying the input array.
        block = np.maximum(array[read], 0)
        if block.dtype.kind == "f" and not np.isfinite(block.max()):
            np.nan_to_num(block, copy=False, posinf=0.)
        for pair, out in maps.items():
            region = tuple(write[i] for i in pair)
            out[region] += block.sum(axis=_OTHER[pair], dtype=np.float64)
        done += block.size
        del block
        report(done / math.prod(sizes))
    return maps


def _rank(maps, indices, cancel):
    records = []
    for scan, detector in _OTHER.items():
        _check(cancel)
        dose = maps[scan]
        mean = dose.mean()
        cv = float(dose.std()/mean) if 0 < mean < math.inf else math.inf
        radius = 0.
        # Never fit a circle across missing strips or unequal pixel strides.
        strides = [np.diff(indices[i]) for i in detector]
        if (math.isfinite(cv) and min(maps[detector].shape) >= 8
                and all(np.all(s == strides[0][0]) for s in strides)):
            pattern = maps[detector] / dose.size
            h, w = pattern.shape
            _, _, r = refine_disk(pattern, ((w-1)/2, (h-1)/2, 0.))
            radius = float(r * strides[0][0])
        records.append(AxisCandidate(scan, detector, cv, radius))
    return tuple(sorted(records, key=lambda c: c.cv))


def _mad(a):
    return np.median(np.abs(a - np.median(a)))


def _fast_hint(dose, scan):
    """Vote on nine patches. Directional sample texture can also be smoother."""
    if min(dose.shape) < 3*_WINDOW:
        return None
    ratios = []
    for row in np.array_split(dose, 3, axis=0):
        for patch in np.array_split(row, 3, axis=1):
            u, v = (_mad(np.diff(patch, axis=i)) for i in (0, 1))
            if min(u, v) > 0:
                ratios.append(u/v)
    if len(ratios) >= 8:
        r = np.array(ratios)
        if np.median(r) > 1.2 and (r > 1).sum() >= 8:
            return scan[1]
        if np.median(r) < 1/1.2 and (r < 1).sum() >= 8:
            return scan[0]
    return None


def detect_axes(source: Source, progress=None, cancel=None) -> AxisDetection:
    """Rank six plane assignments, abstaining on ambiguous or conflicting data.

    Use an open Source. Call progress with fractions in [0, 1], and raise
    InterruptedError if cancel() returns true. No attributes or sidecar files
    are read. A padded RAW layout always requires scan axes (0, 1).
    """
    def report(fraction):
        if progress is not None:
            progress(fraction)
        _check(cancel)

    report(0.)
    array = source.stored
    scan = (0, 1) if source.padded_raw else _first_pass(array)
    indices = _sampling(array.shape, scan)
    maps = _projections(array, indices, lambda f: report(.5*f), cancel)
    records = _rank(maps, indices, cancel)
    best = records[0]
    allowed = not source.padded_raw or best.scan == (0, 1)
    # With interleaved storage we may initially have sampled only strips
    # of the real detector. Verify the proposed grouping with complete
    # frames (or a uniform detector grid for very large frames).
    if allowed and best.scan != scan and math.isfinite(best.cv):
        new = _sampling(array.shape, best.scan)
        if any(not np.array_equal(a, b) for a, b in zip(indices, new)):
            indices = new
            maps = _projections(array, new, lambda f: report(.5+.48*f), cancel)
            records = _rank(maps, new, cancel)
            allowed = records[0].scan == best.scan
            best = records[0]

    confident = (allowed and best.radius > 0 and sum(c.radius > 0 for c in records) == 1
                 and min(maps[best.scan].shape) >= 4 and best.cv < .25
                 and records[1].cv > max(.1, 4*best.cv))
    axes, fast = "YXyx", None
    if confident:
        labels = dict(zip(best.scan + best.detector, "YXyx"))
        axes = "".join(labels[i] for i in range(4))
        if all(len(indices[i]) == array.shape[i] for i in best.detector):
            fast = _fast_hint(maps[best.scan], best.scan)
    report(1.)
    return AxisDetection(axes, confident, fast, records)
