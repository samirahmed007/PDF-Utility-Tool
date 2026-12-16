"""PDF -> DOCX converter (structured, style-preserving).

Maps the shared :class:`~pdf_tool.converters.structure.DocBlock` model onto
WordprocessingML:

* headings       -> built-in Heading 1..6 styles (ranked by PDF font size),
* paragraphs     -> Normal style with per-run bold/italic/font/size/colour,
* lists          -> List Bullet / List Number styles,
* blockquotes    -> indented italic quote paragraphs,
* preformatted   -> Courier New blocks,
* tables         -> real Word tables (Table Grid style),
* images         -> embedded pictures at their PDF point size,
* page breaks    between PDF pages.

Scanned pages go through the selected OCR engine (PaddleOCR / Pix2Text /
Tesseract) exactly like the HTML converter.
"""

from __future__ import annotations

import io
import os
import re
from typing import Callable, Optional, Sequence

import pymupdf as fitz
from docx import Document
from docx.enum.section import WD_ORIENT
from docx.enum.text import WD_BREAK, WD_ALIGN_PARAGRAPH
from docx.shared import Pt, RGBColor, Inches

from .. import __version__
from ..ocr import create_engine, engine_available
from .html import choose_auto_engine
from .structure import (
    DocBlock,
    _LIST_RE,
    _sanitize_font_name,
    detect_document_languages,
    docblocks_from_ocr,
    extract_document,
    flow_runs,
    flow_text,
)

Progress = Optional[Callable[[int, int], None]]
Status = Optional[Callable[[str], None]]


def _hex_to_rgb(color: str) -> Optional[RGBColor]:
    try:
        c = color.lstrip("#")
        if len(c) != 6:
            return None
        return RGBColor(int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16))
    except Exception:
        return None


def _strip_list_marker(text: str) -> str:
    return _LIST_RE.sub("", text, count=1).strip()


def _apply_paragraph_format(paragraph, block: DocBlock) -> None:
    """Vertical rhythm + alignment from the source layout."""
    meta = block.meta or {}
    pf = paragraph.paragraph_format
    space = float(meta.get("space_before") or 0)
    if space > 2 and block.kind != "heading":
        pf.space_before = Pt(min(space, 72))
    indent = float(meta.get("indent_left") or 0)
    if 4 < indent <= 60 and block.kind in ("paragraph", "list"):
        pf.left_indent = Pt(indent)
    if block.align == "justify":
        paragraph.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY


def _add_runs(paragraph, block: DocBlock, body_size: float) -> None:
    """Copy run-level typography from a native block into a Word paragraph."""
    if not block.runs:
        text = block.text
        if block.kind == "list":
            text = _strip_list_marker(text)
        run = paragraph.add_run(flow_text(text))
        font_size = float((block.meta or {}).get("font_size") or 0)
        if font_size and abs(font_size - body_size) >= 0.6:
            run.font.size = Pt(round(font_size, 1))
        return
    for r in flow_runs(list(block.runs)):
        run = paragraph.add_run(r.text)
        run.bold = bool(r.bold)
        run.italic = bool(r.italic)
        if getattr(r, "super", False):
            run.font.superscript = True
        elif getattr(r, "sub", False):
            run.font.subscript = True
        if getattr(r, "small_caps", False):
            run.font.small_caps = True
        font = _sanitize_font_name(r.font)
        if r.mono:
            run.font.name = "Courier New"
        elif font:
            run.font.name = font
        if r.size and abs(r.size - body_size) >= 0.6:
            run.font.size = Pt(round(r.size, 1))
        rgb = _hex_to_rgb(r.color)
        if rgb is not None and r.color.lower() not in ("#000000", "#000"):
            run.font.color.rgb = rgb


