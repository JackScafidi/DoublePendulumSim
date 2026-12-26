import sys, traceback, dpc.ui.panels.view3d as V
o=V._reason
def rr(e): traceback.print_exception(e); return o(e)
V._reason=rr
f=V.View3DPanel._fall_back
def fb(s,why): print('FALLBACK',why); traceback.print_stack(limit=4); return f(s,why)
V.View3DPanel._fall_back=fb
nw=V._new_window
def new(parent):
    v=nw(parent); c=type(v); fail=c.fail; pe=c.paintEvent
    def ff(self,why):
        ctx=self.context(); print('FAIL',why,'exposed',self.isExposed(),'valid',self.isValid(),'ctx',ctx,ctx and ctx.isValid(),'size',self.size(),file=sys.stderr); return fail(self,why)
    c.fail=ff; return v
V._new_window=new
from dpc.ui import perf
perf.main(['--seconds','1'])
