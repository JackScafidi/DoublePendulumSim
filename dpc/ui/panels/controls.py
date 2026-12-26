"""The two bars: what to run (top), and how to watch it (timeline, bottom).

Both are pure widgets: they emit what the user did and hold no simulation
state. The window owns the source and the clock.
"""

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel

from dpc.experiments import Experiment
from dpc.fidelity import PRESETS
from dpc.ui import theme as T
from dpc.ui.widgets import (
    Combo,
    IconButton,
    SegmentedControl,
    Slider,
    StatusPill,
    button,
)

SCRUB_STEPS = 1000
"""Slider resolution: the scrub position is a fraction of the run."""

BEHIND = "falling behind"
DONE = "done"
STOPPED = "stopped"
SAVED = "saved"
STATUSES = (BEHIND, DONE, STOPPED, SAVED)
"""Every status the pill can carry, so it sizes itself once."""

FIDELITIES = tuple(PRESETS)
"""Preset keys in toggle order: ("ideal", "hardware")."""


class ExperimentPanel(QFrame):
    """The top bar: title, experiment picker, fidelity toggle, then Save run,
    Compare, Restart, Stop and Run at the far right."""

    run_pressed = Signal()
    save_pressed = Signal()
    compare_pressed = Signal()
    stop_pressed = Signal()
    restart_pressed = Signal()
    experiment_changed = Signal()
    fidelity_changed = Signal(str)

    def __init__(self, experiments: dict[str, Experiment], parent=None):
        super().__init__(parent)
        self._experiments = experiments

        self.setObjectName("topBar")
        self.setFixedHeight(T.BAR_H)
        h = QHBoxLayout(self)
        h.setContentsMargins(T.PAD_BAR, 0, T.PAD_BAR, 0)
        h.setSpacing(T.PAD_PANEL)

        title = QLabel("Double pendulum on a cart")
        title.setObjectName("title")
        h.addWidget(title)
        h.addSpacing(2 * T.PAD_PANEL)

        self.experiment = Combo()
        self.experiment.setMinimumWidth(220)
        for i, e in enumerate(experiments.values()):
            self.experiment.addItem(e.label, e.key)
            self.experiment.setItemData(i, e.note, Qt.ItemDataRole.ToolTipRole)
        self.experiment.currentIndexChanged.connect(self._on_experiment)
        h.addWidget(self.experiment)

        h.addSpacing(T.PAD_PANEL)
        self.fidelity = SegmentedControl(tuple(k.capitalize() for k in FIDELITIES))
        self.fidelity.setToolTip(
            "Ideal: true state, exact commands.\n"
            "Hardware: encoder noise, estimator, motor limits,\n"
            "laptop timing (250 Hz, 2 ms late)."
        )
        self.fidelity.selected.connect(
            lambda i: self.fidelity_changed.emit(FIDELITIES[i])
        )
        h.addWidget(self.fidelity)
        h.addStretch(1)

        self.save = button("Save run", tip="Save the finished run for Compare")
        self.compare = button("Compare", tip="Overlay saved runs and their scores")
        self.save.clicked.connect(self.save_pressed)
        self.compare.clicked.connect(self.compare_pressed)
        self.save.setEnabled(False)
        h.addWidget(self.save)
        h.addWidget(self.compare)
        h.addSpacing(2 * T.PAD_PANEL)
        self.restart = button("Restart", tip="Run the same experiment from t = 0")
        self.stop = button("Stop", tip="End the run; commands get end(interrupted)")
        self.run = button("Run", primary=True)
        self.restart.clicked.connect(self.restart_pressed)
        self.stop.clicked.connect(self.stop_pressed)
        self.run.clicked.connect(self.run_pressed)
        for b in (self.restart, self.stop, self.run):
            h.addWidget(b)
        self._on_experiment()

    def _on_experiment(self) -> None:
        self.experiment.setToolTip(self.current.note)
        self.experiment_changed.emit()

    @property
    def current(self) -> Experiment:
        return self._experiments[self.experiment.currentData()]

    def set_running(self, running: bool, saveable: bool = False) -> None:
        """Stop while a run is live; Save once it has ended with data."""
        self.stop.setEnabled(running)
        self.save.setEnabled(not running and saveable)


class TransportPanel(QFrame):
    """The timeline bar: play, clock, scrub, speed, and an honest status."""

    play_toggled = Signal(bool)
    scrubbed = Signal(float)
    speed_changed = Signal(float)

    SPEEDS = (0.25, 1.0, 2.0)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._t_end = 1.0
        self._suppress = False
        self.setObjectName("timeline")
        self.setFixedHeight(T.BAR_H)

        h = QHBoxLayout(self)
        h.setContentsMargins(T.PAD_BAR, 0, T.PAD_BAR, 0)
        h.setSpacing(T.PAD_BAR)

        self.play = IconButton("pause")
        self.play.setCheckable(True)
        self.play.setChecked(True)
        self.play.toggled.connect(self._on_play)
        h.addWidget(self.play)

        # Fixed width at the widest time a run can show, so the digits
        # changing never moves the groove beside it.
        self.clock = QLabel()
        self.clock.setObjectName("clock")
        h.addWidget(self.clock)
        self._show_clock(0.0)

        self.slider = Slider()
        self.slider.setRange(0, SCRUB_STEPS)
        self.slider.valueChanged.connect(self._on_scrub)
        h.addWidget(self.slider, 1)

        self.speeds = SegmentedControl(
            tuple(f"{s:g}×" for s in self.SPEEDS), active=self.SPEEDS.index(1.0)
        )
        self.speeds.selected.connect(lambda i: self.speed_changed.emit(self.SPEEDS[i]))
        h.addWidget(self.speeds)

        # Fixed width, always in the layout: the slider is the only thing that
        # stretches, so a neighbour changing width would move the thumb.
        self.status = StatusPill(STATUSES)
        h.addWidget(self.status)

    def showEvent(self, event) -> None:
        # Measured once shown, after the window's stylesheet set the mono font.
        super().showEvent(event)
        fm = self.clock.fontMetrics()
        self.clock.setFixedWidth(fm.horizontalAdvance("000.00 / 000.00 s"))

    def _on_play(self, on: bool) -> None:
        self.play.glyph = "pause" if on else "play"
        self.play.update()
        self.play_toggled.emit(on)

    def _on_scrub(self, v: int) -> None:
        if not self._suppress:
            self.scrubbed.emit(v / SCRUB_STEPS * self._t_end)

    def set_range(self, t_end: float) -> None:
        self._t_end = max(t_end, 1e-9)
        self._show_clock(0.0)

    def set_cursor(self, t: float) -> None:
        """Moved by the clock, so the scrub signal is suppressed."""
        self._suppress = True
        self.slider.setValue(round(t / self._t_end * SCRUB_STEPS))
        self._suppress = False
        self._show_clock(t)

    def _show_clock(self, t: float) -> None:
        self.clock.setText(f"{t:.2f} / {self._t_end:.2f} s")

    def set_status(self, text: str) -> None:
        self.status.set_status(text, alert=text == BEHIND)