def _add_table(doc: Document, block: DocBlock) -> None:
    if block.html and "<" in block.html:
        # OCR table as HTML: fall back to a pre-formatted block of text.
        para = doc.add_paragraph()
        run = para.add_run(re.sub(r"<[^>]+>", " | ", block.html))
        run.font.name = "Courier New"
        run.font.size = Pt(9)
        return
    if not block.table:
        doc.add_paragraph(block.text)
        return
    rows = block.table
    if not rows:
        return
    cols = max(len(r) for r in rows)
    table = doc.add_table(rows=len(rows), cols=cols)
    table.style = "Table Grid"
    widths = (block.meta or {}).get("col_widths")
    if widths and len(widths) == cols:
        try:
            section = doc.sections[0]
            content_w = (section.page_width - section.left_margin
                         - section.right_margin)
            for ci, frac in enumerate(widths):
                table.columns[ci].width = int(content_w * float(frac))
        except Exception:
            pass
    for ri, row in enumerate(rows):
        for ci in range(cols):
            cell_text = row[ci] if ci < len(row) else ""
            cell = table.cell(ri, ci)
            cell.text = ""
            para = cell.paragraphs[0]
            run = para.add_run(cell_text)
            if ri == 0:
                run.bold = True


def _add_block(doc: Document, block: DocBlock, body_size: float) -> None:
    if block.kind == "heading":
        level = max(1, min(6, block.level or 2))
        para = doc.add_paragraph(style=f"Heading {level}")
        _add_runs(para, block, body_size)
        if block.align == "center":
            para.alignment = WD_ALIGN_PARAGRAPH.CENTER
        elif block.align == "right":
            para.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    elif block.kind == "list":
        nest = max(0, min(2, int(block.level or 0)))
        base = "List Number" if block.ordered else "List Bullet"
        style = f"{base} {nest + 1}" if nest else base
        try:
            para = doc.add_paragraph(style=style)
        except KeyError:
            para = doc.add_paragraph(style=base)
        if nest:
            para.paragraph_format.left_indent = Inches(0.25 * nest)
        _add_runs(para, block, body_size)
        _apply_paragraph_format(para, block)
    elif block.kind == "quote":
        para = doc.add_paragraph()
        para.paragraph_format.left_indent = Inches(0.4)
        para.paragraph_format.right_indent = Inches(0.2)
        space = float((block.meta or {}).get("space_before") or 0)
        if space > 2:
            para.paragraph_format.space_before = Pt(min(space, 72))
        _add_runs(para, block, body_size)
        for run in para.runs:
            run.italic = True
    elif block.kind == "pre":
        para = doc.add_paragraph()
        for line in block.text.split("\n"):
            run = para.add_run(line + "\n")
            run.font.name = "Courier New"
            run.font.size = Pt(max(7, body_size - 2))
    elif block.kind == "table":
        _add_table(doc, block)
    elif block.kind == "image":
        if block.image_bytes:
            try:
                width_pt = block.box[2] - block.box[0]
                height_pt = block.box[3] - block.box[1]
                if width_pt <= 0 or height_pt <= 0:
                    width_pt = 432  # 6 in default
                    height_pt = width_pt * 0.6
                doc.add_picture(io.BytesIO(block.image_bytes),
                                width=Inches(width_pt / 72.0))
                doc.paragraphs[-1].alignment = WD_ALIGN_PARAGRAPH.CENTER
            except Exception:
                doc.add_paragraph(f"[image could not be embedded: {block.image_ext}]")
    else:  # paragraph
        para = doc.add_paragraph()
        _add_runs(para, block, body_size)
        if block.align == "center":
            para.alignment = WD_ALIGN_PARAGRAPH.CENTER
        elif block.align == "right":
            para.alignment = WD_ALIGN_PARAGRAPH.RIGHT
        _apply_paragraph_format(para, block)


