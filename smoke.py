from engine import *
from modules.convert import export_pdf,import_files
def check(w,app):
 with tempfile.TemporaryDirectory() as folder:
  root=Path(folder)
  w.page.insert_text((50,100),'TEST DOCUMENT',fontsize=25)
  save(w.d,root/'test.pdf')
  w.open(str(root/'test.pdf'));w.mode='矩形';w.apply([f.Point(40,60),f.Point(290,120)]);app.processEvents()
  for ext in ['docx','xlsx','pptx','png']:
   export_pdf(str(root/'test.pdf'),str(root/('out.'+ext)))
  import_files([str(root/('out.'+e)) for e in ('docx','xlsx','pptx','png')],str(root/'merged.pdf'))
  doc=f.open(root/'merged.pdf')
  if len(doc)<4 or not ocr(doc[-1]):raise RuntimeError('OCR / import')
  save(w.d,root/'encrypted.pdf','test123')
  if not f.open(root/'encrypted.pdf').needs_pass:raise RuntimeError('Encryption')
  result=subprocess.run([str(Path(__file__).with_name('assist'))],input='把这句话翻译为英语：早上好',text=True,capture_output=True,timeout=60)
  print('PASS office, ocr, pdf, encryption. AI:',result.returncode,result.stdout,result.stderr,flush=True)
