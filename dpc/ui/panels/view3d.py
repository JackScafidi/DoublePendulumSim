"""The rig in 3D: rail, cart and both links, posed from each sample.

Like the 2D animation this is a projection from state to pixels and computes
no physics. The pose math lives in dpc.geometry so it can be tested without
Qt; this file only owns the GL items and the camera.

The view is a native child window (QOpenGLWindow), not a QOpenGLWidget. A
QOpenGLWidget anywhere in a window makes Qt composite the whole window with
OpenGL, so every plot repaint cost a full composition and a buffer swap on the
GUI thread, and on a real display each swap can wait for vsync. As a child
window only the 3D picture swaps, and the dashboard stays an ordinary raster
window. The GL window is created the first time the panel is shown, so a
session that stays in 2D never pays for it.

Meshes go to the GPU once. A sample only changes three transforms and the
trail, and asks for one repaint; a sample that changes nothing asks for none.

OpenGL is not available everywhere -- CI and headless machines have none --
so all of this is built defensively. Without it the panel shows a note,
`gl_ok` is False and show_sample/clear do nothing. `gl_ok` can also turn
False when the view is first shown, if the driver fails only then.

Interface the dashboard relies on:
    View3DPanel(parent=None)
    .show_sample(sample: Sample | None, p: Params) -> None
    .clear() -> None
    .set_geometry(geom: RigGeometry) -> None
    .view: the GL window, or None until it is first shown
"""

import math
import sys
from collections import deque

import numpy as np
from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import (
    QColor,
    QMatrix4x4,
    QOpenGLContext,
    QSurfaceFormat,
    QVector3D,
)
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


def _reason(e: Exception) -> str:
    return " ".join(f"{type(e).__name__}: {e}".split())[:160]


def _import_gl():
    """pyqtgraph.opengl, with PyOpenGL's per-call error check switched off.

    That check is a glGetError after every single GL call, which makes some
    drivers wait for the GPU. The flag only counts, and only may be set, before
    OpenGL.GL is first imported. Shader compile and link failures are still
    raised: PyOpenGL reads those from the shader itself.
    """
    import OpenGL

    if "OpenGL.GL" not in sys.modules:
        OpenGL.ERROR_CHECKING = False
    import pyqtgraph.opengl as gl

    return gl


