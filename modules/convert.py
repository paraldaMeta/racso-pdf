"""Conversion subsystem for Racso PDF (macOS).

Provides two public entry points:
- ``import_files(paths, out)``: converts Office/text files via headless
  LibreOffice (isolated temporary profile), converts images via Pillow,
  accepts existing PDFs, and merges all pages in input order via PyMuPDF.
- ``export_pdf(src, out)``: exports a PDF to ``.docx`` (editable text and
  images), ``.xlsx`` (detected tables with spatial/text fallback), ``.pptx``
  (full-page slides), or ``.png`` (first page at ``out`` plus numbered sibling
  PNGs for subsequent pages).

Safety guarantees:
- Never uses ``shell=True``.
- Never overwrites an existing destination file or directory.
- Never performs network access.
"""

from __future__ import annotations

import errno
import io
import math
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any, Sequence

__all__ = ["import_files", "export_pdf"]

# Supported file extensions for import_files()
_PDF_EXTENSIONS = frozenset({".pdf"})

_IMAGE_EXTENSIONS = frozenset({
    ".avif",
    ".bmp",
    ".dib",
    ".gif",
    ".heic",
    ".heif",
    ".ico",
    ".j2k",
    ".jp2",
    ".jpeg",
    ".jpg",
    ".pbm",
    ".pcx",
    ".pgm",
    ".png",
    ".pnm",
    ".ppm",
    ".sgi",
    ".tga",
    ".tif",
    ".tiff",
    ".webp",
    ".xbm",
})

_OFFICE_EXTENSIONS = frozenset({
    # Word & text documents
    ".abw",
    ".cwk",
    ".doc",
    ".docm",
    ".docx",
    ".dot",
    ".dotm",
    ".dotx",
    ".fodt",
    ".odt",
    ".ott",
    ".pages",
    ".rtf",
    ".sdw",
    ".sxw",
    ".txt",
    ".wpd",
    ".wps",
    ".wri",
    # Spreadsheets
    ".csv",
    ".dbf",
    ".dif",
    ".fods",
    ".numbers",
    ".ods",
    ".ots",
    ".sdc",
    ".slk",
    ".sxc",
    ".tsv",
    ".xls",
    ".xlsb",
    ".xlsm",
    ".xlsx",
    ".xlt",
    ".xltm",
    ".xltx",
    # Presentations
    ".fodp",
    ".key",
    ".odp",
    ".otp",
    ".pot",
    ".potm",
    ".potx",
    ".pps",
    ".ppsx",
    ".ppt",
    ".pptm",
    ".pptx",
    ".sdd",
    ".sxi",
    # Drawings, formulas & other Office formats
    ".fodg",
    ".odf",
    ".odg",
    ".otg",
    ".pub",
    ".vdx",
    ".vsd",
    ".vsdx",
})

_EXPORT_EXTENSIONS = frozenset({".docx", ".xlsx", ".pptx", ".png"})

_SOFFICE_TIMEOUT_SECONDS = 180
_DEFAULT_RENDER_DPI = 150
_MAX_RENDER_PIXELS = 4096
_PPTX_MAX_INCHES = 56.0
_EMU_PER_INCH = 914400

# XML 1.0 illegal control characters (excluding \t, \n, \r)
_XML_ILLEGAL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x84\x86-\x9f]")
# Subset font prefix like "ABCDEE+Helvetica-Bold"
_FONT_SUBSET_PREFIX_RE = re.compile(r"^[A-Z]{6}\+")
# Plain integer or decimal number without leading zeros (e.g., 42, -3.14, 0, 0.5)
_PLAIN_INT_RE = re.compile(r"^-?(?:0|[1-9]\d*)$")
_PLAIN_FLOAT_RE = re.compile(r"^-?(?:0|[1-9]\d*)\.\d+$")


# ---------------------------------------------------------------------------
# Filesystem & safety helpers
# ---------------------------------------------------------------------------


def _ensure_not_exists(path: Path) -> None:
    """Raise FileExistsError if *path* already exists (including symlinks)."""
    if os.path.lexists(str(path)):
        raise FileExistsError(f"Destination already exists and will not be overwritten: {path}")


def _make_temp_file(parent: Path, suffix: str = "") -> Path:
    """Create a unique temporary file in *parent* and return its Path."""
    parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=".racsopdf_tmp_", suffix=suffix, dir=str(parent))
    os.close(fd)
    return Path(tmp_name)


def _commit_file_no_overwrite(tmp_path: Path, dest_path: Path) -> None:
    """Atomically publish *tmp_path* to *dest_path* without ever overwriting.

    Uses ``os.link`` + ``os.unlink`` so an existing destination always raises
    ``FileExistsError``. Falls back to exclusive creation (``O_CREAT | O_EXCL``)
    if hard links are unsupported on the destination filesystem.
    """
    _ensure_not_exists(dest_path)
    try:
        try:
            os.link(str(tmp_path), str(dest_path))
            os.unlink(str(tmp_path))
            return
        except FileExistsError:
            raise FileExistsError(
                f"Destination already exists and will not be overwritten: {dest_path}"
            ) from None
        except OSError as exc:
            if exc.errno not in (
                errno.EXDEV,
                errno.EPERM,
                errno.ENOTSUP,
                errno.EACCES,
                errno.EINVAL,
                getattr(errno, "EOPNOTSUPP", errno.ENOTSUP),
            ):
                raise

        # Fallback for filesystems without hard links (e.g., exFAT/FAT32)
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
        fd = os.open(str(dest_path), flags, 0o644)
        try:
            with os.fdopen(fd, "wb") as dst_file, open(tmp_path, "rb") as src_file:
                shutil.copyfileobj(src_file, dst_file)
        except Exception:
            try:
                os.unlink(str(dest_path))
            except OSError:
                pass
            raise
        os.unlink(str(tmp_path))
    finally:
        if os.path.lexists(str(tmp_path)):
            try:
                os.unlink(str(tmp_path))
            except OSError:
                pass


