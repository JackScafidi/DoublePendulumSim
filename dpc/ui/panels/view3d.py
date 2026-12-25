"""The rig in 3D: rail, cart and both links, posed from each sample.

Like the 2D animation this is a projection from state to pixels and computes
no physics. The pose math lives in dpc.geometry so it can be tested without
Qt; this file only owns the GL items and the camera.

OpenGL is not available everywhere -- CI and headless machines have none --
so the GL widget is built defensively. Without it the panel shows a note,
`gl_ok` is False and show_sample/clear do nothing.

Interface the dashboard relies on:
    View3DPanel(parent=None)
    .show_sample(sample: Sample | None, p: Params) -> None
    .clear() -> None
    .set_geometry(geom: RigGeometry) -> None
"""

import math
from collections import deque

import numpy as np
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QMatrix4x4, QOpenGLContext, QVector3D
from PySide6.QtWidgets import QLabel, QVBoxLayout, QWidget

from dpc.geometry import RigGeometry, part_meshes, poses, tip
from dpc.params import Params
from dpc.ui import theme as T
from dpc.ui.sample import Sample

TRAIL_LEN = 90
"""Tip positions kept for the trail, matching the 2D view."""

GROUND_GAP = 0.05
"""m between the lowest reach of the hanging pendulum and the ground grid."""

PART_COLOUR = {
    "rail": T.TEXT_3,
    "base": T.BORDER_STRONG,
    "cart": T.CART_EDGE,
    "link1": T.TH1,
    "link2": T.TH2,
}
"""Flat fills. The links wear their signal colours so the view keys to the
theta plots; cart and rail stay neutral."""

_REST = (0.0, 0.0, 0.0)

SHADER = "dpc_flat"
_LIGHT_FRAG = """
    #ifdef GL_ES
    precision mediump float;
    #endif
    varying vec4 v_color;
    varying vec3 v_normal;
    void main() {
        float d = max(dot(normalize(v_normal), normalize(vec3(-0.3, 0.5, 1.0))), 0.0);
        gl_FragColor = vec4(v_color.rgb * (0.55 + 0.45 * d), v_color.a);
    }
"""
"""Ambient plus a key light from over the viewer's shoulder. pyqtgraph's own
'shaded' program lights from behind the camera, so every face turned toward
the viewer renders at 20% -- a near-black silhouette."""


def _rgba(hex_colour: str, alpha: float = 1.0) -> tuple[float, ...]:
    c = QColor(hex_colour)
    return (c.redF(), c.greenF(), c.blueF(), alpha)


def _gl_available() -> bool:
    """Whether an OpenGL context can actually be created here. False on the
    offscreen platform, which CI uses."""
    return QOpenGLContext().create()


def state_of(s: Sample) -> tuple[float, float, float]:
    """(x, th1, th2): truth when we have it, the step counter and encoders
    otherwise -- the same fallback as the 2D view."""
    if s.truth is not None:
        return float(s.truth[0]), float(s.truth[1]), float(s.truth[2])
    return s.x_count, s.th1, s.th2


