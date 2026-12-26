import sys, traceback, dpc.ui.panels.view3d as V
from PySide6.QtWidgets import *; from PySide6.QtCore import QTimer
o=V._reason
def rr(e): traceback.print_exception(e); return o(e)
V._reason=rr
app=QApplication(sys.argv)
import pyqtgraph.opengl
st=QStackedWidget(); st.addWidget(QWidget()); p=V.View3DPanel(); st.addWidget(p); st.show(); print('gl_ok ctor',p.gl_ok,p.gl_error)
def go():
    st.setCurrentIndex(1); v=p.view
    if v is None: print('none',p.gl_error); return
    pe=type(v).paintEvent; 
    print('visible',v.isVisible(),'exposed',v.isExposed(),'valid',v.isValid(),'fmt',v.format(),'req',v.requestedFormat(),'surf',v.surfaceType(),'parent',v.parent(),'handle',v.handle())
QTimer.singleShot(200,go)
def rep(): print('t',p.gl_ok,p.gl_error,p.view and (p.view.isExposed(),p.view.isValid(),p.view.width(),p.view.height()))
for t in (210,300,600,1500): QTimer.singleShot(t,rep)
QTimer.singleShot(1800,app.quit); app.exec()
