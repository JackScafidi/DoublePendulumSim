"""Where the dashboard's time goes: `dpc-dash --perf [--seconds N]`.

Opens the real window, runs the tuning demo in Hardware mode with full plots,
measures it in 2D, flips the 2D/3D switch, measures again, closes itself and
prints a short plain-text report to paste back. Leave the window in front.

Reading the report:

- frames per second: 50 is full speed.
- longest gap: the worst wait between two frames.
- flushes / frame: whole-window repaints per frame. One is right; more means
  widgets are repainting separately and each one pays for a full compose.
- ms rows: GUI-thread time per frame, mean and worst frame. Each row counts
  only its own time, so they add up to the total. "window compose" is a flush
  minus the painting inside it, "3D swap" the same for the 3D window, waiting
  on the display included. The GPU's own time shows up only as such waits.
- input wait: how long the window took to answer a message, p50 / p95 / max.
  Windows answers a sent message whenever Qt looks at its queue at all, which
  is what the "Not Responding" check watches too. A real click queues behind
  it, so read it with the longest gap: a click waits between the two. The
  measuring thread shares Python's lock, which can add about 5 ms.

The probe patches methods while it runs and puts them back on exit, so the
dashboard pays nothing for it otherwise.
"""

import argparse
import contextlib
import functools
import importlib.metadata
import platform
import statistics
import sys
import threading
import time
from collections import Counter

import pyqtgraph as pg
from PySide6.QtCore import QEvent, QEventLoop, QObject, Qt, QTimer, Signal, qVersion
from PySide6.QtGui import QOpenGLContext, QWindow
from PySide6.QtWidgets import QApplication

from dpc.ui import app as ui
from dpc.ui.panels import animation, inspector, plots
from dpc.ui.source import SimSource

PING_S = 0.015
"""Pause between two input-wait samples: light, and still several a frame."""

PING_TIMEOUT_MS = 3000

SWITCH_TIMEOUT_S = 10.0
"""Longest wait for the first 3D frame before calling it a failure."""

FLUSH, SWAP, PLOTS, PAINT_3D = "window compose", "3D swap", "plots paint", "3D paint"
REST = "rest of tick"

TARGETS = (
    (SimSource, "poll", "physics"),
    (plots.PlotPanel, "redraw", "plots data"),
    (getattr(plots, "_Plot", pg.GraphicsView), "paintEvent", PLOTS),
    (animation.AnimationPanel, "paintEvent", "2D paint"),
    (inspector.Inspector, "set_live", "live text"),
    (ui.Dashboard, "_update_score", "score"),
    (ui.Dashboard, "tick", REST),
)
ROWS = [row for *_, row in TARGETS]
ROWS[4:4] = [PAINT_3D, SWAP, FLUSH]

COL = 24
"""Width of each of the report's two columns."""


