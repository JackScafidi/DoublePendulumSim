"""The --perf diagnostic, and the repaint budget it exists to defend.

The budget tests count work instead of timing it, so a slow CI machine cannot
fail them and a fast one cannot hide a regression.
"""

import gc
import os
import threading

import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pyqtgraph")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pyqtgraph as pg  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from dpc.model import build as build_model  # noqa: E402
from dpc.ui import perf  # noqa: E402
from dpc.ui.app import WINDOW_S, Dashboard  # noqa: E402

M = build_model()


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def probe():
    with perf.Probe() as p:
        yield p


@pytest.fixture
def dash(qapp, probe):
    """On screen, in Hardware mode, with a full plot window behind it."""
    d = Dashboard(model=M)
    d._timer.stop()  # the tests drive the clock themselves
    combo = d.experiments.experiment
    combo.setCurrentIndex(combo.findData("tuning_demo"))
    d.set_fidelity("hardware")
    d.show()
    d.run()
    for _ in range(int(WINDOW_S)):
        d.tick(dt=1.0)
    _settle()
    yield d
    d.close()


def _settle() -> None:
    for _ in range(5):
        QApplication.processEvents()


def _draw(dash, probe, n: int) -> None:
    """Draw `n` frames, letting Qt repaint after each, and count the work."""
    probe.watch(dash)
    probe.reset()
    for _ in range(n):
        dash.tick(dt=0.02)
        _settle()


# -- the tool ---------------------------------------------------------------


def test_the_probe_collects_one_record_per_frame(dash, probe):
    _draw(dash, probe, 5)
    assert len(probe.frames) == 6  # one before the first tick
    for row in ("physics", "plots data", perf.PLOTS, perf.FLUSH):
        assert probe.calls[row] > 0, row
        assert sum(f[row] for f in probe.frames) > 0, row


def test_leaving_the_probe_puts_everything_back(qapp):
    def installed():
        return [vars(cls).get(name) for cls, name, _ in perf.TARGETS]

    before = installed()
    with perf.Probe() as probe:
        assert installed() != before
        d = Dashboard(model=M)
        d._timer.stop()
        d.show()
        _draw(d, probe, 2)
    assert installed() == before
    # PySide still holds the wrapper it found first, so painting on is the test.
    gc.collect()
    probe.reset()
    d.run()
    d.tick(dt=0.02)
    _settle()
    assert not probe.calls
    d.close()


def test_nested_time_is_counted_once():
    probe = perf.Probe()
    probe._time("outer", lambda: probe._time("inner", threading.Event().wait, 0.02))
    assert probe.frames[0]["inner"] >= 15
    assert probe.frames[0]["outer"] < 5


def test_a_refused_windows_ping_counts_until_the_window_answers():
    """A window marked hung refuses at once; that must not read as fast."""

    class User32:
        answers = [0, 0, 0, 1]

        def SendMessageTimeoutW(self, *args):
            return self.answers.pop(0)

        def IsHungAppWindow(self, hwnd):
            return 1

    wait = perf.InputWait.__new__(perf.InputWait)
    wait._user32, wait._hwnd, wait.hung = User32(), 1, False
    wait._stop = threading.Event()
    assert wait._ping_windows() >= 3 * perf.PING_S * 1e3 * 0.9
    assert wait.hung


def test_perf_prints_a_report_that_survives_a_windows_console(qapp, capsys):
    code = perf.main(["--perf", "--seconds", "0.3"])
    text = capsys.readouterr().out
    assert code == ("\nNO 3D" in text)
    lines = text.splitlines()
    assert text.isascii()
    assert len(lines) < 30
    assert max(map(len, lines)) < 80
    for name in ("Python", "Qt", "PySide6", "pyqtgraph", "PyOpenGL", "input wait"):
        assert name in text
    assert lines[-1].startswith(("OK", "SLOW", "HUNG", "NO 3D"))


def test_the_verdict_names_the_worst_view_and_its_cost():
    def run(p95, worst, fps=50.0):
        rows = {"physics": (1.0, 2.0), perf.PLOTS: (9.0, 20.0)}
        return {"fps": fps, "rows": rows, "wait": (1.0, p95, worst), "hung": False}

    assert perf.verdict({"2D": run(2, 9), "3D": run(3, 9)}, 80.0).startswith("OK")
    slow = perf.verdict({"2D": run(60, 90), "3D": run(200, 900)}, 80.0)
    assert slow == (
        "SLOW: input waited up to 900 ms in 3D; biggest cost is plots paint"
    )


# -- the budget -------------------------------------------------------------


def test_a_frame_repaints_the_window_about_once(dash, probe):
    """Every extra flush composes the whole window again, and on Windows waits
    for the display again, with no input handled in between."""
    n = 10
    _draw(dash, probe, n)
    assert probe.calls[perf.FLUSH] > 0
    assert probe.calls[perf.FLUSH] / n <= 2


def test_curves_are_not_handed_more_points_than_they_can_show(dash, probe):
    _draw(dash, probe, 1)
    drawn = 0
    for plot in dash.plots.findChildren(pg.PlotWidget):
        for curve in plot.scene().items():
            if isinstance(curve, pg.PlotCurveItem) and curve.xData is not None:
                drawn += len(curve.xData)
                assert len(curve.xData) <= max(5000, 4 * plot.width())
    assert drawn > 0


def test_a_paused_dashboard_leaves_the_plots_alone(dash, probe):
    dash.transport.play.setChecked(False)
    dash.playing = False
    _draw(dash, probe, 3)  # settle
    _draw(dash, probe, 10)
    assert len(probe.frames) == 11
    assert probe.calls[perf.PLOTS] == 0
