"""Where does the time go, 2D vs 3D? usage: probe1.py VARIANT [secs] [experiment] [fidelity]"""
import sys, time, threading, collections, statistics as st, os
var=set(sys.argv[1].split('+')); S=float(sys.argv[2]) if len(sys.argv)>2 else 5
exp=sys.argv[3] if len(sys.argv)>3 else 'tuning_demo'; fid=sys.argv[4] if len(sys.argv)>4 else 'hardware'
if 'swgl' in var: os.environ['QT_OPENGL']='software'
from PySide6.QtCore import QObject, QEvent, QCoreApplication, QTimer, Qt
from PySide6.QtGui import QSurface, QSurfaceFormat, QOpenGLContext
from PySide6.QtWidgets import QApplication
if 'swap0' in var:
    f=QSurfaceFormat.defaultFormat(); f.setSwapInterval(0); QSurfaceFormat.setDefaultFormat(f)
from dpc.ui import theme as Th
if 'thin' in var: Th.TRACE_W=1.0; Th.LIMIT_W=1.0
import dpc.ui.app as A
from dpc.ui.source import SimSource
from dpc.ui.panels import animation,plots,inspector,view3d
import pyqtgraph as pg, pyqtgraph.opengl as gl
if 'noaa' in var: pg.setConfigOption('antialias',False)
if 'nogl' in var: view3d._gl_available=lambda:False
if 'noplots' in var: plots.PlotPanel.redraw=lambda s,w:None
T=collections.defaultdict(list)
def wrap(o,n,l):
    f=getattr(o,n)
    def g(*a,**k):
        t=time.perf_counter()
        try: return f(*a,**k)
        finally: T[l].append((time.perf_counter()-t)*1e3)
    setattr(o,n,g)
wrap(SimSource,'poll','  physics poll'); wrap(plots.PlotPanel,'redraw','  plots.redraw'); wrap(A.Dashboard,'_update_score','  score')
wrap(animation.AnimationPanel,'paintEvent','  paint 2D'); wrap(plots._Plot,'paintEvent','  paint plot'); hasattr(view3d.View3DPanel,'view') or wrap(gl.GLViewWidget,'paintGL','  paintGL')
wrap(A.Dashboard,'tick','TICK')
oe=A.Dashboard.event
def ev(s,e):
    if e.type()!=QEvent.Type.UpdateRequest: return oe(s,e)
    t=time.perf_counter(); r=oe(s,e); 
    if 'vsync' in var and s.windowHandle().surfaceType()==QSurface.SurfaceType.OpenGLSurface:
        p=1/60; now=time.perf_counter(); time.sleep(p-now%p)
    T['FLUSH (paint+compose)'].append((time.perf_counter()-t)*1e3); return r
A.Dashboard.event=ev
class Ping(QEvent):
    def __init__(s): super().__init__(QEvent.Type.User); s.t=time.perf_counter()
class Rx(QObject):
    lag=[]
    def customEvent(s,e): Rx.lag.append((time.perf_counter()-e.t)*1e3)
class Mouse(QObject):
    n=0; last=None; gaps=[]
    def eventFilter(s,o,e):
        if e.type()==QEvent.Type.MouseMove and o.isWindowType():
            Mouse.n+=1; t=time.perf_counter()
            if Mouse.last: Mouse.gaps.append((t-Mouse.last)*1e3)
            Mouse.last=t
        return False
app=QApplication(sys.argv); w=A.Dashboard(); w.show(); rx=Rx(); m=Mouse(); app.installEventFilter(m)
stop=False; hung=[]; smt=[]
def pinger():
    while not stop: QCoreApplication.postEvent(rx,Ping()); time.sleep(.01)
def win():
    import ctypes; from ctypes import wintypes as W
    u=ctypes.WinDLL('user32',use_last_error=True); h=int(hwnd)
    u.IsHungAppWindow.argtypes=[W.HWND]; u.SendMessageTimeoutW.argtypes=[W.HWND,W.UINT,W.WPARAM,W.LPARAM,W.UINT,W.UINT,ctypes.POINTER(ctypes.c_size_t)]
    r=W.RECT(); i=0
    while not stop:
        t=time.perf_counter(); res=ctypes.c_size_t(); ok=u.SendMessageTimeoutW(h,0,0,0,2,3000,ctypes.byref(res)); smt.append((time.perf_counter()-t)*1e3)
        u.GetWindowRect(h,ctypes.byref(r)); i+=1; u.SetCursorPos(r.left+200+(i%50)*4,r.top+300)
        time.sleep(.015)
def hang():
    import ctypes; u=ctypes.WinDLL('user32'); u.IsHungAppWindow.argtypes=[ctypes.c_void_p]
    while not stop: hung.append(bool(u.IsHungAppWindow(int(hwnd)))); time.sleep(.1)
hwnd=w.winId()
if 'noping' not in var: threading.Thread(target=pinger,daemon=True).start()
if sys.platform=='win32': threading.Thread(target=hang,daemon=True).start(); threading.Thread(target=win,daemon=True).start()
def rep(name,secs):
    lag=Rx.lag or [0]; n=max(1,len(T['TICK']))
    print(f'== {name}: {len(T["TICK"])/secs:.1f} fps; loop lag ms p50 {st.median(lag):.1f} p95 {sorted(lag)[int(.95*len(lag))]:.1f} max {max(lag):.1f}; flushes/tick {len(T["FLUSH (paint+compose)"])/n:.2f} play {w.play_head:.1f}')
    if smt: print(f'   win: hung samples {sum(hung)}/{len(hung)}; SendMessage ms p50 {st.median(smt):.1f} max {max(smt):.1f}; mouse moves {Mouse.n} max gap {max(Mouse.gaps or [0]):.0f} ms')
    for k,v in sorted(T.items(),key=lambda kv:kv[0]): 
        if v: print(f'   {k:26s} n={len(v):4d} mean {st.mean(v):7.2f} max {max(v):7.2f}  per-tick {sum(v)/n:7.2f}')
    sys.stdout.flush()
def reset(): 
    for v in T.values(): v.clear()
    Rx.lag=[]; hung.clear(); smt.clear(); Mouse.n=0; Mouse.gaps=[]; Mouse.last=None
import dpc.experiments as X
ctx=QOpenGLContext(); ctx.create()
sys.stdout.reconfigure(encoding="utf-8")
print('VARIANT',os.environ.get('TREE',''),,sorted(var),'gl_ok',w.view3d.gl_ok,'dpr',w.devicePixelRatioF(),'surface',w.windowHandle().surfaceType())
w.experiments.experiment.setCurrentIndex(list(X.EXPERIMENTS).index(exp)); w.set_fidelity(fid)
w.speed=1.0
def run2(): reset(); w.run()
def to3():
    rep('2D',S); reset(); id0=int(w.winId())
    t=time.perf_counter(); w.view_toggle.selected.emit(1); T['toggle call'].append((time.perf_counter()-t)*1e3)
    QTimer.singleShot(int(S*1000),end); QTimer.singleShot(0,lambda:print('winId same',id0==int(w.winId())))
def end():
    rep('3D',S)
    if w.view3d.gl_ok and 'shot' in var: 
        w.grab().save('shot.png'); w.view3d._view.grabFramebuffer().save('shot3d.png')
        v=w.view3d._view; v.makeCurrent(); from OpenGL import GL; print([GL.glGetString(x) for x in (GL.GL_VENDOR,GL.GL_RENDERER,GL.GL_VERSION)])
    global stop; stop=True; time.sleep(.05); app.quit()
QTimer.singleShot(500,run2); QTimer.singleShot(500+int(S*1000),to3)
app.exec()
