from rail import Rail, SUB
import sys
if __name__=='__main__' and sys.argv[1:]==['--pdf-worker']:
 from worker import execute
 execute()
 sys.exit(0)
from advanced import background, forms
from native import controls
from engine import *
from PySide6.QtCore import *
from PySide6.QtGui import *
from PySide6.QtWidgets import *
from functools import partial
groups={'编辑文档':'批注 编辑 签名 填表 评论 页面尺寸','整理与优化':'文字识别 页面管理 压缩 合并 比较 页码','工具箱':'AI问答 空白文档 测量 密码 翻译 涂黑 修订 绘图','转为 PDF':'图片转PDF Word转PDF 表格转PDF 其他转PDF','导出副本':'转Word 转图片 转Excel 转PPT'}
extra='阅读 搜索 高亮 下划线 删除线 矩形 椭圆 箭头 手绘 插入文字 替换文字 插入图片 链接 旋转 裁剪 删除标记 水印 印章 提取 插页 删除页 移页 复制页 书签 复制文本 编辑图片'
class Cancel(Exception):pass
def need(v):
 if not v:raise Cancel()
 return v
def ask(label,default='',secret=False):
 s,ok=QInputDialog.getText(w,'Racso PDF',label,QLineEdit.Password if secret else QLineEdit.Normal,str(default))
 if not ok:raise Cancel()
 return s
def choice(options):
 menu=QMenu(w)
 menu.setStyleSheet('QMenu{background:#161c26;border:1px solid #404958;padding:5px;color:white}QMenu::item{padding:7px 22px}QMenu::item:selected{background:#304762;border-radius:6px}')
 for item in options.split():menu.addAction(item)
 selected=menu.exec(QCursor.pos());menu.deleteLater()
 return need(selected.text() if selected else '')
def report(title,s):
 a=QDialog(w);a.setWindowTitle(title);v=QVBoxLayout(a);t=QPlainTextEdit();t.setPlainText(s);t.setReadOnly(True);v.addWidget(t);a.resize(670,540);a.exec()
def run(fn,*args):
 try:return fn(*args)
 except Cancel:pass
 except Exception as e:QMessageBox.warning(w,'未完成',str(e) or type(e).__name__)
def button(s,fn):
 b=QPushButton(s);b.clicked.connect(lambda checked=False:run(fn));b.setFocusPolicy(Qt.NoFocus);return b
def pick(fmt='PDF (*.pdf)'):return need(QFileDialog.getOpenFileName(w,'选择文件','',fmt)[0])
def dest(ext='.pdf'):
 path=need(QFileDialog.getSaveFileName(w,'保存为新文件',w.name+' 副本'+ext,'*'+ext)[0])
 if not path.lower().endswith(ext):path+=ext
 if Path(path).exists():raise ValueError('请使用新文件名，保留已有文件。')
 return path
def read(path):
 d=f.open(path)
 if d.needs_pass and not d.authenticate(ask('打开密码','',True)):raise ValueError('无法打开加密文件')
 return d
class Handle(QLabel):
 def mousePressEvent(self,e):self.window().windowHandle().startSystemMove()
 def mouseDoubleClickEvent(self,e):w.full()
from bisect import bisect_right
from collections import OrderedDict

