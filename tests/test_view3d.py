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
