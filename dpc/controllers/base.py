"""The one interface every controller implements.

This is the discrete-time form used across industry: Simulink's discrete
blocks, ros2_control controllers, PX4's rate loops and most MCU firmware all
look like this.

    class Controller:
        reset()                    # back to a blank internal state
        update(t, x, ref) -> u     # one control tick, called every dt seconds

Where it sits in the loop, once per tick:

    sensors ──> estimator ──> x ──> Controller.update(t, x, ref) ──> u
                                                                     │
    plant <── motor/actuator limits (saturation, rate, lag) <────────┘

    t    s. Time since the experiment started.
    x    (6,) state estimate [x, th1, th2, xdot, w1, w2].
         x in m along the rail, + to the right.
         th1, th2 in rad, ABSOLUTE angles measured from straight up, positive
         tipping toward +x. 0 is inverted, pi is hanging. th2 is link 2's own
         angle from vertical, not its angle relative to link 1.
         Rates in m/s and rad/s.
         In the ideal sim this is the true state. In the hardware-mimic sim it
         comes from the estimator and is noisy, quantised and a little late.
    ref  (6,) the state you want, in the same layout. Upright at centre is
         zeros(6).
    u    float. Commanded cart ACCELERATION in m/s^2, not force. The cart is
         driven by a stepper through a belt, and a step/dir stepper can only be
         told how fast to change its step rate. See dpc/dynamics.py
         (deriv_accel) for how the plant takes it.

Two things are deliberately not the controller's job:
    * estimation   happens before it (dpc/estimation.py)
    * saturation   happens after it (dpc/motor.py under the hardware toggle)
You may still clamp inside your own law, for anti-windup for instance. That is
a design decision worth making on purpose.

The sample period is fixed and given to the constructor, so a law can
precompute anything that depends on it (a discretised gain, a filter alpha).

Live tuning (optional). List the numbers you want on sliders in `tunables`
and the dashboard's Tuning card builds one slider per entry and writes the
value into the running controller between ticks:

    class MyLaw(Controller):
        tunables = (
            Tunable("kp", default=10.0, lo=0.0, hi=100.0),
            Tunable("q_th", default=1.0, lo=1e-3, hi=1e3, log=True),
        )

    Each entry becomes an attribute, self.kp, set to its default before your
    __init__ body runs. Read it in update() like any other attribute. If a
    value feeds something precomputed (an LQR gain from Q), override
    set_tunable() to recompute it. On the MCU the same list becomes the set of
    parameters the serial link is allowed to write.
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True)
class Tunable:
    """One live-tunable number on a controller."""

    name: str
    """Attribute name on the controller, e.g. "kp"."""
    default: float
    lo: float
    hi: float
    """Slider range. The dashboard clamps to it."""
    unit: str = ""
    log: bool = False
    """Log-spaced slider, for values that span decades (weights, some gains).
    Needs lo > 0."""


class Controller(ABC):
    """Subclass this. Two methods, both required."""

    tunables: tuple[Tunable, ...] = ()
    """Optional. Numbers the dashboard may change while the controller runs."""

    def __init__(self, dt: float):
        self.dt = dt
        """s. The control period update() will be called at."""
        for p in self.tunables:
            setattr(self, p.name, p.default)

    def set_tunable(self, name: str, value: float) -> None:
        """Called by the dashboard between ticks. Override to recompute
        anything derived from the value, and call super() first."""
        if name not in {p.name for p in self.tunables}:
            raise KeyError(f"{type(self).__name__} has no tunable {name!r}")
        setattr(self, name, float(value))

    @abstractmethod
    def reset(self) -> None:
        """Zero every internal state: integrators, previous errors, warm
        starts. Called when the controller becomes active in an experiment,
        and again on every restart."""

    @abstractmethod
    def update(self, t: float, x: np.ndarray, ref: np.ndarray) -> float:
        """One control tick. Return the commanded cart acceleration in m/s^2."""
