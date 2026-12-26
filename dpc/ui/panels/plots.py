"""The four plots.

Each pairs the numbers that make each other mean something: commanded against
delivered, because the gap between them is the whole actuator model; torque
against its budget, because the torque alone says nothing; true position against
the step count, because their divergence is the failure this project exists to
design against, and both against the ends of the rail they have to live
within.

Curves are created once and updated with setData. Recreating them per frame
allocates on every repaint, which is what makes a live plot stutter. They are
thinned to the pixels available (decimate.py), stroked the cheap way (_Trace),
and each plot repaints once per redraw, so four plots cost one window flush.

The four share one time axis: x is linked and only the bottom plot labels it.
The chrome is ours, not pyqtgraph's: each plot has one header row (title, key,
unit), plots are split by hairlines rather than boxed, and the plot area holds
nothing but the data and a horizontal grid -- a boxed legend floating over the
plot would sit exactly on the end of the trace, the part you are watching.
"""

import numpy as np
import pyqtgraph as pg
from pyqtgraph.Qt.internals import PrimitiveArray
from PySide6.QtCore import QLineF, QTimer
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import (
    QFrame,
    QGraphicsView,
    QHBoxLayout,
    QLabel,
    QVBoxLayout,
    QWidget,
)

from dpc.params import Params
from dpc.ui import theme as T
from dpc.ui.decimate import bins, extremes

pg.setConfigOption("background", T.PANEL)
pg.setConfigOption("foreground", T.TEXT_3)
pg.setConfigOption("antialias", True)

DASH = [4, 3]
"""The dash pattern every non-solid trace and every limit line uses, so a
legend swatch can be drawn with the trace's own pen and still be one mark."""

DEG = 180.0 / np.pi
_NONE = np.empty(0)


def _pen(
    colour: str | QColor, width: float = T.TRACE_W, dash: bool = False, alpha: int = 255
):
    c = QColor(colour)
    c.setAlpha(alpha)
    pen = pg.mkPen(c, width=width)
    if dash:
        pen.setDashPattern(DASH)
    return pen


class Swatch(QWidget):
    """One legend mark: a line in the trace's own colour and dash."""

    def __init__(self, colour: str, dash: bool, parent=None):
        super().__init__(parent)
        self.colour = colour
        self.dash = dash
        self.setFixedSize(T.SWATCH_W, T.SWATCH_H)

    def paintEvent(self, event) -> None:
        q = QPainter(self)
        q.setRenderHint(QPainter.RenderHint.Antialiasing)
        pen = QPen(QColor(self.colour), T.SWATCH_PEN)
        if self.dash:
            # Qt dash lengths are in pen widths, pyqtgraph's in pixels, so the
            # same [4, 3] has to be halved here to draw the same mark.
            pen.setDashPattern([d / 2.0 for d in DASH])
        q.setPen(pen)
        y = self.height() / 2.0
        q.drawLine(0, int(y), self.width(), int(y))
        q.end()


class PlotHead(QWidget):
    """A plot's one header row: title, the key inline, unit at the right.

    The key names every series by swatch, thresholds included: a limit line
    nobody can name is a red dash of unknown meaning.
    """

    def __init__(
        self,
        title: str,
        unit: str,
        entries: tuple[tuple[str, str, bool], ...],
        parent=None,
    ):
        super().__init__(parent)
        self.setFixedHeight(T.PLOT_HEAD_H)
        h = QHBoxLayout(self)
        h.setContentsMargins(T.PAD_PANEL + 4, 0, T.PAD_PANEL + 4, 0)
        h.setSpacing(T.GAP_LEGEND)
        name = QLabel(title)
        name.setObjectName("panelTitle")
        h.addWidget(name)
        self.labels: list[QLabel] = []
        for colour, text, dash in entries:
            item = QHBoxLayout()
            item.setSpacing(5)
            item.addWidget(Swatch(colour, dash))
            lab = QLabel(text)
            lab.setObjectName("note")
            item.addWidget(lab)
            h.addLayout(item)
            self.labels.append(lab)
        h.addStretch(1)
        unit_lab = QLabel(unit)
        unit_lab.setObjectName("headUnit")
        h.addWidget(unit_lab)

    def set_text(self, index: int, text: str) -> None:
        self.labels[index].setText(text)