def _validate_input_file(path: Path) -> Path:
    """Verify *path* exists and is a regular file."""
    if not path.exists():
        raise FileNotFoundError(f"Input file not found: {path}")
    if not path.is_file():
        raise IsADirectoryError(f"Input path is not a regular file: {path}")
    return path


def _sanitize_xml_text(text: str) -> str:
    """Strip characters disallowed in XML 1.0 (docx/xlsx)."""
    if not text:
        return ""
    return _XML_ILLEGAL_RE.sub("", text)


def _open_pdf(src_path: Path) -> Any:
    """Open and validate a readable PDF document via PyMuPDF."""
    import pymupdf as fitz

    doc = fitz.open(str(src_path))
    try:
        if doc.is_encrypted and not doc.authenticate(""):
            raise ValueError(f"PDF is password-protected and cannot be opened: {src_path}")
        if not doc.is_pdf:
            raise ValueError(f"Input file is not a valid PDF: {src_path}")
        return doc
    except Exception:
        doc.close()
        raise


def _compute_render_scale(page_width_pt: float, page_height_pt: float, dpi: int = _DEFAULT_RENDER_DPI) -> float:
    """Return a PyMuPDF zoom factor for *dpi*, capped to avoid extreme memory use."""
    scale = dpi / 72.0
    max_pt = max(page_width_pt, page_height_pt, 1.0)
    if max_pt * scale > _MAX_RENDER_PIXELS:
        scale = _MAX_RENDER_PIXELS / max_pt
    return max(scale, 0.1)


# ---------------------------------------------------------------------------
# Import subsystem: import_files(paths, out)
# ---------------------------------------------------------------------------


def _find_soffice() -> str:
    """Locate the LibreOffice ``soffice`` binary on macOS / PATH."""
    for name in ("soffice", "libreoffice"):
        found = shutil.which(name)
        if found:
            return found

    mac_candidates = [
        Path("/Applications/LibreOffice.app/Contents/MacOS/soffice"),
        Path.home() / "Applications" / "LibreOffice.app" / "Contents" / "MacOS" / "soffice",
        Path("/opt/homebrew/bin/soffice"),
        Path("/usr/local/bin/soffice"),
    ]
    for candidate in mac_candidates:
        if candidate.is_file() and os.access(str(candidate), os.X_OK):
            return str(candidate)

    raise FileNotFoundError(
        "LibreOffice (soffice) executable was not found in PATH or /Applications/LibreOffice.app."
    )


def _convert_office_to_pdf(
    src_path: Path,
    work_dir: Path,
    profile_dir: Path,
    soffice_bin: str,
) -> Path:
    """Convert a single Office/text file to PDF via headless LibreOffice."""
    out_dir = work_dir / "pdf_out"
    out_dir.mkdir(parents=True, exist_ok=True)
    xdg_config = work_dir / "xdg_config"
    xdg_cache = work_dir / "xdg_cache"
    xdg_config.mkdir(parents=True, exist_ok=True)
    xdg_cache.mkdir(parents=True, exist_ok=True)

    profile_dir.mkdir(parents=True, exist_ok=True)
    profile_uri = profile_dir.resolve().as_uri()
    resolved_src = src_path.resolve()

    env = os.environ.copy()
    env["XDG_CONFIG_HOME"] = str(xdg_config)
    env["XDG_CACHE_HOME"] = str(xdg_cache)

    cmd = [
        soffice_bin,
        "--headless",
        "--nologo",
        "--nodefault",
        "--nofirststartwizard",
        "--norestore",
        f"-env:UserInstallation={profile_uri}",
        "--convert-to",
        "pdf",
        "--outdir",
        str(out_dir),
        str(resolved_src),
    ]

    result = subprocess.run(
        cmd,
        shell=False,
        env=env,
        capture_output=True,
        text=True,
        timeout=_SOFFICE_TIMEOUT_SECONDS,
        check=False,
    )

    if result.returncode != 0:
        details = (result.stderr or result.stdout or "").strip()
        raise RuntimeError(
            f"LibreOffice failed to convert {src_path.name} (exit {result.returncode}): {details}"
        )

    expected = out_dir / f"{src_path.stem}.pdf"
    if expected.is_file():
        return expected

    generated = sorted(out_dir.glob("*.pdf"))
    if len(generated) == 1:
        return generated[0]

    details = (result.stderr or result.stdout or "").strip()
    raise RuntimeError(
        f"LibreOffice did not produce a PDF for {src_path.name}: {details}"
    )


