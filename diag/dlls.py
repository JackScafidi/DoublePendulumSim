import sys, ctypes; from ctypes import wintypes as W
if 'nocheck' in sys.argv: import OpenGL; OpenGL.ERROR_CHECKING=False
import dpc.ui.panels.view3d as V
from PySide6.QtWidgets import *; from PySide6.QtCore import QTimer
app=QApplication([]); st=QStackedWidget(); st.addWidget(QWidget()); p=V.View3DPanel(); st.addWidget(p); st.show(); st.setCurrentIndex(1)
def end():
    k=ctypes.WinDLL('kernel32'); k.GetModuleHandleW.restype=W.HMODULE; k.GetModuleFileNameW.argtypes=[W.HMODULE,W.LPWSTR,W.DWORD]
    print(sys.argv[1:],'3D ok:',p.gl_ok,p.gl_error)
    for n in ('opengl32.dll','opengl32sw.dll'):
        h=k.GetModuleHandleW(n); b=ctypes.create_unicode_buffer(300)
        if h: k.GetModuleFileNameW(h,b,300)
        print('  ',n,'->',b.value or 'not loaded')
    app.quit()
QTimer.singleShot(800,end); app.exec()
