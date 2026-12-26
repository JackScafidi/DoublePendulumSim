"""The dashboard window.

Owns the sample buffer, the source and the playback clock; the panels render
what they are handed. You pick an experiment (dpc/experiments.py), a fidelity
(Ideal / Hardware), and Run / Stop / Restart it.

Layout: top bar; a splitter of rig view | plots | inspector; one timeline bar
across the bottom.

One frame is: advance the clock, step the simulation inside a time budget, hand
each panel its data once, let Qt paint, and only then arm the timer for the
next frame. However slow a frame gets, the mouse and keyboard have their turn
before the following one. A frame in which nothing changed draws nothing.
docs/PERFORMANCE.md has the reasons; `dpc-dash --perf` measures it.

tick() is callable without the timer, so a test can drive the clock itself.
"""

import math
import sys
import time
from types import SimpleNamespace

from PySide6.QtCore import QCoreApplication, QEvent, Qt, QTimer
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QSplitter,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

import dpc.demo  # noqa: F401  (registers the tuning demo experiment)
from dpc import runs
from dpc.experiments import EXPERIMENTS, Experiment
from dpc.fidelity import PRESETS
from dpc.model import build as build_model
from dpc.params import Params
from dpc.ui import theme as T
from dpc.ui.panels.animation import AnimationPanel
from dpc.ui.panels.compare import CompareWindow
from dpc.ui.panels.controls import (
    BEHIND,
    DONE,
    SAVED,
    STOPPED,
    ExperimentPanel,
    TransportPanel,
)
from dpc.ui.panels.inspector import Inspector
from dpc.ui.panels.plots import PlotPanel
from dpc.ui.panels.tuning import TuningPanel
from dpc.ui.panels.view3d import View3DPanel
from dpc.ui.sample import Command, SampleBuffer
from dpc.ui.source import SimSource
from dpc.ui.widgets import SegmentedControl

FRAME_MS = 20
"""Repaint interval, 50 Hz."""

GAP_MS = 4
"""Least idle time between one frame's painting and the next frame. Qt paints
before it looks at the mouse, so without a gap a slow frame starves the input:
the plots keep moving in a window that ignores you."""

SIM_BUDGET_S = 0.010
"""Most time one frame may spend stepping the simulation. A controller too slow
for real time (MPC, say) plays back in slow motion instead of freezing."""

BEHIND_FRAMES = 10
"""Frames in a row over budget before the timeline says so. One hiccup, like
opening the 3D view, is not falling behind."""

MAX_STEP_S = 0.1
"""Longest wall-clock step one frame makes up for. A stall longer than this is
skipped rather than caught up on."""

WINDOW_S = 6.0
"""How much history the plots show."""

SCORE_EVERY = 12
"""Fewest frames between score refreshes: about 4 Hz at FRAME_MS."""

PAINTED = QEvent.Type(QEvent.registerEventType())
"""Posted to ourselves below the priority of a repaint, so it arrives once the
frame just handed out has been painted."""


