import main as m
from engine import *
from modules.convert import *
from PySide6.QtTest import QTest
from PySide6.QtCore import QPoint,Qt
app=m.App([]);w=m.w=m.Window();w.show();app.processEvents()
m.QMessageBox.question=lambda *a:m.QMessageBox.Yes
m.ask=lambda *args:'Hello'
m.choice=lambda s:s.split()[-1]
with tempfile.TemporaryDirectory() as folder:
 os.chdir(folder)
 p=w.page;p.insert_text((50,80),'SECRET',fontsize=25);p.insert_text((50,155),'TEST PAGE',fontsize=30)
 field=f.Widget();field.field_type=f.PDF_WIDGET_TYPE_TEXT;field.field_name='Name';field.rect=f.Rect(50,210,250,240);p.add_widget(field)
 save(w.d,'src.pdf');w.open('src.pdf')
 w.mode='填表';w.apply([f.Point(60,220)]*2);assert next(w.page.widgets()).field_value=='Hello'
 w.mode='替换文字';w.apply([f.Point(60,75)]*2);assert 'SECRET' not in w.page.get_text() and 'Hello' in w.page.get_text()
 w.undo(False);assert 'SECRET' in w.page.get_text()
 w.mode='高亮';QTest.mousePress(w.paper,Qt.LeftButton,pos=QPoint(54,55));QTest.mouseRelease(w.paper,Qt.LeftButton,pos=QPoint(143,82));assert list(w.page.annots())
 for mode in '下划线 删除线 矩形 椭圆 箭头 手绘 签名 评论 修订'.split():
  w.mode=mode;w.apply([f.Point(70,300),f.Point(90,330),f.Point(120,315)])
 save(w.d,'marks.pdf');assert len(list(f.open('marks.pdf')[0].annots()))==10
 w.mode='涂黑';w.apply([f.Point(40,40),f.Point(200,90)]);save(w.d,'safe.pdf');assert not f.open('safe.pdf')[0].get_text()
 save(w.d,'pw.pdf','秘密');d=f.open('pw.pdf');assert d.needs_pass and not d.authenticate('wrong') and d.authenticate('秘密')
 print('editing, form, annotations, redaction, encryption ok')
 w.load(read0:=m.read('src.pdf'),'demo');w.action('插页');w.action('复制页');assert len(w.d)==3
 w.action('删除页');w.action('旋转');assert len(w.d)==2
 try:w.action('压缩')
 except ValueError as e:assert '没有缩小' in str(e)
 assert compare(w.d,read0).startswith('未')
 img=image(w.d[0],2);img.save('scan.png');import_files(['scan.png'],'scan.pdf');scan=f.open('scan.pdf');assert ocr(scan[0]);print(scan[0].get_text())
 for ext in ['docx','xlsx','pptx','png']:
  print(export_pdf('src.pdf','export.'+ext))
 import_files(['export.docx','export.xlsx','export.pptx','scan.png'],'combined.pdf');assert len(f.open('combined.pdf'))>=4
 print('roundtrip ok')
