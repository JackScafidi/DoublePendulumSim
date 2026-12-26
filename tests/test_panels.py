"""The panels' own arithmetic: framing, scale and the strings on the key.

Everything here is a pure projection from numbers to pixels, so it is tested
by calling it rather than by looking at it. What a screenshot cannot tell you
is whether the rail is drawn at exactly the rail's length, or whether the key
names the limit it is standing next to.
"""

import os
from dataclasses import replace

import numpy as np
import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pyqtgraph")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QEvent, QPointF  # noqa: E402
from PySide6.QtGui import QPainter, QPixmap  # noqa: E402
from PySide6.QtWidgets import QApplication, QMainWindow  # noqa: E402

from dpc.params import Params  # noqa: E402
from dpc.ui import theme as T  # noqa: E402
from dpc.ui.panels.animation import PAD_X, PAD_Y, AnimationPanel  # noqa: E402
from dpc.ui.panels.plots import PlotPanel, _Trace  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def panel(qapp):
    p = AnimationPanel()
    # Wide and short, so the VERTICAL fit is the one that binds -- which is
    # the case the scale is built for: the drawn mechanism is roughly square
    # and the well is about five times wider than it is tall.
    p.resize(1200, 240)
    return p


def test_the_vertical_fit_puts_the_top_of_the_extent_on_the_padding(panel):
    """When height binds, the drawn extent fills the well exactly between the
    two paddings -- any other placement is height spent on nothing."""
    p = Params()
    lo, hi = panel._extent(p)
    k, _, cy = panel._scale(p)

    sx = (panel.width() - 2 * PAD_X) / (2 * (p.x_lim + 0.06))
    assert k < sx, "this fixture is meant to be height-bound"

    assert cy - hi * k == pytest.approx(PAD_Y)
    assert cy - lo * k == pytest.approx(panel.height() - PAD_Y)


def test_the_rail_is_drawn_at_exactly_the_rail_length(panel):
    """A rail that is not rail_len long is a lie about where the cart stops."""
    seen: list[float] = []

    def to_px(x_m: float, y_m: float) -> QPointF:
        seen.append(x_m)
        return QPointF(600.0 + x_m * 1000.0, 120.0 - y_m * 1000.0)

    pm = QPixmap(1200, 240)
    q = QPainter(pm)
    panel._draw_rail(q, to_px, Params().x_lim)
    q.end()

    assert seen == [-Params().x_lim, Params().x_lim]


def test_the_cart_is_drawn_at_its_real_length_until_it_would_vanish(qapp):
    p = Params()
    k = 4000.0  # 0.09 m -> 360 px, well above the floor
    rect = AnimationPanel._cart_rect(QPointF(0.0, 0.0), p, k)
    assert rect.width() == pytest.approx(p.nominal.cart_len * k)
    assert rect.height() == pytest.approx(rect.width() * T.CART_ASPECT)

    k = 100.0  # 0.09 m -> 9 px, below the floor
    small = AnimationPanel._cart_rect(QPointF(0.0, 0.0), p, k)
    assert small.width() == pytest.approx(T.CART_MIN_W)


def test_the_horizon_step_climbs_a_1_2_5_ladder(panel):
    """A step chosen off the ladder means the same thing after a resize; a
    fraction of the panel height means nothing at all."""
    from dpc.ui.panels.animation import HORIZON_MIN_PX

    for k in (10.0, 100.0, 340.0, 1000.0, 5000.0):
        step = AnimationPanel._horizon_step(k)
        assert step in (0.01, 0.02, 0.05, 0.1, 0.2, 0.5, 1.0, 2.0, 5.0)
        if step != 5.0:
            assert step * k >= HORIZON_MIN_PX


def test_every_threshold_entry_in_the_key_names_its_value(qapp):
    """ "budget" alone is one more thing to go and look up."""
    plots = PlotPanel()
    plots.set_limits(Params())
    assert plots.key_cart.labels[3].text() == (f"rail ±{Params().x_lim * 1000:.0f} mm")
    assert plots.key_accel.labels[2].text() == "a_max ±10"
    assert plots.key_torque.labels[1].text() == (
        f"budget ±{Params().drive.tau_budget * 1e3:.0f}"
    )


def test_the_y_range_never_shrinks_back_inside_a_run(qapp):
    """_peak comes off a sliding window, so the data's own span is not
    monotone: a transient leaving the window would otherwise snap the trace
    and both limit lines to a third of their height in one frame."""
    plots = PlotPanel()
    plots.set_limits(Params())
    accel = plots.accel

    settled = accel._vb.viewRange()[1][1]
    accel.fit(30.0)
    spiked = accel._vb.viewRange()[1][1]
    assert spiked > settled

    accel.fit(0.5)  # the transient has left the window
    assert accel._vb.viewRange()[1][1] == pytest.approx(spiked)

    plots.clear_traces()  # a new run starts a new envelope
    accel.fit(0.5)
    assert accel._vb.viewRange()[1][1] == pytest.approx(settled)


# -- what a redraw costs, and that nothing goes stale -----------------------


class _Window(QMainWindow):
    """Counts how often the window is flushed to the screen."""

    flushes = 0

    def event(self, e):
        self.flushes += e.type() == QEvent.Type.UpdateRequest
        return super().event(e)


