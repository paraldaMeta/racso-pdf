from PySide6.QtCore import QPoint,Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QPushButton
from rail import EDIT
def check(w,app):
 w.watch.stop();app.processEvents();w.focus()
 w.page.insert_text((55,96),'Racso PDF',fontsize=30);w.render()
 bar=w.rail;pos=w.paper.geometry()
 bar.track(QPoint(400,330));assert bar.isHidden()
 bar.track(QPoint(w.width()-2,300));app.processEvents()
 print('icons',[(k,b.text()) for k,b in bar.buttons.items()],bar.geometry(),flush=True)
 assert bar.isVisible() and w.bar.isHidden()
 w.grab().scaledToWidth(900).save('review/rail/preview.png')
 from unittest.mock import patch
 assert all(not b.icon().isNull() for b in bar.buttons.values())
 for name in EDIT.split():
  if name=="水印":
   bar.reveal()
   with patch.dict(w.action.__globals__,ask=lambda *a:"测试水印"):
    QTest.mouseClick(bar.buttons[name],Qt.LeftButton)
   assert "测试水印" in w.page.get_text() and bar.isHidden()
   continue
  bar.reveal();QTest.mouseClick(bar.buttons[name],Qt.LeftButton);assert w.mode==name and bar.isHidden()
 bar.reveal();bar.buttons['批注'].click();app.processEvents();assert bar.fly.isVisible()
 w.grab().scaledToWidth(900).save('review/rail/group.png')
 bar.fly.findChildren(QPushButton)[0].click();assert w.mode=='高亮'
 w.resize(920,545);QTest.qWait(100)
 bar.reveal();bar.buttons['页面管理'].click();app.processEvents()
 print(bar.geometry(),bar.fly.geometry(),flush=True)
 assert bar.fly.geometry().bottom()<w.height() and bar.geometry().bottom()<w.height()
 bar.track(QPoint(120,230));QTest.qWait(600);assert bar.isHidden() and bar.fly.isHidden()
 print('PASS rail',flush=True)