def _normalize_pil_frame_to_rgb(frame: Any) -> Any:
    """Convert any PIL Image frame cleanly to an RGB image (white matte for alpha)."""
    from PIL import Image, ImageOps

    img = ImageOps.exif_transpose(frame)

    if img.mode in ("I;16", "I;16B", "I;16L", "I;16N"):
        img = img.point(lambda value: value * (1.0 / 256.0)).convert("L")
    elif img.mode == "F":
        img = img.convert("L")

    has_transparency = (
        img.mode in ("RGBA", "LA", "PA")
        or (img.mode == "P" and "transparency" in img.info)
    )
    if has_transparency:
        rgba = img.convert("RGBA")
        background = Image.new("RGB", rgba.size, (255, 255, 255))
        background.paste(rgba, mask=rgba.getchannel("A"))
        return background

    if img.mode == "RGB":
        return img.copy()
    return img.convert("RGB")


def _extract_image_dpi(img: Any) -> float:
    """Return a sane numeric DPI from PIL image metadata, defaulting to 100.0."""
    dpi_info = img.info.get("dpi")
    if isinstance(dpi_info, (tuple, list)) and len(dpi_info) >= 1:
        try:
            dpi_x = float(dpi_info[0])
            if math.isfinite(dpi_x) and 36.0 <= dpi_x <= 1200.0:
                return dpi_x
        except (TypeError, ValueError):
            pass
    return 100.0


def _convert_image_to_pdf(src_path: Path, dest_pdf: Path) -> Path:
    """Convert a single- or multi-frame raster image to PDF via Pillow."""
    from PIL import Image, ImageSequence

    with Image.open(str(src_path)) as img:
        dpi = _extract_image_dpi(img)
        frames = [_normalize_pil_frame_to_rgb(frame) for frame in ImageSequence.Iterator(img)]

    if not frames:
        raise ValueError(f"Image contains no readable frames: {src_path}")

    try:
        first, rest = frames[0], frames[1:]
        first.save(
            str(dest_pdf),
            format="PDF",
            resolution=dpi,
            save_all=bool(rest),
            append_images=rest,
        )
    finally:
        for frame in frames:
            try:
                frame.close()
            except Exception:
                pass

    return dest_pdf


def import_files(paths: list[str], out: str) -> str:
    """Convert Office/text files and images to PDF and merge them in order.

    Args:
        paths: Ordered list of input file paths (Office documents, plain text,
            images, or existing PDFs).
        out: Destination PDF path. Must not already exist.

    Returns:
        The destination path as a string.
    """
    import pymupdf as fitz

    if isinstance(paths, (str, bytes, os.PathLike)):
        raise TypeError("paths must be a list of file paths, not a single path string")
    if not isinstance(paths, Sequence) or len(paths) == 0:
        raise ValueError("paths must be a non-empty list of file paths")

    out_path = Path(out)
    _ensure_not_exists(out_path)

    # Validate every input upfront before running conversions.
    validated: list[tuple[Path, str]] = []
    needs_soffice = False
    for raw_path in paths:
        src_path = _validate_input_file(Path(raw_path))
        ext = src_path.suffix.lower()
        if ext in _PDF_EXTENSIONS:
            kind = "pdf"
        elif ext in _IMAGE_EXTENSIONS:
            kind = "image"
        elif ext in _OFFICE_EXTENSIONS:
            kind = "office"
            needs_soffice = True
        else:
            raise ValueError(f"Unsupported input file format ({ext or '<none>'}): {src_path}")
        validated.append((src_path, kind))

    soffice_bin = _find_soffice() if needs_soffice else ""

    with tempfile.TemporaryDirectory(prefix="racsopdf_import_") as tmp_dir_str:
        tmp_root = Path(tmp_dir_str)
        lo_profile_dir = tmp_root / "lo_profile"
        pdf_parts: list[Path] = []

        for idx, (src_path, kind) in enumerate(validated):
            if kind == "pdf":
                # Validate upfront so password-protected/corrupt PDFs fail cleanly.
                with _open_pdf(src_path):
                    pass
                pdf_parts.append(src_path)
            elif kind == "image":
                img_pdf = tmp_root / f"img_{idx:04d}.pdf"
                pdf_parts.append(_convert_image_to_pdf(src_path, img_pdf))
            else:
                item_work = tmp_root / f"office_{idx:04d}"
                item_work.mkdir(parents=True, exist_ok=True)
                pdf_parts.append(
                    _convert_office_to_pdf(src_path, item_work, lo_profile_dir, soffice_bin)
                )

        tmp_out = _make_temp_file(out_path.parent, suffix=".pdf")
        try:
            with fitz.open() as merged:
                for part_path in pdf_parts:
                    with fitz.open(str(part_path)) as part_doc:
                        if part_doc.page_count > 0:
                            merged.insert_pdf(part_doc)
                if merged.page_count == 0:
                    raise RuntimeError("No pages were produced from the input files.")
                merged.save(str(tmp_out), garbage=4, deflate=True)

            _commit_file_no_overwrite(tmp_out, out_path)
        except Exception:
            if os.path.lexists(str(tmp_out)):
                try:
                    os.unlink(str(tmp_out))
                except OSError:
                    pass
            raise

    return str(out_path)


# ---------------------------------------------------------------------------
# Export subsystem: export_pdf(src, out)
# ---------------------------------------------------------------------------