class View3DPanel(QWidget):
    """Orbitable 3D view of the rig. Drag to orbit, wheel to zoom."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumHeight(180)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self._trail: deque[np.ndarray] = deque(maxlen=TRAIL_LEN)
        self._items: dict = {}
        self._auto = True
        self._geom = RigGeometry.from_params(Params())
        self._half_x = 0.0
        self._view = None
        self.gl_ok = False
        if _gl_available():
            try:
                self._build()
                self.gl_ok = True
            # Missing PyOpenGL, an old driver, a shader that will not
            # compile: any of them should cost the 3D view, not the app.
            except Exception:  # noqa: BLE001
                self._view, self._items = None, {}
        if self.gl_ok:
            lay.addWidget(self._view)
        else:
            note = QLabel("The 3D view needs OpenGL, which is not available here")
            note.setObjectName("note")
            note.setAlignment(Qt.AlignmentFlag.AlignCenter)
            lay.addWidget(note)

    # -- public -----------------------------------------------------------

    def show_sample(self, sample: Sample | None, p: Params) -> None:
        if not self.gl_ok:
            return
        n = p.nominal
        if self._auto and self._dims != (n.rail_len, n.l1, n.l2, n.cart_len):
            self._set(RigGeometry.from_params(p))
        if sample is None:
            self._reset()
            return
        state = state_of(sample)
        self._pose(state)
        self._trail.append(tip(state, self._geom)[:3])
        trail = self._items["trail"]
        if len(self._trail) > 1:
            trail.setData(pos=np.array(self._trail))
            trail.setVisible(True)

    def clear(self) -> None:
        if self.gl_ok:
            self._reset()

    def set_geometry(self, geom: RigGeometry) -> None:
        """Draw `geom` from now on, instead of following Params."""
        self._auto = False
        if self.gl_ok:
            self._set(geom)
        else:
            self._geom = geom

    def render_image(self, w: int = 800, h: int = 450):
        """RGBA array of the current view, or None without GL."""
        return self._view.renderToArray((w, h)) if self.gl_ok else None

    # -- GL ---------------------------------------------------------------

    @property
    def _dims(self) -> tuple[float, float, float, float]:
        g = self._geom
        return g.rail_len, g.l1, g.l2, g.cart_size[0]

    def _build(self) -> None:
        import pyqtgraph.opengl as gl
        from pyqtgraph.opengl import shaders

        if SHADER not in shaders.ShaderProgram.names:
            shaded = shaders.getShaderProgram("shaded")
            shaders.ShaderProgram(
                SHADER, [shaded.shaders[0], shaders.FragmentShader(_LIGHT_FRAG)]
            )
        self._view = gl.GLViewWidget()
        self._view.setBackgroundColor(QColor(T.PANEL))
        self._items["grid"] = gl.GLGridItem(color=QColor(T.BORDER_STRONG))
        self._items["trail"] = gl.GLLinePlotItem(
            pos=np.zeros((2, 3)),
            width=2.0,
            antialias=True,
            color=_rgba(T.TH2, T.TRAIL_ALPHA / 255),
            glOptions="translucent",
        )
        for item in self._items.values():
            self._view.addItem(item)
        self._set(self._geom)

    def _set(self, geom: RigGeometry) -> None:
        """Rebuild the part meshes, ground grid and camera for `geom`."""
        import pyqtgraph.opengl as gl

        self._geom = geom
        for name in PART_COLOUR:
            if name in self._items:
                self._view.removeItem(self._items.pop(name))
        meshes = part_meshes(geom)
        # Half-width of everything fixed to the ground (rail, and the base when
        # CAD is loaded): a real rail is longer than its travel.
        self._half_x = max(
            float(np.abs(meshes[k][0][:, 0]).max())
            for k in ("rail", "base")
            if k in meshes
        )
        for name, (v, f) in meshes.items():
            item = gl.GLMeshItem(
                meshdata=gl.MeshData(vertexes=v, faces=f),
                color=_rgba(PART_COLOUR[name]),
                shader=SHADER,
                smooth=False,
            )
            self._view.addItem(item)
            self._items[name] = item

        reach = geom.l1 + geom.l2
        span = max(geom.rail_len + geom.cart_size[0], 2 * reach) + 0.2
        grid = self._items["grid"]
        grid.setSize(span, span * 0.6)
        grid.setSpacing(0.1, 0.1)
        grid.resetTransform()
        pivot_z = geom.cart_z + geom.pivot[1]
        grid.translate(0.0, 0.0, pivot_z - reach - GROUND_GAP)

        self._view.setCameraPosition(
            pos=QVector3D(0.0, 0.0, pivot_z), elevation=14, azimuth=-72
        )
        self._frame()
        self._reset()

    def _frame(self) -> None:
        """Pull the camera back until the whole rail AND the full reach of the
        links, up and down, fit the viewport. pyqtgraph's fov is horizontal,
        so a wide, short card is limited by its height."""
        g = self._geom
        reach = g.l1 + g.l2
        half_w = max(self._half_x, 0.5 * (g.rail_len + g.cart_size[0])) + 0.05
        half_h = reach + 0.08
        w, h = max(self._view.width(), 1), max(self._view.height(), 1)
        t = math.tan(math.radians(self._view.opts["fov"]) / 2)
        # 1.35, not 1.0: the near end of the rail is closer to the camera and
        # perspective makes it wider than half_w on screen.
        self._view.setCameraPosition(distance=max(half_w, half_h * w / h) / t * 1.35)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        if self.gl_ok:
            self._frame()

    def _reset(self) -> None:
        self._trail.clear()
        self._items["trail"].setVisible(False)
        self._pose(_REST)

    def _pose(self, state) -> None:
        for name, m in poses(state, self._geom).items():
            self._items[name].setTransform(QMatrix4x4(*m.ravel()))
