"""The closed loop and the fidelity toggle."""

import numpy as np
import pytest

from dpc.commands import Command, Hold, RunController, Sequential
from dpc.controllers.base import Controller
from dpc.experiments import EXPERIMENTS
from dpc.fidelity import HARDWARE, IDEAL, Fidelity
from dpc.loop import run
from dpc.model import build
from dpc.params import Params
from dpc.scoring import default_score
from dpc.sensors import quantise_angle

M = build()
P = Params()
NUDGED = np.array([0.0, 0.05, 0.05, 0.0, 0.0, 0.0])


class Spy(Controller):
    def reset(self):
        self.xs = []

    def update(self, t, x, ref):
        self.xs.append(np.array(x))
        return 0.0


def test_ideal_hands_the_controller_the_true_state():
    spy = Spy(P.ctrl.ts)
    log = run(M, NUDGED, RunController(spy), P, t_end=0.05, substeps=2)
    assert np.allclose(np.array(spy.xs), log.s)


def test_hardware_estimate_differs_from_truth_but_tracks_it():
    spy = Spy(HARDWARE.control_params(P).ctrl.ts)
    log = run(
        M, NUDGED, RunController(spy), P, t_end=0.2, substeps=2, fidelity=HARDWARE
    )
    err = np.abs(log.x_hat[:, 1:3] - log.s[:, 1:3])
    assert err.max() > 0.0
    assert err.max() < np.radians(1.0)


def test_delay_lands_the_command_late():
    f = Fidelity(delay_ticks=3)
    log = run(M, NUDGED, Hold(1.0), P, t_end=0.01, fidelity=f, substeps=1)
    assert np.all(log.u_applied[:3] == 0.0)
    assert np.all(log.u_applied[3:] == 1.0)


def test_control_every_runs_the_law_slower_and_holds_its_command():
    class Ramp(Spy):
        def update(self, t, x, ref):
            super().update(t, x, ref)
            return float(len(self.xs))

    f = Fidelity(control_every=4)
    law = Ramp(f.control_params(P).ctrl.ts)
    log = run(M, NUDGED, RunController(law), P, t_end=0.011, fidelity=f, substeps=1)
    assert law.dt == pytest.approx(4e-3)
    assert log.u_cmd.tolist() == [1.0] * 4 + [2.0] * 4 + [3.0] * 4
    assert np.allclose(np.array(law.xs), log.s[::4])


def test_command_durations_hold_at_the_laptop_rate():
    log = run(
        M,
        NUDGED,
        Sequential(Hold(1.0, duration=0.02), Hold(-1.0)),
        P,
        t_end=0.03,
        substeps=1,
        fidelity=HARDWARE,
    )
    assert np.all(log.u_cmd[:20] == 1.0)
    assert np.all(log.u_cmd[20:] == -1.0)


def test_a_law_built_for_the_wrong_dt_is_refused():
    with pytest.raises(ValueError, match="dt="):
        run(M, NUDGED, RunController(Spy(1e-3)), P, t_end=0.01, fidelity=HARDWARE)


def test_ideal_delivers_exactly_what_was_commanded():
    log = run(M, NUDGED, Hold(99.0), P, t_end=0.02, substeps=1)
    assert np.all(log.a_del == 99.0)


def test_hardware_limits_what_the_motor_delivers():
    log = run(M, NUDGED, Hold(99.0), P, t_end=0.5, substeps=1, fidelity=HARDWARE)
    assert np.abs(log.a_del).max() <= P.drive.a_max + 1e-9


def test_encoder_quantisation_rounds_to_whole_counts():
    q = 2 * np.pi / 4096
    assert quantise_angle(0.4 * q, 4096) == 0.0
    assert quantise_angle(0.6 * q, 4096) == pytest.approx(q)
    assert quantise_angle(0.123, None) == 0.123


def test_same_seed_same_noise():
    a = run(M, NUDGED, Command(), P, t_end=0.05, substeps=1, fidelity=HARDWARE)
    b = run(M, NUDGED, Command(), P, t_end=0.05, substeps=1, fidelity=HARDWARE)
    assert np.array_equal(a.meas, b.meas)


def test_until_done_stops_after_the_tree_finishes():
    log = run(M, NUDGED, Hold(0.0, duration=0.01), P, t_end=5.0, until_done=True)
    assert log.t[-1] == pytest.approx(0.009)  # ten ticks: 0 to 9 ms


def test_score_splits_by_segment():
    class Zero(Controller):
        def reset(self):
            pass

        def update(self, t, x, ref):
            return 0.0

    tree = Sequential(
        RunController(Zero(P.ctrl.ts), duration=0.05, name="first"),
        RunController(Zero(P.ctrl.ts), duration=0.05, name="second"),
    )
    log = run(M, NUDGED, tree, P, t_end=0.2, substeps=1, until_done=True)
    scores = default_score(log)
    assert [s.label for s in scores] == ["whole run", "first", "second"]
    assert scores[0].max_angle_err == pytest.approx(0.05, abs=0.02)
    assert scores[0].effort == 0.0


def test_every_registered_experiment_runs_in_both_modes():
    for exp in EXPERIMENTS.values():
        for fid in (IDEAL, HARDWARE):
            tree = exp.build(fid.control_params(P))
            log = run(M, exp.start, tree, P, t_end=0.2, substeps=1, fidelity=fid)
            assert np.all(np.isfinite(log.s))
            exp.score(log)
