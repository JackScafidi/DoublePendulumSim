"""The inspector: the right-hand panel, one tab at a time.

Score: the experiment's one-line note, then the whole-run block and one block
per segment. Live: the readout at the play head (active command's mode first).
Parameters: drive limits (editable, they get tuned while playing) and plant
constants (read-only facts; edit them in params.py).

Parameters is laid out after FTC Dashboard's configuration panel: an amber
marker beside any value moved off its default, the default shown inline, a
filter down to only what changed, and a copy button that hands you a snippet
for params.py.

Other panels add their own tab with add_tab(title, widget).
"""

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QScrollArea,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from dpc.experiments import Experiment
from dpc.params import Params
from dpc.scoring import Score
from dpc.ui import theme as T
from dpc.ui.widgets import Check, SpinBox, button

DRIVE_FIELDS = (
    ("a_max", "a_max", "m/s²", 0.1, 100.0, 0.5, 1.0, 2),
    ("v_max", "v_max", "m/s", 0.01, 10.0, 0.05, 1.0, 3),
    ("jerk_max", "jerk_max", "m/s³", 1.0, 100000.0, 25.0, 1.0, 0),
    ("tau_lag", "τ lag", "ms", 0.0, 100.0, 0.5, 1e3, 3),
)
"""name, label, unit, lo, hi, step, scale, decimals. lo/hi/step and the unit
are display units; only the value crossing the panel boundary is SI."""

NOTE_WIDTH = T.INSPECTOR_W - T.SCROLLBAR_W - 2 * T.PAD_INSPECTOR - 4
MARK = "●"


def _note(text: str) -> QLabel:
    """A wrapped line. Qt does not pass a wrapped QLabel's height through a
    scroll area, so the wrapped height is measured and set as a minimum."""
    lab = QLabel(text)
    lab.setObjectName("note")
    lab.setWordWrap(True)
    lab.setMinimumWidth(NOTE_WIDTH)
    rect = lab.fontMetrics().boundingRect(
        0, 0, NOTE_WIDTH, 10000, Qt.TextFlag.TextWordWrap, text
    )
    lab.setMinimumHeight(rect.height() + 4)
    return lab


def _value(text: str) -> QLabel:
    lab = QLabel(text)
    lab.setObjectName("value")
    lab.setMinimumWidth(T.FIELD_W)
    lab.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
    return lab


class SectionHead(QWidget):
    """A section title with a hairline above it and more space above than
    below, so it belongs to the rows beneath it."""

    def __init__(self, title: str, first: bool = False, parent=None):
        super().__init__(parent)
        self.title = title
        self.detail = ""
        self.rule = not first
        v = QVBoxLayout(self)
        v.setContentsMargins(
            0, 0 if first else T.GAP_SECTION_BEFORE, 0, T.GAP_SECTION_AFTER
        )
        self.label = QLabel()
        self.label.setObjectName("sectionTitle")
        self.label.setTextFormat(Qt.TextFormat.RichText)
        v.addWidget(self.label)
        self._refresh()

    def set_detail(self, detail: str) -> None:
        self.detail = detail
        self._refresh()

    def _refresh(self) -> None:
        text = self.title
        if self.detail:
            text += (
                f'<span style="color:{T.TEXT_2}; font-weight:500">'
                f"  {self.detail}</span>"
            )
        self.label.setText(text)

    def paintEvent(self, event) -> None:
        if self.rule:
            q = QPainter(self)
            q.setPen(QPen(QColor(T.BORDER), 1))
            y = T.GAP_SECTION_BEFORE // 2
            q.drawLine(0, y, self.width(), y)
            q.end()


class Row(QWidget):
    """One value: modified marker, name, baseline, field, unit."""

    def __init__(
        self,
        label: str,
        control: QWidget,
        unit: str = "",
        baseline: float | None = None,
        fmt: str = "{:g}",
        scale: float = 1.0,
    ):
        super().__init__()
        self.baseline = baseline
        self.fmt = fmt
        self.scale = scale
        self.modified = False
        self.current = baseline
        self.setFixedHeight(T.ROW_PITCH)

        h = QHBoxLayout(self)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(5)
        self.mark = QLabel(MARK)
        self.mark.setFixedWidth(9)
        self.name = QLabel(label)
        self.name.setObjectName("label")
        self.base = QLabel("")
        self.base.setObjectName("baseline")
        self.unit = QLabel(unit)
        self.unit.setObjectName("unit")
        self.unit.setFixedWidth(T.UNIT_W)
        h.addWidget(self.mark)
        h.addWidget(self.name)
        h.addStretch(1)
        h.addWidget(self.base)
        h.addWidget(control)
        h.addWidget(self.unit)
        self.set_modified(False)

    def set_modified(self, on: bool) -> None:
        self.modified = on
        self.mark.setStyleSheet(
            f"color: {T.MODIFIED if on else 'transparent'}; font-size: {T.SIZE_TICK}px;"
        )
        if on and self.baseline is not None:
            self.base.setText(f"({self.fmt.format(self.baseline * self.scale)})")
        else:
            self.base.setText("")

    def check(self, value: float) -> None:
        if self.baseline is not None:
            self.set_modified(abs(value - self.baseline) > 1e-12)


