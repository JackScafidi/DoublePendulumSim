"""The few controls the stylesheet cannot draw on its own.

Plain buttons are QPushButton (objectName "primary" for the one accent fill).
What is here paints a glyph, a groove or a chip that Qt has no stylesheet hook
for, in the same flat language: dark panels, hairline edges, light ink for
state.
"""

from PySide6.QtCore import QEvent, QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (
    QAbstractButton,
    QComboBox,
    QDoubleSpinBox,
    QLabel,
    QPushButton,
    QSizePolicy,
    QSlider,
    QWidget,
)

from dpc.ui import theme as T

CHEVRON_W = 7.0
CHEVRON_H = 3.2


def chevron(q: QPainter, cx: float, cy: float, colour: str, up: bool = False) -> None:
    """A two-segment chevron centred on (cx, cy), pointing down unless `up`."""
    dy = -CHEVRON_H if up else CHEVRON_H
    q.setPen(
        QPen(
            QColor(colour),
            1.4,
            Qt.PenStyle.SolidLine,
            Qt.PenCapStyle.RoundCap,
            Qt.PenJoinStyle.RoundJoin,
        )
    )
    q.setBrush(Qt.BrushStyle.NoBrush)
    q.drawPolyline(
        [
            QPointF(cx - CHEVRON_W / 2, cy - dy / 2),
            QPointF(cx, cy + dy / 2),
            QPointF(cx + CHEVRON_W / 2, cy - dy / 2),
        ]
    )


def button(text: str, primary: bool = False, tip: str = "") -> QPushButton:
    b = QPushButton(text)
    if primary:
        b.setObjectName("primary")
    b.setToolTip(tip)
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    return b


class IconButton(QPushButton):
    """A fixed square button with a drawn play/pause glyph, so toggling it can
    never change its width and shove the transport row sideways."""

    def __init__(self, glyph: str, size: int = 28, parent=None):
        super().__init__(parent)
        self.glyph = glyph
        self.setFixedSize(size, size)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        q = QPainter(self)
        q.setRenderHint(QPainter.RenderHint.Antialiasing)
        q.setPen(Qt.PenStyle.NoPen)
        q.setBrush(QColor(T.TEXT))
        c = QRectF(self.rect()).center()
        if self.glyph == "pause":
            for dx in (-4.0, 1.0):
                q.drawRoundedRect(QRectF(c.x() + dx, c.y() - 5.5, 3.0, 11.0), 1.0, 1.0)
        else:
            path = QPainterPath()
            path.moveTo(c.x() - 3.5, c.y() - 6.0)
            path.lineTo(c.x() + 5.5, c.y())
            path.lineTo(c.x() - 3.5, c.y() + 6.0)
            path.closeSubpath()
            q.drawPath(path)
        q.end()


class Slider(QSlider):
    """The scrub bar: a thin groove, muted ink progress, a light ink thumb,
    and a click anywhere jumps there."""

    def __init__(self, parent=None):
        super().__init__(Qt.Orientation.Horizontal, parent)
        self.setMinimumHeight(24)

    def _frac(self) -> float:
        span = self.maximum() - self.minimum()
        return 0.0 if span <= 0 else (self.value() - self.minimum()) / span

    def paintEvent(self, event) -> None:
        q = QPainter(self)
        q.setRenderHint(QPainter.RenderHint.Antialiasing)
        pad, gh = T.SCRUB_PAD, T.GROOVE_H
        gw = max(self.width() - 2 * pad, 1)
        top = (self.height() - gh) / 2.0
        r = gh / 2.0
        q.setPen(Qt.PenStyle.NoPen)
        q.setBrush(QColor(T.BORDER_STRONG))
        q.drawRoundedRect(QRectF(pad, top, gw, gh), r, r)
        q.setBrush(QColor(T.TEXT_2))
        x = pad + gw * self._frac()
        q.drawRoundedRect(QRectF(pad, top, x - pad, gh), r, r)
        q.setBrush(QColor(T.ACCENT))
        d = T.THUMB_D
        q.drawEllipse(QRectF(x - d / 2, self.height() / 2 - d / 2, d, d))
        q.end()

    def mousePressEvent(self, e) -> None:
        pad = T.SCRUB_PAD
        gw = max(self.width() - 2 * pad, 1)
        frac = min(1.0, max(0.0, (e.position().x() - pad) / gw))
        self.setValue(round(self.minimum() + frac * (self.maximum() - self.minimum())))
        e.accept()

    mouseMoveEvent = mousePressEvent


