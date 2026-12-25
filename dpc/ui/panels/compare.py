"""Compare saved runs: overlay them on shared axes, scores side by side.

A window of its own, opened from the dashboard's Compare button, so the live
layout stays as it is. Tick runs in the list to overlay them; every run keeps
one colour across all four plots and its column in the score table. The score
block picker switches the table between the whole run and any segment label
("pid", "lqr", ...) the runs share.
"""

from pathlib import Path

import numpy as np
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QPixmap
from PySide6.QtWidgets import (
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from dpc import runs
from dpc.runs import Run
from dpc.scoring import Score
from dpc.ui import theme as T
from dpc.ui.panels.card import card
from dpc.ui.panels.plots import _pen, _Plot
from dpc.ui.widgets import Combo, button

PALETTE = (T.ACCENT, T.X_COUNT, T.X_TRUE, T.A_CMD, T.TAU, T.A_DEL, T.TEXT_2)
"""One colour per ticked run, in tick order; cycles past seven."""

WHOLE = "whole run"

CHANNELS = (
    ("Link 1 angle", "deg", lambda r: np.degrees(r.s[:, 1])),
    ("Link 2 angle", "deg", lambda r: np.degrees(r.s[:, 2])),
    ("Cart position", "cm", lambda r: r.s[:, 0] * 100.0),
    ("Commanded acceleration", "m/s²", lambda r: r.u_cmd),
)
"""title, unit, what to draw. True state, the same signal the scores judge."""


_STYLE = f"""
QListWidget, QTableWidget {{ border: none; background: {T.SURFACE}; }}
QListWidget::item {{ padding: 3px 0; }}
QListWidget::item:selected {{ background: {T.SURFACE_ALT}; color: {T.TEXT}; }}
QListWidget::indicator, QTableWidget::indicator {{
    width: 12px; height: 12px; border: 1px solid {T.BORDER_STRONG};
    border-radius: 3px; background: {T.SURFACE};
}}
QListWidget::indicator:checked {{ background: {T.ACCENT}; border-color: {T.ACCENT}; }}
QHeaderView::section {{
    background: {T.SURFACE}; color: {T.TEXT_3}; border: none;
    border-bottom: 1px solid {T.BORDER}; padding: 4px 8px; font-weight: 600;
}}
"""
"""Only what the shared stylesheet leaves to Qt's defaults (which render black
on its transparent background): list ticks and table headers."""


def _swatch(colour: str) -> QPixmap:
    pm = QPixmap(T.SWATCH_W, T.SWATCH_H)
    pm.fill(QColor(colour))
    return pm


class CompareWindow(QWidget):
    def __init__(self, folder: Path = runs.RUNS_DIR, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Compare runs")
        self.setStyleSheet(T.stylesheet() + _STYLE)
        self.setObjectName("root")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.resize(1280, 820)
        self.folder = Path(folder)
        self.runs: dict[str, Run] = {}
        """Loaded runs by file path."""

        outer = QHBoxLayout(self)
        outer.setContentsMargins(T.PAD_WINDOW, T.PAD_WINDOW, T.PAD_WINDOW, T.PAD_WINDOW)
        outer.setSpacing(T.GAP_PANEL)

        # Left: the run list.
        side = QWidget()
        sv = QVBoxLayout(side)
        sv.setContentsMargins(0, 0, 0, 0)
        sv.setSpacing(T.PAD_PANEL)
        self.list = QListWidget()
        self.list.setMinimumWidth(300)
        self.list.itemChanged.connect(self.redraw)
        sv.addWidget(self.list, 1)
        row = QHBoxLayout()
        self.refresh_btn = button("Refresh", tip=f"Reload {self.folder}")
        self.open_btn = button("Open file…", tip="Add a run file from anywhere")
        self.refresh_btn.clicked.connect(self.refresh)
        self.open_btn.clicked.connect(self._open)
        row.addWidget(self.refresh_btn)
        row.addWidget(self.open_btn)
        row.addStretch(1)
        sv.addLayout(row)
        self.note = QLabel("")
        self.note.setObjectName("note")
        self.note.setWordWrap(True)
        sv.addWidget(self.note)
        outer.addWidget(card("Saved runs", side))

        # Right: plots over the score table.
        main = QVBoxLayout()
        main.setSpacing(T.GAP_PANEL)
        grid = QWidget()
        gl = QHBoxLayout(grid)
        gl.setContentsMargins(0, 0, 0, 0)
        gl.setSpacing(T.GAP_PANEL)
        cols = (QVBoxLayout(), QVBoxLayout())
        for c in cols:
            c.setSpacing(T.GAP_PANEL)
            gl.addLayout(c)
        self.plots: list[_Plot] = []
        for i, (title, unit, _) in enumerate(CHANNELS):
            p = _Plot()
            p.getAxis("bottom").setTickSpacing()  # runs differ in length: auto
            p.setMouseEnabled(x=True, y=True)
            p.enableAutoRange()
            if self.plots:
                p.setXLink(self.plots[0])
            self.plots.append(p)
            cols[i % 2].addWidget(card(title, p, unit=unit))
        main.addWidget(grid, 3)

        table_box = QWidget()
        tv = QVBoxLayout(table_box)
        tv.setContentsMargins(0, 0, 0, 0)
        self.block = Combo()
        self.block.setMinimumWidth(180)
        self.block.currentIndexChanged.connect(self._fill_table)
        self.table = QTableWidget()
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setShowGrid(False)
        tv.addWidget(self.table)
        scores = card("Scores", table_box)
        scores.head.insertWidget(1, self.block)
        main.addWidget(scores, 2)
        outer.addLayout(main, 1)

        self.refresh()

    # -- the list -----------------------------------------------------------

    def refresh(self, select: Path | None = None) -> None:
        """Reload the folder, keep what was ticked, tick `select` if given."""
        ticked = set(self.ticked_paths()) | ({str(select)} if select else set())
        extra = [p for p in self.runs if Path(p).parent != self.folder]
        paths = [str(p) for p in runs.saved(self.folder)] + extra
        if select is not None and str(select) not in paths:
            paths.insert(0, str(select))
        bad = []
        self.list.blockSignals(True)
        self.list.clear()
        for p in paths:
            try:
                r = self.runs.get(p) or runs.load(p)
            except Exception as e:  # noqa: BLE001  (a bad file is skipped, not fatal)
                bad.append(f"{Path(p).name}: {e}")
                continue
            self.runs[p] = r
            it = QListWidgetItem(r.label)
            it.setToolTip(p)
            it.setData(Qt.ItemDataRole.UserRole, p)
            it.setFlags(it.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            on = p in ticked
            it.setCheckState(Qt.CheckState.Checked if on else Qt.CheckState.Unchecked)
            self.list.addItem(it)
        self.list.blockSignals(False)
        if bad:
            self.note.setText("Skipped: " + "; ".join(bad))
        elif not paths:
            self.note.setText(
                f"No runs yet. Save one from the dashboard: {self.folder}"
            )
        else:
            self.note.setText("")
        self.redraw()

    def _open(self) -> None:
        files, _ = QFileDialog.getOpenFileNames(
            self, "Open runs", str(self.folder), "Runs (*.npz)"
        )
        for f in files:
            self.add(Path(f))

    def add(self, path: Path) -> None:
        """Load a file from anywhere, tick it and draw it."""
        self.refresh(select=Path(path))

    def ticked_paths(self) -> list[str]:
        out = []
        for i in range(self.list.count()):
            it = self.list.item(i)
            if it.checkState() == Qt.CheckState.Checked:
                out.append(it.data(Qt.ItemDataRole.UserRole))
        return out

    def ticked(self) -> list[Run]:
        return [self.runs[p] for p in self.ticked_paths()]

    # -- drawing ------------------------------------------------------------

    def redraw(self) -> None:
        for p in self.plots:
            p.clear()
        # Setting a swatch emits itemChanged, which would call redraw again.
        self.list.blockSignals(True)
        k = 0
        for i in range(self.list.count()):
            it = self.list.item(i)
            if it.checkState() != Qt.CheckState.Checked:
                it.setIcon(QPixmap())
                continue
            colour = PALETTE[k % len(PALETTE)]
            k += 1
            it.setIcon(_swatch(colour))
            r = self.runs[it.data(Qt.ItemDataRole.UserRole)]
            for p, (_, _, f) in zip(self.plots, CHANNELS, strict=True):
                p.plot(r.t, f(r), pen=_pen(colour))
        self.list.blockSignals(False)
        self._fill_blocks()
        self._fill_table()

    def _fill_blocks(self) -> None:
        """Whole run, then every segment label any ticked run has."""
        labels = [WHOLE]
        for r in self.ticked():
            for sc in r.scores[1:]:
                if sc["label"] not in labels:
                    labels.append(sc["label"])
        keep = self.block.currentText()
        self.block.blockSignals(True)
        self.block.clear()
        self.block.addItems(labels)
        self.block.setCurrentIndex(labels.index(keep) if keep in labels else 0)
        self.block.blockSignals(False)

    def _fill_table(self) -> None:
        chosen = self.ticked()
        label = self.block.currentText() or WHOLE
        blocks = [_block(r, label) for r in chosen]
        first = next((b for b in blocks if b is not None), None)
        metrics = [(n, u) for n, _, u in first.rows()] if first else []
        self.table.clear()
        self.table.setColumnCount(len(chosen) + 1)
        self.table.setRowCount(len(metrics))
        self.table.setHorizontalHeaderLabels(["metric"] + [r.label for r in chosen])
        for row, (name, unit) in enumerate(metrics):
            text = f"{name} ({unit})" if unit else name
            self.table.setItem(row, 0, QTableWidgetItem(text))
        for col, b in enumerate(blocks, start=1):
            values = {n: v for n, v, _ in b.rows()} if b is not None else {}
            for row, (name, _) in enumerate(metrics):
                it = QTableWidgetItem(values.get(name, "—"))
                it.setTextAlignment(
                    Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
                )
                self.table.setItem(row, col, it)
        self.table.resizeColumnsToContents()


def _block(r: Run, label: str) -> Score | None:
    """The run's score block for `label`; the whole run is always first."""
    if label == WHOLE:
        found = r.scores[:1]
    else:
        found = [s for s in r.scores if s["label"] == label]
    if not found:
        return None
    d = dict(found[0])
    d.setdefault("extra", {})
    try:
        return Score(**d)
    except TypeError:  # a hand-rolled score dict that is not a Score
        return None