def pdf_to_docx(
    input_path: str,
    output_path: str,
    *,
    page_range: Optional[Sequence[int]] = None,
    title: Optional[str] = None,
    ocr_engine: str = "auto",
    languages: Sequence[str] = ("auto",),
    tesseract_cmd: Optional[str] = None,
    force_ocr: bool = False,
    include_images: bool = True,
    include_tables: bool = True,
    page_breaks: bool = True,
    ocr_dpi: int = 150,
    progress: Progress = None,
    status: Status = None,
    ocr_engine_instance=None,
) -> dict:
    """Convert a PDF into a structured .docx file."""
    if ocr_dpi <= 0:
        raise ValueError("OCR DPI must be a positive integer.")

    pages_struct, body_size = extract_document(
        input_path,
        page_range=page_range,
        include_images=include_images,
        include_tables=include_tables,
    )

    engine = None
    engine_name = ""
    if ocr_engine_instance is not None:
        engine = ocr_engine_instance
        engine_name = engine.label
    else:
        wanted = choose_auto_engine(tesseract_cmd) if ocr_engine == "auto" else ocr_engine
        if wanted and engine_available(wanted, tesseract_cmd=tesseract_cmd)[0]:
            engine_name = wanted

    # Resolve languages (auto-detect unless the user chose them manually).
    if ocr_engine_instance is not None:
        resolved_langs = [str(l) for l in languages if l and l != "auto"]
        lang_reason = "injected engine"
    elif engine_name:
        resolved_langs, lang_reason = detect_document_languages(
            languages, input_path, pages_struct,
            force_ocr=force_ocr, engine_name=engine_name,
            tesseract_cmd=tesseract_cmd, ocr_dpi=ocr_dpi,
        )
    else:
        resolved_langs, lang_reason = [], "no OCR engine available"

    doc = Document()
    # Base style: use the detected body size.
    try:
        normal = doc.styles["Normal"]
        normal.font.size = Pt(round(body_size, 1))
    except Exception:
        pass

    # --- page geometry from the source PDF (layout fidelity) -------------
    try:
        if pages_struct:
            first = pages_struct[0]
            w, h = float(first.width), float(first.height)
            text_blocks = [
                b for ps in pages_struct for b in ps.blocks
                if b.kind in ("paragraph", "list", "heading", "quote", "pre")
                and b.box and b.box[2] > b.box[0]
            ]

            def _margin(value: float) -> int:
                return Pt(max(18.0, min(144.0, value)))

            section = doc.sections[0]
            if w > h:
                section.orientation = WD_ORIENT.LANDSCAPE
            section.page_width = Pt(w)
            section.page_height = Pt(h)
            if text_blocks:
                section.left_margin = _margin(min(b.box[0] for b in text_blocks))
                section.top_margin = _margin(min(b.box[1] for b in text_blocks))
                section.right_margin = _margin(w - max(b.box[2] for b in text_blocks))
                section.bottom_margin = _margin(h - max(b.box[3] for b in text_blocks))
    except Exception:
        pass

    # Title / core properties.
    src_doc = fitz.open(input_path)
    try:
        meta_title = title or (src_doc.metadata or {}).get("title") or \
            os.path.splitext(os.path.basename(input_path))[0]
    finally:
        src_doc.close()
    doc.core_properties.title = meta_title
    doc.core_properties.comments = f"Converted by PDF Utility Tool {__version__}"

    total = len(pages_struct)
    ocr_pages_used = 0
    block_count = 0

    src = fitz.open(input_path)
    try:
        for idx, ps in enumerate(pages_struct):
            if progress:
                progress(idx, total)
            needs_ocr = force_ocr or not any(
                b.kind in ("paragraph", "heading", "list", "quote", "pre", "table")
                for b in ps.blocks
            )
            blocks = ps.blocks
            if needs_ocr:
                if engine is None and engine_name and ocr_engine_instance is None:
                    try:
                        engine = create_engine(engine_name, resolved_langs,
                                               tesseract_cmd=tesseract_cmd)
                    except Exception:
                        engine = None
                if engine is not None:
                    if status:
                        status(f"OCR page {ps.number}/{total} ({engine.label})...")
                    page = src[ps.number - 1]
                    pix = page.get_pixmap(dpi=ocr_dpi)
                    from PIL import Image as _Image
                    pil = _Image.open(io.BytesIO(pix.tobytes("png")))
                    blocks = docblocks_from_ocr(engine.recognize_blocks(pil))
                    ocr_pages_used += 1

            if idx > 0 and page_breaks:
                brk = doc.add_paragraph()
                brk.add_run().add_break(WD_BREAK.PAGE)

            for b in blocks:
                _add_block(doc, b, body_size)
                block_count += 1
        if progress:
            progress(total, total)
    finally:
        src.close()

    doc.save(output_path)
    return {
        "output": output_path,
        "pages": total,
        "ocr_pages": ocr_pages_used,
        "blocks": block_count,
        "body_size": body_size,
        "engine": engine_name or ("none" if ocr_pages_used == 0 else "auto"),
        "title": meta_title,
        "languages": resolved_langs,
        "language_source": lang_reason,
    }
