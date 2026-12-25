"""Live tuning: one slider per Tunable the running controllers declare.

Builds itself from Controller.tunables (dpc/controllers/base.py), grouped by
the RunController's label, so "PID, then LQR" gets a PID group and an LQR
group. A drag emits (key, value) with key "label.name"; the dashboard sends it
down the same Command path as the drive constants, so it lands on the next
tick. The dashboard hides the card when nothing in the experiment is
tunable.
"""

import math

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from dpc.controllers.base import Tunable
from dpc.ui import theme as T
from dpc.ui.widgets import Slider, button

STEPS = 1000
"""Slider resolution."""

MAX_HEIGHT = 360
"""px. Past this the card scrolls instead of squeezing the constants."""


def to_frac(p: Tunable, v: float) -> float:
    if p.hi <= p.lo:
        return 0.0
    if p.log:
        return math.log(v / p.lo) / math.log(p.hi / p.lo)
    return (v - p.lo) / (p.hi - p.lo)


def from_frac(p: Tunable, f: float) -> float:
    f = min(max(f, 0.0), 1.0)
    if p.log:
        return p.lo * (p.hi / p.lo) ** f
    return p.lo + f * (p.hi - p.lo)


class TuneRow(QWidget):
    """Name, value, unit on one line; the slider under it."""

    moved = Signal(float)

    def __init__(self, p: Tunable, value: float, parent=None):
        super().__init__(parent)
        self.p = p
        self.value = value
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 2, 0, 2)
        v.setSpacing(0)

        top = QHBoxLayout()
        top.setSpacing(6)
        self.mark = QLabel("●")
        self.mark.setFixedWidth(9)
        self.mark.setStyleSheet(f"color: {T.MODIFIED};")
        keep = self.mark.sizePolicy()
        keep.setRetainSizeWhenHidden(True)
        self.mark.setSizePolicy(keep)
        name = QLabel(p.name)
        name.setObjectName("label")
        self.readout = QLabel()
        self.readout.setObjectName("unit")
        top.addWidget(self.mark)
        top.addWidget(name)
        top.addStretch(1)
        top.addWidget(self.readout)
        v.addLayout(top)

        self.slider = Slider()
        self.slider.setRange(0, STEPS)
        self.slider.setToolTip(f"{p.lo:g} to {p.hi:g}{' (log)' if p.log else ''}")
        self.slider.valueChanged.connect(
            lambda i: self.moved.emit(from_frac(self.p, i / STEPS))
        )
        v.addWidget(self.slider)
        self.set_value(value)

    @property
    def modified(self) -> bool:
        return not math.isclose(self.value, self.p.default, rel_tol=1e-9)

    def set_value(self, value: float) -> None:
        """Show a value without emitting moved."""
        self.value = value
        self.slider.blockSignals(True)
        self.slider.setValue(round(to_frac(self.p, value) * STEPS))
        self.slider.blockSignals(False)
        self.readout.setText(f"{value:.4g} {self.p.unit}".strip())
        self.mark.setVisible(self.modified)


class TuningPanel(QScrollArea):
    changed = Signal(str, float)
    """"label.name" and the slider's new value."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWidgetResizable(True)
        self.setFixedWidth(T.CONSTANTS_WIDTH)
        self.setMaximumHeight(MAX_HEIGHT)
        self.setFrameShape(QFrame.Shape.NoFrame)
        body = QWidget()
        self._v = QVBoxLayout(body)
        self._v.setContentsMargins(0, 0, T.PAD_PANEL, 0)
        self._v.setSpacing(0)
        self.setWidget(body)

        # The dashboard puts these two in the card header.
        self.copy_btn = button("copy", tip="Copy tuned values as Python")
        self.copy_btn.clicked.connect(self.copy_values)
        self.reset_btn = button("reset", tip="Return every slider to its default")
        self.reset_btn.clicked.connect(self.reset_all)
        self._rows_box = QVBoxLayout()
        self._rows_box.setSpacing(0)
        self._v.addLayout(self._rows_box)
        self._v.addStretch(1)

        self.rows: dict[str, TuneRow] = {}

    def set_tunables(self, items: list[tuple[str, Tunable, float]]) -> None:
        """(label, tunable, value) rows. Rebuilds only if the set of keys
        changed, so a Restart keeps the sliders in place."""
        keys = [f"{lab}.{p.name}" for lab, p, _ in items]
        if keys != list(self.rows):
            self._rebuild(items)
        else:
            for key, (_, _, value) in zip(keys, items, strict=True):
                self.rows[key].set_value(value)

    def set_value(self, key: str, value: float) -> None:
        self.rows[key].set_value(value)

    def _rebuild(self, items) -> None:
        while self._rows_box.count():
            w = self._rows_box.takeAt(0).widget()
            if w is not None:
                w.deleteLater()
        self.rows.clear()
        last = None
        for label, p, value in items:
            if label != last:
                head = QLabel(label)
                head.setObjectName("sectionTitle")
                head.setContentsMargins(0, 0 if last is None else 8, 0, 2)
                self._rows_box.addWidget(head)
                last = label
            key = f"{label}.{p.name}"
            row = TuneRow(p, value)
            row.moved.connect(lambda v, k=key: self.changed.emit(k, v))
            self._rows_box.addWidget(row)
            self.rows[key] = row

    def reset_all(self) -> None:
        for key, row in list(self.rows.items()):
            if row.modified:
                self.changed.emit(key, row.p.default)

    def snippet(self) -> str:
        """One line per controller, ready to paste as constructor values."""
        groups: dict[str, list[str]] = {}
        for key, row in self.rows.items():
            label = key.rpartition(".")[0]
            groups.setdefault(label, []).append(f"{row.p.name}={row.value:.6g}")
        return "\n".join(f"# {lab}: {', '.join(kv)}" for lab, kv in groups.items())

    def copy_values(self) -> None:
        QApplication.clipboard().setText(self.snippet())
