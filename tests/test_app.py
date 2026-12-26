import os
import time

import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pyqtgraph")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication  # noqa: E402

from dpc.experiments import EXPERIMENTS  # noqa: E402
from dpc.fidelity import PRESETS  # noqa: E402
from dpc.model import ModelConfig  # noqa: E402
from dpc.model import build as build_model  # noqa: E402
from dpc.ui.app import BEHIND_FRAMES, GAP_MS, SCORE_EVERY, Dashboard  # noqa: E402
from dpc.ui.panels.controls import BEHIND  # noqa: E402

M = build_model(ModelConfig())


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def dash(qapp):
    d = Dashboard(model=M)
    d._timer.stop()  # the tests drive the clock themselves
    yield d
    d.close()


def _ticks(dash, n: int, dt: float = 0.02) -> None:
    for _ in range(n):
        dash.tick(dt=dt)


def test_window_assembles_with_every_panel(dash):
    for name in (
        "experiments",
        "animation",
        "view3d",
        "transport",
        "plots",
        "inspector",
    ):
        assert getattr(dash, name) is not None


def test_the_selector_lists_every_experiment(dash):
    combo = dash.experiments.experiment
    assert combo.count() == len(EXPERIMENTS)
    assert {combo.itemData(i) for i in range(combo.count())} == set(EXPERIMENTS)


def test_nothing_runs_before_run_is_pressed(dash):
    _ticks(dash, 10)
    assert len(dash.buffer) == 0


def test_selecting_an_experiment_and_running_produces_samples(dash):
    combo = dash.experiments.experiment
    combo.setCurrentIndex(combo.count() - 1)
    exp = dash.experiments.current
    dash.run()
    _ticks(dash, 20)
    assert dash.loaded is exp
    assert len(dash.buffer) > 0
    assert dash.t_end == exp.t_max


def test_the_cursor_never_runs_past_the_head(dash):
    dash.run()
    _ticks(dash, 20)
    assert dash.play_head <= dash.buffer.t_head + 1e-9


def test_stop_ends_the_run(dash):
    dash.run()
    _ticks(dash, 10)
    dash.stop()
    n = len(dash.buffer)
    _ticks(dash, 20)
    assert dash.source.done
    assert len(dash.buffer) == n
    assert dash.transport.status.text() == "stopped"
    assert not dash.experiments.stop.isEnabled()


def test_restart_returns_to_zero_with_a_fresh_tree(dash):
    dash.run()
    _ticks(dash, 30)
    old_root = dash.source.loop._sched.root
    dash.restart()
    assert len(dash.buffer) == 0
    assert dash.play_head == 0.0
    assert dash.source.loop._sched.root is not old_root
    _ticks(dash, 5)
    assert dash.buffer.window(0.0, 1.0)["t"][0] == pytest.approx(0.0)


def test_restart_after_stop_runs_again(dash):
    dash.run()
    _ticks(dash, 10)
    dash.stop()
    dash.restart()
    _ticks(dash, 10)
    assert not dash.source.done
    assert len(dash.buffer) > 0


def test_toggling_fidelity_changes_the_source_and_restarts(dash):
    dash.run()
    _ticks(dash, 30)
    dash.experiments.fidelity.selected.emit(1)
    assert dash.source.fidelity == PRESETS["hardware"]
    assert len(dash.buffer) == 0
    _ticks(dash, 30)
    w = dash.buffer.window(0.0, dash.buffer.t_head)
    assert (w["x_hat"] != w["truth"]).any(), "hardware estimates, not truth"
    dash.set_fidelity("ideal")
    assert dash.source.fidelity == PRESETS["ideal"]


def test_the_score_section_populates(dash):
    dash.run()
    _ticks(dash, SCORE_EVERY * 3)
    labels = dash.inspector._score_labels
    assert ("whole run", "settle time") in labels
    assert labels[("whole run", "max cart travel")].text() != ""


def test_a_score_function_that_raises_is_shown_not_fatal(dash, monkeypatch):
    from dataclasses import replace

    def boom(log):
        raise ValueError("nope")

    dash.run()
    monkeypatch.setattr(dash, "loaded", replace(dash.loaded, score=boom))
    _ticks(dash, SCORE_EVERY * 2)
    assert dash.inspector._score_keys[0].startswith("score() raised")


def test_the_3d_view_takes_samples_when_shown(dash, monkeypatch):
    seen = []
    monkeypatch.setattr(dash.view3d, "show_sample", lambda s, p: seen.append(s))
    dash.run()
    _ticks(dash, 5)
    assert seen == []
    dash.view_toggle.selected.emit(1)
    _ticks(dash, 5)
    assert dash.views.currentWidget() is dash.view3d
    assert seen and seen[-1] is not None


def test_editing_a_constant_reaches_the_source(dash):
    dash.set_fidelity("hardware")
    dash.run()
    dash.inspector.changed.emit("drive.a_max", 1.0)
    _ticks(dash, 40)
    w = dash.buffer.window(0.0, dash.buffer.t_head)
    assert len(w["a_del"]) > 0
    assert max(abs(w["a_del"])) <= 1.0 + 1e-6


