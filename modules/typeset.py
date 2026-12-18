from __future__ import annotations
from collections.abc import Callable
from functools import lru_cache
from pathlib import Path
import re
import pymupdf as fitz

_CJK = r"\u2e80-\u9fff\uac00-\ud7af\uf900-\ufaff\uff00-\uffef"
_SUB_RE = re.compile(r"^[A-Z]{6}\+")
_CJK_RE = re.compile(f"[{_CJK}]")
_TOK_RE = re.compile(f"[{_CJK}]|[^\\s{_CJK}]+|\\s+")
_MAC_DIRS = (Path("/System/Library/Fonts"), Path("/System/Library/Fonts/Supplemental"), Path("/Library/Fonts"), Path.home() / "Library/Fonts")
_CJK_FILES = ("/System/Library/Fonts/PingFang.ttc", "/System/Library/Fonts/Hiragino Sans GB.ttc", "/System/Library/Fonts/STHeiti Light.ttc", "/System/Library/Fonts/Supplemental/Songti.ttc", "/System/Library/Fonts/Supplemental/Arial Unicode.ttf")

def _covers(font: fitz.Font, text: str) -> bool:
    return all(font.has_glyph(ord(c)) > 0 for c in text if not c.isspace() and ord(c) >= 32)

@lru_cache(maxsize=1)
def _mac_fonts() -> dict[str, str]:
    idx: dict[str, str] = {}
    for d in reversed(_MAC_DIRS):
        try:
            for p in d.iterdir():
                if p.suffix.lower() in {".ttf", ".otf", ".ttc"}:
                    idx[re.sub(r"[^a-z0-9]", "", p.stem.lower())] = str(p)
        except OSError: pass
    return idx

@lru_cache(maxsize=32)
def _load_font(src: str, is_file: bool) -> fitz.Font | None:
    try:
        return fitz.Font(fontfile=src) if is_file else fitz.Font(fontname=src)
    except Exception: return None

def _match_font(page: fitz.Page, span: dict, text: str) -> fitz.Font:
    raw = str(span.get("font", ""))
    low = _SUB_RE.sub("", raw).strip().lower()
    for entry in (page.get_fonts(full=True) if page.parent and raw else ()):
        xref, ext, _, base, name = entry[:5]
        if raw in (base, name) or (low and low == _SUB_RE.sub("", base).strip().lower()):
            try:
                _, ext2, _, buf = page.parent.extract_font(xref)
                if buf and (ext2 or ext or "").lower() in {"ttf", "otf", "ttc", "cff"} and _covers(f := fitz.Font(fontbuffer=buf), text):
                    return f
            except Exception: pass
    flags = int(span.get("flags", 0))
    bold, italic = bool(flags & 16) or "bold" in low, bool(flags & 2) or "italic" in low or "oblique" in low
    mono, serif = bool(flags & 8) or any(k in low for k in ("mono", "cour", "menlo", "consol")), bool(flags & 4) or any(k in low for k in ("serif", "times", "song", "mincho"))
    if not _CJK_RE.search(text):
        key = re.sub(r"[^a-z0-9]", "", low)
        if key and (p := _mac_fonts().get(key)) and (f := _load_font(p, True)) and _covers(f, text):
            return f
        grp = ("cour", "cobo", "coit", "cobi") if mono else (("tiro", "tibo", "tiit", "tibi") if serif else ("helv", "hebo", "heit", "hebi"))
        if (f := _load_font(grp[bold + 2 * italic], False)) and _covers(f, text):
            return f
    for p in ((_CJK_FILES[3], *_CJK_FILES[:3], _CJK_FILES[4]) if serif else _CJK_FILES):
        if Path(p).is_file() and (f := _load_font(p, True)) and _covers(f, text):
            return f
    return _load_font("cjk", False) or fitz.Font("helv")