def _dashes(x: np.ndarray, y: np.ndarray, start: float):
    """Cut a polyline in pixels where the DASH pattern turns on and off.

    `start` is how far into the pattern the first point falls. Returns the
    polyline with the cuts added, which of its segments are drawn, and the
    distance walked to each original point, which gives the next `start`.
    """
    # The square caps of the pen this stands in for lengthen each dash by its
    # width; the thin line that draws it adds a pixel of its own.
    on, period = (DASH[0] + 1) * T.TRACE_W - 1.0, sum(DASH) * T.TRACE_W
    walk = np.zeros(len(x))
    np.cumsum(np.nan_to_num(np.hypot(np.diff(x), np.diff(y))), out=walk[1:])
    a = np.arange(0.0, start + walk[-1], period) - start
    cuts = np.concatenate((a, a + on))
    cuts = cuts[(cuts > 0.0) & (cuts < walk[-1])]
    s = np.concatenate((walk, cuts))
    order = np.argsort(s, kind="stable")
    s = s[order]
    x = np.concatenate((x, np.interp(cuts, walk, x)))[order]
    y = np.concatenate((y, np.interp(cuts, walk, y)))[order]
    return x, y, ((s[1:] + s[:-1]) / 2.0 + start) % period < on, walk


class _Trace(pg.PlotCurveItem):
    """A curve that costs a tenth as much to draw and looks the same.

    Qt outlines and fills any stroke wider than one pixel, which is
    milliseconds a trace and a hundred of them on a noisy one. At one pixel it
    has a direct line drawer. So a 1.6 px trace is two 1 px lines set 0.3 px
    either side of the data.
    """

    def __init__(self, colour: str, dash: bool = False, alpha: int = 255):
        super().__init__(pen=_pen(colour, dash=dash, alpha=alpha))
        self._dash = dash
        # Overlapping lines would add up if see-through, so a faint trace is
        # mixed with the background instead and goes under the solid ones:
        # over its own colour it never showed anyway.
        a, ink, paper = alpha / 255, QColor(colour), QColor(T.PANEL)
        mix = zip(ink.getRgb()[:3], paper.getRgb()[:3], strict=True)
        self._fine = _pen(QColor(*(round(a * i + (1 - a) * p) for i, p in mix)), 1.0)
        self.setZValue(-1 if alpha < 255 else 0)
        self._pair = PrimitiveArray(QLineF, 4)
        self._built: np.ndarray | None = None
        self._scale = (0.0, 0.0)
        self._phase = 0.0
        self._walk: tuple[np.ndarray, np.ndarray] | None = None

    def _build(self, sx: float, sy: float) -> None:
        t = self.xData
        x, y = t * sx, self.yData * sy
        # Every segment has end caps, so very short ones only thicken the line:
        # drop a point that shares a two-pixel column with the one before
        # it and is not visibly away from it.
        near = np.hypot(np.diff(x), np.diff(y)) < 0.75
        near &= np.diff(np.floor(x / 2.0)) == 0.0
        far = np.append(True, ~near)
        far[-1] = True
        t, x, y = t[far], x[far], y[far]
        if self._dash:
            # Carry the pattern on from where the window's new left edge fell
            # in the last one, so dashes ride along with the trace.
            if self._walk is not None and self._walk[0][0] <= t[0]:
                self._phase += np.interp(t[0], *self._walk)
            self._phase %= sum(DASH) * T.TRACE_W
            x, y, on, walk = _dashes(x, y, self._phase)
            self._walk = (t, walk)
        dx, dy = np.diff(x), np.diff(y)
        run = np.hypot(dx, dy)
        keep = run > 0.0  # also drops every segment that touches a NaN
        if self._dash:
            keep &= on
        dx, dy, run = dx[keep], dy[keep], run[keep]
        # Qt's thin line is one pixel tall, or wide if it is steep, whatever its
        # slope. So the pair is set apart along that same axis, and further on
        # a slant, but never so far that daylight shows between them.
        steep = np.abs(dy) > np.abs(dx)
        slant = run / np.where(steep, np.abs(dy), np.abs(dx))
        gap = np.minimum((T.TRACE_W * slant - 1.0) / 2.0, 0.5)
        nx, ny = gap * steep, gap * ~steep
        x, y = x[:-1][keep], y[:-1][keep]
        n = len(x)
        self._pair.resize(2 * n)
        out = self._pair.ndarray()  # x0, y0, x1, y1, a row a line
        ends = np.stack((x, y, x + dx, y + dy), axis=1)
        apart = np.stack((nx, ny, nx, ny), axis=1)
        out[:n], out[n:] = ends + apart, ends - apart
        out /= (sx, sy, sx, sy)

    def paint(self, p, opt, widget) -> None:
        if self.xData is None or len(self.xData) < 2:
            return
        # Device pixels, because that is what a cosmetic pen is measured in.
        m = p.deviceTransform()
        scale = (m.m11(), m.m22())
        if 0.0 in scale:
            return
        if self._built is not self.yData or self._scale != scale:
            self._build(*scale)
            self._built, self._scale = self.yData, scale
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(self._fine)
        p.drawLines(*self._pair.drawargs())


