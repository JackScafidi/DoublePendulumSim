"""The boundary between hardware and software, made explicit.

Everything above this line is truth the simulator happens to know. Everything
below it is what firmware actually has at the top of a control tick. The
Measurement struct is the whole of that second list -- if a quantity is not in
it, no controller may use it.
"""

import math
from dataclasses import dataclass

import numpy as np

from dpc.fidelity import IDEAL, Fidelity
from dpc.motor import MotorState, step_count
from dpc.params import Params


@dataclass(frozen=True)
class Measurement:
    """Three signals and the timing they belong to. Nothing else exists.

    There are no rates here, because the hardware measures none: a controller
    that needs theta1dot must difference the angles itself, exactly as it will
    on the bench.
    """

    t: float
    """s since start."""

    th1: float
    """rad. Encoder at the cart joint. Quantised on hardware."""

    th2: float
    """rad. Encoder at the elbow. Quantised on hardware."""

    x_count: float
    """m. Position implied by the total of the steps commanded.

    Not a sensor reading. On an open-loop stepper the cart has no position
    reference at all, so this is the controller's own history played back to
    it, and it drifts silently from the truth whenever the motor slips."""

    dt: float
    """s. The control period this reading belongs to. Passed in rather than
    read from a clock, so the same controller runs at any rate, in simulation
    or on the target, without edits."""


def quantise_angle(theta: float, cpr: int | None) -> float:
    """Round an angle to the nearest whole encoder count.

    Absolute angle rather than wrapped: the project measures angles as a
    continuous quantity (pi is hanging, 2*pi is a full turn later), and the
    firmware will unwrap its encoder the same way.
    """
    if cpr is None:
        return theta
    q = 2.0 * math.pi / cpr
    return round(theta / q) * q


def measure(
    t: float,
    s: np.ndarray,
    st: MotorState,
    dt: float,
    p: Params,
    fid: Fidelity = IDEAL,
    rng: np.random.Generator | None = None,
) -> Measurement:
    """Build a measurement from the true state and the motor's own counter.

    Noise then quantisation, in that order, because that is the order the
    hardware applies them: the magnet wobbles, then the encoder rounds. Under
    the ideal fidelity both are off and the angles are copied from truth.
    """
    th1, th2 = float(s[1]), float(s[2])
    if fid.angle_noise_std > 0.0:
        if rng is None:
            raise ValueError("angle noise needs a random generator")
        th1 += float(rng.normal(0.0, fid.angle_noise_std))
        th2 += float(rng.normal(0.0, fid.angle_noise_std))
    return Measurement(
        t=t,
        th1=quantise_angle(th1, fid.encoder_cpr),
        th2=quantise_angle(th2, fid.encoder_cpr),
        x_count=step_count(st, p) * p.drive.step_res,
        dt=dt,
    )
