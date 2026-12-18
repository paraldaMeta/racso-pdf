"""Offline exchange of comment threads, with page and parent checks."""
from hashlib import sha256
from pathlib import Path
import json
from modules.fields import reply
import pymupdf as f

def page_key(page):
    return sha256(page.get_pixmap(matrix=f.Matrix(.65,.65),annots=False).samples).hexdigest()

def thread(page):
    by_id={}
    result=[]
    pending=list(page.annots())
    while pending:
        old=len(pending)
        for a in pending[:]:
            parent=a.irt_xref
            if parent>0 and parent not in by_id:continue
            info=a.info
            item=dict(parent=by_id.get(parent,''),kind=a.type[0],author=info['title'],text=info['content'],pos=[round(v,1) for v in a.rect.tl])
            key=sha256(json.dumps(item,sort_keys=True).encode()).hexdigest()
            by_id[a.xref]=key
            result.append(dict(item,key=key,xref=a.xref))
            pending.remove(a)
        if old==len(pending):raise ValueError('原批注链不完整，无法合并')
    return result

def export_thread(doc,path):
    pages=[]
    for page in doc:
        items=thread(page)
        if items:pages.append([page.number,page_key(page),items])
    with open(path,'x',encoding='utf-8') as file:json.dump(pages,file,ensure_ascii=False)

def import_thread(doc,path):
    if Path(path).stat().st_size>5_000_000:raise ValueError('讨论记录过大')
    pages=json.loads(Path(path).read_text(encoding='utf-8'))
    n=0
    for i,digest,items in pages:
        if not 0<=i<len(doc) or page_key(doc[i])!=digest:raise ValueError('页面与讨论记录不一致')
        page=doc[i];refs={it['key']:it['xref'] for it in thread(page)}
        for item in items:
            if item['key'] in refs:continue
            if not item['parent']:
                raise ValueError('找不到原批注。请在同一份已批注的底稿上交换回复。')
            if item['parent'] not in refs:raise ValueError('缺少父级回复')
            refs[item['key']]=reply(page,refs[item['parent']],item['author'],item['text']);n+=1
    return n