def test_scrubbing_back_reviews_history_without_resimulating(dash):
    dash.run()
    _ticks(dash, 30)
    head, n = dash.buffer.t_head, len(dash.buffer)
    dash._on_scrub(head / 2.0)
    assert dash.play_head == pytest.approx(head / 2.0)
    assert len(dash.buffer) == n


def test_a_paused_dashboard_computes_nothing(dash):
    dash.run()
    _ticks(dash, 10)
    n = len(dash.buffer)
    dash._on_play(False)
    _ticks(dash, 30)
    assert len(dash.buffer) == n


def test_the_run_ends_and_says_so(dash):
    dash.run()
    for _ in range(400):
        dash.tick(dt=0.05)
        if dash.source.done:
            break
    assert dash.source.done
    assert dash.transport.status.text() == "done"


def test_the_body_is_rig_plots_inspector(dash):
    assert dash.body.count() == 3
    assert dash.body.widget(1) is dash.plots
    assert dash.body.widget(2) is dash.inspector


def test_the_plots_share_one_time_axis(dash):
    p = dash.plots
    for plot in (p.angles, p.cart, p.accel):
        assert plot.getViewBox().linkedView(0) is p.torque.getViewBox()
        assert not plot.getPlotItem().getAxis("bottom").isVisible()
    p.torque.getViewBox().setXRange(1.0, 3.0, padding=0)
    lo, hi = p.angles.getViewBox().viewRange()[0]
    assert (lo, hi) == pytest.approx((1.0, 3.0))


def test_the_timeline_shows_the_clock(dash):
    dash.run()
    _ticks(dash, 25)
    assert dash.transport.clock.text() == (
        f"{dash.play_head:.2f} / {dash.loaded.t_max:.2f} s"
    )


def test_save_is_offered_only_once_a_run_has_ended(dash):
    assert not dash.experiments.save.isEnabled()
    dash.run()
    _ticks(dash, 10)
    assert not dash.experiments.save.isEnabled()
    dash.stop()
    assert dash.experiments.save.isEnabled()


def test_a_saved_run_shows_up_ticked_in_compare(dash, tmp_path, monkeypatch):
    from dpc import runs
    from dpc.ui.panels import compare

    monkeypatch.setattr(runs, "RUNS_DIR", tmp_path)
    monkeypatch.setattr(
        compare.CompareWindow.__init__, "__defaults__", (tmp_path, None)
    )
    dash.run()
    _ticks(dash, 20)
    dash.stop()
    first = dash.save_run(tmp_path / "a.npz")
    assert dash.transport.status.text() == "saved"
    dash.open_compare()
    win = dash.compare
    assert win.list.count() == 1
    win.list.item(0).setCheckState(compare.Qt.CheckState.Checked)
    dash.experiments.fidelity.selected.emit(1)  # hardware, restarts
    _ticks(dash, 20)
    dash.stop()
    second = dash.save_run(tmp_path / "b.npz")
    assert set(win.ticked_paths()) == {str(first), str(second)}
    assert len(win.plots[0].listDataItems()) == 2
    assert win.table.columnCount() == 3
    assert win.table.item(0, 0).text().startswith("settle time")
    assert runs.load(second).fidelity == "hardware"


def test_a_slow_controller_plays_slowly_instead_of_freezing(dash, monkeypatch):
    dash.run()
    step = dash.source.loop.step
    monkeypatch.setattr(dash.source.loop, "step", lambda: time.sleep(0.004) or step())
    for _ in range(BEHIND_FRAMES + 1):
        dash._t_wall = time.perf_counter() - 0.05  # 50 ticks due, 200 ms of work
        n = len(dash.buffer)
        dash.tick()
        assert 1 <= len(dash.buffer) - n <= 5
    assert dash.transport.status.text() == BEHIND
    monkeypatch.undo()
    dash.tick()
    assert dash.transport.status.text() == ""


def test_the_next_frame_waits_until_this_one_is_painted(dash, qapp):
    """The timer is armed by an event that sorts behind every repaint."""
    dash._frame()
    assert not dash._timer.isActive()
    qapp.sendPostedEvents(dash)
    assert dash._timer.isActive()
    assert dash._timer.interval() >= GAP_MS
    dash._timer.stop()


def test_a_closed_dashboard_stops_ticking(dash, qapp):
    dash._frame()
    dash.close()
    qapp.sendPostedEvents(dash)
    assert not dash._timer.isActive()


def test_live_text_updates_only_while_its_tab_is_open(dash, monkeypatch):
    calls = []
    monkeypatch.setattr(dash.inspector, "set_live", calls.append)
    dash.run()
    _ticks(dash, 5)
    assert not calls
    dash.inspector.setCurrentIndex(dash.inspector.live_tab)
    assert len(calls) == 1  # at once, not on the next frame
    _ticks(dash, 5)
    assert len(calls) == 6
