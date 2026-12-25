"""Your experiments. Each one is a function that builds a command tree.

The framework is in dpc/commands.py (same shape as FTCLib, which your 22581
autos use). This file is yours: add an experiment by writing a function and
decorating it. It shows up in the dashboard's Experiments tab automatically.

    @experiment("Short label", start="nudged", t_max=20.0)
    def my_experiment(p: Params) -> Command:
        pid = PID(dt=p.ctrl.ts, ...)
        return Sequential(
            RunController(pid, ref=UPRIGHT, duration=5.0),
            Wait(1.0),
            ...
        )

    start   where the pendulum begins: a scenario key from dpc/scenarios.py
            ("hanging", "upright", "nudged", "folded", "flat") or a (6,) state.
    t_max   s. Hard stop, even if the tree has not finished.
    score   optional function(Log) -> list[Score]; defaults to
            scoring.default_score (whole run plus one block per controller).
            The score measures error from rig.ref, which RunController sets
            and which otherwise stays upright (zeros) unless you set it.

The function is called again on every start and restart, so build fresh
controllers inside it. Never share one controller object between runs.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

import numpy as np

from dpc.commands import (  # noqa: F401
    Command,
    Deadline,
    Hold,
    Instant,
    Parallel,
    Race,
    Run,
    RunController,
    Sequential,
    Wait,
    WaitUntil,
)
from dpc.params import Params
from dpc.scenarios import by_key
from dpc.scoring import default_score

UPRIGHT = np.zeros(6)
"""Both links straight up, cart at centre, everything still."""

HANGING = np.array([0.0, np.pi, np.pi, 0.0, 0.0, 0.0])


@dataclass(frozen=True)
class Experiment:
    key: str
    label: str
    build: Callable[[Params], Command]
    start: np.ndarray
    t_max: float
    score: Callable
    note: str


EXPERIMENTS: dict[str, Experiment] = {}


def experiment(
    label: str,
    start: str | np.ndarray = "hanging",
    t_max: float = 10.0,
    score: Callable | None = None,
):
    """Register the decorated function as an experiment."""
    s0 = by_key(start).s0 if isinstance(start, str) else np.asarray(start)

    def wrap(fn: Callable[[Params], Command]):
        EXPERIMENTS[fn.__name__] = Experiment(
            key=fn.__name__,
            label=label,
            build=fn,
            start=np.array(s0, float),
            t_max=t_max,
            score=score or default_score,
            note=(fn.__doc__ or "").strip(),
        )
        return fn

    return wrap


# --------------------------------------------------------------------------
# A working example that needs no controller of yours
# --------------------------------------------------------------------------


@experiment("Push left, then right", start="hanging", t_max=6.0)
def push_left_right(p: Params) -> Command:
    """Open-loop pushes from hanging: no controller, just the motor. Shows what
    a command alone does to the links, and exercises the framework end to end."""
    return Sequential(
        # Score against hanging, not upright: there is no controller here to
        # set a reference, and rig.ref defaults to upright.
        Instant(lambda rig: setattr(rig, "ref", HANGING), name="score vs hanging"),
        Hold(-2.0, duration=0.3, name="push left"),
        Hold(+2.0, duration=0.3, name="brake"),
        Wait(1.5),
        Hold(+2.0, duration=0.3, name="push right"),
        Hold(-2.0, duration=0.3, name="brake"),
        WaitUntil(lambda rig: rig.t > 5.5, name="watch it swing"),
    )


# --------------------------------------------------------------------------
# Yours to fill in. Uncomment once the controllers exist.
# --------------------------------------------------------------------------

# from dpc.controllers.pid import PID
# from dpc.controllers.lqr import LQR
# from dpc.controllers.mpc import MPC
#
#
# @experiment("PID, then LQR, then MPC", start="nudged", t_max=20.0)
# def pid_lqr_mpc(p: Params) -> Command:
#     """Hand the same balance problem to each law in turn."""
#     dt = p.ctrl.ts
#     return Sequential(
#         RunController(PID(dt), ref=UPRIGHT, duration=5.0),   # TODO gains
#         RunController(LQR(dt), ref=UPRIGHT, duration=5.0),   # TODO Q, R
#         RunController(MPC(dt), ref=UPRIGHT, duration=5.0),   # TODO horizon
#     )
#
#
# @experiment("LQR, fall back when it tips too far", start="nudged")
# def lqr_with_fallback(p: Params) -> Command:
#     """TODO: what should happen when |th1| grows past the linear region?"""
#     dt = p.ctrl.ts
#     too_far = lambda rig: abs(rig.x[1]) > np.radians(20)     # noqa: E731
#     return Sequential(
#         RunController(LQR(dt), ref=UPRIGHT, until=too_far),
#         Hold(0.0, duration=1.0, name="give up"),
#     )