def _configure_docx_section(section: Any, page_width_pt: float, page_height_pt: float) -> tuple[float, float]:
    """Configure a python-docx section to match PDF page size and return usable (w, h) in inches."""
    from docx.enum.section import WD_ORIENT
    from docx.shared import Inches

    width_in = max(page_width_pt / 72.0, 1.0)
    height_in = max(page_height_pt / 72.0, 1.0)
    # Word OOXML section dimension limit is 22 inches.
    if max(width_in, height_in) > 22.0:
        factor = 22.0 / max(width_in, height_in)
        width_in *= factor
        height_in *= factor

    section.orientation = WD_ORIENT.LANDSCAPE if width_in > height_in else WD_ORIENT.PORTRAIT
    section.page_width = Inches(width_in)
    section.page_height = Inches(height_in)

    margin_x = min(0.75, width_in * 0.1)
    margin_y = min(0.75, height_in * 0.1)
    section.left_margin = Inches(margin_x)
    section.right_margin = Inches(margin_x)
    section.top_margin = Inches(margin_y)
    section.bottom_margin = Inches(margin_y)

    usable_w = max(width_in - 2.0 * margin_x, 0.5)
    usable_h = max(height_in - 2.0 * margin_y, 0.5)
    return usable_w, usable_h


def _decode_pdf_image_block_to_png(page: Any, block: dict[str, Any]) -> bytes | None:
    """Convert a PyMuPDF image block into clean PNG bytes for python-docx."""
    import pymupdf as fitz
    from PIL import Image

    raw_bytes = block.get("image")
    mask_bytes = block.get("mask")

    if raw_bytes:
        try:
            with Image.open(io.BytesIO(raw_bytes)) as img:
                if mask_bytes:
                    try:
                        with Image.open(io.BytesIO(mask_bytes)) as mask_img:
                            mask_l = mask_img.convert("L")
                            if mask_l.size != img.size:
                                mask_l = mask_l.resize(img.size)
                            rgba = img.convert("RGBA")
                            rgba.putalpha(mask_l)
                            out_buf = io.BytesIO()
                            rgba.save(out_buf, format="PNG")
                            return out_buf.getvalue()
                    except Exception:
                        pass

                converted = img.convert("RGBA") if img.mode in ("RGBA", "LA", "PA") else img.convert("RGB")
                out_buf = io.BytesIO()
                converted.save(out_buf, format="PNG")
                return out_buf.getvalue()
        except Exception:
            pass

    # Fallback: crop the image region directly from the rendered page.
    bbox = block.get("bbox")
    if bbox and len(bbox) == 4:
        clip = fitz.Rect(bbox) & page.rect
        if not clip.is_empty and clip.width >= 1.0 and clip.height >= 1.0:
            scale = _compute_render_scale(clip.width, clip.height, dpi=_DEFAULT_RENDER_DPI)
            pix = page.get_pixmap(matrix=fitz.Matrix(scale, scale), clip=clip, alpha=False)
            return pix.tobytes("png")

    return None


def _needs_space_between(prev_text: str, next_text: str) -> bool:
    """Heuristic for inserting a space when joining consecutive PDF lines."""
    if not prev_text or not next_text:
        return False
    last_ch = prev_text[-1]
    first_ch = next_text[0]
    if last_ch.isspace() or first_ch.isspace():
        return False
    if last_ch == "-":
        return False
    # Do not insert spaces between CJK characters.
    if "\u4e00" <= last_ch <= "\u9fff" and "\u4e00" <= first_ch <= "\u9fff":
        return False
    return True


def _clean_font_name(raw_font: str) -> str:
    """Strip PDF subset tags and style suffixes from a font name."""
    name = _FONT_SUBSET_PREFIX_RE.sub("", raw_font or "").strip()
    if "," in name:
        name = name.split(",", 1)[0].strip()
    return name


def _add_text_block_to_docx(word_doc: Any, block: dict[str, Any], page_width_pt: float) -> bool:
    """Emit editable Word paragraph(s) for a PyMuPDF text block. Returns True if text was added."""
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.shared import Pt, RGBColor

    lines = block.get("lines") or []
    if not lines:
        return False

    # Group lines within the block into paragraphs when there is a large vertical gap.
    para_groups: list[list[dict[str, Any]]] = []
    current_group: list[dict[str, Any]] = []
    prev_y1: float | None = None
    prev_h: float = 0.0

    for line in lines:
        spans = line.get("spans") or []
        line_text = "".join(_sanitize_xml_text(s.get("text", "")) for s in spans)
        if not line_text.strip():
            continue
        bbox = line.get("bbox", (0.0, 0.0, 0.0, 0.0))
        y0, y1 = float(bbox[1]), float(bbox[3])
        line_h = max(y1 - y0, 1.0)

        if current_group and prev_y1 is not None and (y0 - prev_y1) > max(prev_h * 0.85, 8.0):
            para_groups.append(current_group)
            current_group = []

        current_group.append(line)
        prev_y1 = y1
        prev_h = line_h

    if current_group:
        para_groups.append(current_group)

    if not para_groups:
        return False

    for group in para_groups:
        paragraph = word_doc.add_paragraph()
        paragraph.paragraph_format.space_before = Pt(0)
        paragraph.paragraph_format.space_after = Pt(4)

        # Detect clearly centered single/short blocks.
        gx0 = min(float(ln["bbox"][0]) for ln in group)
        gx1 = max(float(ln["bbox"][2]) for ln in group)
        g_width = gx1 - gx0
        g_center = (gx0 + gx1) / 2.0
        if (
            page_width_pt > 0
            and g_width < page_width_pt * 0.72
            and gx0 > page_width_pt * 0.14
            and abs(g_center - page_width_pt / 2.0) <= 18.0
        ):
            paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER

        prev_emitted = ""
        for line in group:
            spans = line.get("spans") or []
            line_clean_first = ""
            for sp in spans:
                txt = _sanitize_xml_text(sp.get("text", ""))
                if txt:
                    line_clean_first = txt
                    break
            if prev_emitted and _needs_space_between(prev_emitted, line_clean_first):
                paragraph.add_run(" ")

            for span in spans:
                text = _sanitize_xml_text(span.get("text", ""))
                if not text:
                    continue
                run = paragraph.add_run(text)

                flags = int(span.get("flags", 0))
                font_raw = str(span.get("font", ""))
                font_lower = font_raw.lower()

                is_bold = bool(flags & 16) or ("bold" in font_lower) or ("black" in font_lower)
                is_italic = bool(flags & 2) or ("italic" in font_lower) or ("oblique" in font_lower)
                if is_bold:
                    run.bold = True
                if is_italic:
                    run.italic = True

                size = span.get("size")
                if isinstance(size, (int, float)) and math.isfinite(size):
                    clamped_size = min(max(float(size), 4.0), 144.0)
                    run.font.size = Pt(round(clamped_size, 1))

                font_name = _clean_font_name(font_raw)
                if font_name:
                    run.font.name = font_name

                color = span.get("color")
                if isinstance(color, int) and 0 <= color <= 0xFFFFFF:
                    r = (color >> 16) & 0xFF
                    g = (color >> 8) & 0xFF
                    b = color & 0xFF
                    run.font.color.rgb = RGBColor(r, g, b)

                prev_emitted = text

    return True


