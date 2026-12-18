import pymupdf as f
from PySide6.QtTest import QTest
from PySide6.QtGui import QWheelEvent
from PySide6.QtCore import Qt,QPoint,QPointF
def check(w,app):
 d=f.open()
 for i in range(120):
  p=d.new_page(width=600,height=740)
  p.insert_text((45,60),str(i+1))
  if i==2:p.set_rotation(90)
 w.load(d,'test');QTest.qWait(150)
 bar=w.scroll.verticalScrollBar();view=w.scroll.viewport();paper=w.paper
 assert bar.value()==0 and w.i==0
 def wheel(delta):
  ev=QWheelEvent(QPointF(160,160),QPointF(view.mapToGlobal(QPoint(160,160))),QPoint(),QPoint(0,delta),Qt.NoButton,Qt.NoModifier,Qt.NoScrollPhase,False)
  app.sendEvent(view,ev);app.processEvents()
 for i in range(100):
  wheel(-120)
  if bar.value()>paper.tops[1]-350:break
 print('wheel',bar.value(),paper.tops[1],w.i,list(paper.cache),flush=True)
 assert 0<bar.value()<paper.tops[1] and w.i==1 and 0 in paper.cache and 1 in paper.cache
 pos=bar.value();w.action('矩形')
 QTest.mousePress(paper,Qt.LeftButton,pos=QPoint(100,paper.tops[1]+40));QTest.mouseRelease(paper,Qt.LeftButton,pos=QPoint(200,paper.tops[1]+120))
 assert len(list(d[1].annots()))==1 and not list(d[0].annots()) and bar.value()==pos
 pg=d[1];assert abs(next(pg.annots()).rect.y0-40/w.z)<3
 w.action('阅读');wheel(120);assert bar.value()<pos
 w.goto(2);assert bar.value()==paper.tops[2]
 w.zoom(.83);assert abs(bar.value()-paper.tops[2])<2
 for i in [10,23,50,119]:w.goto(i);app.processEvents()
 assert w.i==119 and len(paper.cache)<=4
 w.goto(0);assert bar.value()==0
 print('PASS continuous scroll, page seam editing, zoom, jump, cache',flush=True)
