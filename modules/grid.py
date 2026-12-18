from __future__ import annotations

import math
import re
from collections.abc import Iterable
from typing import Any

import pymupdf

_ILLEGAL_XML_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")
_FORMULA_CHARS = ("=", "+", "-", "@")
_Box = tuple[float, float, float, float]


def _safe_str(value: Any) -> str:
    raw = _ILLEGAL_XML_RE.sub("", "" if value is None else str(value))
    text = raw.replace("\r\n", "\n").replace("\r", "\n")
    if raw and (raw[0] in (*_FORMULA_CHARS, "\t", "\r") or text.lstrip()[:1] in _FORMULA_CHARS):
        text = "'" + text
    return text[:32767]


def _box(cell: Any) -> _Box | None:
    return None if cell is None else (float(cell[0]), float(cell[1]), float(cell[2]), float(cell[3]))


def _same(a: _Box | None, b: _Box | None) -> bool:
    return a is not None and b is not None and all(abs(x - y) <= 0.5 for x, y in zip(a, b))


def _fill_edges(starts: list[float | None], start_val: float, end_val: float) -> list[float]:
    edges: list[float | None] = [*starts, end_val]
    if edges[0] is None:
        edges[0] = start_val
    i = 0
    while i < len(edges) - 1:
        j = next(k for k in range(i + 1, len(edges)) if edges[k] is not None)
        lo, hi = float(edges[i]), float(edges[j])
        for k in range(i + 1, j):
            edges[k] = lo + (hi - lo) * (k - i) / (j - i)
        i = j
    return [float(v) for v in edges]


def write_table(ws: Any, table: Any, offset: int = 0) -> int:
    if not isinstance(offset, int) or isinstance(offset, bool) or offset < 0:
        raise ValueError("offset must be a non-negative integer")
    extracted = table.extract() or []
    rows = list(getattr(table, "rows", None) or [])
    nrows = max(len(extracted), len(rows))
    ncols = max([len(r) for r in extracted] + [len(getattr(r, "cells", None) or []) for r in rows], default=0)
    if nrows == 0 or ncols == 0:
        return offset
    texts = [[extracted[r][c] if r < len(extracted) and c < len(extracted[r]) else None for c in range(ncols)] for r in range(nrows)]
    boxes = [[_box(rows[r].cells[c]) if r < len(rows) and rows[r].cells and c < len(rows[r].cells) else None for c in range(ncols)] for r in range(nrows)]
    flat = [b for row in boxes for b in row if b is not None]
    tb = _box(getattr(table, "bbox", None))
    min_x, max_x = min((b[0] for b in flat), default=tb[0] if tb else 0.0), max((b[2] for b in flat), default=tb[2] if tb else float(ncols))
    min_y, max_y = min((b[1] for b in flat), default=tb[1] if tb else 0.0), max((b[3] for b in flat), default=tb[3] if tb else float(nrows))
    col_starts = [min((boxes[r][c][0] for r in range(nrows) if boxes[r][c] is not None and (c == 0 or not _same(boxes[r][c - 1], boxes[r][c]))), default=None) for c in range(ncols)]
    row_starts = [min((boxes[r][c][1] for c in range(ncols) if boxes[r][c] is not None and (r == 0 or not _same(boxes[r - 1][c], boxes[r][c]))), default=(float(rows[r].bbox[1]) if r < len(rows) and getattr(rows[r], "bbox", None) else None)) for r in range(nrows)]
    cx, ry = _fill_edges(col_starts, min_x, max_x), _fill_edges(row_starts, min_y, max_y)
    cmids, rmids = [(cx[c] + cx[c + 1]) / 2.0 for c in range(ncols)], [(ry[r] + ry[r + 1]) / 2.0 for r in range(nrows)]
    seen: set[tuple[int, int]] = set()
    for r in range(nrows):
        for c in range(ncols):
            if (r, c) in seen:
                continue
            b, r1, c1 = boxes[r][c], r, c
            if b is not None:
                while c1 + 1 < ncols and b[2] + 0.5 >= cmids[c1 + 1]:
                    if (r, c1 + 1) in seen or (boxes[r][c1 + 1] is not None and not _same(boxes[r][c1 + 1], b)):
                        break
                    c1 += 1
                while r1 + 1 < nrows and b[3] + 0.5 >= rmids[r1 + 1]:
                    if any((r1 + 1, cc) in seen or (boxes[r1 + 1][cc] is not None and not _same(boxes[r1 + 1][cc], b)) for cc in range(c, c1 + 1)):
                        break
                    r1 += 1
            val = next((texts[rr][cc] for rr in range(r, r1 + 1) for cc in range(c, c1 + 1) if texts[rr][cc] not in (None, "")), texts[r][c])
            ws.cell(row=offset + r + 1, column=c + 1, value=_safe_str(val))
            if r1 > r or c1 > c:
                ws.merge_cells(start_row=offset + r + 1, start_column=c + 1, end_row=offset + r1 + 1, end_column=c1 + 1)
            seen.update((rr, cc) for rr in range(r, r1 + 1) for cc in range(c, c1 + 1))
    return offset + nrows


def sanitize(doc: pymupdf.Document, terms: Iterable[str]) -> pymupdf.Document:
    if terms is None or isinstance(terms, (str, bytes)):
        raise ValueError("terms must be a non-empty iterable of strings")
    raw_terms = list(terms)
    if any(not isinstance(t, str) or not t.strip() for t in raw_terms):
        raise ValueError("terms must contain non-empty strings")
    unique_terms = list(dict.fromkeys(raw_terms))
    found: set[str] = set()
    page_hits: list[list[pymupdf.Rect]] = []
    for page in doc:
        hits: list[pymupdf.Rect] = []
        for term in unique_terms:
            if rects := [r for r in page.search_for(term) if not r.is_empty]:
                found.add(term)
                hits.extend(r * page.rotation_matrix for r in rects)
        page_hits.append(hits)
    if missing := [t for t in unique_terms if t not in found]:
        raise ValueError("存在未匹配的关键词，请逐页检查，未生成副本。")
    with pymupdf.open() as tmp:
        mat = pymupdf.Matrix(2.0, 2.0)
        for page, hits in zip(doc, page_hits):
            if page.rect.width <= 0 or page.rect.height <= 0:
                continue
            scale=min(2,5000/max(page.rect.width,page.rect.height))
            mat=pymupdf.Matrix(scale,scale)
            pix = page.get_pixmap(matrix=mat, colorspace=pymupdf.csRGB, alpha=False, annots=True)
            sx, sy = pix.width / page.rect.width, pix.height / page.rect.height
            for r in hits:
                x0, y0 = max(0, math.floor((r.x0 - page.rect.x0) * sx) - 1), max(0, math.floor((r.y0 - page.rect.y0) * sy) - 1)
                x1, y1 = min(pix.width, math.ceil((r.x1 - page.rect.x0) * sx) + 1), min(pix.height, math.ceil((r.y1 - page.rect.y0) * sy) + 1)
                if x1 > x0 and y1 > y0:
                    pix.set_rect(pymupdf.IRect(pix.x + x0, pix.y + y0, pix.x + x1, pix.y + y1), (0, 0, 0))
            out_page = tmp.new_page(width=page.rect.width, height=page.rect.height)
            out_page.insert_image(out_page.rect, pixmap=pix, keep_proportion=False)
        tmp.set_metadata({})
        tmp.del_xml_metadata()
        raw_pdf = tmp.tobytes(garbage=4, deflate=True)
    return pymupdf.open(stream=raw_pdf, filetype="pdf")
