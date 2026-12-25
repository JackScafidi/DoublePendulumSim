import dataclasses
from dataclasses import FrozenInstanceError

import numpy as np
import pytest

from dpc.motor import MotorState
from dpc.params import Params
from dpc.sensors import Measurement, measure

P = Params()
S = np.array([0.11, 0.22, 0.33, 0.44, 0.55, 0.66])


def test_measurement_carries_no_rates():
    """The structural guard. Hardware measures neither cart velocity nor either
    angular rate, so no controller may be handed one."""
    names = {f.name for f in dataclasses.fields(Measurement)}
    assert names == {"t", "th1", "th2", "x_count", "dt"}
    for forbidden in ("xdot", "w1", "w2", "s", "state"):
        assert forbidden not in names


def test_angles_come_from_truth_today():
    m = measure(0.5, S, MotorState(), 1e-3, P)
    assert m.th1 == pytest.approx(S[1])
    assert m.th2 == pytest.approx(S[2])
    assert m.t == pytest.approx(0.5)
    assert m.dt == pytest.approx(1e-3)


def test_position_comes_from_the_step_counter_not_the_truth():
    """The cart has no position sensor. What the controller sees is the total
    of the steps it commanded."""
    st = MotorState(x_count=0.02)
    m = measure(0.0, S, st, 1e-3, P)
    assert m.x_count != pytest.approx(S[0])
    assert m.x_count == pytest.approx(0.02, abs=P.drive.step_res)


def test_reported_position_is_quantised_to_whole_microsteps():
    res = P.drive.step_res
    m = measure(0.0, S, MotorState(x_count=100.4 * res), 1e-3, P)
    assert m.x_count == pytest.approx(100 * res)


def test_measurement_is_frozen():
    m = measure(0.0, S, MotorState(), 1e-3, P)
    with pytest.raises(FrozenInstanceError):
        # The rejected assignment is what is under test, so the type
        # checker's objection to it is exactly the behaviour asserted.
        m.th1 = 0.0  # type: ignore[misc]


def test_hardware_preset_encoders_and_cart_sensor():
    """Proposed parts: 8192-count shoulder, 16384-count elbow reading th2 - th1,
    and a motor-shaft encoder, so x follows the real cart, not the steps."""
    from dpc.fidelity import HARDWARE

    st = MotorState(x_count=0.02)
    m = measure(0.0, S, st, 1e-3, P, dataclasses.replace(HARDWARE, angle_noise_std=0))
    q1, q2 = 2 * np.pi / 8192, 2 * np.pi / 16384
    assert m.th1 == pytest.approx(round(S[1] / q1) * q1)
    assert m.th2 - m.th1 == pytest.approx(round((S[2] - S[1]) / q2) * q2)
    qx = 2 * np.pi * P.drive.r_pulley / 16384
    assert m.x_count == pytest.approx(S[0], abs=qx)


def test_legacy_hardware_has_no_cart_sensor():
    from dpc.fidelity import LEGACY_HARDWARE

    fid = dataclasses.replace(LEGACY_HARDWARE, angle_noise_std=0)
    m = measure(0.0, S, MotorState(x_count=0.02), 1e-3, P, fid)
    assert m.x_count == pytest.approx(0.02, abs=P.drive.step_res)
