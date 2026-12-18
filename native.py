"""Use AppKit's standard buttons and transparent full-size content view."""
import sys,ctypes as c
def controls(widget,visible):
 if sys.platform!='darwin' or widget.windowHandle() is None:return
 from PySide6.QtGui import QGuiApplication
 if QGuiApplication.platformName()!='cocoa':return
 lib=c.CDLL('/usr/lib/libobjc.A.dylib')
 ptr=c.c_void_p
 lib.sel_registerName.argtypes=[c.c_char_p];lib.sel_registerName.restype=ptr
 def msg(o,name,*args,result=ptr):
  fun=c.CFUNCTYPE(result,ptr,ptr,*[type(a) for a in args])(('objc_msgSend',lib))
  return fun(o,lib.sel_registerName(name.encode()),*args)
 win=msg(int(widget.winId()),'window')
 if not win:return
 if not widget.property('fitted'):
  msg(win,'setStyleMask:',c.c_ulong(msg(win,'styleMask',result=c.c_ulong)|32768),result=None)
  msg(win,'setTitlebarAppearsTransparent:',c.c_bool(True),result=None)
  msg(win,'setTitleVisibility:',c.c_long(1),result=None)
  widget.setProperty('fitted',True)
 for i in range(3):
  btn=msg(win,'standardWindowButton:',c.c_long(i))
  if btn:msg(btn,'setHidden:',c.c_bool(not visible),result=None)