class _Plot(pg.PlotWidget):
    """One plot with the project's chrome already applied."""

    def __init__(self):
        super().__init__()
        mono = T.fonts()[1]
        self._lim: float | None = None
        self._span = 0.0
        self._peak = 0.0
        """The largest magnitude seen since the run began, expand-only.

        `_peak` is handed to fit() over a sliding 6 s window, so the data's own
        span is NOT monotone: a 30 m/s^2 transient at t = 1 s leaves the window
        at t = 7 s and the span would collapse to a third of its height in one
        frame, taking the trace and both limit lines with it. Latching it is
        the same envelope the animation's vertical frame uses, for the same
        reason, and it is what the design doc already claims happens."""
        # The view box, held rather than reached for. PlotWidget inherits a
        # DIFFERENT setYRange(r, padding) from GraphicsView and shadows it at
        # construction with a bound PlotItem method, so calling self.setYRange
        # works but reads as the wrong signature; going to the view box says
        # which one is meant.
        self._vb: pg.ViewBox = self.getViewBox()

        for name in ("bottom", "left"):
            axis = self.getAxis(name)
            # No axis line: the hairlines between plots are the frame, the
            # grid the reference.
            axis.setPen(pg.mkPen(color=(0, 0, 0, 0)))
            axis.setTickPen(pg.mkPen(T.GRID, width=1))
            axis.setTextPen(T.TEXT_3)
            axis.setTickFont(QFont(mono, T.SIZE_TICK))
            # tickAlpha pins the grid to the pen's own strength; left alone,
            # pyqtgraph derives an alpha per level and the line fades out.
            axis.setStyle(maxTickLevel=1, tickLength=3, tickTextOffset=6, tickAlpha=255)
        self.getAxis("left").setGrid(255)
        self.getAxis("left").setWidth(T.AXIS_W)
        self.getPlotItem().setContentsMargins(0, 4, T.PAD_PANEL, 2)
        # Two to eight labels an axis. Time is the one axis whose spacing is
        # known in advance, so it is set rather than negotiated.
        self.getAxis("bottom").setTickSpacing(major=1.0, minor=0.5)

        self.setMenuEnabled(False)
        self.setMouseEnabled(x=False, y=False)
        self.hideButtons()

    def limit_line(self, colour: str = T.LIMIT):
        line = pg.InfiniteLine(angle=0, pen=_pen(colour, T.LIMIT_W, dash=True))
        self.addItem(line)
        return line

    def set_limit(self, lim: float) -> None:
        """Frame the y axis from the threshold, not from the data.

        A limit line drawn flush with the top of the view shows no headroom,
        which is the only thing it is there to show -- and the trace can never
        visibly cross it, because crossing would just rescale the axis.
        """
        self._lim = abs(lim)
        self.fit(0.0)

    def reset_peak(self) -> None:
        """A new run starts a new envelope. Called from clear_traces."""
        self._peak = 0.0

    def fit(self, peak: float) -> None:
        """Hold the limit-derived range unless the data has outgrown it.

        One headroom for both halves of the max: the threshold and the data
        are framed by the same rule, and two different multipliers in one
        expression means the axis silently changes its margin the moment the
        data wins.
        """
        if self._lim is None:
            return
        self._peak = max(self._peak, abs(peak))
        span = max(self._lim, self._peak) * T.LIMIT_HEADROOM
        if span != self._span:
            self._span = span
            self._vb.setYRange(-span, span, padding=0)


def _peak(values) -> float:
    if len(values) == 0:
        return 0.0
    finite = values[np.isfinite(values)]
    return float(np.max(np.abs(finite))) if finite.size else 0.0


def _differs(a: np.ndarray, b: np.ndarray) -> bool:
    d = np.abs(a[:, :3] - b[:, :3])
    return bool(((d > 1e-9) & (d < np.inf)).any())


