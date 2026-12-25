"""The one card shape everything on the page uses.

A hairline-bordered frame on the page surface with a header row: the name on
the left, `head` free for a control (the mechanism's 2D | 3D switch), and a
mono slot on the right for a unit or a live readout.
"""

from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QVBoxLayout, QWidget

from dpc.ui import theme as T

HEAD_MIN_CHARS = 8
"""How much of the header slot survives a narrow window."""


class HeadSlot(QLabel):
    """The header's right slot. Elides rather than letting a long live readout
    set the card's minimum width."""

    def __init__(self, text: str = "", parent=None):
        super().__init__(parent)
        self.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self._full = ""
        self.set_full(text)

    def set_full(self, text: str) -> None:
        if text != self._full:
            self._full = text
            self._elide()

    @property
    def full(self) -> str:
        return self._full

    def sizeHint(self) -> QSize:
        fm = self.fontMetrics()
        return QSize(fm.horizontalAdvance(self._full), fm.height())

    def minimumSizeHint(self) -> QSize:
        fm = self.fontMetrics()
        return QSize(fm.averageCharWidth() * HEAD_MIN_CHARS, fm.height())

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._elide()

    def _elide(self) -> None:
        self.setText(
            self.fontMetrics().elidedText(
                self._full, Qt.TextElideMode.ElideRight, max(self.width(), 0)
            )
        )


class Card(QFrame):
    def __init__(
        self,
        title: str | None,
        body: QWidget,
        unit: str = "",
        footer: QWidget | None = None,
        inset: int = T.CARD_INSET,
    ):
        super().__init__()
        self.setObjectName("card")
        v = QVBoxLayout(self)
        v.setContentsMargins(inset, inset - 2, inset, inset - 2)
        v.setSpacing(6)

        self.head_left = QLabel((title or "").upper())
        self.head_left.setObjectName("panelTitle")
        self.head_right = HeadSlot(unit)
        self.head_right.setObjectName("headUnit")
        self.head = QHBoxLayout()
        self.head.setContentsMargins(0, 0, 0, 0)
        self.head.setSpacing(T.PAD_PANEL)
        self.head.addWidget(self.head_left)
        self.head.addStretch(1)
        self.head.addWidget(self.head_right)
        if title or unit:
            v.addLayout(self.head)

        v.addWidget(body, 1)
        if footer is not None:
            v.addWidget(footer)


def card(
    title: str | None,
    body: QWidget,
    unit: str = "",
    footer: QWidget | None = None,
    inset: int = T.CARD_INSET,
) -> Card:
    return Card(title, body, unit=unit, footer=footer, inset=inset)
