import io
import pymupdf as fitz
from PIL import Image, ImageChops, ImageFilter


def _render_page(page, scale):
    mat = fitz.Matrix(scale, scale)
    pix = page.get_pixmap(matrix=mat, colorspace=fitz.csRGB, alpha=False)
    if pix.width <= 0 or pix.height <= 0:
        return Image.new("RGB", (1, 1), (255, 255, 255))
    return Image.frombytes("RGB", (pix.width, pix.height), pix.samples)


def _merge_overlapping_boxes(boxes):
    merged = list(boxes)
    changed = True
    while changed and len(merged) > 1:
        changed = False
        result = []
        for x0, y0, x1, y1 in merged:
            placed = False
            for idx, (rx0, ry0, rx1, ry1) in enumerate(result):
                if x0 <= rx1 and rx0 <= x1 and y0 <= ry1 and ry0 <= y1:
                    result[idx] = (min(x0, rx0), min(y0, ry0), max(x1, rx1), max(y1, ry1))
                    placed = True
                    changed = True
                    break
            if not placed:
                result.append((x0, y0, x1, y1))
        merged = result
    return merged


def _find_diff_regions(img_a, img_b, threshold=16, pad=4):
    w, h = img_a.size
    diff = ImageChops.difference(img_a, img_b)
    r, g, b = diff.split()
    diff_max = ImageChops.lighter(ImageChops.lighter(r, g), b)
    mask = diff_max.point(lambda v: 255 if v > threshold else 0, mode="L")
    if mask.getbbox() is None:
        return []

    cell = min(10, max(4, max(w, h) // 180))
    gw = (w + cell - 1) // cell
    gh = (h + cell - 1) // cell
    padded = Image.new("L", (gw * cell, gh * cell), 0)
    padded.paste(mask, (0, 0))
    resampling = getattr(Image, "Resampling", Image)
    coarse = padded.resize((gw, gh), resample=resampling.BOX)
    coarse = coarse.point(lambda v: 255 if v > 0 else 0, mode="L")
    dilated = coarse.filter(ImageFilter.MaxFilter(3)) if (gw >= 3 and gh >= 3) else coarse

    data = dilated.tobytes()
    visited = bytearray(gw * gh)
    boxes = []

    for idx, val in enumerate(data):
        if not val or visited[idx]:
            continue
        visited[idx] = 1
        stack = [idx]
        min_x = max_x = idx % gw
        min_y = max_y = idx // gw
        while stack:
            cur = stack.pop()
            cx = cur % gw
            cy = cur // gw
            if cx < min_x:
                min_x = cx
            elif cx > max_x:
                max_x = cx
            if cy < min_y:
                min_y = cy
            elif cy > max_y:
                max_y = cy
            for ny in (cy - 1, cy, cy + 1):
                if 0 <= ny < gh:
                    row_off = ny * gw
                    for nx in (cx - 1, cx, cx + 1):
                        if 0 <= nx < gw:
                            nidx = row_off + nx
                            if data[nidx] and not visited[nidx]:
                                visited[nidx] = 1
                                stack.append(nidx)

        px0 = min_x * cell
        py0 = min_y * cell
        px1 = min((max_x + 1) * cell, w)
        py1 = min((max_y + 1) * cell, h)
        sub_bbox = mask.crop((px0, py0, px1, py1)).getbbox()
        if sub_bbox is not None:
            bx0 = max(0, px0 + sub_bbox[0] - pad)
            by0 = max(0, py0 + sub_bbox[1] - pad)
            bx1 = min(w, px0 + sub_bbox[2] + pad)
            by1 = min(h, py0 + sub_bbox[3] + pad)
            boxes.append((bx0, by0, bx1, by1))

    return _merge_overlapping_boxes(boxes)


def _fit_fontsize(text, max_width, max_size, min_size=5.0):
    size = max_size
    if not text or max_width <= 0:
        return size
    length = fitz.get_text_length(text, fontname="helv", fontsize=size)
    if length > max_width and length > 0:
        size = max(min_size, size * (max_width / length) * 0.96)
    return size


def _format_page_label(side_name, page, index, total, show_size=False):
    if page is None:
        return f"{side_name} - Page {index + 1} (missing)"
    parts = [f"{side_name} - Page {index + 1}/{total}"]
    raw_label = ""
    if hasattr(page, "get_label"):
        try:
            raw_label = (page.get_label() or "").strip()
        except Exception:
            raw_label = ""
    if raw_label and raw_label != str(index + 1):
        safe_label = raw_label.encode("ascii", "replace").decode("ascii")
        parts.append(f"[{safe_label}]")
    if show_size:
        parts.append(f"({page.rect.width:.0f}x{page.rect.height:.0f} pt)")
    return " ".join(parts)


def _place_page(out_page, target_rect, src_doc, pno, fallback_img):
    src_page = src_doc[pno]
    has_annots = (
        getattr(src_page, "first_annot", None) is not None
        or getattr(src_page, "first_widget", None) is not None
    )
    if not has_annots:
        try:
            out_page.show_pdf_page(target_rect, src_doc, pno)
            return
        except Exception:
            pass
    if fallback_img is not None:
        buf = io.BytesIO()
        fallback_img.save(buf, format="PNG")
        out_page.insert_image(target_rect, stream=buf.getvalue())


def visual_compare(
    a,
    b,
    dpi=150.0,
    max_dim=1600,
    threshold=16,
    pad=4,
    label_a="Document A",
    label_b="Document B",
):
    if not isinstance(a, fitz.Document) or not isinstance(b, fitz.Document):
        raise TypeError("a and b must be open fitz.Document instances")
    if a.is_closed or b.is_closed:
        raise ValueError("Input PDF documents must be open")

    out = fitz.open()
    len_a = len(a)
    len_b = len(b)
    total_pages = max(len_a, len_b)
    if total_pages == 0:
        return out

    base_scale = max(float(dpi), 1.0) / 72.0
    max_px = max(int(max_dim), 64)

    for idx in range(total_pages):
        page_a = a[idx] if idx < len_a else None
        page_b = b[idx] if idx < len_b else None

        wa = max(float(page_a.rect.width), 1.0) if page_a is not None else 0.0
        ha = max(float(page_a.rect.height), 1.0) if page_a is not None else 0.0
        wb = max(float(page_b.rect.width), 1.0) if page_b is not None else 0.0
        hb = max(float(page_b.rect.height), 1.0) if page_b is not None else 0.0

        slot_w = max(wa, wb, 1.0)
        slot_h = max(ha, hb, 1.0)
        size_mismatch = (
            page_a is not None
            and page_b is not None
            and (abs(wa - wb) > 0.5 or abs(ha - hb) > 0.5)
        )

        scale = min(base_scale, max_px / max(slot_w, slot_h))
        img_a = _render_page(page_a, scale) if page_a is not None else None
        img_b = _render_page(page_b, scale) if page_b is not None else None

        diff_rects_pt = []
        if page_a is not None and page_b is not None:
            canvas_w = max(img_a.width, img_b.width, 1)
            canvas_h = max(img_a.height, img_b.height, 1)
            canvas_a = Image.new("RGB", (canvas_w, canvas_h), (255, 255, 255))
            canvas_a.paste(img_a, (0, 0))
            canvas_b = Image.new("RGB", (canvas_w, canvas_h), (255, 255, 255))
            canvas_b.paste(img_b, (0, 0))
            pixel_boxes = _find_diff_regions(canvas_a, canvas_b, threshold=threshold, pad=pad)
            for px0, py0, px1, py1 in pixel_boxes:
                rx0 = max(0.0, min(slot_w, px0 / scale))
                ry0 = max(0.0, min(slot_h, py0 / scale))
                rx1 = max(0.0, min(slot_w, px1 / scale))
                ry1 = max(0.0, min(slot_h, py1 / scale))
                if rx1 > rx0 and ry1 > ry0:
                    diff_rects_pt.append((rx0, ry0, rx1, ry1))

        base_dim = min(slot_w, slot_h)
        margin = max(8.0, min(24.0, base_dim * 0.03))
        gap = max(8.0, min(24.0, base_dim * 0.03))
        font_size = max(7.0, min(13.0, slot_w * 0.022))
        header_h = max(18.0, font_size * 2.0)

        out_w = margin + slot_w + gap + slot_w + margin
        out_h = margin + header_h + slot_h + margin
        out_page = out.new_page(width=out_w, height=out_h)

        left_x = margin
        right_x = margin + slot_w + gap
        slot_y = margin + header_h

        left_slot = fitz.Rect(left_x, slot_y, left_x + slot_w, slot_y + slot_h)
        right_slot = fitz.Rect(right_x, slot_y, right_x + slot_w, slot_y + slot_h)

        bg = out_page.new_shape()
        bg.draw_rect(out_page.rect)
        bg.finish(fill=(0.95, 0.95, 0.96), color=None)

        if page_a is not None:
            rect_a = fitz.Rect(left_x, slot_y, left_x + wa, slot_y + ha)
            if size_mismatch and (wa < slot_w or ha < slot_h):
                bg.draw_rect(left_slot)
                bg.finish(fill=(0.91, 0.91, 0.93), color=(0.78, 0.78, 0.80), width=0.5, dashes="[3 3] 0")
            bg.draw_rect(rect_a)
            bg.finish(fill=(1.0, 1.0, 1.0), color=None)
        else:
            rect_a = None
            bg.draw_rect(left_slot)
            bg.finish(fill=(0.92, 0.92, 0.94), color=(0.75, 0.75, 0.78), width=0.75, dashes="[4 4] 0")

        if page_b is not None:
            rect_b = fitz.Rect(right_x, slot_y, right_x + wb, slot_y + hb)
            if size_mismatch and (wb < slot_w or hb < slot_h):
                bg.draw_rect(right_slot)
                bg.finish(fill=(0.91, 0.91, 0.93), color=(0.78, 0.78, 0.80), width=0.5, dashes="[3 3] 0")
            bg.draw_rect(rect_b)
            bg.finish(fill=(1.0, 1.0, 1.0), color=None)
        else:
            rect_b = None
            bg.draw_rect(right_slot)
            bg.finish(fill=(0.92, 0.92, 0.94), color=(0.75, 0.75, 0.78), width=0.75, dashes="[4 4] 0")

        bg.commit(overlay=False)

        if page_a is not None:
            _place_page(out_page, rect_a, a, idx, img_a)
        if page_b is not None:
            _place_page(out_page, rect_b, b, idx, img_b)

        overlay = out_page.new_shape()
        if page_a is not None and page_b is not None:
            for rx0, ry0, rx1, ry1 in diff_rects_pt:
                overlay.draw_rect(fitz.Rect(left_x + rx0, slot_y + ry0, left_x + rx1, slot_y + ry1))
                overlay.draw_rect(fitz.Rect(right_x + rx0, slot_y + ry0, right_x + rx1, slot_y + ry1))
            if diff_rects_pt:
                overlay.finish(
                    fill=(1.0, 0.0, 0.0),
                    color=(0.85, 0.0, 0.0),
                    width=0.75,
                    fill_opacity=0.25,
                    stroke_opacity=0.70,
                )
        elif page_a is not None:
            overlay.draw_rect(rect_a)
            overlay.finish(
                fill=(1.0, 0.0, 0.0),
                color=(0.85, 0.0, 0.0),
                width=1.0,
                fill_opacity=0.22,
                stroke_opacity=0.75,
            )
        elif page_b is not None:
            overlay.draw_rect(rect_b)
            overlay.finish(
                fill=(1.0, 0.0, 0.0),
                color=(0.85, 0.0, 0.0),
                width=1.0,
                fill_opacity=0.22,
                stroke_opacity=0.75,
            )

        if rect_a is not None:
            overlay.draw_rect(rect_a)
        if rect_b is not None:
            overlay.draw_rect(rect_b)
        if rect_a is not None or rect_b is not None:
            overlay.finish(fill=None, color=(0.70, 0.70, 0.74), width=0.6)
        overlay.commit(overlay=True)

        missing_text = "Missing page"
        if page_a is None:
            ms = _fit_fontsize(missing_text, slot_w * 0.7, max(font_size * 1.2, 9.0))
            mw = fitz.get_text_length(missing_text, fontname="helv", fontsize=ms)
            out_page.insert_text(
                fitz.Point(left_x + (slot_w - mw) / 2.0, slot_y + slot_h / 2.0 + ms * 0.35),
                missing_text,
                fontsize=ms,
                fontname="helv",
                color=(0.48, 0.48, 0.52),
            )
        if page_b is None:
            ms = _fit_fontsize(missing_text, slot_w * 0.7, max(font_size * 1.2, 9.0))
            mw = fitz.get_text_length(missing_text, fontname="helv", fontsize=ms)
            out_page.insert_text(
                fitz.Point(right_x + (slot_w - mw) / 2.0, slot_y + slot_h / 2.0 + ms * 0.35),
                missing_text,
                fontsize=ms,
                fontname="helv",
                color=(0.48, 0.48, 0.52),
            )

        if page_a is None:
            status_text = "ADDED"
            status_color = (0.78, 0.08, 0.08)
        elif page_b is None:
            status_text = "REMOVED"
            status_color = (0.78, 0.08, 0.08)
        elif not diff_rects_pt:
            status_text = "IDENTICAL"
            status_color = (0.18, 0.48, 0.22)
        elif len(diff_rects_pt) == 1:
            status_text = "1 CHANGE"
            status_color = (0.78, 0.08, 0.08)
        else:
            status_text = f"{len(diff_rects_pt)} CHANGES"
            status_color = (0.78, 0.08, 0.08)

        text_a = _format_page_label(label_a, page_a, idx, len_a, show_size=size_mismatch)
        text_b = _format_page_label(label_b, page_b, idx, len_b, show_size=size_mismatch)

        baseline_y = margin + header_h - max(4.0, font_size * 0.45)
        fs_a = _fit_fontsize(text_a, max(10.0, slot_w - 4.0), font_size)
        out_page.insert_text(
            fitz.Point(left_x, baseline_y),
            text_a,
            fontsize=fs_a,
            fontname="helv",
            color=(0.15, 0.15, 0.18),
        )

        fs_status = _fit_fontsize(status_text, max(10.0, slot_w * 0.35), font_size)
        status_w = fitz.get_text_length(status_text, fontname="helv", fontsize=fs_status)
        fs_b = _fit_fontsize(text_b, max(10.0, slot_w - status_w - 10.0), font_size)
        out_page.insert_text(
            fitz.Point(right_x, baseline_y),
            text_b,
            fontsize=fs_b,
            fontname="helv",
            color=(0.15, 0.15, 0.18),
        )
        out_page.insert_text(
            fitz.Point(right_x + slot_w - status_w, baseline_y),
            status_text,
            fontsize=fs_status,
            fontname="helv",
            color=status_color,
        )

    if len(out) > 0 and hasattr(out, "set_page_labels"):
        out.set_page_labels([{"startpage": 0, "style": "D", "firstpagenum": 1}])

    return out
