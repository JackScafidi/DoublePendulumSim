import os

import numpy as np
import pytest

from dpc.commands import Hold, RunController, Sequential, controllers_in
from dpc.controllers.base import Controller, Tunable
from dpc.demo import Shake


class Gain(Controller):
    tunables = (
        Tunable("k", default=2.0, lo=0.0, hi=10.0),
        Tunable("w", default=1.0, lo=0.01, hi=100.0, log=True),
    )

    def reset(self) -> None:
        pass

    def update(self, t, x, ref) -> float:
        return self.k


def test_tunables_become_attributes_at_their_defaults():
    g = Gain(0.001)
    assert (g.k, g.w) == (2.0, 1.0)


def test_set_tunable_writes_and_rejects_unknown_names():
    g = Gain(0.001)
    g.set_tunable("k", 4)
    assert g.k == 4.0
    with pytest.raises(KeyError):
        g.set_tunable("nope", 1.0)


def test_controllers_in_walks_groups_and_dedupes():
    a, b = Gain(0.001), Gain(0.001)
    tree = Sequential(
        RunController(a, name="first", duration=1.0),
        Hold(0.0, duration=0.1),
        Sequential(RunController(b, duration=1.0), RunController(a, duration=1.0)),
    )
    assert controllers_in(tree) == [("first", a), ("Gain", b)]


def test_shake_follows_its_sliders():
    s = Shake(0.001)
    s.reset()
    u0 = s.update(0.0, np.zeros(6), np.zeros(6))
    s.reset()
    s.set_tunable("amp", 2 * s.amp)
    assert s.update(0.0, np.zeros(6), np.zeros(6)) == pytest.approx(2 * u0)


# -- the dashboard ---------------------------------------------------------

pytest.importorskip("PySide6")
pytest.importorskip("pyqtgraph")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication  # noqa: E402

from dpc.model import ModelConfig  # noqa: E402
from dpc.model import build as build_model  # noqa: E402
from dpc.ui.app import Dashboard  # noqa: E402
from dpc.ui.panels.tuning import STEPS, from_frac, to_frac  # noqa: E402

M = build_model(ModelConfig())


@pytest.fixture
def dash():
    _ = QApplication.instance() or QApplication([])
    d = Dashboard(model=M)
    d._timer.stop()
    yield d
    d.close()


def _pick(dash, key: str) -> None:
    combo = dash.experiments.experiment
    combo.setCurrentIndex(combo.findData(key))


def _shake(dash) -> Shake:
    return next(c for _, c in dash.source._targets if isinstance(c, Shake))


def test_slider_mapping_round_trips_linear_and_log():
    for p in Gain.tunables:
        for v in (p.lo, p.default, p.hi):
            assert from_frac(p, to_frac(p, v)) == pytest.approx(v)


def test_gains_tab_hidden_until_an_experiment_declares_tunables(dash):
    _pick(dash, "push_left_right")
    dash.run()
    assert not dash.inspector.isTabVisible(dash.gains_tab)
    _pick(dash, "tuning_demo")
    dash.run()
    assert dash.inspector.isTabVisible(dash.gains_tab)
    assert list(dash.tuning.rows) == ["Shake.amp", "Shake.freq"]


def test_dragging_a_slider_retunes_the_running_controller(dash):
    _pick(dash, "tuning_demo")
    dash.run()
    dash.tick(dt=0.1)
    dash.tuning.rows["Shake.amp"].slider.setValue(STEPS)
    assert _shake(dash).amp == pytest.approx(0.15)
    assert dash.tuning.rows["Shake.amp"].modified


def test_tuned_values_survive_restart_and_reset_returns_defaults(dash):
    _pick(dash, "tuning_demo")
    dash.run()
    dash.tuning.rows["Shake.freq"].slider.setValue(0)
    dash.restart()
    assert _shake(dash).freq == pytest.approx(0.2)
    assert "freq=0.2" in dash.tuning.snippet()
    dash.tuning.reset_all()
    assert _shake(dash).freq == pytest.approx(1.0)
    assert not dash.tuning.rows["Shake.freq"].modified


def test_source_clamps_to_the_declared_range(dash):
    from dpc.ui.sample import Command

    _pick(dash, "tuning_demo")
    dash.run()
    dash.source.send(Command("set_param", "controller.Shake.amp", 9.0))
    assert _shake(dash).amp == pytest.approx(0.15)
    with pytest.raises(ValueError):
        dash.source.send(Command("set_param", "controller.Shake.nope", 1.0))
