import main as m,traceback,io
from engine import *
from modules.convert import *
from docx import Document
from pptx import Presentation
from openpyxl import load_workbook
app=m.App([]);w=m.w=m.Window();w.show();w.watch.stop();app.processEvents()
m.QMessageBox.question=lambda *a:m.QMessageBox.Yes
m.choice=lambda s:s.split()[0]
m.ask=lambda label,default='',*a: {'向文档提问':'What is the project number? Answer in digits only.','目标语言':'中文','副本打开密码（最长 40 字节）':'123abc','重复密码':'123abc','起始页码':'5','比例尺 1 比':'1'}.get(label,'NEW')
reports=[]
m.report=lambda title,s:reports.append(s)
def create():
 d=blank();d[0].insert_text((50,80),'Project number is 471.',fontsize=18);return d
def opened():
 return f.open(stream=w.d.tobytes(),filetype='pdf')
with tempfile.TemporaryDirectory() as folder:
 os.chdir(folder)
 save(create(),'base.pdf')
 for j,s in enumerate(' '.join(m.groups.values()).split(),1):
  try:
   if s in ('批注','编辑','页面管理','绘图'):
    w.action(s);assert w.rail.isVisible()
    s={'批注':'高亮','编辑':'替换文字','页面管理':'插页','绘图':'手绘'}[s]
   w.load(create(),'audit');reports.clear();path=str(j)+'.pdf';m.dest=lambda ext='.pdf':str(j)+ext
   pts=[f.Point(50,61),f.Point(100,71),f.Point(216,84)]
   if j in (1,2,3,4,5,18,19,20):
    if j==4:
     field=f.Widget();field.field_type=f.PDF_WIDGET_TYPE_TEXT;field.field_name='Name';field.rect=f.Rect(40,45,250,90);w.page.add_widget(field)
    w.action(s);w.apply([f.Point(55,74)]*2 if j==2 else pts)
    d=opened();p=d[0];anns=list(p.annots())
    if j==2:assert 'NEW' in p.get_text() and '471' not in p.get_text()
    elif j==4:assert next(p.widgets()).field_value=='NEW'
    elif j==18:assert not p.get_text() and max(image(p).getpixel((70,72)))<20
    else:
     assert anns[0].type[1]=={1:'Highlight',3:'Ink',5:'Text',19:'StrikeOut',20:'Ink'}[j]
     if j in (5,19):assert anns[0].info['content']=='NEW'
     if j in (3,20):assert len(anns[0].vertices[0])==3
   elif j==6:
    m.choice=lambda s:'A5';w.action(s);assert opened()[0].rect.width==420 and '471' in opened()[0].get_text()
   elif j==7:
    image(w.page,2).save('scan.png');import_files(['scan.png'],'scan.pdf');w.open('scan.pdf');w.action(s);assert '471' in opened()[0].get_text()
   elif j==8:
    w.action(s);w.action('复制页');w.action('删除页');w.action('旋转');assert len(opened())==2 and opened()[1].rotation==90
   elif j==9:
    buf=io.BytesIO();Image.effect_noise((1200,1200),80).convert('RGB').save(buf,'PNG');w.page.insert_image(f.Rect(0,0,200,200),stream=buf.getvalue());save(w.d,'large.pdf');w.action(s);save(w.d,path);assert Path(path).stat().st_size<Path('large.pdf').stat().st_size
   elif j==10:
    d=blank();d[0].insert_text((60,80),'SECOND');save(d,'second.pdf');m.QFileDialog.getOpenFileNames=lambda *a:(['second.pdf'],'');w.action(s);out=opened();assert len(out)==2 and '471' in out[0].get_text() and 'SECOND' in out[1].get_text()
   elif j==11:
    m.pick=lambda:'second.pdf';w.action(s);assert 'CHANGE' in f.open(path)[0].get_text()
   elif j==12:w.action(s);assert '5' in opened()[0].get_text()
   elif j in (13,17):
    w.action(s);print(reports[-1][:120]);assert '471' in reports[-1] and (j!=17 or any('\u4e00'<=c<='\u9fff' for c in reports[-1]))
   elif j==14:w.action(s);assert len(opened())==1 and not opened()[0].get_text()
   elif j==15:w.action(s);w.apply([f.Point(0,0),f.Point(72,0)]);assert '25.40 mm' in reports[-1]
   elif j==16:w.action(s);w.save();d=f.open(path);assert d.needs_pass and not d.authenticate('no') and d.authenticate('123abc')
   elif j<=24:
    ext=['png','docx','xlsx','pptx'][j-21];src='in.'+ext;export_pdf('base.pdf',src);m.QFileDialog.getOpenFileNames=lambda *a:([src],'');w.action(s);assert len(w.d)>0 and image(w.page).convert('L').getextrema()[0]<220
   else:
    w.action(s)
    if j==25:assert '471' in str([p.text for p in Document('25.docx').paragraphs])
    if j==26:assert Image.open('26.png').convert('L').getextrema()[0]<100
    if j==27:assert '471' in str(list(load_workbook('27.xlsx').active.values))
    if j==28:assert any('471' in getattr(x,'text','') for x in Presentation('28.pptx').slides[0].shapes)
   print(j,s,'PASS')
  except Exception:print(j,s,'FAIL');traceback.print_exc()
  finally:m.choice=lambda s:s.split()[0]