def _add_image_to_docx(
    word_doc: Any,
    png_bytes: bytes,
    bbox_w_pt: float,
    bbox_h_pt: float,
    usable_w_in: float,
    usable_h_in: float,
) -> None:
    """Insert a PNG image into a Word document scaled safely within page margins."""
    from docx.shared import Inches

    target_w = max(bbox_w_pt / 72.0, 0.1)
    target_h = max(bbox_h_pt / 72.0, 0.1)

    scale = min(1.0, usable_w_in / target_w, usable_h_in / target_h)
    final_w = max(target_w * scale, 0.1)

    paragraph = word_doc.add_paragraph()
    run = paragraph.add_run()
    run.add_picture(io.BytesIO(png_bytes), width=Inches(final_w))


def _export_docx(pdf_doc: Any, out_path: Path) -> None:
    """Export PDF pages to an editable Word (.docx) document with text and images."""
    import docx
    import pymupdf as fitz
    from docx.enum.section import WD_SECTION

    word_doc = docx.Document()
    first_rect = pdf_doc[0].rect
    usable_w, usable_h = _configure_docx_section(word_doc.sections[0], first_rect.width, first_rect.height)
    prev_w, prev_h = first_rect.width, first_rect.height

    for page_idx, page in enumerate(pdf_doc):
        rect = page.rect
        if page_idx > 0:
            if abs(rect.width - prev_w) > 10.0 or abs(rect.height - prev_h) > 10.0:
                section = word_doc.add_section(WD_SECTION.NEW_PAGE)
                usable_w, usable_h = _configure_docx_section(section, rect.width, rect.height)
            else:
                word_doc.add_page_break()
            prev_w, prev_h = rect.width, rect.height

        page_dict = page.get_text("dict", sort=True)
        blocks = page_dict.get("blocks") or []
        blocks.sort(key=lambda b: (round(float(b["bbox"][1]), 1), round(float(b["bbox"][0]), 1)))

        page_has_content = False
        for block in blocks:
            btype = block.get("type")
            if btype == 0:
                if _add_text_block_to_docx(word_doc, block, rect.width):
                    page_has_content = True
            elif btype == 1:
                png_bytes = _decode_pdf_image_block_to_png(page, block)
                if png_bytes:
                    bx0, by0, bx1, by1 = block.get("bbox", (0.0, 0.0, rect.width, rect.height))
                    _add_image_to_docx(
                        word_doc,
                        png_bytes,
                        max(float(bx1) - float(bx0), 1.0),
                        max(float(by1) - float(by0), 1.0),
                        usable_w,
                        usable_h,
                    )
                    page_has_content = True

        # Fallback for purely vector/drawing pages with no text or raster image blocks.
        if not page_has_content and rect.width > 0 and rect.height > 0:
            scale = _compute_render_scale(rect.width, rect.height, dpi=_DEFAULT_RENDER_DPI)
            pix = page.get_pixmap(matrix=fitz.Matrix(scale, scale), alpha=False)
            _add_image_to_docx(
                word_doc,
                pix.tobytes("png"),
                rect.width,
                rect.height,
                usable_w,
                usable_h,
            )

    tmp_out = _make_temp_file(out_path.parent, suffix=".docx")
    try:
        word_doc.save(str(tmp_out))
        _commit_file_no_overwrite(tmp_out, out_path)
    except Exception:
        if os.path.lexists(str(tmp_out)):
            try:
                os.unlink(str(tmp_out))
            except OSError:
                pass
        raise


def _clean_excel_cell(value: Any) -> Any:
    """Sanitize a cell value for openpyxl and convert plain numbers safely."""
    if value is None:
        return ""
    text = _sanitize_xml_text(str(value)).strip()
    if not text:
        return ""
    # Prevent accidental spreadsheet formula evaluation on untrusted PDF text.
    if text[0] in ("=", "+", "@"):
        return text
    if _PLAIN_INT_RE.match(text):
        try:
            return int(text)
        except ValueError:
            return text
    if _PLAIN_FLOAT_RE.match(text):
        try:
            num = float(text)
            if math.isfinite(num):
                return num
        except ValueError:
            return text
    return text


