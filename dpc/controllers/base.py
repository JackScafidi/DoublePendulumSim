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
"""

from abc import ABC, abstractmethod

import numpy as np


class Controller(ABC):
    """Subclass this. Two methods, both required."""

    def __init__(self, dt: float):
        self.dt = dt
        """s. The control period update() will be called at."""

    @abstractmethod
    def reset(self) -> None:
        """Zero every internal state: integrators, previous errors, warm
        starts. Called when the controller becomes active in an experiment,
        and again on every restart."""

    @abstractmethod
    def update(self, t: float, x: np.ndarray, ref: np.ndarray) -> float:
        """One control tick. Return the commanded cart acceleration in m/s^2."""