def _new_window(parent):
    """A pyqtgraph 3D view that is a QOpenGLWindow. Built in a function
    because the base classes only import where OpenGL is installed.

    `parent` is the dashboard's own QWindow. Naming it here hands ownership to
    Qt; left to Python, the window can be freed before the container that
    embeds it, and Qt then crashes while closing.
    """
    from pyqtgraph.opengl import GLLinePlotItem, shaders
    from pyqtgraph.opengl.GLViewWidget import GLViewMixin
    from PySide6.QtOpenGL import QOpenGLWindow

    class RigWindow(GLViewMixin, QOpenGLWindow):
        failed = Signal(str)
        """Why OpenGL turned out not to work once there was a real context."""

        broken = False
        hold = False
        """While True, update() does nothing. Every pyqtgraph setter asks for
        a repaint; the panel holds them and asks once."""

        def update(self) -> None:
            if not self.hold:
                super().update()

        def initializeGL(self) -> None:
            try:
                # pyqtgraph caches compiled programs per process, but they
                # belong to one context: drop those of an earlier window.
                program = shaders.getShaderProgram(SHADER)
                program.prog = GLLinePlotItem._shaderProgram = None
                super().initializeGL()
                # Compile now. In paintGL pyqtgraph would swallow a failure
                # and print it again every frame.
                es2 = self.context().hasExtension(b"GL_ARB_ES2_compatibility")
                program.program(es2_compat=es2)
                GLLinePlotItem.getShaderProgram()
            except Exception as e:  # noqa: BLE001  (driver trouble: show the note)
                self.fail(_reason(e))

        def paintEvent(self, event) -> None:
            super().paintEvent(event)
            if self.isExposed() and not self.isValid():
                self.fail("no OpenGL context for the window")

        def fail(self, why: str) -> None:
            if not self.broken:
                self.broken = True
                self.items.clear()
                self.failed.emit(why)

        def mousePressEvent(self, event) -> None:
            # A widget gets the keyboard when clicked; a child window has to
            # ask, and the arrow keys need it.
            self.requestActivate()
            super().mousePressEvent(event)

        def focusOutEvent(self, event) -> None:
            # A held arrow key's release goes to whoever has the focus next,
            # and the view would orbit for ever.
            self.keysPressed.clear()
            self.evalKeyState()
            super().focusOutEvent(event)

    view = RigWindow(QOpenGLWindow.UpdateBehavior.NoPartialUpdate, parent)
    fmt = QSurfaceFormat.defaultFormat()
    fmt.setDepthBufferSize(24)
    # Do not wait for vsync: the swap runs on the GUI thread, and the desktop
    # compositor already keeps a window from tearing.
    fmt.setSwapInterval(0)
    view.setFormat(fmt)
    view.setBackgroundColor(QColor(T.PANEL))
    return view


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
        self._state: tuple[float, float, float] | None = None
        """What is drawn; None is the rig at rest with no trail."""
        self._items: dict = {}
        self._auto = True
        self._geom = RigGeometry.from_params(Params())
        self._half_x = 0.0
        self._view = None
        self._container: QWidget | None = None
        self.gl_ok = _gl_available()
        self.gl_error = "" if self.gl_ok else "no OpenGL context"
        """Why gl_ok is False. Shown under the note and in `dpc-dash --perf`."""
        if self.gl_ok:
            # Missing PyOpenGL, an old driver, a shader that will not
            # compile: any of them should cost the 3D view, not the app.
            try:
                self._build_items()
            except Exception as e:  # noqa: BLE001
                self.gl_ok, self.gl_error = False, _reason(e)
        if not self.gl_ok:
            self._fall_back(self.gl_error)

    # -- public -----------------------------------------------------------

    @property
    def view(self):
        """The GL window, or None before the first show or without GL."""
        return self._view

    def show_sample(self, sample: Sample | None, p: Params) -> None:
        if not self.gl_ok:
            return
        n = p.nominal
        if self._auto and self._dims != (n.rail_len, n.l1, n.l2, n.cart_len):
            self._set(RigGeometry.from_params(p))
        if sample is None:
            self.clear()
            return
        state = state_of(sample)
        if state != self._state:
            self._state = state
            self._trail.append(tip(state, self._geom)[:3])
            self._draw()

    def clear(self) -> None:
        if self.gl_ok and self._state is not None:
            self._reset()

    def set_geometry(self, geom: RigGeometry) -> None:
        """Draw `geom` from now on, instead of following Params."""
        self._auto = False
        if self.gl_ok:
            self._set(geom)
        else:
            self._geom = geom

    def render_image(self, w: int = 800, h: int = 450):
        """BGRA array of the current view, or None without GL or before the
        view was first shown."""
        if self._view is None or not self._view.isValid():
            return None
        return self._view.renderToArray((w, h))

    # -- GL ---------------------------------------------------------------

    @property
    def _dims(self) -> tuple[float, float, float, float]:
        g = self._geom
        return g.rail_len, g.l1, g.l2, g.cart_size[0]

    def _build_items(self) -> None:
        """Everything that needs no context: imports, meshes, normals. Doing
        it at startup keeps the first switch to 3D short."""
        gl = _import_gl()
        from pyqtgraph.opengl import shaders

        if SHADER not in shaders.ShaderProgram.names:
            shaded = shaders.getShaderProgram("shaded")
            shaders.ShaderProgram(
                SHADER, [shaded.shaders[0], shaders.FragmentShader(_LIGHT_FRAG)]
            )
        self._items["grid"] = gl.GLGridItem(color=QColor(T.BORDER_STRONG))
        self._items["trail"] = gl.GLLinePlotItem(
            pos=np.zeros((2, 3)),
            width=2.0,
            antialias=True,
            color=_rgba(T.TH2, T.TRAIL_ALPHA / 255),
            glOptions="translucent",
        )
        self._set(self._geom)

    def _open_view(self) -> None:
        """Create the GL window and hand it the items built so far."""
        self._view = _new_window(self.window().windowHandle())
        # Queued: it fires inside the window's own paint event, and falling
        # back deletes the window.
        self._view.failed.connect(self._fall_back, Qt.ConnectionType.QueuedConnection)
        for item in self._items.values():
            self._view.addItem(item)
        self._aim()
        self._container = QWidget.createWindowContainer(self._view, self)
        self._container.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self.layout().addWidget(self._container)

    def _fall_back(self, why: str) -> None:
        """Swap the view, if there is one, for a note that says why."""
        self.gl_ok, self.gl_error = False, why
        self._view, self._items = None, {}
        if self._container is not None:
            self._container.hide()
            self._container.deleteLater()  # takes the GL window with it
            self._container = None
        note = QLabel(f"The 3D view needs OpenGL, which is not available here\n{why}")
        note.setWordWrap(True)
        note.setObjectName("note")
        note.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.layout().addWidget(note)

    def _set(self, geom: RigGeometry) -> None:
        """Rebuild the part meshes, ground grid and camera for `geom`."""
        gl = _import_gl()

        self._geom = geom
        for name in PART_COLOUR:
            old = self._items.pop(name, None)
            if old is not None and self._view is not None:
                self._view.removeItem(old)
        meshes = part_meshes(geom)
        # Half-width of everything fixed to the ground (rail, and the base when
        # CAD is loaded): a real rail is longer than its travel.
        self._half_x = max(
            float(np.abs(meshes[k][0][:, 0]).max())
            for k in ("rail", "base")
            if k in meshes
        )
        for name, (v, f) in meshes.items():
            data = gl.MeshData(vertexes=v, faces=f)
            data.faceNormals(indexed="faces")  # cached, so not in the first paint
            item = gl.GLMeshItem(
                meshdata=data,
                color=_rgba(PART_COLOUR[name]),
                shader=SHADER,
                smooth=False,
            )
            self._items[name] = item
            if self._view is not None:
                self._view.addItem(item)

        reach = geom.l1 + geom.l2
        span = max(geom.rail_len + geom.cart_size[0], 2 * reach) + 0.2
        grid = self._items["grid"]
        grid.setSize(span, span * 0.6)
        grid.setSpacing(0.1, 0.1)
        grid.resetTransform()
        grid.translate(0.0, 0.0, geom.cart_z + geom.pivot[1] - reach - GROUND_GAP)

        self._aim()
        self._reset()

    def _aim(self) -> None:
        """Put the camera at its home angle, looking at the cart joint."""
        if self._view is not None:
            pivot_z = self._geom.cart_z + self._geom.pivot[1]
            self._view.setCameraPosition(
                pos=QVector3D(0.0, 0.0, pivot_z), elevation=14, azimuth=-72
            )
            self._frame()

    def _frame(self) -> None:
        """Pull the camera back until the whole rail AND the full reach of the
        links, up and down, fit the viewport. pyqtgraph's fov is horizontal,
        so a wide, short card is limited by its height."""
        g = self._geom
        reach = g.l1 + g.l2
        half_w = max(self._half_x, 0.5 * (g.rail_len + g.cart_size[0])) + 0.05
        half_h = reach + 0.08
        w, h = max(self.width(), 1), max(self.height(), 1)
        t = math.tan(math.radians(self._view.opts["fov"]) / 2)
        # 1.35, not 1.0: the near end of the rail is closer to the camera and
        # perspective makes it wider than half_w on screen.
        self._view.setCameraPosition(distance=max(half_w, half_h * w / h) / t * 1.35)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if self.gl_ok and self._view is None:
            try:
                self._open_view()
            except Exception as e:  # noqa: BLE001
                self._fall_back(_reason(e))

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        if self._view is not None:
            self._frame()

    def _reset(self) -> None:
        self._state = None
        self._trail.clear()
        self._draw()

    def _draw(self) -> None:
        """Move the items to the current state, then ask for one repaint. A
        hidden view needs none: showing it paints it whole."""
        if self._view is not None:
            self._view.hold = True
        for name, m in poses(self._state or _REST, self._geom).items():
            self._items[name].setTransform(QMatrix4x4(*m.ravel()))
        trail = self._items["trail"]
        trail.setVisible(len(self._trail) > 1)
        if len(self._trail) > 1:
            trail.setData(pos=np.array(self._trail))
        if self._view is not None:
            self._view.hold = False
            if self.isVisible():
                self._view.update()
