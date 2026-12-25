"""Scoring a run: the same handful of numbers for every experiment.

Each metric is computed for the whole run and again for every Segment (one per
RunController), so "PID 5 s, then LQR 5 s, then MPC 5 s" can be compared
segment by segment on identical starting conditions.

Scores use the TRUE state, not the estimate: the score is the judge, not a
participant, and under the hardware toggle the estimate is exactly the thing
that might be lying.

An experiment can replace the default with its own function of the Log; see
the `score=` argument to @experiment in dpc/experiments.py.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

import numpy as np

if TYPE_CHECKING:
    from dpc.loop import Log


@dataclass(frozen=True)
class Band:
    """How close counts as settled."""

    angle: float = math.radians(2.0)
    """rad. Both link angles within this of the reference."""

    x: float = 0.01
    """m. Cart within this of the reference position."""


def wrap(a: np.ndarray) -> np.ndarray:
    """Angle error folded into (-pi, pi], so 2*pi - 0.01 reads as -0.01."""
    return (a + np.pi) % (2.0 * np.pi) - np.pi


@dataclass(frozen=True)
class Score:
    """One block of metrics over one stretch of time."""

    label: str
    t0: float
    t1: float
    settle_time: float
    """s from the start of the stretch until the state enters the band and
    never leaves it again. NaN if it never settles."""
    max_angle_err: float
    """rad. Worst |angle - ref| over either link."""
    max_cart_travel: float
    """m. Worst |x| -- distance from rail centre, because the end stops are
    what limits you, not the reference."""
    effort: float
    """(m/s^2)^2 s. Integral of commanded acceleration squared."""
    rms_angle_err: float
    """rad. RMS of the larger link error."""
    rail_ticks: int
    """Ticks the step counter spent pinned against an end stop."""
    final_angle_err: float
    """rad. Worst link error on the last tick."""
    extra: dict = field(default_factory=dict)
    """Anything an experiment's own score function wants to add."""

    def rows(self) -> list[tuple[str, str, str]]:
        """(name, value, unit) rows for the dashboard."""
        st = "—" if math.isnan(self.settle_time) else f"{self.settle_time:.2f}"
        out = [
            ("settle time", st, "s"),
            ("max angle error", f"{math.degrees(self.max_angle_err):.1f}",
             "deg"),
            ("rms angle error", f"{math.degrees(self.rms_angle_err):.2f}",
             "deg"),
            ("final angle error",
             f"{math.degrees(self.final_angle_err):.2f}", "deg"),
            ("max cart travel", f"{self.max_cart_travel * 100:.1f}", "cm"),
            ("effort ∫u²dt", f"{self.effort:.2f}", "m²/s³"),
            ("rail contact", f"{self.rail_ticks}", "ticks"),
        ]
        out += [(k, f"{v:.4g}" if isinstance(v, float) else str(v), "")
                for k, v in self.extra.items()]
        return out


def score_window(log: Log, t0: float, t1: float, label: str = "run",
                 band: Band = Band()) -> Score:
    """Metrics over ticks with t0 <= t <= t1."""
    t = log.t
    sel = (t >= t0 - 1e-12) & (t <= t1 + 1e-12)
    if not sel.any():
        nan = math.nan
        return Score(label, t0, t1, nan, nan, nan, nan, nan, 0, nan)

    tt = t[sel]
    s = log.s[sel]
    ref = log.ref[sel]
    u = log.u_cmd[sel]

    err_ang = np.abs(wrap(s[:, 1:3] - ref[:, 1:3]))
    worst = err_ang.max(axis=1)
    err_x = np.abs(s[:, 0] - ref[:, 0])

    inside = (worst <= band.angle) & (err_x <= band.x)
    if inside[-1]:
        # Last tick outside the band, plus one, is where it settled for good.
        outside = np.flatnonzero(~inside)
        k = 0 if outside.size == 0 else int(outside[-1]) + 1
        settle = float(tt[k] - tt[0])
    else:
        settle = math.nan

    dt = float(np.median(np.diff(tt))) if tt.size > 1 else 0.0
    return Score(
        label=label, t0=float(tt[0]), t1=float(tt[-1]),
        settle_time=settle,
        max_angle_err=float(worst.max()),
        max_cart_travel=float(np.abs(s[:, 0]).max()),
        effort=float(np.sum(u * u) * dt),
        rms_angle_err=float(np.sqrt(np.mean(worst * worst))),
        rail_ticks=int(np.count_nonzero(log.pinned[sel])),
        final_angle_err=float(worst[-1]),
    )


def default_score(log: Log) -> list[Score]:
    """The whole run first, then one Score per segment."""
    if len(log.t) == 0:
        return []
    out = [score_window(log, float(log.t[0]), float(log.t[-1]), "whole run")]
    for seg in log.segments:
        t1 = seg.t1 if not math.isnan(seg.t1) else float(log.t[-1])
        out.append(score_window(log, seg.t0, t1, seg.label))
    return out