class Dashboard(QMainWindow):
    def __init__(self, model=None, params: Params | None = None):
        super().__init__()
        self.setWindowTitle("Double pendulum on a cart")
        self.setStyleSheet(T.stylesheet() + T.layout_stylesheet())
        self.resize(1440, 900)

        self.params = params or Params()
        self.model = model if model is not None else build_model()
        self.source = SimSource(self.model, self.params)
        self.buffer = SampleBuffer()

        self.play_head = 0.0
        """s being drawn: the buffer head when live, behind it when scrubbing.
        Not `cursor`, which would shadow QWidget.cursor()."""
        self.speed = 1.0
        self.t_end = 1.0
        self.playing = True
        self.loaded: Experiment | None = None
        """The experiment the source is running, or None before the first
        Run."""
        self._t_wall = time.perf_counter()
        self._frames = 0
        self._scored_n = -1
        self._score_due = SCORE_EVERY
        self._drawn: tuple | None = None
        """What the panels show, or None to draw the next frame regardless."""
        self._over_budget = 0
        self._closed = False
        self.compare: CompareWindow | None = None
        """Opened on first use of Compare."""

        self._build()
        self._on_experiment()
        self.inspector.set_params(self.params, self.source.substeps)
        self.experiments.set_running(False)

        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        # The default timer runs in 15.6 ms steps on Windows: 20 becomes 31.
        self._timer.setTimerType(Qt.TimerType.PreciseTimer)
        self._timer.timeout.connect(self._frame)
        self._timer.start(FRAME_MS)

    # -- assembly ---------------------------------------------------------

    def _build(self) -> None:
        root = QWidget()
        root.setObjectName("root")
        outer = QVBoxLayout(root)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        self.experiments = ExperimentPanel(EXPERIMENTS)
        self.experiments.run_pressed.connect(self.run)
        self.experiments.stop_pressed.connect(self.stop)
        self.experiments.restart_pressed.connect(self.restart)
        self.experiments.save_pressed.connect(self.save_run)
        self.experiments.compare_pressed.connect(self.open_compare)
        self.experiments.fidelity_changed.connect(self.set_fidelity)
        self.experiments.experiment_changed.connect(self._on_experiment)
        outer.addWidget(self.experiments)

        self.animation = AnimationPanel()
        self.view3d = View3DPanel()
        self.views = QStackedWidget()
        self.views.addWidget(self.animation)
        self.views.addWidget(self.view3d)
        self.view_toggle = SegmentedControl(("2D", "3D"))
        self.view_toggle.selected.connect(self._on_view)
        rig = QFrame()
        rig.setObjectName("panel")
        v = QVBoxLayout(rig)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        head = QHBoxLayout()
        head.setContentsMargins(T.PAD_PANEL + 4, 0, T.PAD_PANEL, 0)
        title = QLabel("Rig")
        title.setObjectName("panelTitle")
        title.setFixedHeight(T.HEAD_H)
        head.addWidget(title)
        head.addStretch(1)
        head.addWidget(self.view_toggle)
        v.addLayout(head)
        v.addWidget(self.views, 1)

        self.plots = PlotPanel()

        self.inspector = Inspector()
        self.inspector.changed.connect(self._on_constant_changed)
        self.inspector.currentChanged.connect(lambda _: self._redraw())

        self.body = QSplitter(Qt.Orientation.Horizontal)
        self.body.setHandleWidth(T.SPLIT_W)
        self.body.setChildrenCollapsible(False)
        for i, w in enumerate((rig, self.plots, self.inspector)):
            self.body.addWidget(w)
            self.body.setStretchFactor(i, 0 if w is self.inspector else 1)
        rest = self.width() - T.INSPECTOR_W
        self.body.setSizes([rest // 2, rest - rest // 2, T.INSPECTOR_W])
        outer.addWidget(self.body, 1)

        self.transport = TransportPanel()
        self.transport.play_toggled.connect(self._on_play)
        self.transport.speed_changed.connect(self._on_speed)
        self.transport.scrubbed.connect(self._on_scrub)
        outer.addWidget(self.transport)

        # Gains: one slider per tunable of the loaded experiment, as a tab.
        self.tuning = TuningPanel()
        self.tuning.changed.connect(self._on_tuned)
        gains = QWidget()
        g = QVBoxLayout(gains)
        g.setContentsMargins(T.PAD_INSPECTOR, T.PAD_INSPECTOR, T.PAD_INSPECTOR, 0)
        tools = QHBoxLayout()
        tools.addStretch(1)
        tools.addWidget(self.tuning.copy_btn)
        tools.addWidget(self.tuning.reset_btn)
        g.addLayout(tools)
        g.addWidget(self.tuning, 1)
        self.gains_tab = self.inspector.add_tab("Gains", gains)
        self.inspector.setTabVisible(self.gains_tab, False)

        self.setCentralWidget(root)

    # -- wiring -----------------------------------------------------------

    def _on_constant_changed(self, name: str, value: float) -> None:
        """Straight through to the source as a Command: the same path the
        hardware link will take."""
        self.source.send(Command(kind="set_param", name=name, value=value))
        self.params = self.source.params
        self.plots.set_limits(self.params)
        self.inspector.set_params(self.params, self.source.substeps)
        self._drawn = None

    def _on_experiment(self) -> None:
        exp = self.experiments.current
        self.inspector.set_experiment(exp)
        if self.loaded is None:
            # Nothing loaded yet, so the timeline can show this run's length.
            self.t_end = exp.t_max
            self.transport.set_range(exp.t_max)

    def _on_tuned(self, key: str, value: float) -> None:
        """A slider moved: same Command path, lands on the next tick."""
        self.source.send(
            Command(kind="set_param", name=f"controller.{key}", value=value)
        )
        self.tuning.set_value(key, self.source.tuned[key])

    def _refresh_tuning(self) -> None:
        items = self.source.tunables()
        self.tuning.set_tunables(items)
        self.inspector.setTabVisible(self.gains_tab, bool(items))

    def _on_view(self, i: int) -> None:
        self.views.setCurrentIndex(i)
        self._redraw()

    def _on_play(self, on: bool) -> None:
        self.playing = on
        self._t_wall = time.perf_counter()

    def _on_speed(self, value: float) -> None:
        self.speed = value
        self._t_wall = time.perf_counter()

    def _on_scrub(self, t: float) -> None:
        """Scrubbing reviews the buffer; nothing is resimulated."""
        self.play_head = t
        self._t_wall = time.perf_counter()
        self._render()

    def set_fidelity(self, key: str) -> None:
        """Ideal or Hardware. Restarts the loaded run so the change shows."""
        self.source.fidelity = PRESETS[key]
        if self.loaded is not None:
            self.restart()

    # -- run control ------------------------------------------------------

    def run(self) -> None:
        """Start the selected experiment from its own start state."""
        exp = self.experiments.current
        if self.loaded is None or exp.key != self.loaded.key:
            self.source.tuned.clear()  # tuned values belong to one experiment
        self.loaded = exp
        self.source.params = self.params
        self.source.start(
            lambda: exp.build(self.source.fidelity.control_params(self.source.params)),
            exp.start,
            exp.t_max,
        )
        self.t_end = exp.t_max
        self.transport.set_range(exp.t_max)
        self._reset_view()

    def stop(self) -> None:
        """End the run now; its commands get end(interrupted=True)."""
        if self.loaded is None or self.source.done:
            return
        self.source.stop()
        self.transport.set_status(STOPPED)
        self.experiments.set_running(False, saveable=len(self.buffer) > 0)
        self._update_score()

    def restart(self) -> None:
        """Same experiment, fresh command tree, back to t = 0."""
        if self.loaded is None:
            self.run()
            return
        self.source.restart()
        self._reset_view()

    def _reset_view(self) -> None:
        self.buffer.clear()
        self.animation.clear()
        self.view3d.clear()
        self.plots.clear_traces()
        self.plots.set_limits(self.params)
        self.play_head = 0.0
        self._drawn = None
        self._scored_n = -1
        self._over_budget = 0
        self.inspector.set_score([])
        self._t_wall = time.perf_counter()
        self.transport.set_status("")
        self.experiments.set_running(True)
        self._refresh_tuning()
        self.playing = True
        self.transport.play.setChecked(True)

    # -- the loop ---------------------------------------------------------

    def _frame(self) -> None:
        """What the timer calls: one tick, then PAINTED to arm the next."""
        self._t_frame = time.perf_counter()
        try:
            self.tick()
        finally:
            priority = Qt.EventPriority.LowEventPriority.value - 1
            QCoreApplication.postEvent(self, QEvent(PAINTED), priority)

    def customEvent(self, event) -> None:
        if event.type() == PAINTED and not self._closed:
            spent = (time.perf_counter() - self._t_frame) * 1e3
            self._timer.start(max(GAP_MS, round(FRAME_MS - spent)))

    def tick(self, dt: float | None = None) -> None:
        """One frame. `dt` defaults to the wall-clock interval since the last
        frame, and then the time budget applies; a test passes it to advance
        the clock deterministically, however long that takes."""
        now = time.perf_counter()
        budget = None
        if dt is None:
            dt, budget = min(now - self._t_wall, MAX_STEP_S), SIM_BUDGET_S
        self._t_wall = now

        if self.loaded is not None and self.playing and not self.source.done:
            self.play_head = min(
                self.play_head + dt * self.speed, self.buffer.t_head + 1.0
            )
            self.buffer.extend(self.source.poll(self.play_head, budget))
            self._over_budget = self._over_budget + 1 if self.source.cut_short else 0
            if self.source.done:
                self.transport.set_status(DONE)
                self.experiments.set_running(False, saveable=True)
                self._update_score()
            else:
                behind = self._over_budget >= BEHIND_FRAMES
                self.transport.set_status(BEHIND if behind else "")

        # Never draw ahead of what exists.
        self.play_head = min(self.play_head, self.buffer.t_head)
        self._frames += 1
        if self._frames >= self._score_due:
            t = time.perf_counter()
            self._update_score()
            # A frame per ms it took keeps scoring near 5% of the time, however
            # long the run gets.
            cost_ms = (time.perf_counter() - t) * 1e3
            self._score_due = self._frames + max(SCORE_EVERY, round(cost_ms))
        self._render()

    def _log(self) -> SimpleNamespace:
        """The buffer as a Log-shaped record, for score functions and saving."""
        w = self.buffer.window(0.0, self.buffer.t_head)
        return SimpleNamespace(
            t=w["t"],
            s=w["truth"],
            x_hat=w["x_hat"],
            ref=w["ref"],
            u_cmd=w["a_cmd"],
            a_cmd=w["a_cmd"],
            a_del=w["a_del"],
            F_req=w["F_req"],
            tau=w["tau"],
            x_count=w["x_count"],
            slipped=w["slipped"],
            pinned=w["pinned"],
            segments=self.source.segments,
        )

    def _update_score(self) -> None:
        """Score the run so far with the experiment's own score function."""
        n = len(self.buffer)
        if self.loaded is None or n == 0 or n == self._scored_n:
            return
        self._scored_n = n
        try:
            scores = self.loaded.score(self._log())
        except Exception as e:  # noqa: BLE001  (user code: show, do not crash)
            self.inspector.set_score(f"score() raised {type(e).__name__}: {e}")
            return
        self.inspector.set_score(scores)

    # -- saved runs -------------------------------------------------------

    def save_run(self, path=None):
        """Write the ended run to runs/ (or `path`) and return where it went."""
        if self.loaded is None or len(self.buffer) == 0:
            return None
        log = self._log()
        try:
            scores = self.loaded.score(log)
        except Exception:  # noqa: BLE001  (the run is still worth keeping)
            scores = []
        run = runs.Run.from_log(log, self.loaded.key, self.source.fidelity.name, scores)
        out = runs.save(run, path)
        self.transport.set_status(SAVED)
        self.experiments.save.setToolTip(f"Saved {out}")
        if self.compare is not None:
            self.compare.add(out)
        return out

    def closeEvent(self, event) -> None:
        self._closed = True  # or a PAINTED still on its way restarts the timer
        self._timer.stop()
        if self.compare is not None:
            self.compare.close()
        super().closeEvent(event)

    def open_compare(self) -> None:
        if self.compare is None:
            self.compare = CompareWindow()
        else:
            self.compare.refresh()
        self.compare.show()
        self.compare.raise_()

    def _redraw(self) -> None:
        """Draw now, even if the time shown has not moved."""
        self._drawn = None
        self._render()

    def _render(self) -> None:
        frame = (self.play_head, len(self.buffer))
        if frame == self._drawn:
            return
        self._drawn = frame
        self.transport.set_cursor(self.play_head)
        s = self.buffer.at(self.play_head)
        # The 2D panel always gets the sample: it keeps the trail, and costs
        # nothing to update while hidden.
        self.animation.show_sample(s, self.params)
        if self.views.currentWidget() is self.view3d:
            self.view3d.show_sample(s, self.params)
        self.plots.redraw(
            self.buffer.window(max(0.0, self.play_head - WINDOW_S), self.play_head)
        )
        if self.inspector.currentIndex() == self.inspector.live_tab:
            self._render_live(s)

    def _render_live(self, s) -> None:
        """Fixed-width fields, so a live column does not jitter sideways."""
        if s is None:
            self.inspector.set_live([("—", "no run yet", "")])
            return
        x_true = float(s.truth[0]) if s.truth is not None else float("nan")
        self.inspector.set_live(
            [
                ("mode", s.mode, ""),
                (
                    "θ₁ / θ₂",
                    f"{math.degrees(s.th1):6.1f} / {math.degrees(s.th2):6.1f}",
                    "deg",
                ),
                ("cart x", f"{x_true:7.4f}", "m"),
                ("step count", f"{s.x_count:7.4f}", "m"),
                ("counting error", f"{(s.x_count - x_true) * 1e3:+7.2f}", "mm"),
                ("a cmd / del", f"{s.a_cmd:6.2f} / {s.a_del:6.2f}", "m/s²"),
                ("τ motor", f"{s.tau * 1e3:7.1f}", "mN·m"),
                ("slipped", f"{self.source.n_slip:6d}", "ticks"),
                ("pinned", f"{self.source.n_pin:6d}", "ticks"),
            ]
        )


def main() -> int:
    if "--perf" in sys.argv:
        from dpc.ui import perf  # imports this module

        return perf.main(sys.argv[1:])
    app = QApplication(sys.argv)
    win = Dashboard()
    win.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