class Inspector(QTabWidget):
    changed = Signal(str, float)
    """Dotted name and new SI value, e.g. "drive.a_max"."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setDocumentMode(True)
        self.setMinimumWidth(T.INSPECTOR_W)

        self._rows: dict[str, Row] = {}
        self._only_modified = False

        self._v = self._page("Score")
        self._experiment_head = self._head("")
        self._experiment_box = self._box()
        self._score_box = self._box()
        self._v.addStretch(1)

        self._v = self._page("Live")
        self.live_tab = self.count() - 1
        self._live_box = self._box()
        self._v.addStretch(1)

        self._v = self._page("Parameters")
        self._header()
        self._drive_box = self._section("Drive")
        self._plant_box = self._section("Plant")
        self._v.addStretch(1)

        self._live_labels: dict[str, QLabel] = {}
        self._live_keys: list[str] = []
        self._score_labels: dict[tuple[str, str], QLabel] = {}
        self._score_keys: list = []
        self.set_score([])

    def add_tab(self, title: str, widget: QWidget) -> int:
        """Drop another panel in as a tab; returns its index."""
        return self.addTab(widget, title)

    # -- header -----------------------------------------------------------

    def _header(self) -> None:
        bar = QWidget()
        h = QHBoxLayout(bar)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(4)
        self.filter_btn = button(
            "modified", tip="Show only values changed from default"
        )
        self.filter_btn.setCheckable(True)
        self.filter_btn.toggled.connect(self._set_filter)
        self.copy_btn = button("copy", tip="Copy modified values as Python")
        self.copy_btn.clicked.connect(self.copy_modified)
        self.reset_btn = button("reset", tip="Return every value to default")
        self.reset_btn.clicked.connect(self.reset_modified)
        h.addStretch(1)
        for b in (self.filter_btn, self.copy_btn, self.reset_btn):
            h.addWidget(b)
        self._v.addWidget(bar)

    def _set_filter(self, on: bool) -> None:
        self._only_modified = on
        self._apply_filter()

    def _apply_filter(self) -> None:
        for row in self._rows.values():
            row.setVisible(row.modified or not self._only_modified)

    def reset_modified(self) -> None:
        """Emit each modified value back at its baseline, down the ordinary
        edit path."""
        for name, row in list(self._rows.items()):
            if row.modified and row.baseline is not None:
                self.changed.emit(name, float(row.baseline))

    def modified_snippet(self) -> str:
        lines = [
            f"{n.split('.', 1)[1]}={self._rows[n].current:g},"
            for n in sorted(self._rows)
            if self._rows[n].modified
        ]
        return "\n".join(lines) if lines else "# nothing modified"

    def copy_modified(self) -> None:
        QApplication.clipboard().setText(self.modified_snippet())

    # -- scaffolding ------------------------------------------------------

    def _page(self, title: str) -> QVBoxLayout:
        """A scrolling tab; returns the column to fill."""
        scroll = QScrollArea()
        scroll.setObjectName("panel")
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        body = QWidget()
        v = QVBoxLayout(body)
        pad = T.PAD_INSPECTOR
        v.setContentsMargins(pad, pad, pad, pad)
        v.setSpacing(0)
        scroll.setWidget(body)
        self.addTab(scroll, title)
        return v

    def _box(self) -> QVBoxLayout:
        box = QVBoxLayout()
        box.setSpacing(0)
        self._v.addLayout(box)
        return box

    def _head(self, title: str) -> SectionHead:
        head = SectionHead(title, first=self._v.count() == 0)
        self._v.addWidget(head)
        return head

    def _section(self, title: str) -> QVBoxLayout:
        self._head(title)
        return self._box()

    def _clear(self, box: QVBoxLayout, prefix: str | None = None) -> None:
        while box.count():
            item = box.takeAt(0)
            w = item.widget() if item is not None else None
            if w is not None:
                # setParent(None) first: until deleteLater runs, a removed
                # widget still paints at its old geometry.
                w.setParent(None)
                w.deleteLater()
        if prefix:
            for key in [k for k in self._rows if k.startswith(prefix)]:
                del self._rows[key]

    def _spin(
        self,
        name: str,
        lo: float,
        hi: float,
        step: float,
        value: float,
        decimals: int = 2,
        scale: float = 1.0,
    ) -> SpinBox:
        s = SpinBox()
        s.setRange(lo, hi)
        s.setSingleStep(step)
        s.setDecimals(decimals)
        s.setValue(value * scale)
        s.valueChanged.connect(lambda v, n=name, k=scale: self._edited(n, float(v) / k))
        return s

    def _edited(self, name: str, value: float) -> None:
        row = self._rows.get(name)
        if row is not None:
            row.current = value
            row.check(value)
            self._apply_filter()
        self.changed.emit(name, value)

    def _add(
        self,
        box: QVBoxLayout,
        name: str,
        label: str,
        control: QWidget,
        baseline: float,
        current: float,
        unit: str = "",
        fmt: str = "{:g}",
        scale: float = 1.0,
    ) -> None:
        row = Row(label, control, unit=unit, baseline=baseline, fmt=fmt, scale=scale)
        row.current = current
        row.check(current)
        self._rows[name] = row
        box.addWidget(row)

    # -- content ----------------------------------------------------------

    def set_experiment(self, exp: Experiment) -> None:
        self._experiment_head.title = exp.label
        self._experiment_head.set_detail(f"{exp.t_max:g} s")
        self._clear(self._experiment_box)
        if exp.note:
            self._experiment_box.addWidget(_note(" ".join(exp.note.split())))

    def set_score(self, scores: list[Score] | str) -> None:
        """Whole run first, then one block per segment. A string is shown as
        a note (no run yet, or the experiment's score function raised).
        Widgets are rebuilt only when the set of rows changes."""
        if isinstance(scores, str) or not scores:
            text = scores or "Scored live once a run starts."
            if self._score_keys != [text]:
                self._clear(self._score_box)
                self._score_labels.clear()
                self._score_box.addWidget(_note(text))
                self._score_keys = [text]
            return
        blocks = [(s.label, s.rows()) for s in scores]
        keys = [(lab, [r[0] for r in rows]) for lab, rows in blocks]
        if keys != self._score_keys:
            self._clear(self._score_box)
            self._score_labels.clear()
            for lab, rows in blocks:
                self._score_box.addWidget(SectionHead(lab))
                for name, val, unit in rows:
                    w = _value(val)
                    self._score_labels[(lab, name)] = w
                    self._score_box.addWidget(Row(name, w, unit))
            self._score_keys = keys
            return
        for lab, rows in blocks:
            for name, val, _ in rows:
                self._score_labels[(lab, name)].setText(val)

    def set_params(self, p: Params, substeps: int) -> None:
        base = Params().drive
        self._clear(self._drive_box, "drive.")
        d = p.drive
        for field, label, unit, lo, hi, step, scale, dec in DRIVE_FIELDS:
            name = f"drive.{field}"
            value = getattr(d, field)
            self._add(
                self._drive_box,
                name,
                label,
                self._spin(name, lo, hi, step, value, dec, scale),
                getattr(base, field),
                value,
                unit,
                scale=scale,
            )

        slip = Check()
        slip.setChecked(d.slip_enable)
        slip.toggled.connect(
            lambda v: self._edited("drive.slip_enable", float(bool(v)))
        )
        self._add(
            self._drive_box,
            "drive.slip_enable",
            "slip",
            slip,
            float(base.slip_enable),
            float(d.slip_enable),
            "",
            "{:.0f}",
        )

        for label, val, unit in (
            ("τ budget", f"{d.tau_budget * 1e3:.1f}", "mN·m"),
            ("step res", f"{d.step_res * 1e6:.2f}", "µm"),
            ("ts", f"{p.ctrl.ts * 1e3:.2f}", "ms"),
            ("substeps", str(substeps), ""),
        ):
            self._drive_box.addWidget(Row(label, _value(val), unit))

        self._clear(self._plant_box)
        e = p.effective()
        for label, val, unit in (
            ("m_cart", f"{e['m_cart']:.3f}", "kg"),
            ("m_rotor", f"{e['m_rotor']:.3f}", "kg"),
            ("m₁ / m₂", f"{e['m1']:.3f} / {e['m2']:.3f}", "kg"),
            ("l₁ / l₂", f"{e['l1']:.3f} / {e['l2']:.3f}", "m"),
            ("lc₁ / lc₂", f"{e['lc1']:.3f} / {e['lc2']:.3f}", "m"),
            ("I₁", f"{e['I1']:.2e}", "kg·m²"),
            ("I₂", f"{e['I2']:.2e}", "kg·m²"),
            ("g", f"{e['g']:.3f}", "m/s²"),
            ("rail length", f"{p.nominal.rail_len * 1e3:.0f}", "mm"),
        ):
            self._plant_box.addWidget(Row(label, _value(val), unit))
        self._plant_box.addWidget(_note("Measured quantities. Edit in params.py."))
        self._apply_filter()

    def set_live(self, rows: list[tuple[str, str, str]]) -> None:
        """Called every frame: widgets are built once, then only their text
        changes."""
        keys = [label for label, _, _ in rows]
        if keys != self._live_keys:
            self._clear(self._live_box)
            self._live_labels.clear()
            for label, val, unit in rows:
                w = _value(val)
                self._live_labels[label] = w
                self._live_box.addWidget(Row(label, w, unit))
            self._live_keys = keys
            return
        for label, val, _ in rows:
            self._live_labels[label].setText(val)
