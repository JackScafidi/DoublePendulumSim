"""Reconstructing what the hardware does not measure: Measurement in, state out.

In the controller pipeline this is the block BEFORE the controller:

    sensors -> Estimator -> x_hat -> Controller.update(t, x_hat, ref) -> u
            -> actuator limits (motor.py) -> plant

Every estimator turns one Measurement (two angles, a step count, no rates) into
a full 6-state estimate [x, th1, th2, xdot, w1, w2]. Two ship here:

    TruthEstimator            -- simulation only. Returns the true state, so a
                                 control law can be checked before estimation
                                 error is allowed to muddy it.
    FiniteDifferenceEstimator -- builds the state from the measurement alone by
                                 differencing and low-passing, below.

A Kalman filter or observer of your own goes here too: implement reset() and
update(m, truth) -> x_hat, add a name to Fidelity.estimator, and add it to
make_estimator().

The original note on rate estimation follows.

The encoders give angles; a controller needs angular rates. Differencing is the
crudest way to get them and it amplifies quantisation noise, so the difference
is low-passed. This is deliberately the simplest thing that works -- it is the
seat an observer takes later, once there is a plant worth observing.

Lives on the controller's side of the wire, because on the target it runs on
the MCU alongside the control law.
"""

import math
from typing import Protocol

import numpy as np

from dpc.sensors import Measurement


class RateEstimator:
    """Backward difference of each angle with a first-order low-pass.

    The two channels are independent; nothing here couples them, and nothing
    here knows about the plant. Fixed-size scalar state and no allocation, for
    transcription to C++.
    """

    __slots__ = ("tau", "_th1", "_th2", "_w1", "_w2", "_primed")

    def __init__(self, tau: float = 0.0):
        self.tau = tau
        """s. Filter time constant. Zero gives a raw difference."""
        self.reset()

    def reset(self) -> None:
        """Forget everything. The next update primes the difference and reports
        zero rates rather than inventing one from a single sample."""
        self._th1 = 0.0
        self._th2 = 0.0
        self._w1 = 0.0
        self._w2 = 0.0
        self._primed = False

    def update(self, th1: float, th2: float, dt: float) -> tuple[float, float]:
        """One tick. Returns (w1, w2) in rad/s."""
        if not self._primed:
            self._th1 = th1
            self._th2 = th2
            self._primed = True
            return 0.0, 0.0

        raw1 = (th1 - self._th1) / dt
        raw2 = (th2 - self._th2) / dt
        self._th1 = th1
        self._th2 = th2

        if self.tau > 0.0:
            # Exact zero-order-hold response, matching the lag in motor.py so
            # the two filters in the loop are discretised the same way.
            alpha = 1.0 - math.exp(-dt / self.tau)
            self._w1 = self._w1 + alpha * (raw1 - self._w1)
            self._w2 = self._w2 + alpha * (raw2 - self._w2)
        else:
            self._w1 = raw1
            self._w2 = raw2

        return self._w1, self._w2


class Estimator(Protocol):
    """The contract every estimator meets."""

    def reset(self) -> None:
        """Forget everything. Called at the start of every run and restart."""
        ...

    def update(self, m: Measurement, truth: np.ndarray) -> np.ndarray:
        """One tick. Returns the (6,) state estimate.

        `truth` is passed to every estimator so the loop never branches on
        which one it holds, but only TruthEstimator may read it. Anything that
        will run on the MCU must ignore it.
        """
        ...


class TruthEstimator:
    """The ideal sim's estimator: no estimation at all."""

    def reset(self) -> None:
        pass

    def update(self, m: Measurement, truth: np.ndarray) -> np.ndarray:
        return np.array(truth, dtype=float, copy=True)


class FiniteDifferenceEstimator:
    """Angles from the encoders, x from the step counter, every rate by
    backward difference through the same first-order low-pass.

    The cart rate is differenced from x_count like the angles are, rather than
    read from the motor's own commanded rate: the controller does not get to
    see inside the step generator, only the count it reads back.
    """

    __slots__ = ("_rates", "_x", "_xd", "_primed", "tau")

    def __init__(self, tau: float = 5e-3):
        self.tau = tau
        self._rates = RateEstimator(tau)
        self.reset()

    def reset(self) -> None:
        self._rates.reset()
        self._x = 0.0
        self._xd = 0.0
        self._primed = False

    def update(self, m: Measurement, truth: np.ndarray) -> np.ndarray:
        w1, w2 = self._rates.update(m.th1, m.th2, m.dt)
        if not self._primed:
            self._x = m.x_count
            self._primed = True
        else:
            raw = (m.x_count - self._x) / m.dt
            self._x = m.x_count
            if self.tau > 0.0:
                alpha = 1.0 - math.exp(-m.dt / self.tau)
                self._xd = self._xd + alpha * (raw - self._xd)
            else:
                self._xd = raw
        return np.array([m.x_count, m.th1, m.th2, self._xd, w1, w2])


def make_estimator(name: str, tau: float = 5e-3) -> Estimator:
    """Build the estimator a Fidelity names."""
    if name == "truth":
        return TruthEstimator()
    if name == "finite_difference":
        return FiniteDifferenceEstimator(tau)
    raise ValueError(f"unknown estimator {name!r}")