def _data(t0: float, t1: float, noise: float = 0.01) -> dict:
    t = np.arange(round(t0 * 1000), round(t1 * 1000)) * 1e-3
    truth = np.outer(np.sin(3.0 * t), [0.1, 1.0, 1.5, 0.0, 0.0, 0.0])
    return {
        "t": t,
        "truth": truth,
        "x_hat": truth + noise * np.sin(400.0 * t)[:, None],
        "th1": truth[:, 1],
        "th2": truth[:, 2],
        "x_count": truth[:, 0],
        "a_cmd": 2.0 * np.sin(3.0 * t),
        "a_del": 2.0 * np.sin(3.0 * t - 0.1),
        "tau": 0.01 * np.cos(3.0 * t),
    }


@pytest.fixture
def shown(qapp):
    """A panel in a real window with a full 6 s drawn and settled."""
    w = _Window()
    p = PlotPanel()
    w.setCentralWidget(p)
    w.resize(700, 850)
    w.show()
    p.set_limits(Params())
    p.redraw(_data(0.0, 6.0))
    for _ in range(5):
        qapp.processEvents()
    w.flushes = 0
    yield w, p, lambda: [qapp.processEvents() for _ in range(5)]
    w.close()


def test_a_redraw_is_one_window_flush(shown):
    """Four plots on a linked axis used to set each other off for ten."""
    w, p, settle = shown
    for i in range(1, 6):
        p.redraw(_data(0.05 * i, 6.0 + 0.05 * i))
        settle()
        assert w.flushes == i


def test_the_same_window_again_repaints_nothing(shown):
    w, p, settle = shown
    for _ in range(3):
        p.redraw(_data(0.0, 6.0))
        settle()
    assert w.flushes == 0


def test_clear_and_new_limits_show_without_a_redraw(shown):
    w, p, settle = shown
    before = p.accel.grab().toImage()
    tighter = replace(Params().drive, a_max=5.0)
    p.set_limits(replace(Params(), drive=tighter))
    settle()
    assert w.flushes >= 1  # the key's text changes too, and lays out again
    limits = p.accel.grab().toImage()
    assert limits != before

    w.flushes = 0
    p.clear_traces()
    settle()
    assert w.flushes == 1
    assert p.accel.grab().toImage() != limits

    p.clear_traces()  # an idle dashboard does this every tick
    settle()
    assert w.flushes == 1

    p.redraw(_data(0.0, 6.0))  # the same window, but it is no longer drawn
    settle()
    assert w.flushes == 2
    assert len(p.c_tau.xData)


def test_the_four_time_axes_agree_after_a_redraw_and_a_resize(shown):
    w, p, settle = shown
    p.redraw(_data(2.0, 8.0))
    w.resize(900, 700)
    settle()
    p.redraw(_data(2.1, 8.1))
    lo, hi = p.torque._vb.viewRange()[0]
    assert lo < 2.1 and hi > 8.09
    for plot in (p.angles, p.cart, p.accel):
        assert plot._vb.viewRange()[0] == pytest.approx([lo, hi], abs=1e-6)


def test_a_big_jump_is_framed_right_in_one_redraw(shown):
    """Scrubbing while paused draws once, so once has to be enough."""
    w, p, settle = shown
    p.redraw(_data(0.0, 0.05))
    first = [plot._vb.viewRange() for plot in p.plots]
    settle()
    assert w.flushes == 1
    assert [plot._vb.viewRange() for plot in p.plots] == first
    lo, hi = first[0][0]
    assert -0.01 < lo < 0.0 and 0.049 < hi < 0.06


def test_a_full_window_is_thinned_but_keeps_its_spike(shown):
    _, p, _ = shown
    w = _data(1.0, 7.0)
    w["a_del"][3210] = 33.0
    p.redraw(w)
    assert len(p.c_adel.xData) <= 2 * p.accel.width() + 4
    assert p.c_adel.yData.max() == 33.0
    assert p.accel._vb.viewRange()[1][1] == pytest.approx(33.0 * T.LIMIT_HEADROOM)


def test_dashes_ride_along_with_the_trace(qapp):
    """The pattern is anchored to the data, not to the window's left edge."""

    def edges(t0):
        t = np.arange(t0, t0 + 600.0)
        curve.setData(t, np.zeros(600))
        curve._build(1.0, 1.0)
        a = curve._pair.ndarray()
        a = a[: len(a) // 2]
        cut = np.flatnonzero(a[1:, 0] - a[:-1, 2] > 0.5)
        return a[cut, 2]

    curve = _Trace(T.TH1, dash=True)
    first = edges(1000.0)
    moved = edges(1033.0)
    first, moved = first[first > 1050.0], moved[moved < 1590.0]
    assert len(first) > 40
    np.testing.assert_allclose(first, moved[-len(first) :], atol=1e-6)


def test_a_gap_in_the_data_is_a_gap_in_the_trace(qapp):
    for dash in (False, True):
        curve = _Trace(T.TH1, dash=dash)
        t = np.arange(300.0)
        y = np.zeros(300)
        y[100:200] = np.nan
        curve.setData(t, y)
        curve._build(1.0, 1.0)
        a = curve._pair.ndarray()
        assert np.isfinite(a).all()
        assert not ((a[:, 2] > 100.0) & (a[:, 0] < 199.0)).any()

        curve.setData(t, np.full(300, np.nan))
        curve._build(1.0, 1.0)
        assert len(curve._pair.ndarray()) == 0