class Paper(QWidget):
 def __init__(self,owner):
  super().__init__()
  self.owner=owner;self.boxes=[];self.tops=[];self.pts=[]
  self.cache=OrderedDict();self.hit=None;self.adjusting=False
  self.active=0;self.current_doc=None
  self.setAttribute(Qt.WA_OpaquePaintEvent)
 def activate(self,i):
  win=self.owner
  self.active=win.i=i;win.z=self.scales[i]
  win.count.setText(f'{i+1} / {len(self.boxes)}')
 def onScroll(self,value):
  if self.adjusting or not self.boxes:return
  bar=self.owner.scroll.verticalScrollBar()
  y=value+self.owner.scroll.viewport().height()//2
  i=max(0,bisect_right(self.tops,y)-1)
  if value==0:i=0
  elif value==bar.maximum():i=len(self.boxes)-1
  self.activate(i)
 def layoutPages(self):
  win=self.owner;bar=win.scroll.verticalScrollBar()
  self.adjusting=True
  try:
   same=self.current_doc is win.d and self.active==win.i and self.boxes
   relative=(bar.value()-self.tops[self.active])/self.boxes[self.active].height() if same else 0
   self.current_doc=win.d
   self.cache.clear();self.hit=None;self.pts=[]
   self.boxes=[];self.tops=[];self.scales=[]
   width=win.scroll.viewport().width();y=0
   for page in win.d:
    rect=page.rect
    z=min(width/rect.width if win.fit else win.z,5,6000/max(rect.width,rect.height))
    box=QRect(0,y,max(1,round(rect.width*z)),max(1,round(rect.height*z)))
    self.boxes.append(box);self.tops.append(y);self.scales.append(z)
    y+=box.height()+12
   width=max(b.width() for b in self.boxes)
   for box in self.boxes:box.moveLeft((width-box.width())//2)
   self.resize(width,y-12)
   self.activate(win.i)
   bar.setValue(self.tops[win.i]+round(relative*self.boxes[win.i].height()))
   self.update()
  finally:self.adjusting=False
 def jump(self,i):
  self.hit=None;self.owner.scroll.verticalScrollBar().setValue(self.tops[i]);self.activate(i);self.update()
 def highlight(self,i,r):
  z=self.scales[i];box=self.boxes[i]
  self.hit=QRectF(box.x()+r.x0*z,box.y()+r.y0*z,r.width*z,r.height*z)
  self.owner.scroll.ensureVisible(int(self.hit.x()),int(self.hit.y()),50,80)
  self.activate(i);self.update()
 def mousePressEvent(self,e):
  win=self.owner;win.rail.hide();win.retract()
  self.start=win.scroll.verticalScrollBar().value();self.origin=e.globalPosition()
  self.drag=win.mode=='阅读'
  i=bisect_right(self.tops,e.position().y())-1
  if i<0 or not self.boxes[i].contains(e.position().toPoint()):return
  self.source=i;self.pts=[e.position()]
  if not self.drag:self.activate(i)
 def mouseMoveEvent(self,e):
  if getattr(self,'drag',False):
   self.owner.scroll.verticalScrollBar().setValue(self.start+int(self.origin.y()-e.globalPosition().y()))
  elif self.pts:self.pts.append(e.position());self.update()
 def paintEvent(self,e):
  p=QPainter(self);p.fillRect(e.rect(),QColor('#0a0c10'))
  try:
   for i in range(max(0,bisect_right(self.tops,e.rect().top())-1),len(self.boxes)):
    box=self.boxes[i]
    if box.top()>e.rect().bottom():break
    if not box.intersects(e.rect()):continue
    if i not in self.cache:
     z=self.scales[i]
     pix=self.owner.d[i].get_pixmap(matrix=f.Matrix(z,z),alpha=False)
     self.cache[i]=QPixmap.fromImage(QImage(pix.samples,pix.width,pix.height,pix.stride,QImage.Format_RGB888))
     while len(self.cache)>4:self.cache.popitem(last=False)
    self.cache.move_to_end(i);p.drawPixmap(box,self.cache[i])
   if self.hit:p.fillRect(self.hit,QColor(255,200,10,135))
   if len(self.pts)>1:
    p.setClipRect(self.boxes[self.source]);p.setPen(QPen(QColor('#287de7'),2))
    if self.owner.mode in ('手绘','签名'):p.drawPolyline(QPolygonF(self.pts))
    elif self.owner.mode in ('测量','箭头'):p.drawLine(self.pts[0],self.pts[-1])
    else:p.fillRect(QRectF(self.pts[0],self.pts[-1]).normalized(),QColor(48,133,255,70))
  finally:p.end()
 def mouseReleaseEvent(self,e):
  pts=self.pts;self.pts=[];self.update()
  if not pts or self.drag:return
  win=self.owner;box=self.boxes[self.source]
  if not box.contains(e.position().toPoint()):win.notify('请在同一页内完成编辑');return
  self.activate(self.source);matrix=win.page.derotation_matrix
  points=[f.Point((v.x()-box.x())/win.z,(v.y()-box.y())/win.z)*matrix for v in pts+[e.position()] if box.contains(v.toPoint())]
  run(win.apply,points)
class Window(QWidget):
 def __init__(self):
  super().__init__();self.setAttribute(Qt.WA_ContentsMarginsRespectsSafeArea,False);self.setMinimumSize(920,545);self.setWindowFlags(Qt.Window|Qt.ExpandedClientAreaHint|Qt.NoTitleBarBackgroundHint);self.resize(1160,820);self.setAcceptDrops(True)
  self.name='未命名';self.d=None;self.mode='阅读';self.dirty=False;self.password='';self.hist=[];self.redo=[];self.z=1;self.fit=True
  v=QVBoxLayout(self);v.setContentsMargins(0,0,0,0);v.setSpacing(0)
  self.bar=QFrame(self);self.bar.setObjectName('hud');h=QHBoxLayout(self.bar);h.setContentsMargins(12,5,12,5);h.setSpacing(3)
  self.title=Handle('  Racso   /   PDF');self.title.setMinimumWidth(130)
  h.addWidget(self.title,1)
  self.count=button('1 / 1',lambda:self.goto(int(ask('页码',self.i+1))-1))
  for s,fn in [('打开',self.open),('↑',lambda:self.goto(self.i-1)),('',None),('↓',lambda:self.goto(self.i+1)),('−',lambda:self.zoom(.83)),('适宽',lambda:self.zoom(0)),('＋',lambda:self.zoom(1.2)),('↶',lambda:self.undo(False)),('↷',lambda:self.undo(True)),('另存',self.save),('工具',self.toggleTools),('全屏',self.full)]:
   h.addWidget(button(s,fn) if s else self.count)
  row=QHBoxLayout();row.setSpacing(0);v.addLayout(row,1)
  self.tools=QScrollArea(self);self.tools.setFixedWidth(222);self.tools.setWidgetResizable(True);panel=QWidget();self.tools.setWidget(panel);self.tools.setObjectName("drawer")
  self.sections={};grid=QGridLayout(panel);grid.setSpacing(5);n=0
  for title,names in {'常用':'阅读 搜索',**groups,'更多':'书签 复制文本 水印 印章 删除标记 批注汇总 批注回复 交换回复 表单计算 缩略图 段落排版 原位翻译 安全副本'}.items():
   label=QLabel(title);label.setStyleSheet('color:#93acbb;padding:10px 3px 3px;font-weight:bold');grid.addWidget(label,n,0,1,2);n+=1
   self.sections[title]=[label]
   for j,s in enumerate(names.split()):
    tool=button(s,partial(self.action,s));self.sections[title].append(tool);grid.addWidget(tool,n+j//2,j%2)
   for item in self.sections[title]:item.setVisible(QSettings('Racso','PDF').value(title,True,type=bool))
   n+=j//2+1
  grid.addWidget(button('定制工具组',self.customize),n,0,1,2);grid.setRowStretch(n+1,1)
  self.scroll=QScrollArea();self.scroll.setAlignment(Qt.AlignCenter);row.addWidget(self.scroll,1);self.paper=Paper(self);self.scroll.setWidget(self.paper);self.scroll.verticalScrollBar().valueChanged.connect(self.paper.onScroll)
  self.scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff);self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
  self.tip=QLabel(self);self.tip.setObjectName('tip');self.tip.hide()
  self.notice=QTimer(self);self.notice.setSingleShot(True);self.notice.timeout.connect(self.tip.hide)
  self.rail=Rail(self,lambda n:run(self.action,n));self.rail.hide()
  self.tools.hide();self.bar.hide();self.delay=QTimer(self);self.delay.setSingleShot(True);self.delay.timeout.connect(self.retract)
  self.watch=QTimer(self);self.watch.timeout.connect(self.hover);self.watch.start(60);self.last=None
  self.bar.raise_();self.tools.raise_()
  for key,fn in [('Ctrl+O',self.open),('Ctrl+S',self.save),('Ctrl+Z',lambda:self.undo(False)),('Ctrl+Shift+Z',lambda:self.undo(True)),('Ctrl+F',lambda:self.action('搜索')),('Right',lambda:self.goto(self.i+1)),('Left',lambda:self.goto(self.i-1)),('Escape',self.escape),('Tab',self.focus),('Ctrl+E',self.toggleTools),('Ctrl+M',self.showMinimized),('F11',self.full),('Ctrl+W',self.close),('Ctrl+Q',self.close)]:
   QShortcut(QKeySequence(key),self,activated=lambda fn=fn:run(fn))
  self.load(blank(),'未命名')
 @property
 def page(self):return self.d[self.i]
 def customize(self):
  dlg=QDialog(self);dlg.setWindowTitle('显示工具组');v=QVBoxLayout(dlg)
  for title,items in self.sections.items():
   cb=QCheckBox(title);cb.setChecked(not items[0].isHidden());v.addWidget(cb)
   def toggle(on,title=title,items=items):
    QSettings('Racso','PDF').setValue(title,on)
    for x in items:x.setVisible(on)
   cb.toggled.connect(toggle)
  v.addWidget(button('完成',dlg.accept));dlg.exec()
 def resizeEvent(self,e):
  self.bar.setGeometry(85,7,self.width()-100,44)
  self.rail.place()
  self.tip.move(18,self.height()-52)
  if self.fit:QTimer.singleShot(40,self.render)
 def dragEnterEvent(self,e):
  if e.mimeData().hasUrls():e.acceptProposedAction()
 def dropEvent(self,e):run(self.open,e.mimeData().urls()[0].toLocalFile())
 def full(self):self.showNormal() if self.isFullScreen() else self.showFullScreen()
 def showEvent(self,event):
  super().showEvent(event);QTimer.singleShot(0,lambda:controls(self,False))
 def hover(self):
  if not self.isVisible() or QApplication.activeModalWidget() or QApplication.activePopupWidget():return
  pos=self.mapFromGlobal(QCursor.pos())
  if pos==self.last:return
  self.last=pos
  if not QApplication.mouseButtons():self.rail.track(pos)
  if 0<=pos.y()<=10 and 0<=pos.x()<self.width() and not QApplication.mouseButtons():
   self.delay.stop()
   if self.bar.isHidden():self.bar.show();controls(self,True)
  elif self.bar.isVisible():
   if self.rect().contains(pos) and (pos.y()<58 or self.tools.isVisible() and self.tools.geometry().contains(pos)):self.delay.stop()
   elif not self.delay.isActive():self.delay.start(380)
 def retract(self):
  self.bar.hide();controls(self,False)
 def toggleTools(self):
  if self.rail.isVisible():self.rail.hide()
  else:self.rail.reveal()
 def focus(self):
  self.rail.hide();self.retract();self.tip.hide();self.mode='阅读';self.render()
 def notify(self,text):
  self.tip.setText(text);self.tip.adjustSize();self.tip.show();self.notice.start(1900)
 def escape(self):
  if self.rail.isVisible() or self.bar.isVisible() or self.mode!='阅读':self.focus()
  elif self.isFullScreen():self.full()
  else:self.action('阅读')
 def confirm(self):
  if self.dirty and QMessageBox.question(self,'尚未另存','放弃未保存的修改？',QMessageBox.Yes|QMessageBox.No,QMessageBox.No)!=QMessageBox.Yes:raise Cancel()
 def closeEvent(self,e):
  if getattr(self,'working',False):e.ignore();return
  try:self.confirm()
  except Cancel:e.ignore()
 def open(self,path=None):
  if getattr(self,'working',False):raise ValueError('后台任务尚未完成')
  self.confirm();path=path or pick();d=read(path)
  if not d.is_pdf:raise ValueError('请使用左侧转换工具')
  self.load(d,Path(path).stem)
 def load(self,d,name):
  pw=need(ask('加密文件，请为副本设置密码','',True)) if d.metadata.get('encryption') else ''
  self.name=name;self.d=d;self.i=0;self.hist=[];self.redo=[];self.password='';self.dirty=False;self.mode='阅读';self.fit=True;self.rail.hide();self.retract()
  self.password=pw
  self.render()
 def goto(self,i):
  self.paper.jump(min(max(i,0),len(self.d)-1))
 def zoom(self,k):self.fit=not k;self.z*=k;self.render()
 def render(self):
  self.paper.layoutPages()
  self.title.setText(('已修改   ' if self.dirty else '')+self.name[:18]+'   ·   '+self.mode)
  self.title.setToolTip(f'   {self.mode}    ·    {int(self.z*100)}%     ｜   '+('拖入 PDF 或按 ⌘O 打开     上下滚动连续阅读    Tab 专注    Esc 返回' if self.mode=='阅读' else '点按或拖框操作     Esc 返回阅读     ⌘Z 撤销'))
  self.paper.setCursor(Qt.OpenHandCursor if self.mode=='阅读' else Qt.CrossCursor)
 def state(self):return self.d.tobytes(),self.i,self.password,self.dirty
 def restore(self,s):
  data,self.i,self.password,self.dirty=s;self.d=f.open(stream=data,filetype='pdf');self.render()
 def undo(self,redo):
  a,b=(self.redo,self.hist) if redo else (self.hist,self.redo)
  if a:b.append(self.state());self.restore(a.pop());self.dirty=True;self.render()
 def mutate(self,fn):
  s=self.state()
  try:fn();self.dirty=True;self.i=min(self.i,len(self.d)-1);self.render()
  except Exception:self.restore(s);raise
  self.hist.append(s);self.redo.clear()
  while len(self.hist)>1 and (len(self.hist)>20 or sum(len(h[0]) for h in self.hist)>180000000):self.hist.pop(0)
 def save(self):
  path=dest();save(self.d,path,self.password);self.dirty=False;self.render();self.notify('   已另存   '+path)
 def action(self,s):
  self.rail.hide();self.retract()

  if s=='缩略图':
   from modules.pages import SortPages
   dialog=SortPages(self.d,self)
   if dialog.exec():
    seq=dialog.order()
    if seq and seq!=list(range(len(self.d))):
     def reorder():
      arrange(self.d,seq);self.i=seq.index(self.i) if self.i in seq else 0
     self.mutate(reorder)
   dialog.deleteLater();return
  if s=='表单计算':forms(self);return
  if s=='交换回复':
   from modules.discussion import import_thread,export_thread
   if choice('导出讨论记录 合并同底稿回复')=='导出讨论记录':
    export_thread(self.d,dest('.json'));self.notify('已导出包含姓名与评论的讨论记录')
   else:
    path=pick('讨论记录 (*.json)')
    def merge():self.notify('合并回复 '+str(import_thread(self.d,path))+' 条')
    self.mutate(merge)
   return
  if s=='批注回复':
   from modules.fields import reply
   pg=self.page;items=list(pg.annots())
   if not items:raise ValueError('本页还没有批注')
   names=[f"{a.xref}  {a.info['title']}  {a.info['content'][:60] or a.type[1]}" for a in items]
   val,ok=QInputDialog.getItem(self,'批注回复','选择本页的讨论',names,0,False)
   if ok:
    key=items[names.index(val)].xref;author=need(ask('署名'));text=need(ask('回复'))
    self.mutate(lambda:reply(pg,key,author,text))
   return
  if s=='原位翻译':
   lang=need(ask('翻译全文，按原文字区域排版。目标语言','简体中文'))
   background(self,'translate',lang=lang);return
  if s=='安全副本':
   terms=[t.strip() for t in ask('栅格化全部页面并清除附件、原始元数据及表单。可见批注和表单外观仍会印在页面上。可填写待遮盖的可搜索文字，每项以 | 隔开。扫描图请先手动涂黑。').split('|') if t.strip()]
   if QMessageBox.question(self,'检查副本','将整份文档转为图片。自动匹配可能漏掉图片与断行文字，请逐页检查后另存。',QMessageBox.Yes|QMessageBox.No,QMessageBox.No)==QMessageBox.Yes:background(self,'clean',terms=terms)
   return
  if s=='文字识别':
   background(self,'ocr',all=choice('当前页 全文')=='全文',page=self.i);return
  if s=='压缩':
   background(self,'compress',dpi=int(choice('150 100 72')));return
  if s=='空白文档':self.confirm();self.load(blank(),'未命名');return
  if s.endswith('转PDF'):
   from modules.convert import import_files
   paths=need(QFileDialog.getOpenFileNames(self,'选择要转换的文件')[0]);path=dest();background(self,'import',target=path,paths=[str(Path(x).resolve()) for x in paths]);self.open(path);return
  if s.startswith('转'):
   from modules.convert import export_pdf
   path=dest({'转Word':'.docx','转Excel':'.xlsx','转图片':'.png','转PPT':'.pptx'}[s])
   background(self,'export',target=path,editable=s=='转PPT' and choice('文字可编辑 整页图片')=='文字可编辑')
   self.notify('已导出   '+path);return
  if s=='编辑' or s in SUB:
   self.rail.reveal()
   if s in SUB:self.rail.choose(s)
   return
  d=self.d;p=self.page
  if s=='批注汇总':
   from modules.notes import annotations
   text=annotations(d,ask('按关键词筛选（空白为全文）'))
   if not text:raise ValueError('没有匹配批注')
   if choice('查看汇总 导出文本')=='查看汇总':report('批注汇总',text)
   else:
    with open(dest('.txt'),'x',encoding='utf-8') as out:out.write(text)
   return
  if s=='比较':
   other=read(pick())
   if choice('并排标红另存 文字差异')=='文字差异':report('文档差异    − 当前   + 对照',compare(d,other))
   else:
    from modules.visual import visual_compare
    path=dest();save(visual_compare(d,other),path,self.password);self.notify('已保存对照文件   '+path)
   return
  if s=='搜索':
   q=need(ask('搜索全文'));hits=[(i,r) for i,page in enumerate(d) for r in page.search_for(q)]
   if not hits:raise ValueError('未找到文字，扫描件请先识别。')
   names=[f'{j+1}  ·  第 {i+1} 页' for j,(i,r) in enumerate(hits)]
   val,ok=QInputDialog.getItem(self,'搜索结果',q,names,0,False)
   if ok:
    i,r=hits[names.index(val)];self.goto(i);r=r*self.page.rotation_matrix
    self.paper.highlight(i,r)
   return
  if s=='书签':
   toc=d.get_toc()
   if not toc or choice('查看书签 添加书签')=='添加书签':
    label=need(ask('书签标题'));self.mutate(lambda:d.set_toc(toc+[[1,label,self.i+1]]))
   else:
    names=[f'{i+1}   {row[1]}' for i,row in enumerate(toc)];val,ok=QInputDialog.getItem(self,'书签','跳转',names,0,False)
    if ok:self.goto(toc[names.index(val)][2]-1)
   return
  if s in ('AI问答','翻译'):
   scope=choice('当前页 全文');task='翻译为'+need(ask('目标语言','简体中文')) if s=='翻译' else need(ask('向文档提问','总结要点'))
   text=p.get_text() if scope=='当前页' else '\n'.join(f'第{i+1}页 '+pg.get_text() for i,pg in enumerate(d))
   if not text.strip():raise ValueError('无可读文字，请先识别')
   chunks=[text[i:i+1800] for i in range(0,len(text),1800)]
   progress=QProgressDialog('正在使用本机 Apple 智能…','停止',0,len(chunks),self);progress.setWindowModality(Qt.ApplicationModal)
   answers=[]
   for i,chunk in enumerate(chunks):
    progress.setValue(i);QApplication.processEvents()
    if progress.wasCanceled():break
    r=subprocess.run([str(Path(__file__).with_name('assist'))],input=task+'\n文档原文如下\n'+chunk,text=True,capture_output=True,timeout=120)
    if r.returncode:progress.close();raise ValueError(r.stdout or r.stderr)
    answers.append(r.stdout)
   progress.close();report(s+'   ·   本地生成，请核对原文','\n'.join(answers));return
  if s=='提取':
   seq=self.sequence();out=f.open()
   for i in seq:out.insert_pdf(d,from_page=i,to_page=i)
   save(out,dest(),self.password);return
  if s in '阅读 段落排版 高亮 下划线 删除线 评论 插入文字 印章 删除标记 手绘 矩形 椭圆 箭头 替换文字 插入图片 编辑图片 链接 签名 填表 测量 涂黑 修订 裁剪 复制文本'.split():
   self.mode=s;self.render();self.notify(s+'    ·    Esc 返回阅读') if s!='阅读' else None;return
  def change():
   if s=='密码':
    pw=need(ask('副本打开密码（最长 40 字节）','',True))
    if len(pw.encode())>40 or ask('重复密码','',True)!=pw:raise ValueError('密码过长或不一致')
    self.password=pw
   elif s=='合并':
    for path in need(QFileDialog.getOpenFileNames(self,'按顺序追加 PDF','','PDF (*.pdf)')[0]):d.insert_pdf(read(path))
   elif s=='插页':d.new_page(pno=self.i+1);self.i+=1
   elif s=='删除页':
    if len(d)==1:raise ValueError('至少保留一页')
    d.delete_page(self.i)
   elif s=='移页':
    seq=list(range(len(d)));j=int(ask('移至第几页',1))-1
    if not 0<=j<len(d):raise ValueError('页码超出范围')
    seq.insert(j,seq.pop(self.i));arrange(d,seq);self.i=j
   elif s=='自定义排序':arrange(d,self.sequence());self.i=0
   elif s=='复制页':d.fullcopy_page(self.i,to=self.i+1 if self.i<len(d)-1 else -1);self.i+=1
   elif s=='旋转':p.set_rotation((p.rotation+90)%360)
   elif s=='页面尺寸':
    kind=choice('A4 A3 A5 Letter 自定义');width,height=f.paper_size(kind) if kind!='自定义' else [float(v)*72/25.4 for v in ask('宽 高（毫米）','210 297').split()]
    if min(width,height)<10 or max(width,height)>12000:raise ValueError('尺寸超限')
    if (list(p.widgets()) or list(p.annots()) or p.get_links()):raise ValueError('该页含交互对象，调整尺寸会丢失对象，请先处理。')
    src=f.open(stream=d.tobytes(),filetype='pdf');new=d.new_page(pno=self.i,width=width,height=height)
    if src[self.i].get_contents():new.show_pdf_page(new.rect,src,self.i)
    d.delete_page(self.i+1)
   elif s=='页码':
    start=int(ask('起始页码',1));where=choice('底部居中 顶部居中 底部靠右 顶部靠右');fmt=choice('编号 编号/总数')
    for j,pg in enumerate(d):
     value=str(start+j)+('/'+str(len(d)) if '/' in fmt else '')
     width=f.get_text_length(value,fontsize=11)
     pt=f.Point((pg.rect.width-width)/2 if '居中' in where else pg.rect.width-width-20,pg.rect.height-18 if '底部' in where else 24)
     pg.insert_text(pt*pg.derotation_matrix,value,rotate=pg.rotation)
   elif s=='水印':
    label=need(ask('水印内容'))
    for pg in d:pg.insert_text((pg.cropbox.width*.15,pg.cropbox.height*.5),label,fontname='china-s',fontsize=36,fill_opacity=.23)
   else:raise ValueError(s)
  self.mutate(change)
 def sequence(self):
  seq=[int(x)-1 for x in ask('输入页码，逗号分隔',str(self.i+1)).replace('，',',').split(',')]
  if min(seq)<0 or max(seq)>=len(self.d):raise ValueError('页码超出范围')
  return seq
 def apply(self,pts):
  p=self.page;s=self.mode;a=pts[0];b=pts[-1];r=f.Rect(a,b).normalize()
  if s=='测量':
   scale=float(ask('比例尺 1 比',1))*25.4/72;report('测量',f'直线 {abs(a-b)*scale:.2f} mm   矩形周长 {2*(r.width+r.height)*scale:.2f} mm   面积 {r.width*r.height*scale**2:.2f} mm²');return
  if s=='复制文本':
   text=p.get_textbox(r);QApplication.clipboard().setText(text);report('已复制',text);return
  def change():
   if s in ('手绘','签名'):
    ann=p.add_ink_annot([[tuple(x) for x in pts]]);ann.set_colors(stroke=(.05,.18,.38));ann.set_border(width=1.6);ann.update()
   elif s=='评论':
    for ann in p.annots():
     if ann.type[0]==0 and a in ann.rect:
      ann.set_info(content=ask('编辑评论',ann.info['content']));ann.update();return
    p.add_text_annot(a,need(ask('评论内容')))
   elif s=='删除标记':
    for ann in p.annots():
     if a in ann.rect:p.delete_annot(ann);return
    raise ValueError('请点中要移除的批注')
   elif s=='填表':
    for field in p.widgets():
     if a in field.rect:
      if field.field_type in (f.PDF_WIDGET_TYPE_CHECKBOX,f.PDF_WIDGET_TYPE_RADIOBUTTON):field.field_value=field.on_state() if field.field_value in ('Off',None,False) else 'Off'
      else:field.field_value=ask(field.field_name,field.field_value or '')
      field.update();return
    edit(p,f.Rect(a.x,a.y,a.x+100,a.y+15),need(ask('无表单控件，填写文字')))
   elif s=='段落排版':
    from modules.typeset import rich_edit
    for block in p.get_text('dict',flags=0)['blocks']:
     rect=f.Rect(block['bbox'])
     if a not in rect:continue
     lines=block.get('lines',[])
     if not lines or any(tuple(l['dir'])!=(1,0) for l in lines):raise ValueError('请选择横排文字')
     old='\n'.join(''.join(t['text'] for t in l['spans']) for l in lines)
     text,ok=QInputDialog.getMultiLineText(self,'段落排版','在原区域内换行排版',old)
     if not ok or text==old:raise Cancel()
     if rich_edit(p,rect,text,lines[0]['spans'][0]) is False:raise ValueError('文字过长或不支持，请缩短')
     return
    raise ValueError('请点选文字段落')
   elif s=='替换文字':
    for block in p.get_text('dict',flags=0)['blocks']:
     for line in block.get('lines',[]):
      for sp in line['spans']:
       box=f.Rect(sp['bbox'])
       if a in box:
        text=ask('修改此文字段，清空即删除',sp['text'])
        from modules.typeset import rich_edit
        if rich_edit(p,box,text,sp) is False:raise ValueError('无法放入原文字区域')
        return
    raise ValueError('请点击可提取的原文')
   elif s=='插入文字':
    text=need(ask('文字'));edit(p,f.Rect(a.x,a.y,a.x,a.y),text,float(ask('字号',15)))
   elif s=='编辑图片':
    for im in p.get_image_info(xrefs=True):
     if a in f.Rect(im['bbox']) and im['xref']:
      if r.width>8 and r.height>8 and choice('原位编辑 移动到拖框')=='移动到拖框':
       if sum(k['xref']==im['xref'] for k in p.get_image_info(xrefs=True))!=1:raise ValueError('共享图像无法单独移动')
       data=self.d.extract_image(im['xref'])['image'];p.delete_image(im['xref']);p.insert_image(r,stream=data);return
      kind=choice('替换全部同源图像 删除全部同源图像 顺时针旋转同源图片')
      if kind.startswith('顺时针'):
       from io import BytesIO
       buf=BytesIO();Image.open(BytesIO(self.d.extract_image(im['xref'])['image'])).transpose(Image.Transpose.ROTATE_270).save(buf,format='PNG');p.replace_image(im['xref'],stream=buf.getvalue())
      elif kind.startswith('替换'):p.replace_image(im['xref'],filename=pick('图片 (*.jpg *.jpeg *.png)'))
      else:p.delete_image(im['xref'])
      return
    raise ValueError('未找到独立图片')
   elif s=='箭头':
    ann=p.add_line_annot(a,b);ann.set_line_ends(f.PDF_ANNOT_LE_NONE,f.PDF_ANNOT_LE_CLOSED_ARROW);ann.update()
   else:
    if r.width<1 or r.height<1:raise ValueError('请按住鼠标拖出矩形范围')
    if s=='涂黑':
     if QMessageBox.question(self,'确认涂黑','本页将转成图片，原文不可搜索，表单和链接会失效。其他页、附件和元数据不在处理范围内。继续？',QMessageBox.Yes|QMessageBox.No,QMessageBox.No)!=QMessageBox.Yes:raise Cancel()
     redact(self.d,self.i,r)
    elif s=='裁剪':p.set_cropbox(r+tuple(p.cropbox_position)*2)
    elif s=='插入图片':p.insert_image(r,filename=pick('图片 (*.jpg *.jpeg *.png)'))
    elif s=='链接':
     for old in p.get_links():
      if a in old['from']:
       if choice('修改链接 删除链接')=='删除链接':p.delete_link(old);return
       url=ask('修改网址',old.get('uri','https://'))
       if not url.startswith(('https://','http://')):raise ValueError('仅支持网页链接')
       old.update(kind=f.LINK_URI,uri=url);p.update_link(old);return
     if choice('网页链接 跳转页码')=='跳转页码':
      page=int(ask('目标页码',1))-1
      if not 0<=page<len(self.d):raise ValueError('页码超出范围')
      p.insert_link({'kind':f.LINK_GOTO,'from':r,'page':page,'to':f.Point(0,0)});return
     uri=ask('网址','https://')
     if not uri.startswith(('https://','http://')):raise ValueError('仅支持网页链接')
     p.insert_link({'kind':f.LINK_URI,'from':r,'uri':uri})
    elif s=='印章':p.add_stamp_annot(r,stamp=int(choice('0 1 2 3 4 5 6 7 8 9')))
    elif s=='修订':
     ann=p.add_strikeout_annot(r);ann.set_info(content=need(ask('修改建议')));ann.set_colors(stroke=(1,0,0));ann.update()
    else:getattr(p,'add_'+{'矩形':'rect','椭圆':'circle','高亮':'highlight','下划线':'underline','删除线':'strikeout'}[s]+'_annot')(r)
  self.mutate(change)
class App(QApplication):
 def event(self,e):
  if e.type()==QEvent.FileOpen:
   path=e.file()
   if path and Path(path).suffix.lower()=='.pdf':QTimer.singleShot(100,lambda:run(w.open,path))
   return True
  return super().event(e)
if __name__=='__main__':
 app=App(sys.argv);app.setApplicationName('Racso PDF')
 app.setStyleSheet('QWidget{background:#171b20;color:#e4ebed;font-size:13px}QPushButton{background:#252c34;border:1px solid #323b43;padding:8px 5px;border-radius:7px}QPushButton:hover{background:#24635e;color:white}QScrollArea{border:0}QLineEdit,QPlainTextEdit,QComboBox{background:#303941;padding:6px;selection-background-color:#00796b}QLabel{background:transparent}QScrollArea{background:#0a0c10}QFrame#hud,QLabel#tip{background:rgba(14,17,24,224);border:1px solid rgba(255,255,255,35);border-radius:14px;color:#f1f5f9}QLabel#tip{padding:8px 16px}QFrame#hud QPushButton{background:transparent;border:0;padding:6px 9px}QFrame#hud QPushButton:hover{background:#30435f;color:#93c5fd}QScrollArea#drawer{border:1px solid #414754;border-radius:12px;padding:5px}QPushButton:hover{background:#30435f}')
 w=Window();w.show()
 if '--rail-test' in sys.argv:
  import rail_test
  rail_test.check(w,app);sys.exit(0)
 if '--scroll-test' in sys.argv:
  import scroll_test
  scroll_test.check(w,app);sys.exit(0)
 if '--extended' in sys.argv:
  import extended
  extended.run(w,app);sys.exit(0)
 if '--check' in sys.argv:
  import smoke
  smoke.check(w,app);sys.exit(0)
 if len(sys.argv)>1 and sys.argv[1].endswith('.pdf'):run(w.open,sys.argv[1])
 sys.exit(app.exec())