class Probe(QObject):
    """Times the dashboard's hot methods from the inside, one Counter of
    milliseconds per frame.

    Enter it before building the Dashboard. PySide looks a paintEvent up once
    per widget and keeps what it found, and the frame timer keeps the tick it
    was connected to, so a later patch is not seen.
    """

    _kept: list = []
    """Every wrapper ever installed. For the same reason a widget may go on
    calling one after the patch is gone, and PySide does not hold a reference:
    freeing it would crash the process."""

    def __init__(self):
        super().__init__()
        self._saved: list[tuple[object, str, object]] = []
        self._watched: list[QObject] = []
        self._inner: list[float] = []
        """ms spent in timed calls nested inside each open one."""
        self.reset()

    def reset(self) -> None:
        self.calls: Counter[str] = Counter()
        self.frames: list[Counter[str]] = [Counter()]
        """frames[0] is whatever lands before the first tick."""
        self.starts: list[float] = [time.perf_counter()]

    def __enter__(self):
        for cls, name, row in TARGETS:
            self._patch(cls, name, row)
        return self

    def __exit__(self, *exc) -> None:
        for obj in self._watched:
            with contextlib.suppress(RuntimeError):  # already deleted by Qt
                obj.removeEventFilter(self)
        for owner, name, original in reversed(self._saved):
            if original is None:
                delattr(owner, name)  # it was inherited
            else:
                setattr(owner, name, original)
        self._saved.clear()
        self._watched.clear()

    def _patch(self, owner, name: str, row: str) -> None:
        """Wrap a method on a class, or on one object that already exists."""
        f = getattr(owner, name, None)
        if f is None:
            return

        @functools.wraps(f)
        def timed(*args, **kwargs):
            if not self._saved:  # a kept wrapper outliving the probe
                return f(*args, **kwargs)
            if row == REST:
                self.frames.append(Counter())
                self.starts.append(time.perf_counter())
            return self._time(row, f, *args, **kwargs)

        self._kept.append(timed)
        self._saved.append((owner, name, vars(owner).get(name)))
        setattr(owner, name, timed)

    def _time(self, row: str, f, *args, **kwargs):
        t = time.perf_counter()
        self._inner.append(0.0)
        try:
            return f(*args, **kwargs)
        finally:
            ms = (time.perf_counter() - t) * 1e3
            self.frames[-1][row] += ms - self._inner.pop()
            self.calls[row] += 1
            if self._inner:
                self._inner[-1] += ms

    def watch(self, obj: QObject) -> None:
        """Time the repaints of the dashboard window or of the 3D view."""
        if obj in self._watched:
            return
        self._watched.append(obj)
        if obj.isWindowType() or obj.isWindow():
            obj.installEventFilter(self)
        self._patch(obj, "paintGL", PAINT_3D)

    def eventFilter(self, obj, event) -> bool:
        if event.type() != QEvent.Type.UpdateRequest:
            return False
        # Deliver it from here, which is the only place that sees both ends.
        self._time(SWAP if isinstance(obj, QWindow) else FLUSH, obj.event, event)
        return True


class _Echo(QObject):
    """Answers a ping from another thread through the Qt event queue."""

    ping = Signal()

    def __init__(self):
        super().__init__()
        self.answered = threading.Event()
        self.at = 0.0
        self.ping.connect(self._answer, Qt.ConnectionType.QueuedConnection)

    def _answer(self) -> None:
        self.at = time.perf_counter()
        self.answered.set()


class InputWait:
    """Samples how long the GUI thread takes to answer, from a side thread.

    One ping is out at a time, so a blocked window is one long sample rather
    than a pile of them.
    """

    def __init__(self, window):
        self.ms: list[float] = []
        self.hung = False
        """Windows would have shown "Not Responding" at some point."""
        self._stop = threading.Event()
        if sys.platform == "win32":
            self.how = "window message"
            self._user32, self._hwnd = _user32(), int(window.winId())
            self._ping = self._ping_windows
        else:
            self.how = "posted Qt event"
            self._echo = _Echo()
            self._ping = self._ping_qt
        self._thread = threading.Thread(target=self._run, daemon=True)

    def __enter__(self):
        self._thread.start()
        return self

    def __exit__(self, *exc) -> None:
        self._stop.set()
        while self._thread.is_alive():  # it may be waiting on this very thread
            QApplication.processEvents()
            self._thread.join(0.002)

    def _run(self) -> None:
        while not self._stop.wait(PING_S):
            ms = self._ping()
            if ms is not None:
                self.ms.append(ms)

    def _ping_qt(self) -> float | None:
        self._echo.answered.clear()
        t = time.perf_counter()
        self._echo.ping.emit()
        while not self._echo.answered.wait(0.1):
            if self._stop.is_set():
                return None
        return (self._echo.at - t) * 1e3

    def _ping_windows(self) -> float | None:
        import ctypes

        block_abort_if_hung, answer = 0x0001 | 0x0002, ctypes.c_size_t()
        t = time.perf_counter()
        # A refusal (timed out, or already marked hung) comes back early, so
        # the clock keeps running until the window really answers.
        while not self._user32.SendMessageTimeoutW(
            self._hwnd,
            0,  # WM_NULL
            0,
            0,
            block_abort_if_hung,
            PING_TIMEOUT_MS,
            ctypes.byref(answer),
        ):
            self.hung |= bool(self._user32.IsHungAppWindow(self._hwnd))
            if self._stop.wait(PING_S):
                return None
        return (time.perf_counter() - t) * 1e3


