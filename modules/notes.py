def annotations(doc,query=""):
    rows=[]
    for idx,page in enumerate(doc,1):
        for annot in page.annots():
            info=annot.info
            quote=page.get_textbox(annot.rect) if annot.type[0] in (8,9,10,11) else ''
            prefix=f"回复 #{annot.irt_xref} · " if annot.irt_xref else ""
            text=f"第 {idx} 页 · #{annot.xref} · {prefix} · {annot.type[1]} · {info.get('title') or '未署名'}\n{quote}\n{info.get('content','')}"
            if query.casefold() in text.casefold():rows.append(text.strip())
    return '\n\n'.join(rows)
