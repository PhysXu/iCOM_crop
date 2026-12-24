"""Relative detector handedness with explicit abstention, independent of axis names."""
from __future__ import annotations

from dataclasses import dataclass, replace

import numpy as np

from icom_core import check, curl_energy
from icom_focus import parallax_scores


@dataclass(frozen=True)
class MirrorReport:
    # Pair indices 0 and 1 refer to Mirror qy off and on.
    curl: tuple
    votes: tuple
    phase: tuple | None
    choice: bool | None
    reason: str


def _curl_pair(raw, p):
    return tuple(curl_energy(*raw, replace(p, flip_y=flip)) for flip in (False, True))


def _vote(costs):
    if None in costs:
        return None
    # A small gap or nearly one-dimensional contrast is ambiguous.
    if min(costs) > .22 or abs(costs[0] - costs[1]) < .09:
        return None
    return int(costs[1] < costs[0])


def assess_mirror(src, p, radius, raw, flux, replacements, progress, cancel, nbed=False):
    """Compare both parities on exactly the same frames. No file or axis labels."""
    check(cancel)
    costs = _curl_pair(raw, p)
    spatial = _vote(costs)
    h, w = raw[0].shape
    votes = [0, 0]
    if min(h, w) >= 32:
        for rows in np.array_split(np.arange(h), 2):
            for cols in np.array_split(np.arange(w), 2):
                check(cancel)
                patch = tuple(v[rows[0]:rows[-1]+1, cols[0]:cols[-1]+1] for v in raw)
                vote = _vote(_curl_pair(patch, p))
                if vote is not None:
                    votes[vote] += 1
    if spatial is not None and (votes[spatial] < 3 or votes[1-spatial]):
        spatial = None

    # Strong defocus can make the uncorrected COM almost curl-insensitive.
    # A consistent two-dimensional phase slope can then determine parity.
    phase = parallax = None
    if radius > 0 and min(h, w) >= 32:
        try:
            phase = parallax_scores(src, p, radius, flux, replacements, progress, cancel, nbed)
        except ValueError:
            pass  # no supported aperture, frequency band or neighboring views
        if phase is not None:
            off, on, rms, support = phase
            if (np.isfinite(phase).all() and .12 <= rms <= 2.5 and support >= .08
                    and max(off, on) >= .75 and abs(off-on) >= .10):
                parallax = int(on > off)
    check(cancel)
    if spatial is not None and parallax is not None and spatial != parallax:
        choice, reason = None, 'conflict'
    elif parallax is not None:
        choice, reason = bool(parallax), 'both' if spatial is not None else 'phase'
    elif spatial is not None:
        choice, reason = bool(spatial), 'curl'
    else:
        choice, reason = None, 'weak'
    return MirrorReport(costs, tuple(votes), phase, choice, reason)
