"""A stand-in controller that exists only to show live tuning.

Shake is not a control law: it ignores the state and drives the cart open
loop. It declares two tunables, so the dashboard's Tuning card gets two
sliders, and the "Tuning demo" experiment below lets you drag them while the
pendulum swings. Copy the pattern into your own controllers; see Tunable in
dpc/controllers/base.py.
"""

import math

import numpy as np

from dpc.commands import Command, RunController
from dpc.controllers.base import Controller, Tunable
from dpc.experiments import experiment
from dpc.params import Params


class Shake(Controller):
    """Cart position follows -amp * (1 - cos(phase)): a back-and-forth of
    2 * amp that starts from rest."""

    tunables = (
        Tunable("amp", default=0.05, lo=0.0, hi=0.15, unit="m"),
        Tunable("freq", default=1.0, lo=0.2, hi=3.0, unit="Hz", log=True),
    )

    def reset(self) -> None:
        self._phase = 0.0

    def update(self, t: float, x: np.ndarray, ref: np.ndarray) -> float:
        w = 2 * math.pi * self.freq
        self._phase += w * self.dt  # phase, not w*t, so a freq drag is smooth
        return -self.amp * w * w * math.cos(self._phase)


@experiment("Tuning demo: shake the cart", start="hanging", t_max=60.0)
def tuning_demo(p: Params) -> Command:
    """Open-loop shake with live sliders. Drag freq toward the links' swing
    frequency and watch them pump up. Not one of your controllers."""
    return RunController(Shake(p.ctrl.ts), ref=np.array([0, np.pi, np.pi, 0, 0, 0]))
