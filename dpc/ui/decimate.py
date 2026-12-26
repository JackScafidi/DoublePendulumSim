"""Thin a trace to what the screen can show, without losing a spike.

A 6 s window holds 6000 samples and a plot is 600 pixels wide, so nine samples
in ten land on top of another one. Each bin of time about one pixel wide keeps
its lowest and its highest sample, in the order they came, which draws the same
pixels: a spike one sample wide is the extreme of its bin and always survives.

Bins sit on multiples of the bin width in absolute time, not on the start of
the window. A bin then holds the same samples on every frame it is visible, so
the trace slides instead of shimmering.
"""

import numpy as np


def bins(t: np.ndarray, width: float) -> np.ndarray | None:
    """The index each occupied bin starts at, or None if thinning gains nothing.

    One answer serves every channel sampled at `t`, which must ascend.
    """
    if len(t) == 0 or not width > 0.0:
        return None
    k = np.floor(t / width)
    starts = np.flatnonzero(np.r_[True, k[1:] != k[:-1]])
    return starts if 2 * len(starts) + 2 < len(t) else None


def extremes(y: np.ndarray, starts: np.ndarray | None) -> np.ndarray | slice:
    """What to keep of `y`: an ascending index, at most two samples a bin plus
    the first and last of all, so both ends of the trace stay put.

    NaN never counts as an extreme. A bin of nothing but NaN keeps one, so the
    gap it draws survives too.
    """
    if starts is None:
        return slice(None)
    n = len(y)
    counts = np.diff(starts, append=n)
    keep = np.zeros(n, dtype=bool)
    keep[[0, -1]] = True
    for pick in (np.fmin, np.fmax):
        best = pick.reduceat(y, starts)
        hit = np.flatnonzero(y == np.repeat(best, counts))
        # First hit of each bin: written backwards, the earliest lands last.
        first = starts.copy()
        first[(np.searchsorted(starts, hit, side="right") - 1)[::-1]] = hit[::-1]
        keep[first] = True
    return np.flatnonzero(keep)
