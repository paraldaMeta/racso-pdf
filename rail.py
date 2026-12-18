"""Edge-revealed tool palette. Use macOS symbol names at runtime."""
from PySide6.QtCore import Qt, QSize, QTimer
from PySide6.QtGui import QIcon,QPainter,QColor
from PySide6.QtWidgets import QToolButton,QFrame,QVBoxLayout,QLabel,QWidget,QPushButton

EDIT='替换文字 段落排版 插入文字 插入图片 编辑图片 链接 水印 裁剪'
SUB={
 '批注':'高亮 下划线 删除线 评论 印章 删除标记 批注汇总 批注回复 交换回复',
 '绘图':'手绘 矩形 椭圆 箭头 签名 测量',
 '页面管理':'缩略图 插页 删除页 移页 复制页 旋转 裁剪 提取 自定义排序 页面尺寸 页码',
}
SYMBOLS=dict(zip(('阅读 搜索 '+EDIT+' 批注 绘图 页面管理 更多').split(),
 'hand.raised magnifyingglass character.cursor.ibeam text.alignleft textformat photo.badge.plus photo.on.rectangle link drop crop highlighter pencil.tip rectangle.stack ellipsis.circle'.split()))
SYMBOLS.update(dict(zip('高亮 下划线 删除线 评论 印章 删除标记 批注汇总 批注回复 交换回复 手绘 矩形 椭圆 箭头 签名 测量 缩略图 插页 删除页 移页 复制页 旋转 提取 自定义排序 页面尺寸 页码'.split(),
'highlighter underline strikethrough bubble.left seal eraser list.bullet arrowshape.turn.up.left arrow.left.arrow.right scribble rectangle oval arrow.up.right signature ruler square.grid.2x2 plus.rectangle trash arrow.up.arrow.down doc.on.doc rotate.right square.and.arrow.up line.3.horizontal.decrease arrow.up.left.and.arrow.down.right number'.split())))
def symbol(name):
    icon=QIcon.fromTheme(SYMBOLS.get(name,'circle'))
    if icon.isNull():return icon
    src=icon.pixmap(QSize(42,42),1.0)
    p=QPainter(src)
    p.setCompositionMode(QPainter.CompositionMode_SourceIn)
    p.fillRect(src.rect(),QColor('#eff5fd'))
    p.end()
    return QIcon(src)

class Rail(QFrame):
    def __init__(self,owner,dispatch):
        super().__init__(owner)
        self.owner=owner;self.dispatch=dispatch;self.buttons={}
        self.setObjectName('rail')
        self.setStyleSheet("""
        QFrame#rail,QFrame#flyout {background:rgba(14,17,24,227);border:1px solid rgba(255,255,255,38);border-radius:15px}
        QToolButton,QPushButton {border:none;background:transparent;border-radius:9px;padding:0;color:#f1f5f9}
        QToolButton:hover,QPushButton:hover {background:rgba(160,194,236,45)}
        QToolButton:checked {background:rgba(85,155,239,130)}
        QPushButton{text-align:left;padding-left:10px}
        QLabel{background:transparent;color:#9cb8d8;font-weight:600}
        """)
        layout=QVBoxLayout(self);layout.setContentsMargins(6,7,6,7);layout.setSpacing(2)
        for name in SYMBOLS:
            if name not in ('阅读 搜索 '+EDIT+' 批注 绘图 页面管理 更多').split():continue
            if name in ('替换文字','批注'):
                line=QFrame();line.setFixedHeight(1);line.setStyleSheet('background:#4a515e');layout.addWidget(line)
            btn=QToolButton();btn.setAccessibleName(name);btn.setToolTip(name);btn.setFocusPolicy(Qt.NoFocus)
            ico=symbol(name)
            if ico.isNull():btn.setText(name[:2])
            else:btn.setIcon(ico)
            btn.setIconSize(QSize(21,21));btn.setCheckable(True)
            btn.clicked.connect(lambda checked=False,n=name:self.choose(n))
            self.buttons[name]=btn;layout.addWidget(btn)
        self.fly=QFrame(owner);self.fly.setObjectName('flyout');self.fly.setStyleSheet(self.styleSheet())
        self.flyLayout=QVBoxLayout(self.fly);self.flyLayout.setContentsMargins(9,10,9,10);self.flyLayout.setSpacing(2)
        self.fly.hide();self.group=None
        self.timer=QTimer(self);self.timer.setSingleShot(True);self.timer.timeout.connect(self.hide)
    def place(self):
        height=self.owner.height()
        size=max(26,min(38,(height-106)//len(self.buttons)))
        for b in self.buttons.values():b.setFixedSize(38,size)
        self.resize(52,self.sizeHint().height())
        self.move(self.owner.width()-64,max(55,(height-self.height())//2))
        self.owner.tools.setGeometry(self.x()-231,55,222,height-70)
        if self.group in SUB:self.placeFly()
    def placeFly(self):
        self.fly.resize(167,self.fly.sizeHint().height())
        self.fly.move(self.x()-175,min(self.owner.height()-self.fly.height()-10,self.y()+self.buttons[self.group].y()))
    def mark(self):
        mode=self.owner.mode
        for n,b in self.buttons.items():
            b.setChecked(n==(self.group or next((s for s,names in SUB.items() if mode in names.split() and mode not in self.buttons),mode)))
    def reveal(self):
        self.timer.stop();self.place();self.mark();self.show();self.raise_()
    def hide(self):
        self.timer.stop();self.group=None;self.fly.hide();self.owner.tools.hide();super().hide()
    def choose(self,name):
        if name not in SUB and name!='更多':
            self.hide();self.dispatch(name);return
        prev=self.group;self.group=None;self.owner.tools.hide();self.fly.hide()
        if prev!=name:
            self.group=name
            if name=='更多':
                self.owner.tools.show();self.owner.tools.raise_()
            else:
                while self.flyLayout.count():
                    old=self.flyLayout.takeAt(0).widget();old.hide();old.deleteLater()
                label=QLabel('  '+name);label.setFixedHeight(25);self.flyLayout.addWidget(label)
                for tool in SUB[name].split():
                    btn=QPushButton(symbol(tool),'  '+tool);btn.setFixedHeight(33)
                    btn.clicked.connect(lambda checked=False,n=tool:self.choose(n));self.flyLayout.addWidget(btn)
                self.fly.show();self.placeFly();self.fly.raise_()
        self.mark()
    def track(self,pos):
        width=self.owner.width()
        if width-10<=pos.x()<width and 54<=pos.y()<self.owner.height():
            if self.isHidden():self.reveal()
            self.timer.stop()
        elif self.isVisible():
            areas=[self,self.fly,self.owner.tools]
            if any(x.isVisible() and x.geometry().adjusted(-10,-9,14,9).contains(pos) for x in areas):self.timer.stop()
            elif not self.timer.isActive():self.timer.start(480)
