"""The 3D view: pose math, the STL reader, and a panel that never crashes.

The pose tests are the ones that matter. A screenshot cannot tell you that a
link at pi/2 lies along +x rather than -x, or that link 2 hangs off link 1's
tip rather than off the cart.
"""

import math
import os
import struct

import numpy as np
import pytest

from dpc.geometry import RigGeometry, load_stl, part_meshes, poses, tip
from dpc.params import LEGACY, Params

G = RigGeometry.from_params(LEGACY)
"""Placeholder boxes: the legacy links do not match the CAD."""
CAD = RigGeometry.from_params(Params())


def _axis(m):
    """Where a pose sends the link's own +z."""
    return m[:3, :3] @ np.array([0.0, 0.0, 1.0])


def test_upright_links_point_up():
    ps = poses([0.0, 0.0, 0.0], G)
    for name in ("link1", "link2"):
        assert np.allclose(_axis(ps[name]), [0.0, 0.0, 1.0])


def test_quarter_turn_lays_links_along_plus_x():
    ps = poses([0.0, math.pi / 2, math.pi / 2], G)
    for name in ("link1", "link2"):
        assert np.allclose(_axis(ps[name]), [1.0, 0.0, 0.0])


def test_cart_translates_with_x():
    a, b = poses([0.0, 0, 0], G), poses([0.3, 0, 0], G)
    for name in ("cart", "link1", "link2"):
        assert np.allclose(b[name][:3, 3] - a[name][:3, 3], [0.3, 0.0, 0.0])


def test_link2_hangs_off_link1_tip():
    ps = poses([0.1, 0.7, -1.2], G)
    end1 = ps["link1"] @ np.array([0.0, 0.0, G.l1, 1.0])
    gap = ps["link2"][:3, 3] - end1[:3]
    assert np.allclose(gap, [0.0, G.elbow_dy, 0.0])


def test_tip_matches_the_planar_kinematics():
    x, th1, th2 = 0.2, 0.4, -2.0
    t = tip([x, th1, th2, 0, 0, 0], G)
    assert math.isclose(t[0], x + G.l1 * math.sin(th1) + G.l2 * math.sin(th2))
    for g in (G, CAD):
        t = tip([x, th1, th2, 0, 0, 0], g)
        z0 = g.cart_z + g.pivot[1]
        assert math.isclose(t[2], z0 + g.l1 * math.cos(th1) + g.l2 * math.cos(th2))


def test_placeholder_meshes_have_the_nominal_lengths():
    m = part_meshes(G)
    for name, length in (("link1", G.l1), ("link2", G.l2)):
        z = m[name][0][:, 2]
        assert math.isclose(z.max() - z.min(), length)
    assert m["rail"][0][:, 0].max() > G.rail_len / 2


def test_default_params_draw_the_cad():
    assert CAD.cart_stl is not None and G.cart_stl is None
    assert CAD.cart_z == pytest.approx(0.120)
    assert CAD.l1 == pytest.approx(Params().nominal.l1)
    m = part_meshes(CAD)
    assert set(m) == {"rail", "base", "cart", "link1", "link2"}
    # link meshes sit on their pivot and reach the next joint along +z
    z1 = m["link1"][0][:, 2]
    assert z1.min() < 0.0 < CAD.l1 < z1.max() + 0.02
    # the shoulder sits above the rail top (70 mm) and the cart rides it
    assert m["rail"][0][:, 2].max() == pytest.approx(0.070, abs=1e-3)


def test_cad_shoulder_is_at_the_cart_frame():
    ps = poses([0.2, 0.0, 0.0], CAD)
    assert np.allclose(ps["cart"][:3, 3], [0.2, 0.0, 0.120])
    assert np.allclose(ps["link1"][:3, 3], [0.2, 0.0, 0.120])
    assert np.allclose(ps["link2"][:3, 3], [0.2, 0.0, 0.120 + CAD.l1])