def _user32():
    """user32 with the two calls declared: a default int argument would cut a
    64-bit window handle in half."""
    import ctypes
    from ctypes import wintypes as w

    dll = ctypes.WinDLL("user32", use_last_error=True)
    dll.SendMessageTimeoutW.argtypes = (
        *(w.HWND, w.UINT, w.WPARAM, w.LPARAM, w.UINT, w.UINT),
        ctypes.POINTER(ctypes.c_size_t),
    )
    dll.SendMessageTimeoutW.restype = ctypes.c_ssize_t
    dll.IsHungAppWindow.argtypes = (w.HWND,)
    dll.IsHungAppWindow.restype = w.BOOL
    return dll


def _spin(seconds: float) -> None:
    """Run the event loop for a while, as the application would."""
    loop = QEventLoop()
    QTimer.singleShot(int(seconds * 1e3), loop.quit)
    loop.exec()


def _view(dash):
    """The GL view itself, or None while it is not built or there is no GL."""
    panel = getattr(dash, "view3d", None)
    return getattr(panel, "view", None) or getattr(panel, "_view", None)


def measure(dash, probe: Probe, seconds: float) -> dict:
    """Let the dashboard run for `seconds` and sum up what the probe saw."""
    probe.watch(dash)
    probe.reset()
    with InputWait(dash) as wait:
        _spin(seconds)
        frames, starts, now = probe.frames[1:], probe.starts[:], time.perf_counter()
        flushes = probe.calls[FLUSH]
    n = max(1, len(frames))
    totals = [sum(f.values()) for f in frames] or [0.0]
    ms = sorted(wait.ms) or [0.0]
    return {
        "fps": len(frames) / (now - starts[0]),
        "gap": max(b - a for a, b in zip(starts, [*starts[1:], now], strict=True))
        * 1e3,
        "flushes": flushes / n,
        "rows": {
            row: (sum(f[row] for f in frames) / n, max(f[row] for f in frames))
            for row in ROWS
            if any(f[row] for f in frames)
        },
        "total": (statistics.mean(totals), max(totals)),
        "wait": (statistics.median(ms), ms[int(0.95 * (len(ms) - 1))], ms[-1]),
        "how": wait.how,
        "hung": wait.hung,
    }


def switch_to_3d(dash, probe: Probe) -> float | None:
    """Flip the switch and wait for the first 3D frame. Returns the ms it
    took, or None when no frame came."""
    probe.reset()
    t = time.perf_counter()
    dash.view_toggle.set_active(1)
    dash.view_toggle.selected.emit(1)
    while (took := time.perf_counter() - t) < SWITCH_TIMEOUT_S:
        view = _view(dash)
        if view is not None:
            probe.watch(view)
        elif took > 1.0:
            return None  # the panel has had its chance to build one
        if probe.calls[PAINT_3D]:
            return took * 1e3
        _spin(0.005)
    return None


def _version(package: str) -> str:
    try:
        return importlib.metadata.version(package)
    except importlib.metadata.PackageNotFoundError:
        return "missing"


def _gl_strings(dash) -> list[str]:
    """Who draws the 3D view, asked of its own context."""
    view = _view(dash)
    if view is None:
        why = getattr(getattr(dash, "view3d", None), "gl_error", "")
        return [f"3D view: no OpenGL. {why}".rstrip(" .")]
    try:
        view.makeCurrent()
        gl = QOpenGLContext.currentContext().functions()
        found = [gl.glGetString(name) or "?" for name in (0x1F00, 0x1F01, 0x1F02)]
        view.doneCurrent()
    except Exception as e:  # noqa: BLE001  (a report with a hole beats none)
        return [f"3D view: OpenGL, details unavailable ({type(e).__name__})"]
    vendor, renderer, version = found
    return [f"3D view: {vendor} | {renderer}", f"OpenGL {version}"]


def describe(dash) -> list[str]:
    """The machine and the window: everything that is not a timing."""
    screen, ratio = dash.screen(), dash.devicePixelRatioF()
    size = screen.size() * screen.devicePixelRatio()
    handle = dash.windowHandle()
    surface = handle.surfaceType().name.removesuffix("Surface") if handle else "none"
    return [
        f"{platform.platform()}, Python {platform.python_version()}",
        f"Qt {qVersion()}, PySide6 {_version('PySide6')}, "
        f"pyqtgraph {_version('pyqtgraph')}, PyOpenGL {_version('PyOpenGL')}",
        f"screen {size.width()}x{size.height()} at {ratio:.0%}, "
        f"{screen.refreshRate():.0f} Hz; window {dash.width()}x{dash.height()}, "
        f"{surface}",
        *_gl_strings(dash),
    ]


