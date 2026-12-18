from engine import *
from modules.convert import export_pdf
from pptx import Presentation
with tempfile.TemporaryDirectory() as folder:
 os.chdir(folder)
 d=blank();d[0].insert_text((40,120),'文档测试',fontsize=42,fontname='china-s')
 a=blank();a[0].insert_image(a[0].rect,stream=d[0].get_pixmap(matrix=f.Matrix(2,2)).tobytes());ocr(a[0]);print('OCR',a[0].get_text())
 edit(d[0],d[0].search_for('文档测试')[0],'中文标题',32);save(d,'cn.pdf');print('edit',f.open('cn.pdf')[0].get_text())
 export_pdf('cn.pdf','zh.pptx',editable=True)
 print('ppt',[x.text for x in Presentation('zh.pptx').slides[0].shapes if x.has_text_frame])