class SpinBox(QDoubleSpinBox):
    """An editable value. The native arrow block is sized to nothing by the
    stylesheet; these chevrons replace it in the reserved gutter."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedWidth(T.FIELD_W)
        self.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.lineEdit().setTextMargins(0, 0, T.ARROW_W, 0)

    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        q = QPainter(self)
        q.setRenderHint(QPainter.RenderHint.Antialiasing)
        cx = self.width() - 5.0 - T.ARROW_W / 2.0
        cy = self.height() / 2.0
        chevron(q, cx, cy - 4.0, T.TEXT_3, up=True)
        chevron(q, cx, cy + 4.0, T.TEXT_3)
        q.end()


class Combo(QComboBox):
    """A picker with a drawn chevron, since the stylesheet removes the native
    arrow."""

    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        q = QPainter(self)
        q.setRenderHint(QPainter.RenderHint.Antialiasing)
        chevron(
            q, self.width() - 1.0 - (T.ARROW_W + 6) / 2.0, self.height() / 2.0, T.TEXT_3
        )
        q.end()


class Check(QAbstractButton):
    """A square toggle. Checked is light ink fill plus a dark tick, so the
    state is never colour alone."""

    def __init__(self, side: int = 16, parent=None):
        super().__init__(parent)
        self.setCheckable(True)
        self.side = side
        self.setFixedSize(side, side)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def sizeHint(self):
        return self.size()

    minimumSizeHint = sizeHint

    def paintEvent(self, event) -> None:
        q = QPainter(self)
        q.setRenderHint(QPainter.RenderHint.Antialiasing)
        body = QRectF(0.5, 0.5, self.side - 1.0, self.side - 1.0)
        on = self.isChecked()
        q.setPen(QPen(QColor(T.ACCENT if on else T.BORDER_STRONG), 1))
        q.setBrush(QColor(T.ACCENT if on else T.PANEL_2))
        q.drawRoundedRect(body, T.RADIUS_CTRL, T.RADIUS_CTRL)
        if on:
            q.setPen(
                QPen(
                    QColor(T.ON_ACCENT),
                    2.0,
                    Qt.PenStyle.SolidLine,
                    Qt.PenCapStyle.RoundCap,
                    Qt.PenJoinStyle.RoundJoin,
                )
            )
            c = body.center()
            q.drawPolyline(
                [
                    QPointF(c.x() - 4.0, c.y() + 0.2),
                    QPointF(c.x() - 1.2, c.y() + 3.2),
                    QPointF(c.x() + 4.2, c.y() - 3.4),
                ]
            )
        q.end()


class SegmentedControl(QWidget):
    """N equal chips in one hairline track, the active one filled with light
    ink and dark text. One choice, so one control."""

    selected = Signal(int)

    def __init__(self, labels: tuple[str, ...], active: int = 0, parent=None):
        super().__init__(parent)
        self.labels = labels
        self._active = active
        self.pad = 1
        """The track's border; chips sit inside it."""
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)

    def _chip(self) -> tuple[int, int]:
        # Measured at layout time, after the stylesheet has resolved the font.
        fm = self.fontMetrics()
        return (
            max(fm.horizontalAdvance(t) for t in self.labels) + 2 * T.PAD_PANEL + 4,
            fm.height() + 2 * T.PAD_ICON,
        )

    def sizeHint(self) -> QSize:
        w, h = self._chip()
        return QSize(len(self.labels) * w + 2 * self.pad, h + 2 * self.pad)

    minimumSizeHint = sizeHint

    def changeEvent(self, event) -> None:
        super().changeEvent(event)
        if event.type() == QEvent.Type.FontChange:
            self.updateGeometry()

    @property
    def active(self) -> int:
        return self._active

    def set_active(self, index: int) -> None:
        """Reflect state back. Does not emit, so it is never mistaken for a
        click."""
        self._active = index
        self.update()

    def paintEvent(self, event) -> None:
        q = QPainter(self)
        q.setRenderHint(QPainter.RenderHint.Antialiasing)
        track = QRectF(0.5, 0.5, self.width() - 1.0, self.height() - 1.0)
        q.setPen(QPen(QColor(T.BORDER_STRONG), 1))
        q.setBrush(QColor(T.PANEL_2))
        q.drawRoundedRect(track, T.RADIUS_CTRL, T.RADIUS_CTRL)

        chip_w = (self.width() - 2 * self.pad) / len(self.labels)
        for i, text in enumerate(self.labels):
            chip = QRectF(
                self.pad + i * chip_w, self.pad, chip_w, self.height() - 2 * self.pad
            )
            if i == self._active:
                q.setPen(Qt.PenStyle.NoPen)
                q.setBrush(QColor(T.ACCENT))
                q.drawRoundedRect(
                    chip.adjusted(1, 1, -1, -1), T.RADIUS_CTRL - 1, T.RADIUS_CTRL - 1
                )
                q.setPen(QColor(T.ON_ACCENT))
            else:
                q.setPen(QColor(T.TEXT_2))
            q.drawText(chip, Qt.AlignmentFlag.AlignCenter, text)
        q.end()

    def mousePressEvent(self, e) -> None:
        chip_w = max(self.width() - 2 * self.pad, 1) / len(self.labels)
        i = int((e.position().x() - self.pad) // chip_w)
        i = min(len(self.labels) - 1, max(0, i))
        if i != self._active:
            self.set_active(i)
            self.selected.emit(i)
        e.accept()


class StatusPill(QLabel):
    """The transport's status as a small pill.

    Its width is the widest status it can ever carry, measured once, so a
    status arriving mid-run never shortens the scrub groove beside it."""

    def __init__(self, statuses: tuple[str, ...] = (), parent=None):
        super().__init__("", parent)
        self.alert = False
        self.statuses = statuses
        self.setContentsMargins(T.PAD_PILL_X, T.PAD_PILL_Y, T.PAD_PILL_X, T.PAD_PILL_Y)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Preferred)

    def sizeHint(self) -> QSize:
        fm = self.fontMetrics()
        widest = max((fm.horizontalAdvance(t) for t in self.statuses), default=0)
        m = self.contentsMargins()
        return QSize(widest + m.left() + m.right(), fm.height() + m.top() + m.bottom())

    minimumSizeHint = sizeHint

    def set_status(self, text: str, alert: bool = False) -> None:
        if text == self.text() and alert == self.alert:
            return
        self.alert = alert
        self.setText(text)
        self.update()

    def paintEvent(self, event) -> None:
        if not self.text():
            return
        q = QPainter(self)
        q.setRenderHint(QPainter.RenderHint.Antialiasing)
        m = self.contentsMargins()
        w = min(
            float(self.width()),
            self.fontMetrics().horizontalAdvance(self.text()) + m.left() + m.right(),
        )
        body = QRectF((self.width() - w) / 2 + 0.5, 0.5, w - 1.0, self.height() - 1.0)
        r = body.height() / 2
        if self.alert:
            q.setPen(Qt.PenStyle.NoPen)
            q.setBrush(QColor(T.MODIFIED))
        else:
            q.setPen(QPen(QColor(T.BORDER_STRONG), 1))
            q.setBrush(QColor(T.PANEL_2))
        q.drawRoundedRect(body, r, r)
        q.setPen(QColor(T.ON_ACCENT if self.alert else T.TEXT_2))
        q.drawText(body, Qt.AlignmentFlag.AlignCenter, self.text())
        q.end()