def _set(curve: _Trace, t=_NONE, y=_NONE) -> bool:
    """Give a curve its data. False if it was empty and stays so."""
    if len(t) == 0 and (curve.xData is None or len(curve.xData) == 0):
        return False
    curve.setData(t, y)
    return True


class PlotPanel(QFrame):
    """The four plots in one column on a shared, linked time axis. Renders
    what it is handed and computes nothing."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("panel")
        col = QVBoxLayout(self)
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(0)

        self.angles = _Plot()
        self.cart = _Plot()
        self.accel = _Plot()
        self.torque = _Plot()
        self.plots = (self.torque, self.angles, self.cart, self.accel)
        self._curves: list[_Trace] = []
        self._shown: tuple | None = None
        """What redraw last drew, so the same window twice costs nothing."""
        self._bin = 0.0
        """s of the window each thinning bin covers, about a pixel."""

        # Two or more series are never distinguished by colour alone, and a
        # threshold is a series as far as the key is concerned.
        self.key_angles = PlotHead(
            "Link angles",
            "deg",
            ((T.TH1, "θ₁", False), (T.TH2, "θ₂", False), (T.TEXT_3, "estimate", True)),
        )
        self.key_cart = PlotHead(
            "Cart position",
            "m",
            (
                (T.X_TRUE, "true", False),
                (T.X_TRUE, "estimate", True),
                (T.X_COUNT, "step count", True),
                (T.LIMIT, "rail ends", True),
            ),
        )
        self.key_accel = PlotHead(
            "Acceleration",
            "m/s²",
            (
                (T.A_CMD, "commanded", False),
                (T.A_DEL, "delivered", False),
                (T.LIMIT, "a_max", True),
            ),
        )
        self.key_torque = PlotHead(
            "Motor torque",
            "mN·m",
            ((T.TAU, "τ motor", False), (T.LIMIT, "budget", True)),
        )

        pairs = (
            (self.key_angles, self.angles),
            (self.key_cart, self.cart),
            (self.key_accel, self.accel),
            (self.key_torque, self.torque),
        )
        for i, (head, plot) in enumerate(pairs):
            if i:
                rule = QFrame()
                rule.setObjectName("rule")
                rule.setFixedHeight(1)
                col.addWidget(rule)
            col.addWidget(head)
            col.addWidget(plot, 1)
            if plot is not self.torque:
                # One time axis, labelled once, at the bottom.
                plot.setXLink(self.torque)
                plot.hideAxis("bottom")

        self.c_th1 = self._trace(self.angles, T.TH1)
        self.c_th2 = self._trace(self.angles, T.TH2)
        self.c_th1_hat = self._trace(self.angles, T.TH1, True, T.EST_ALPHA)
        self.c_th2_hat = self._trace(self.angles, T.TH2, True, T.EST_ALPHA)

        self.c_xtrue = self._trace(self.cart, T.X_TRUE)
        self.c_xhat = self._trace(self.cart, T.X_TRUE, True, T.EST_ALPHA)
        self.c_xcount = self._trace(self.cart, T.X_COUNT, True)
        self.l_xpos = self.cart.limit_line()
        self.l_xneg = self.cart.limit_line()

        self.c_acmd = self._trace(self.accel, T.A_CMD)
        self.c_adel = self._trace(self.accel, T.A_DEL)
        self.l_amax = self.accel.limit_line()
        self.l_amin = self.accel.limit_line()

        self.c_tau = self._trace(self.torque, T.TAU)
        self.l_taup = self.torque.limit_line()
        self.l_taum = self.torque.limit_line()

        # Left to itself a plot repaints for every item that changes, and a
        # shared time axis has the four of them set each other off: ten window
        # flushes a frame. So they are told never to, and _show asks once.
        # A resize is the one change that does not start here. Its layout
        # lands in several steps, so the repaint waits for the last of them.
        self._settle = QTimer(self, singleShot=True, interval=0)
        self._settle.timeout.connect(self._show)
        for plot in self.plots:
            plot.setViewportUpdateMode(
                QGraphicsView.ViewportUpdateMode.NoViewportUpdate
            )
            plot._vb.sigResized.connect(self._on_resized)

    def _on_resized(self) -> None:
        self._settle.start()

    def _trace(self, plot: _Plot, *style) -> _Trace:
        curve = _Trace(*style)
        plot.addItem(curve)
        self._curves.append(curve)
        return curve

    def _show(self) -> None:
        """Frame the data and repaint each plot once.

        The two ranges nobody else sets are set here, the shared time axis and
        the angles, not left to pyqtgraph's auto-range: that runs inside the
        paint, so it moves the axis of plots that have already been painted.
        """
        if self._shown is not None:
            self.torque._vb.setXRange(*self._shown[1:3])
            ends = [
                b
                for c in (self.c_th1, self.c_th2, self.c_th1_hat, self.c_th2_hat)
                for b in c.dataBounds(1)
                if b is not None and np.isfinite(b)
            ]
            if ends:
                self.angles._vb.setYRange(min(ends), max(ends))
        for plot in self.plots:
            plot.viewport().update()

    def set_limits(self, p: Params) -> None:
        """The threshold lines. Set on run rather than per frame -- they only
        move when a drive or plant limit is edited."""
        tau_mnm = p.drive.tau_budget * 1e3
        self.l_xpos.setValue(p.x_lim)
        self.l_xneg.setValue(-p.x_lim)
        self.l_amax.setValue(p.drive.a_max)
        self.l_amin.setValue(-p.drive.a_max)
        self.l_taup.setValue(tau_mnm)
        self.l_taum.setValue(-tau_mnm)

        self.cart.set_limit(p.x_lim)
        self.accel.set_limit(p.drive.a_max)
        self.torque.set_limit(tau_mnm)

        # The key names the number, not just the colour: "budget" alone is one
        # more thing to go and look up.
        self.key_cart.set_text(3, f"rail ±{p.x_lim * 1e3:.0f} mm")
        self.key_accel.set_text(2, f"a_max ±{p.drive.a_max:g}")
        self.key_torque.set_text(1, f"budget ±{tau_mnm:.0f}")
        self._show()

    def clear_traces(self) -> None:
        self._shown = None
        for plot in (self.cart, self.accel, self.torque):
            plot.reset_peak()
        if any([_set(curve) for curve in self._curves]):
            self._show()

    def _starts(self, t: np.ndarray, px: float) -> np.ndarray | None:
        """Where the thinning bins start, one bin a pixel.

        The bin width only follows the window when it is off by more than a
        few percent. The span of a sliding window wobbles by a sample, and
        re-cutting every bin for that would make the trace shimmer.
        """
        width = (t[-1] - t[0]) / px
        if abs(width - self._bin) > 0.03 * self._bin:
            self._bin = width
        return bins(t, self._bin)

    def redraw(self, w: dict) -> None:
        t = w["t"]
        if len(t) == 0:
            self.clear_traces()
            return
        view = self.torque.viewport()
        px = max(1.0, view.width() * view.devicePixelRatioF())
        shown = (len(t), t[0], t[-1], px)
        if shown == self._shown:
            return
        self._shown = shown
        starts = self._starts(t, px)

        def put(curve: _Trace, y: np.ndarray, scale: float = 1.0) -> float:
            """Draw one channel; returns its peak, which thinning keeps."""
            i = extremes(y, starts)
            y = y[i] * scale
            _set(curve, t[i], y)
            return _peak(y)

        truth, x_hat = w["truth"], w["x_hat"]
        # All-NaN truth means real hardware: no true state exists, so the
        # solid traces fall back to the measurement and the estimate is the
        # only other thing to show.
        has_truth = truth.size and not np.isnan(truth[:, 0]).all()
        x_peak = put(self.c_xcount, w["x_count"])
        if has_truth:
            put(self.c_th1, truth[:, 1], DEG)
            put(self.c_th2, truth[:, 2], DEG)
            x_peak = max(x_peak, put(self.c_xtrue, truth[:, 0]))
        else:
            put(self.c_th1, w["th1"], DEG)
            put(self.c_th2, w["th2"], DEG)
            _set(self.c_xtrue)

        # The estimate only earns a trace when it differs from truth, which
        # is the hardware toggle; under Ideal it would sit exactly on top.
        if has_truth and _differs(x_hat, truth):
            put(self.c_th1_hat, x_hat[:, 1], DEG)
            put(self.c_th2_hat, x_hat[:, 2], DEG)
            put(self.c_xhat, x_hat[:, 0])
        else:
            for c in (self.c_th1_hat, self.c_th2_hat, self.c_xhat):
                _set(c)

        # The limit frames the axis; the data is only allowed to widen it.
        self.cart.fit(x_peak)
        self.accel.fit(max(put(self.c_acmd, w["a_cmd"]), put(self.c_adel, w["a_del"])))
        self.torque.fit(put(self.c_tau, w["tau"], 1e3))
        self._show()
