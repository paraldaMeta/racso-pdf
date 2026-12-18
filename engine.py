import os,sys,subprocess,tempfile,difflib
from pathlib import Path
import pymupdf as f
from PIL import Image,ImageDraw
os.environ["PATH"] += ":/opt/homebrew/bin:/usr/local/bin:/Applications/LibreOffice.app/Contents/MacOS"
def blank():
 d=f.open();d.new_page();return d
def save(d,path,password=''):
 args=dict(garbage=4,deflate=True,deflate_images=True,use_objstms=1)
 if password:
  args.update(encryption=f.PDF_ENCRYPT_AES_256,user_pw=password,owner_pw=os.urandom(16).hex())
 data=d.tobytes(**args)
 with f.open(stream=data,filetype='pdf') as check:
  if check.needs_pass and not check.authenticate(password):raise ValueError('密码校验失败')
  assert len(check)==len(d)
 with open(path,'xb') as file:file.write(data)
def image(p,z=1):
 pix=p.get_pixmap(matrix=f.Matrix(z,z))
 return Image.frombytes("RGB",(pix.width,pix.height),pix.samples)
def ocr(p):
 import pytesseract as t
 data=t.image_to_data(image(p,2.5),lang="chi_sim+chi_tra+eng",output_type=t.Output.DICT)
 n=0
 for i,s in enumerate(data['text']):
  if not s.strip():continue
  x,y,w,h=[data[k][i]/2.5 for k in ('left','top','width','height')]
  point=f.Point(x,y+h*.88)*p.derotation_matrix
  p.insert_text(point,s,fontname='china-s',fontsize=max(1,min(h,w/len(s))),render_mode=3,rotate=p.rotation)
  n+=1
 return n
def edit(p,r,s,size=13):
 if not r.is_empty:
  p.add_redact_annot(r,fill=False)
  p.apply_redactions(images=0,graphics=0)
 if s:
  font='china-s' if not s.isascii() else 'helv'
  width=f.get_text_length(s,fontname=font,fontsize=1)
  size=min(size,(p.cropbox.width-r.x0)/max(.1,width))
  if size<3:raise ValueError("内容过长，请分行插入")
  p.insert_text((r.x0,r.y0+size),s,fontsize=size,fontname=font)
def redact(d,i,r):
 p=d[i]
 if next(p.annots(types=[f.PDF_ANNOT_REDACT]),None) is not None:raise ValueError("本页还有未应用的涂黑标记，已停止以免误删。")
 p.add_redact_annot(r,fill=(0,0,0))
 p.apply_redactions()
 # Rebuild this page from rendered pixels, removing hidden objects, fields and comments.
 pix=p.get_pixmap(matrix=f.Matrix(2,2))
 box=p.rect
 d.new_page(pno=i,width=box.width,height=box.height).insert_image(box,stream=pix.tobytes())
 d.delete_page(i+1)
def compare(a,b):
 lines=[]
 for i in range(max(len(a),len(b))):
  if i>=min(len(a),len(b)):lines.append(f'第 {i+1} 页仅在'+('左侧' if i<len(a) else '右侧'));continue
  x,y=a[i],b[i]
  diff=list(difflib.unified_diff(x.get_text().splitlines(),y.get_text().splitlines(),lineterm='',n=1))
  if diff or image(x,.8).tobytes()!=image(y,.8).tobytes():
   lines.append(f'第 {i+1} 页\n'+('\n'.join(diff) or '图像或排版不同'))
 return '\n'.join(lines) or '未检测到差异'

def arrange(doc,seq):
    """Keep the catalog and original page identities when changing page order."""
    if len(set(seq))!=len(seq):
        if doc.embfile_count():raise ValueError('带附件的文档请先使用复制页，再进行重排。')
        doc.select(seq)
        return
    attachments=doc.embfile_names()
    order=list(range(len(doc)))
    for dst,key in enumerate(seq):
        src=order.index(key,dst)
        if src!=dst:
            doc.move_page(src,dst)
            order.insert(dst,order.pop(src))
    if len(seq)<len(doc):doc.delete_pages(len(seq),len(doc)-1)
    if doc.embfile_names()!=attachments:raise ValueError('重排会影响附件，已回滚。')
