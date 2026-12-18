from engine import *
from advanced import background
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QProgressDialog
from openpyxl import load_workbook
from modules.pages import SortPages
from modules.notes import annotations

def run(w,app):
    from modules.fields import calculate,fill,reply
    from modules.typeset import rich_edit
    d=blank();p=d[0];p.insert_text((50,60),'Original text in bold',fontname='hebo',fontsize=16,color=(1,0,0))
    sp=p.get_text('dict')['blocks'][0]['lines'][0]['spans'][0]
    rich_edit(p,f.Rect(50,40,230,120),'Two lines\nNew heading',sp)
    print('typesetting',p.get_text(),p.get_fonts(),flush=True)
    assert 'Original' not in p.get_text() and 'heading' in p.get_text()
    d=blank()
    for j in range(1,120):d.new_page()
    dlg=SortPages(d,w);dlg.show();app.processEvents();dlg._render_visible()
    assert 0<len(dlg._rendered)<120
    grid=dlg.list_widget;grid.item(0).setSelected(True);grid.reorder(3);assert dlg.order()[:3]==[1,2,0]
    dlg._delete_selected();assert len(dlg.order())==119;dlg.reject();dlg.deleteLater();app.processEvents()
    print('thumbnails OK',flush=True)
    d=blank();p=d[0]
    for i,key in enumerate(['qty','price','total']):
        item=f.Widget();item.field_name=key;item.field_type=f.PDF_WIDGET_TYPE_TEXT;item.rect=f.Rect(50,50+i*35,150,75+i*35);p.add_widget(item)
    values={'qty':'3','price':'12.5'};values['total']=str(calculate('qty*price',values));fill(d,values)
    d=f.open(stream=d.tobytes(),filetype='pdf');p=d[0];assert float(list(p.widgets())[2].field_value)==37.5
    try:calculate('sum([1,2])',{})
    except Exception:pass
    else:raise AssertionError('unexpected syntax')
    print('forms OK',flush=True)
    a=p.add_text_annot((280,240),'initial');ref=a.xref
    reply(p,ref,'Reviewer','Reply test')
    d=f.open(stream=d.tobytes(),filetype='pdf');p=d[0]
    assert any(a.irt_xref==ref and a.info['content']=='Reply test' for a in p.annots())
    assert 'Reply test' in annotations(d)
    print('reply OK',flush=True)
    d=blank();p=d[0]
    for y in (50,90,130):p.draw_line((50,y),(300,y))
    for x in (50,175,300):p.draw_line((x,90 if x==175 else 50),(x,130))
    p.insert_text((60,80),'Totals');p.insert_text((60,110),'=1+2');p.insert_text((200,110),'second')
    w.load(d,'sample')
    with tempfile.TemporaryDirectory() as tmp:
        out=Path(tmp)/'sheet.xlsx';background(w,'export',target=str(out),editable=False)
        sheet=load_workbook(out).active;print(sheet.merged_cells, list(sheet.values),flush=True)
        assert 'A1:B1' in str(sheet.merged_cells) and sheet['A2'].data_type!='f' and sheet['B2'].value=='second'
    d=blank();d[0].insert_text((55,85),'Good morning',fontsize=20);d[0].draw_line((40,130),(230,130))
    w.load(d,'demo');background(w,'translate',lang='简体中文')
    print('translation:',w.page.get_text(),flush=True)
    assert any('\u4e00'<=c<='\u9fff' for c in w.page.get_text()) and w.page.get_drawings()
    d=blank();d.set_metadata({'author':'secret'});d.embfile_add('private.txt',b'hidden');p=d[0];p.insert_text((50,100),'SECRET')
    w.load(d,'demo');background(w,'clean',terms=['SECRET'])
    assert not w.d.embfile_count() and not w.d.metadata['author'] and not w.page.get_text() and max(image(w.page).getpixel((60,96)))<20
    print('clean OK',flush=True)
    d=blank()
    for i in range(119):d.new_page()
    w.load(d,'cancel');ticks=[]
    timer=QTimer();timer.setInterval(10)
    def cancel():
        ticks.append(1)
        if len(ticks)>4:
            for item in app.topLevelWidgets():
                if isinstance(item,QProgressDialog):item.canceled.emit();item.cancel()
    timer.timeout.connect(cancel);timer.start()
    try:background(w,'ocr',all=True,page=0)
    except ValueError as exc:assert '取消' in str(exc)
    finally:timer.stop()
    assert len(ticks)>=5 and w.d is d and not w.dirty
    print('cancellation OK',flush=True)
