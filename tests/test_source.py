import numpy as np
import pytest

from dpc.commands import Command as Idle
from dpc.commands import Hold
from dpc.fidelity import Fidelity
from dpc.model import ModelConfig
from dpc.model import build as build_model
from dpc.params import Params
from dpc.scenarios import by_key
from dpc.ui.sample import Command
from dpc.ui.source import SimSource

M = build_model(ModelConfig())
MOTOR = Fidelity(name="motor", motor_limits=True)


def _src(**kw):
    return SimSource(M, Params(), fidelity=MOTOR, **kw)


def _go(src, a=2.0, key="hanging", t_end=5.0):
    src.start(lambda: Hold(a), by_key(key).s0, t_end)


def test_poll_produces_only_what_the_clock_asks_for():
    """Nothing is computed ahead of the playback cursor."""
    src = _src()
    _go(src)
    first = src.poll(0.010)
    assert len(first) == 11
    assert first[-1].t == pytest.approx(0.010)
    assert src.poll(0.010) == []


def test_samples_are_contiguous_across_polls():
    src = _src()
    _go(src)
    got = src.poll(0.005) + src.poll(0.012)
    assert [s.t for s in got] == pytest.approx(list(np.arange(13) * 1e-3))


def test_truth_estimate_and_ref_are_populated_in_simulation():
    src = _src()
    _go(src, key="nudged")
    s = src.poll(0.002)[0]
    for v in (s.truth, s.x_hat, s.ref):
        assert v is not None and v.shape == (6,)


def test_it_stops_at_t_end():
    src = _src()
    _go(src, t_end=1.0)
    src.poll(6.0)
    assert src.done
    assert src.poll(10.0) == []


def test_hanging_at_rest_under_no_command_does_not_move():
    src = _src()
    src.start(Idle, by_key("hanging").s0, 1.0)
    out = src.poll(0.05)
    assert out[-1].truth == pytest.approx(by_key("hanging").s0, abs=1e-9)


def test_drive_parameters_can_be_commanded():
    src = _src()
    _go(src, a=99.0)
    src.send(Command(kind="set_param", name="drive.a_max", value=1.0))
    out = src.poll(0.5)
    assert max(abs(s.a_del) for s in out) == pytest.approx(1.0, rel=1e-6)


def test_an_unknown_command_target_is_refused_rather_than_ignored():
    src = _src()
    _go(src)
    with pytest.raises(ValueError, match="unknown command target"):
        src.send(Command(kind="set_param", name="plant.m1", value=1.0))


def test_reset_rebuilds_the_tree_and_returns_to_the_start():
    built = []

    def build():
        built.append(1)
        return Hold(1.0)

    src = _src()
    src.start(build, by_key("nudged").s0, 5.0)
    src.poll(0.2)
    src.send(Command(kind="reset"))
    out = src.poll(0.0)
    assert out[0].t == 0.0
    assert out[0].truth == pytest.approx(by_key("nudged").s0)
    assert len(built) == 2


def test_stop_ends_the_run():
    src = _src()
    _go(src)
    src.poll(0.1)
    src.send(Command(kind="stop"))
    assert src.done
    assert src.poll(1.0) == []


def test_a_poll_is_bounded_so_the_ui_cannot_freeze():
    """Out of time, it hands over what it has and says it was cut short."""
    src = _src()
    _go(src)
    assert len(src.poll(4.0, budget_s=0.0)) == 1
    assert src.cut_short
    src.poll(0.1)
    assert not src.cut_short


def test_a_budget_changes_when_samples_come_never_what_they_are():
    whole, pieces = _src(), _src()
    _go(whole, t_end=0.2)
    _go(pieces, t_end=0.2)
    want, got = whole.poll(1.0), []
    while not pieces.done:
        got += pieces.poll(1.0, budget_s=0.0)
    assert [s.t for s in got] == [s.t for s in want]
    assert np.array_equal([s.truth for s in got], [s.truth for s in want])


def test_substeps_default_is_the_dashboard_value_not_the_library_one():
    assert _src().substeps == 2
    assert Params().ctrl.substeps == 10