def _assign_excel_cell(cell: Any, value: Any) -> None:
    """Write *value* to an openpyxl cell without executing leading-equals formulas."""
    cleaned = _clean_excel_cell(value)
    if isinstance(cleaned, str) and cleaned.startswith("="):
        cell.value = cleaned
        cell.data_type = "s"
    else:
        cell.value = cleaned


def _extract_page_tables(page: Any) -> list[list[list[str]]]:
    """Extract non-empty tables from *page* using PyMuPDF's table detector."""
    if not hasattr(page, "find_tables"):
        return []
    try:
        finder = page.find_tables()
    except Exception:
        return []

    raw_tables = getattr(finder, "tables", None) or []
    sorted_tables = sorted(raw_tables, key=lambda t: (t.bbox[1], t.bbox[0]))

    results: list[list[list[str]]] = []
    for table in sorted_tables:
        try:
            rows = table.extract() or []
        except Exception:
            continue
        cleaned_rows: list[list[str]] = []
        for row in rows:
            cleaned_row = [_sanitize_xml_text("" if cell is None else str(cell)).strip() for cell in row]
            if any(cleaned_row):
                cleaned_rows.append(cleaned_row)
        if cleaned_rows:
            results.append(cleaned_rows)
    return results


def _fallback_spatial_rows(page: Any) -> list[list[str]]:
    """Infer tabular rows/columns from word positions when find_tables() finds none."""
    words = page.get_text("words", sort=True) or []
    if not words:
        return []

    # Sort top-to-bottom, left-to-right.
    words.sort(key=lambda w: (round(float(w[1]), 1), float(w[0])))

    # Group words into visual rows based on vertical overlap / midpoint proximity.
    word_rows: list[list[tuple[float, float, float, float, str]]] = []
    for w in words:
        x0, y0, x1, y1, text = float(w[0]), float(w[1]), float(w[2]), float(w[3]), _sanitize_xml_text(str(w[4]))
        if not text.strip():
            continue
        mid_y = (y0 + y1) / 2.0
        placed = False
        if word_rows:
            last_row = word_rows[-1]
            row_y0 = min(item[1] for item in last_row)
            row_y1 = max(item[3] for item in last_row)
            row_h = max(row_y1 - row_y0, 4.0)
            row_mid = (row_y0 + row_y1) / 2.0
            if abs(mid_y - row_mid) <= max(row_h * 0.55, 3.0):
                last_row.append((x0, y0, x1, y1, text))
                placed = True
        if not placed:
            word_rows.append([(x0, y0, x1, y1, text)])

    if not word_rows:
        return []

    # Estimate typical character width to distinguish inter-word spaces from column gaps.
    char_widths = [
        (item[2] - item[0]) / max(len(item[4]), 1)
        for row in word_rows
        for item in row
        if item[2] > item[0]
    ]
    char_widths.sort()
    median_char_w = char_widths[len(char_widths) // 2] if char_widths else 5.0
    col_gap_threshold = max(median_char_w * 2.2, 12.0)

    # Split each row into visual cell segments (x0, text).
    segmented_rows: list[list[tuple[float, str]]] = []
    for row in word_rows:
        row.sort(key=lambda item: item[0])
        segments: list[tuple[float, str]] = []
        seg_x0 = row[0][0]
        seg_prev_x1 = row[0][2]
        seg_parts = [row[0][4]]
        for x0, _y0, x1, _y1, txt in row[1:]:
            if (x0 - seg_prev_x1) >= col_gap_threshold:
                segments.append((seg_x0, " ".join(seg_parts).strip()))
                seg_x0 = x0
                seg_parts = [txt]
            else:
                seg_parts.append(txt)
            seg_prev_x1 = max(seg_prev_x1, x1)
        segments.append((seg_x0, " ".join(seg_parts).strip()))
        segmented_rows.append(segments)

    max_segments = max(len(r) for r in segmented_rows)
    if max_segments <= 1:
        # Single-column plain text page.
        return [[seg[0][1]] for seg in segmented_rows if seg and seg[0][1]]

    # Cluster segment start x-coordinates into stable column anchors.
    all_x0 = sorted(seg[0] for r in segmented_rows for seg in r)
    cluster_tol = max(median_char_w * 3.0, 18.0)
    col_anchors: list[float] = []
    for x in all_x0:
        if not col_anchors or (x - col_anchors[-1]) > cluster_tol:
            col_anchors.append(x)

    grid: list[list[str]] = []
    for segments in segmented_rows:
        row_cells = [""] * len(col_anchors)
        for x0, text in segments:
            col_idx = min(range(len(col_anchors)), key=lambda i: abs(col_anchors[i] - x0))
            if row_cells[col_idx]:
                row_cells[col_idx] = f"{row_cells[col_idx]} {text}"
            else:
                row_cells[col_idx] = text
        # Trim trailing empty cells per row.
        while row_cells and not row_cells[-1]:
            row_cells.pop()
        if any(row_cells):
            grid.append(row_cells)
    return grid


def _export_xlsx(pdf_doc: Any, out_path: Path) -> None:
    """Export PDF tables to Excel (.xlsx) with spatial-grid and plain-text fallbacks."""
    import openpyxl
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter

    wb = openpyxl.Workbook()
    default_ws = wb.active
    wb.remove(default_ws)

    header_font = Font(bold=True)
    header_fill = PatternFill(start_color="E8EEF5", end_color="E8EEF5", fill_type="solid")
    thin_side = Side(border_style="thin", color="D0D7DE")
    cell_border = Border(left=thin_side, right=thin_side, top=thin_side, bottom=thin_side)
    wrap_align = Alignment(vertical="top", wrap_text=True)

    for page_idx, page in enumerate(pdf_doc, start=1):
        ws = wb.create_sheet(title=f"Page {page_idx}"[:31])
        from modules.ruled import ruled
        from modules.grid import write_table
        detected=ruled(page)
        if detected:
            for tbl in detected:
                write_table(ws,tbl,ws.max_row+1 if ws["A1"].value is not None else 0)
            for row in ws.iter_rows():
                for cell in row:
                    cell.alignment=wrap_align
                    cell.border=cell_border
                    if cell.row==1:
                        cell.fill=header_fill
                        cell.font=header_font
                    if cell.data_type=='f':cell.data_type='s'
            for j in range(1,ws.max_column+1):ws.column_dimensions[get_column_letter(j)].width=20
            continue
        tables = _extract_page_tables(page)

        current_row = 1
        if tables:
            for t_idx, table_rows in enumerate(tables):
                if t_idx > 0:
                    current_row += 1  # Blank separator row between tables
                for r_offset, row_vals in enumerate(table_rows):
                    for c_idx, raw_val in enumerate(row_vals, start=1):
                        cell = ws.cell(row=current_row, column=c_idx)
                        _assign_excel_cell(cell, raw_val)
                        cell.alignment = wrap_align
                        cell.border = cell_border
                        if r_offset == 0:
                            cell.font = header_font
                            cell.fill = header_fill
                    current_row += 1
        else:
            # Fallback 1: spatial multi-column inference from word bounding boxes.
            fallback_rows = _fallback_spatial_rows(page)
            if not fallback_rows:
                # Fallback 2: plain text lines.
                raw_text = _sanitize_xml_text(page.get_text("text") or "")
                fallback_rows = [[line.strip()] for line in raw_text.splitlines() if line.strip()]

            for row_vals in fallback_rows:
                for c_idx, raw_val in enumerate(row_vals, start=1):
                    cell = ws.cell(row=current_row, column=c_idx)
                    _assign_excel_cell(cell, raw_val)
                    cell.alignment = wrap_align
                current_row += 1

        # Auto-fit column widths conservatively.
        for col_idx in range(1, ws.max_column + 1):
            max_len = 8
            for row_idx in range(1, ws.max_row + 1):
                val = ws.cell(row=row_idx, column=col_idx).value
                if val is not None:
                    longest_line = max((len(line) for line in str(val).splitlines()), default=0)
                    max_len = max(max_len, longest_line + 2)
            ws.column_dimensions[get_column_letter(col_idx)].width = min(max_len, 60)

    tmp_out = _make_temp_file(out_path.parent, suffix=".xlsx")
    try:
        wb.save(str(tmp_out))
        _commit_file_no_overwrite(tmp_out, out_path)
    except Exception:
        if os.path.lexists(str(tmp_out)):
            try:
                os.unlink(str(tmp_out))
            except OSError:
                pass
        raise


def _export_pptx(pdf_doc: Any, out_path: Path, editable=False) -> None:
    """Export every PDF page as a full-page slide in a PowerPoint (.pptx) deck."""
    import pymupdf as fitz
    from pptx import Presentation
    from pptx.util import Emu

    prs = Presentation()

    first_rect = pdf_doc[0].rect
    slide_w_in = max(first_rect.width / 72.0, 1.0)
    slide_h_in = max(first_rect.height / 72.0, 1.0)
    if max(slide_w_in, slide_h_in) > _PPTX_MAX_INCHES:
        factor = _PPTX_MAX_INCHES / max(slide_w_in, slide_h_in)
        slide_w_in *= factor
        slide_h_in *= factor

    slide_w_emu = int(round(slide_w_in * _EMU_PER_INCH))
    slide_h_emu = int(round(slide_h_in * _EMU_PER_INCH))
    prs.slide_width = Emu(slide_w_emu)
    prs.slide_height = Emu(slide_h_emu)

    if len(prs.slide_layouts) > 6 and len(prs.slide_layouts[6].placeholders) == 0:
        blank_layout = prs.slide_layouts[6]
    else:
        blank_layout = min(prs.slide_layouts, key=lambda layout: len(layout.placeholders))

    for page in pdf_doc:
        rect = page.rect
        scale = _compute_render_scale(rect.width, rect.height, dpi=_DEFAULT_RENDER_DPI)
        spans = []
        if editable and not page.rotation:
            lines = [line for block in page.get_text("dict", flags=0)["blocks"] for line in block.get("lines", [])]
            if all(tuple(line['dir']) == (1,0) for line in lines):
                spans = [sp for line in lines for sp in line["spans"] if sp["text"].strip() and sp.get("alpha",255)>0]
            if spans and len(spans)<1500 and not list(page.annots()):
                for sp in spans:
                    page.add_redact_annot(sp["bbox"],fill=False)
                page.apply_redactions(images=0,graphics=0)
            else:
                spans = []
        pix = page.get_pixmap(matrix=fitz.Matrix(scale, scale), alpha=False)
        png_bytes = pix.tobytes("png")

        slide = prs.slides.add_slide(blank_layout)

        # Fit preserving aspect ratio; exact full-bleed when page aspect matches slide.
        page_w = max(rect.width, 1.0)
        page_h = max(rect.height, 1.0)
        page_ratio = page_w / page_h
        slide_ratio = slide_w_emu / slide_h_emu

        if abs(page_ratio - slide_ratio) < 1e-3:
            left_emu, top_emu, width_emu, height_emu = 0, 0, slide_w_emu, slide_h_emu
        elif page_ratio > slide_ratio:
            width_emu = slide_w_emu
            height_emu = int(round(slide_w_emu / page_ratio))
            left_emu = 0
            top_emu = (slide_h_emu - height_emu) // 2
        else:
            height_emu = slide_h_emu
            width_emu = int(round(slide_h_emu * page_ratio))
            left_emu = (slide_w_emu - width_emu) // 2
            top_emu = 0

        slide.shapes.add_picture(
            io.BytesIO(png_bytes),
            Emu(left_emu),
            Emu(top_emu),
            width=Emu(width_emu),
            height=Emu(height_emu),
        )

        if spans:
            from pptx.util import Pt
            from pptx.dml.color import RGBColor
            k=width_emu/page_w
            for sp in spans:
                x,y,x2,y2=sp["bbox"]
                box=slide.shapes.add_textbox(int(left_emu+x*k),int(top_emu+y*k),max(1,int((x2-x)*k)),max(1,int((y2-y)*k)))
                tf=box.text_frame
                tf.margin_top=tf.margin_bottom=tf.margin_left=tf.margin_right=0
                tf.word_wrap=False
                r=tf.paragraphs[0].add_run()
                r.text=_sanitize_xml_text(sp["text"])
                r.font.size=Pt(max(1,min(400,sp["size"]*k/12700)))
                r.font.bold=bool(sp["flags"]&16)
                r.font.italic=bool(sp["flags"]&2)
                r.font.color.rgb=RGBColor.from_string(f"{sp['color']:06X}")

    tmp_out = _make_temp_file(out_path.parent, suffix=".pptx")
    try:
        prs.save(str(tmp_out))
        _commit_file_no_overwrite(tmp_out, out_path)
    except Exception:
        if os.path.lexists(str(tmp_out)):
            try:
                os.unlink(str(tmp_out))
            except OSError:
                pass
        raise


def _export_png(pdf_doc: Any, out_path: Path) -> None:
    """Export all PDF pages as PNGs: page 1 at *out_path*, pages 2..N as numbered siblings."""
    import pymupdf as fitz

    page_count = pdf_doc.page_count
    width = len(str(page_count))
    targets: list[Path] = [out_path]
    for page_num in range(2, page_count + 1):
        sibling_name = f"{out_path.stem}_{page_num:0{width}d}{out_path.suffix}"
        targets.append(out_path.with_name(sibling_name))

    # Fail fast if any target PNG already exists.
    for target in targets:
        _ensure_not_exists(target)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    staged: list[tuple[Path, Path]] = []
    committed: list[Path] = []
    try:
        for page, target in zip(pdf_doc, targets):
            rect = page.rect
            scale = _compute_render_scale(rect.width, rect.height, dpi=_DEFAULT_RENDER_DPI)
            pix = page.get_pixmap(matrix=fitz.Matrix(scale, scale), alpha=False)
            tmp_png = _make_temp_file(out_path.parent, suffix=".png")
            staged.append((tmp_png, target))
            pix.save(str(tmp_png))

        for tmp_png, target in staged:
            _commit_file_no_overwrite(tmp_png, target)
            committed.append(target)
    except Exception:
        for tmp_png, _ in staged:
            if os.path.lexists(str(tmp_png)):
                try:
                    os.unlink(str(tmp_png))
                except OSError:
                    pass
        for path in committed:
            try:
                os.unlink(str(path))
            except OSError:
                pass
        raise


def export_pdf(src: str, out: str, editable=False) -> str:
    """Export a PDF to ``.docx``, ``.xlsx``, ``.pptx``, or ``.png``.

    Args:
        src: Source PDF file path.
        out: Destination file path. Its extension selects the target format
            (``.docx``, ``.xlsx``, ``.pptx``, or ``.png``). Must not already exist.
            For multi-page ``.png`` exports, page 1 is written to ``out`` and
            pages 2..N are written as numbered sibling PNGs in the same directory.

    Returns:
        The primary destination path as a string.
    """
    src_path = _validate_input_file(Path(src))
    out_path = Path(out)
    ext = out_path.suffix.lower()

    if ext not in _EXPORT_EXTENSIONS:
        supported = ", ".join(sorted(_EXPORT_EXTENSIONS))
        raise ValueError(f"Unsupported export format ({ext or '<none>'}). Supported: {supported}")

    _ensure_not_exists(out_path)

    with _open_pdf(src_path) as pdf_doc:
        if pdf_doc.page_count == 0:
            raise ValueError(f"Source PDF contains no pages: {src_path}")

        if ext == ".docx":
            _export_docx(pdf_doc, out_path)
        elif ext == ".xlsx":
            _export_xlsx(pdf_doc, out_path)
        elif ext == ".pptx":
            _export_pptx(pdf_doc, out_path, editable)
        elif ext == ".png":
            _export_png(pdf_doc, out_path)

    return str(out_path)