def _wrap(text: str, font: fitz.Font, size: float, max_w: float) -> list[str]:
    out: list[str] = []
    for para in text.splitlines() or [""]:
        cur = ""
        for tok in _TOK_RE.findall(para):
            if not cur and tok.isspace(): continue
            if font.text_length((cur + tok).rstrip(), fontsize=size) <= max_w:
                cur += tok
                continue
            if cur.strip(): out.append(cur.rstrip())
            cur = ""
            for part in (() if tok.isspace() else (tok,) if font.text_length(tok, fontsize=size) <= max_w else tuple(tok)):
                if cur and font.text_length(cur + part, fontsize=size) > max_w:
                    out.append(cur)
                    cur = ""
                cur += part
        if cur.strip() or not para.strip(): out.append(cur.rstrip())
    return out

def rich_edit(page: fitz.Page, rect: fitz.Rect, text: str, span: dict) -> bool:
    if next(page.annots(types=[fitz.PDF_ANNOT_REDACT]),None) is not None:
        raise ValueError("本页已有待应用的涂黑标记，已停止排版以免意外删除其他文字。")
    r, span = fitz.Rect(rect), span or {}
    if r.is_empty or r.is_infinite or page.rotation: return False
    if not text.strip():
        page.add_redact_annot(r,fill=False)
        page.apply_redactions(images=0,graphics=0)
        return True
    font = _match_font(page, span, text)
    base = max(4.0, float(span.get("size", 11.0)))
    asc, desc = max(0.5, font.ascender or 0.8), min(-0.1, font.descender or -0.2)
    gh, lead = max(0.8, asc - desc), max(0.8, asc - desc) * 1.15
    tw: fitz.TextWriter | None = None
    for sz in sorted({max(4.0, base * (1.0 - 0.05 * i)) for i in range(11)}, reverse=True):
        lines = _wrap(text, font, sz, r.width)
        if not lines or max(font.text_length(ln, fontsize=sz) for ln in lines) > r.width + 0.5 or sz * gh + (len(lines) - 1) * sz * lead > r.height + 0.5:
            continue
        try:
            tw = fitz.TextWriter(page.rect)
            for i, ln in enumerate(lines):
                if ln: tw.append((r.x0, r.y0 + sz * asc + i * sz * lead), ln, font=font, fontsize=sz)
            break
        except Exception: tw = None
    if tw is None: return False
    c = span.get("color", 0)
    rgb = tuple(float(v) for v in c) if isinstance(c, (tuple, list)) and len(c) == 3 else (((int(c) >> 16) & 255) / 255.0, ((int(c) >> 8) & 255) / 255.0, (int(c) & 255) / 255.0)
    page.add_redact_annot(r, fill=False)
    page.apply_redactions(images=fitz.PDF_REDACT_IMAGE_NONE, graphics=getattr(fitz, "PDF_REDACT_LINE_ART_NONE", 0))
    tw.write_text(page, color=rgb)
    return True

def translate_doc(doc: fitz.Document, translate: Callable[[str], str]) -> int:
    skipped = done = 0
    for page in doc:
        widgets = [w.rect for w in (page.widgets() or ())]
        blocks = page.get_text("dict",flags=0).get("blocks", ())
        if not blocks:skipped+=1
        for blk in blocks:
            lines = blk.get("lines", ()) if blk.get("type") == 0 else ()
            spans = [s for ln in lines for s in ln.get("spans", ()) if s.get("text", "").strip()]
            if not spans: continue
            horiz = all(ln.get("wmode", 0) == 0 and ln.get("dir", (1, 0))[0] >= 0.95 and abs(ln.get("dir", (1, 0))[1]) <= 0.05 for ln in lines if any(s.get("text", "").strip() for s in ln.get("spans", ())))
            rect = fitz.Rect(blk["bbox"])
            if page.rotation or not horiz or rect.is_empty or any(rect.intersects(other["bbox"]) for other in blocks if other is not blk) or any(rect.intersects(w) for w in widgets):
                skipped += 1
                continue
            src = "\n".join("".join(s.get("text", "") for s in ln.get("spans", ())) for ln in lines).strip()
            if len(src)>1800:skipped+=1;continue
            dst = translate(src)
            if not isinstance(dst, str) or not dst.strip() or (dst != src and not rich_edit(page, rect, dst, max(spans, key=lambda s: len(s.get("text", "").strip())))):
                skipped += 1
            else:done+=1
    if not done:raise ValueError('没有能原位排版的文字，原稿未修改')
    doc.subset_fonts()
    return skipped