TRI = [(0, 0, 0), (10, 0, 0), (0, 20, 0)]


def test_load_binary_stl(tmp_path):
    path = tmp_path / "tri.stl"
    body = struct.pack("<12fH", 0, 0, 1, *(c for v in TRI for c in v), 0)
    path.write_bytes(b"\0" * 80 + struct.pack("<I", 1) + body)
    v, f = load_stl(path)
    assert np.allclose(v, np.array(TRI) * 1e-3)
    assert f.tolist() == [[0, 1, 2]]


def test_load_ascii_stl(tmp_path):
    path = tmp_path / "tri.stl"
    verts = "\n".join(f"      vertex {x} {y} {z}" for x, y, z in TRI)
    path.write_text(
        "solid t\n  facet normal 0 0 1\n    outer loop\n"
        f"{verts}\n    endloop\n  endfacet\nendsolid t\n"
    )
    v, f = load_stl(path, scale=1.0)
    assert np.allclose(v, TRI)
    assert f.shape == (1, 3)


def test_stl_path_replaces_the_placeholder(tmp_path):
    path = tmp_path / "cart.stl"
    path.write_text(
        "solid c\nfacet normal 0 0 1\nouter loop\n"
        "vertex 0 0 0\nvertex 1 0 0\nvertex 0 1 0\n"
        "endloop\nendfacet\nendsolid c\n"
    )
    g = RigGeometry(rail_len=1.0, l1=0.2, l2=0.2, cart_stl=str(path))
    assert len(part_meshes(g)["cart"][0]) == 3


# -- panel ---------------------------------------------------------------------


@pytest.fixture(scope="module")
def panel():
    pytest.importorskip("PySide6")
    pytest.importorskip("pyqtgraph")
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    from dpc.ui.panels.view3d import View3DPanel

    app = QApplication.instance() or QApplication([])
    w = View3DPanel()
    yield w
    w.deleteLater()
    app.processEvents()


def test_panel_constructs_and_reports_gl(panel):
    assert isinstance(panel.gl_ok, bool)


def test_panel_tolerates_empty_input(panel):
    panel.show_sample(None, Params())
    panel.clear()


def test_panel_draws_a_sample(panel):
    from dpc.ui.sample import Sample

    truth = np.array([0.1, 0.2, -0.3, 0.0, 0.0, 0.0])
    s = Sample(0.0, 0.2, -0.3, 0.1, 0, 0, 0, 0, "test", False, False, truth=truth)
    for _ in range(3):
        panel.show_sample(s, Params())
    panel.show_sample(
        Sample(0.0, 0.2, -0.3, 0.1, 0, 0, 0, 0, "test", False, False), Params()
    )
    panel.set_geometry(G)
    panel.set_geometry(CAD)
    panel.clear()


# -- panel, with the GL parts standing in or real -------------------------------


def _sample(x=0.1, th1=0.2, th2=-0.3):
    from dpc.ui.sample import Sample

    truth = np.array([x, th1, th2, 0.0, 0.0, 0.0])
    return Sample(0.0, th1, th2, x, 0, 0, 0, 0, "test", False, False, truth=truth)


@pytest.fixture
def view3d(panel):
    """The module, with OpenGL claimed to work even where it does not. Items
    and meshes need no context, so everything up to painting is testable."""
    pytest.importorskip("OpenGL.GL", exc_type=ImportError)
    pytest.importorskip("PySide6.QtOpenGL", exc_type=ImportError)
    from dpc.ui.panels import view3d

    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(view3d, "_gl_available", lambda: True)
        yield view3d


@pytest.fixture
def fake_window(view3d, monkeypatch):
    """Stands in for the GL window and counts the repaints asked of it."""
    from pyqtgraph.opengl.GLViewWidget import GLViewMixin
    from PySide6.QtCore import Signal
    from PySide6.QtGui import QWindow

    class Window(GLViewMixin, QWindow):
        failed = Signal(str)
        hold = False
        asked = 0

        def isValid(self):
            return False

        def update(self):
            self.asked += not self.hold

    monkeypatch.setattr(view3d, "_new_window", lambda parent: Window(parent))