def verdict(runs: dict[str, dict], first: float | None) -> str:
    """One line: is it responsive, and if not, how bad and what to look at."""
    slow = {}
    for name, r in runs.items():
        _, p95, worst = r["wait"]
        if r["hung"]:
            slow[name] = "HUNG: Windows marked the window as not responding"
        elif p95 > 50 or worst > 250:
            slow[name] = f"SLOW: input waited up to {worst:.0f} ms"
        elif r["fps"] < 25:
            slow[name] = f"SLOW: only {r['fps']:.0f} frames per second"
    if slow:
        name = max(slow, key=lambda k: (runs[k]["hung"], runs[k]["wait"][2]))
        rows = runs[name]["rows"]
        cost = max(rows, key=lambda row: rows[row][0], default="unknown")
        return f"{slow[name]} in {name}; biggest cost is {cost}"
    if first is not None and first > 1000:
        return f"SLOW: the first switch into 3D took {first:.0f} ms"
    if "3D" not in runs or runs["3D"].get("no_gl"):
        return "NO 3D: the 3D view could not start; 2D is responsive"
    return "OK: responsive in " + " and ".join(runs)


def report(info: list[str], runs: dict[str, dict], first: float | None = None) -> str:
    """The text to paste back: ASCII, because a Windows console may not be
    UTF-8, and narrow enough that it does not wrap."""

    def line(label: str, cell) -> str:
        return f"{label:<16}" + "".join(f"{cell(r):>{COL}}" for r in runs.values())

    def pair(ms) -> str:
        return f"{ms[0]:.1f}{ms[1]:>9.1f}"

    lines = [*info]
    if first is not None:
        lines.append(f"first switch into 3D: {first:.0f} ms")
    lines += [
        f"{'':<16}" + "".join(f"{name:>{COL}}" for name in runs),
        line("frames / second", lambda r: f"{r['fps']:.1f}"),
        line("longest gap ms", lambda r: f"{r['gap']:.0f}"),
        line("flushes / frame", lambda r: f"{r['flushes']:.2f}"),
        line("ms per frame", lambda r: "mean      max"),
    ]
    for row in ROWS:
        if any(row in r["rows"] for r in runs.values()):
            lines.append(
                line(f"  {row}", lambda r, k=row: pair(r["rows"].get(k, (0.0, 0.0))))
            )
    lines += [
        line("  total", lambda r: pair(r["total"])),
        line("input wait ms", lambda r: " / ".join(f"{v:.0f}" for v in r["wait"])),
        f"  (p50 / p95 / max, by {next(iter(runs.values()))['how']})",
        verdict(runs, first),
    ]
    text = "\n".join(s[:79].rstrip() for s in lines)
    return text.encode("ascii", "replace").decode()


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="dpc-dash --perf", description=__doc__)
    ap.formatter_class = argparse.RawDescriptionHelpFormatter
    ap.add_argument("--perf", action="store_true", help=argparse.SUPPRESS)
    ap.add_argument("--seconds", type=float, default=4.0, help="per view (default 4)")
    seconds = ap.parse_args(argv).seconds

    app = QApplication.instance() or QApplication(sys.argv[:1])
    with Probe() as probe:
        dash = ui.Dashboard()
        try:
            dash.show()
            combo = dash.experiments.experiment
            combo.setCurrentIndex(max(0, combo.findData("tuning_demo")))
            dash.set_fidelity("hardware")
            dash.run()
            for _ in range(int(ui.WINDOW_S)):
                dash.tick(dt=1.0)  # a full plot window, as after a few seconds
            _spin(0.5)
            runs = {"2D": measure(dash, probe, seconds)}
            first = switch_to_3d(dash, probe)
            if first is not None:
                runs["3D"] = measure(dash, probe, seconds * 1.25)
                runs["3D"]["no_gl"] = _view(dash) is None
            info = describe(dash)
            if not dash.isVisible():
                info.append("(the window was closed early: these numbers are partial)")
        finally:
            dash._timer.stop()
            dash.close()
            app.processEvents()
    text = report(info, runs, first)
    print(text)
    return int("\nNO 3D" in text)  # so CI notices a 3D view that quietly gave up


if __name__ == "__main__":
    raise SystemExit(main())