def test_the_window_is_built_on_first_show_with_the_last_sample(view3d, fake_window):
    p = view3d.View3DPanel()
    p.show_sample(_sample(0.0), Params())
    p.show_sample(_sample(0.3), Params())
    assert p.gl_ok and p.view is None and p.render_image() is None
    p.show()
    assert set(p.view.items) == set(p._items.values())
    assert p._items["cart"].transform().column(3).x() == pytest.approx(0.3)
    assert p._items["trail"].visible()
    first = p.view
    p.hide()
    p.show()
    assert p.view is first
    p.deleteLater()


def test_one_repaint_per_change_and_none_without_one(view3d, fake_window):
    p = view3d.View3DPanel()
    p.show()

    def asked(*samples):
        before = p.view.asked
        for s in samples:
            p.show_sample(s, Params())
        return p.view.asked - before

    assert asked(None, None) == 0
    assert asked(_sample(0.1)) == 1
    assert asked(_sample(0.2)) == 1
    assert asked(_sample(0.2), _sample(0.2)) == 0
    assert asked(None, None) == 1
    p.hide()
    assert asked(_sample(0.3)) == 0
    p.deleteLater()


def test_a_window_that_cannot_be_built_leaves_the_note(view3d, monkeypatch):
    from PySide6.QtWidgets import QLabel

    def boom(parent):
        raise RuntimeError("no driver")

    monkeypatch.setattr(view3d, "_new_window", boom)
    p = view3d.View3DPanel()
    p.show()
    assert p.gl_ok is False and p.view is None
    assert "OpenGL" in p.findChild(QLabel).text()
    p.show_sample(_sample(), Params())
    p.set_geometry(G)
    p.deleteLater()


def test_a_driver_that_fails_later_leaves_the_note(view3d, fake_window):
    from PySide6.QtWidgets import QApplication, QLabel

    p = view3d.View3DPanel()
    p.show()
    p.view.failed.emit("driver went away")
    QApplication.processEvents()
    assert p.gl_ok is False and p.view is None
    assert "OpenGL" in p.findChild(QLabel).text()
    p.show_sample(_sample(), Params())
    p.deleteLater()


def test_losing_the_focus_stops_a_held_arrow_key(view3d):
    from PySide6.QtCore import QEvent, Qt
    from PySide6.QtGui import QFocusEvent, QKeyEvent

    v = view3d._new_window(None)
    key = Qt.Key.Key_Left, Qt.KeyboardModifier.NoModifier
    v.keyPressEvent(QKeyEvent(QEvent.Type.KeyPress, *key))
    assert v.keyTimer.isActive()
    v.focusOutEvent(QFocusEvent(QEvent.Type.FocusOut))
    assert not v.keyTimer.isActive()


def test_with_real_gl_the_dashboard_window_stays_raster(panel):
    """Only the 3D view may swap: an OpenGL surface on the top-level window
    means Qt composites the whole dashboard again on every repaint."""
    if not panel.gl_ok:
        pytest.skip("no OpenGL here")
    from PySide6.QtGui import QSurface
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QStackedWidget, QWidget

    from dpc.ui.panels.view3d import View3DPanel

    stack, p = QStackedWidget(), View3DPanel()
    stack.addWidget(QWidget())
    stack.addWidget(p)
    stack.show()
    handle = int(stack.winId())
    p.show_sample(_sample(), Params())
    stack.setCurrentIndex(1)
    QTest.qWait(300)
    assert int(stack.winId()) == handle
    assert stack.windowHandle().surfaceType() == QSurface.SurfaceType.RasterSurface
    assert p.gl_ok, p.gl_error
    assert p.view.format().swapInterval() == 0
    assert np.ptp(p.render_image(200, 120)[..., :3]) > 100
    stack.close()
    stack.deleteLater()
