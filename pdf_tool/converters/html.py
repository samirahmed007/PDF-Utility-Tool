"""PDF -> semantic HTML5 converter.

Produces a standalone, standards-compliant HTML5 document that preserves
the PDF's structure and typography:

* headings (h1-h6 ranked by font size),
* paragraphs with run-level <strong>/<em>, font families, sizes and colours,
* ordered / unordered lists (markers detected and converted to <li>),
* blockquotes (indented passages), <pre><code> for monospaced blocks,
* tables (native PDF tables via the table finder, OCR tables as HTML),
* embedded images (base64 data URIs - fully self-contained output),
* per-page <section> wrappers, print CSS, viewport + charset metas.

Scanned pages are run through the selected OCR engine (PaddleOCR /
Pix2Text / Tesseract); Pix2Text additionally yields layout-aware blocks.
"""

from __future__ import annotations

import base64
import html as _html
import os
import re
from typing import Callable, Optional, Sequence

import pymupdf as fitz

from .. import __version__
from ..ocr import (
    ENGINE_PADDLE,
    ENGINE_PIX2TEXT,
    ENGINE_TESSERACT,
    create_engine,
    engine_available,
)
from .structure import (
    DocBlock,
    PageStructure,
    _LIST_RE,
    _sanitize_font_name,
    classify_blocks,
    detect_document_languages,
    docblocks_from_ocr,
    extract_document,
    extract_page_blocks,
    flow_runs,
    flow_text,
    order_blocks,
)

Progress = Optional[Callable[[int, int], None]]
Status = Optional[Callable[[str], None]]

AUTO_ENGINE_ORDER = (ENGINE_PADDLE, ENGINE_PIX2TEXT, ENGINE_TESSERACT)


def choose_auto_engine(tesseract_cmd: Optional[str] = None) -> Optional[str]:
    for name in AUTO_ENGINE_ORDER:
        ok, _ = engine_available(name, tesseract_cmd=tesseract_cmd)
        if ok:
            return name
    return None


def _esc(text: str) -> str:
    return _html.escape(text or "", quote=False)


def _runs_to_html(runs, body_size: float) -> str:
    """Render run-level typography to inline HTML (with line-flow healing)."""
    parts: list[str] = []
    for r in flow_runs(list(runs)):
        text = _esc(r.text)
        if not text:
            continue
        style: list[str] = []
        font = _sanitize_font_name(r.font)
        if font:
            family = font if " " in font else font
            style.append(f"font-family:'{family}',sans-serif")
        if r.size and abs(r.size - body_size) >= 0.6:
            style.append(f"font-size:{r.size:.1f}pt")
        if r.color and r.color.lower() not in ("#000000", "#000"):
            style.append(f"color:{r.color}")
        if r.mono:
            style.append("font-family:'DejaVu Sans Mono','Courier New',monospace")
        if getattr(r, "small_caps", False):
            style.append("font-variant:small-caps")
        style_attr = f' style="{"; ".join(style)}"' if style else ""
        inner = f"<span{style_attr}>{text}</span>"
        if getattr(r, "super", False):
            inner = f"<sup>{inner}</sup>"
        elif getattr(r, "sub", False):
            inner = f"<sub>{inner}</sub>"
        if r.bold:
            inner = f"<strong>{inner}</strong>"
        if r.italic:
            inner = f"<em>{inner}</em>"
        parts.append(inner)
    return "".join(parts)


def _strip_list_marker(text: str) -> str:
    return _LIST_RE.sub("", text, count=1).strip()


def _plain_text(block: DocBlock, keep_lines: bool = False) -> str:
    text = block.text
    if block.kind == "list":
        text = _strip_list_marker(text)
    if keep_lines:
        return _esc(text)
    return _esc(flow_text(text))


def _table_html(block: DocBlock) -> str:
    if block.html and "<" in block.html:
        return block.html
    if not block.table:
        return f"<pre>{_esc(block.text)}</pre>"
    rows_html = []
    for i, row in enumerate(block.table):
        cells = []
        tag = "th" if i == 0 else "td"
        for cell in row:
            cells.append(f"<{tag}>{_esc(cell)}</{tag}>")
        rows_html.append("<tr>" + "".join(cells) + "</tr>")
    colgroup = ""
    widths = (block.meta or {}).get("col_widths")
    if widths:
        colgroup = "<colgroup>" + "".join(
            f'<col style="width:{w * 100:.1f}%">' for w in widths
        ) + "</colgroup>"
    return f"<table>{colgroup}" + "".join(rows_html) + "</table>"


def _block_style(b: DocBlock, body_size: float) -> str:
    """Inline style reproducing the source's alignment, indents, line
    height and vertical spacing."""
    styles: list[str] = []
    if b.align in ("center", "right", "justify"):
        styles.append(f"text-align:{b.align}")
    meta = b.meta or {}
    indent = float(meta.get("indent_left") or 0)
    if 4 < indent <= 60 and b.kind in ("paragraph", "quote"):
        styles.append(f"margin-left:{indent:.0f}pt")
    line_h = float(meta.get("line_height") or 0)
    if line_h > 0 and body_size > 0:
        ratio = line_h / body_size
        if 0.8 < ratio < 3.0:
            styles.append(f"line-height:{ratio:.2f}")
    space = float(meta.get("space_before") or 0)
    if space > 2:
        styles.append(f"margin-top:{min(space, 72):.0f}pt")
    font_size = float(meta.get("font_size") or 0)
    if font_size and abs(font_size - body_size) >= 0.6 and b.kind in ("paragraph", "list"):
        styles.append(f"font-size:{font_size:.1f}pt")
    if not styles:
        return ""
    return ' style="' + "; ".join(styles) + '"'


def _list_item_content(item: DocBlock, body_size: float) -> str:
    if item.runs:
        joined = "".join(r.text for r in item.runs)
        m = _LIST_RE.match(joined)
        skip = len(m.group(0)) if m else 0
        trimmed = []
        for r in item.runs:
            if skip <= 0:
                trimmed.append(r)
                continue
            if len(r.text) <= skip:
                skip -= len(r.text)
                continue
            from dataclasses import replace
            trimmed.append(replace(r, text=r.text[skip:]))
            skip = 0
        return _runs_to_html(trimmed, body_size)
    return _plain_text(item)


def _render_list_group(items: Sequence[DocBlock], body_size: float) -> str:
    """Render consecutive list blocks as properly nested <ul>/<ol>."""
    base = min(it.level for it in items)
    out_html: list[str] = []
    stack: list[dict] = []

    def container_html(cont: dict) -> str:
        tag = "ol" if cont["ordered"] else "ul"
        return f"<{tag}>" + "".join(cont["items"]) + f"</{tag}>"

    def nest_into_parent(frag: str) -> None:
        if stack and stack[-1]["items"]:
            last = stack[-1]["items"][-1]
            if last.endswith("</li>"):
                stack[-1]["items"][-1] = last[:-5] + frag + "</li>"
            else:
                stack[-1]["items"].append(frag)
        else:
            out_html.append(frag)

    for it in items:
        lvl = max(0, it.level - base)
        li = "<li>" + _list_item_content(it, body_size) + "</li>"
        if not stack:
            stack.append({"ordered": it.ordered, "level": lvl, "items": [li]})
            continue
        top = stack[-1]
        if lvl == top["level"]:
            top["items"].append(li)
        elif lvl > top["level"]:
            stack.append({"ordered": it.ordered, "level": lvl, "items": [li]})
        else:
            while stack and stack[-1]["level"] > lvl:
                nest_into_parent(container_html(stack.pop()))
            if stack and stack[-1]["level"] == lvl:
                stack[-1]["items"].append(li)
            else:
                stack.append({"ordered": it.ordered, "level": lvl, "items": [li]})
    while stack:
        nest_into_parent(container_html(stack.pop()))
    return "\n".join(out_html)


def render_blocks_html(blocks: Sequence[DocBlock], body_size: float) -> str:
    """Render one page's blocks to HTML5 fragments."""
    out: list[str] = []
    i = 0
    n = len(blocks)
    while i < n:
        b = blocks[i]
        style = _block_style(b, body_size)

        if b.kind == "list":
            group: list[DocBlock] = []
            while i < n and blocks[i].kind == "list":
                group.append(blocks[i])
                i += 1
            out.append(_render_list_group(group, body_size))
            continue

        if b.kind == "heading":
            level = max(1, min(6, b.level or 2))
            content = _runs_to_html(b.runs, body_size) if b.runs else _plain_text(b)
            out.append(f"<h{level}{style}>{content}</h{level}>")
        elif b.kind == "quote":
            content = _runs_to_html(b.runs, body_size) if b.runs else _plain_text(b)
            out.append(f"<blockquote{style}>{content}</blockquote>")
        elif b.kind == "pre":
            out.append(f"<pre>{_esc(b.text)}</pre>")
        elif b.kind == "table":
            out.append(_table_html(b))
        elif b.kind == "image":
            if b.image_bytes:
                b64 = base64.b64encode(b.image_bytes).decode("ascii")
                ext = (b.image_ext or "png").lower()
                mime = {"jpg": "jpeg", "jpeg": "jpeg", "png": "png",
                        "gif": "gif", "bmp": "bmp", "webp": "webp"}.get(ext, "png")
                alt = _esc(b.meta.get("alt", ""))
                out.append(
                    f'<figure class="page-image"><img src="data:image/{mime};base64,{b64}" '
                    f'alt="{alt}" loading="lazy"/></figure>'
                )
        else:  # paragraph
            content = _runs_to_html(b.runs, body_size) if b.runs else _plain_text(b)
            out.append(f"<p{style}>{content}</p>")
        i += 1
    return "\n".join(out)


DEFAULT_CSS = """
:root {
  --ink: #16181d;
  --paper: #ffffff;
  --muted: #6b7280;
  --accent: #2563eb;
  --hairline: #e5e7eb;
}
* { box-sizing: border-box; }
html { -webkit-text-size-adjust: 100%; }
body {
  margin: 0;
  background: #eef0f3;
  color: var(--ink);
  font-family: 'Segoe UI', 'Helvetica Neue', Arial, sans-serif;
  font-size: var(--body-size, 11pt);
  line-height: 1.5;
  tab-size: 4;
}
.document {
  max-width: 54rem;
  margin: 2rem auto;
  padding: 2.75rem 3.25rem;
  background: var(--paper);
  box-shadow: 0 1px 3px rgba(0,0,0,.12);
  border-radius: 4px;
}
.page + .page {
  border-top: 1px solid var(--hairline);
  margin-top: 2rem;
  padding-top: 1.5rem;
}
h1, h2, h3, h4, h5, h6 {
  line-height: 1.25;
  margin: 1.1em 0 .5em;
  font-weight: 700;
  color: var(--ink);
}
h1 { font-size: 1.7em; }
h2 { font-size: 1.4em; }
h3 { font-size: 1.2em; }
p { margin: .55em 0; }
strong { font-weight: 700; }
em { font-style: italic; }
ul, ol { margin: .6em 0; padding-left: 1.8em; }
li { margin: .25em 0; }
blockquote {
  margin: 1em 0;
  padding: .35em 1.1em;
  border-left: 3px solid var(--accent);
  background: #f8fafc;
  color: #374151;
  font-style: italic;
}
pre {
  margin: .8em 0;
  padding: .9em 1.1em;
  background: #f6f8fa;
  border: 1px solid var(--hairline);
  border-radius: 6px;
  overflow-x: auto;
  font-family: 'DejaVu Sans Mono', 'Courier New', monospace;
  font-size: .92em;
  white-space: pre-wrap;
}
table {
  border-collapse: collapse;
  width: 100%;
  margin: 1em 0;
  font-size: .96em;
}
th, td { border: 1px solid #d1d5db; padding: .4em .65em; vertical-align: top; }
th { background: #f3f4f6; font-weight: 700; text-align: left; }
tr:nth-child(even) td { background: #fafafa; }
figure.page-image { margin: 1em 0; text-align: center; }
figure.page-image img { max-width: 100%; height: auto; }
.doc-footer {
  max-width: 54rem;
  margin: 0 auto 2rem;
  color: var(--muted);
  font-size: 12px;
  text-align: center;
}
@media print {
  body { background: #fff; }
  .document { box-shadow: none; margin: 0; padding: 0; max-width: none; border-radius: 0; }
  .page { page-break-after: always; }
  .doc-footer { display: none; }
}
"""


def _default_title(input_path: str, doc: fitz.Document) -> str:
    try:
        t = (doc.metadata or {}).get("title") or ""
        if t.strip():
            return t.strip()
    except Exception:
        pass
    return os.path.splitext(os.path.basename(input_path))[0]


def pdf_to_html(
    input_path: str,
    output_path: str,
    *,
    page_range: Optional[Sequence[int]] = None,
    title: Optional[str] = None,
    lang: str = "en",
    ocr_engine: str = "auto",
    languages: Sequence[str] = ("auto",),
    tesseract_cmd: Optional[str] = None,
    force_ocr: bool = False,
    include_images: bool = True,
    include_tables: bool = True,
    include_page_divs: bool = True,
    ocr_dpi: int = 150,
    progress: Progress = None,
    status: Status = None,
    ocr_engine_instance=None,
) -> dict:
    """Convert a PDF to a standalone structured HTML5 file."""
    if ocr_dpi <= 0:
        raise ValueError("OCR DPI must be a positive integer.")

    doc_meta = fitz.open(input_path)
    try:
        doc_title = title or _default_title(input_path, doc_meta)
    finally:
        doc_meta.close()

    pages_struct, body_size = extract_document(
        input_path,
        page_range=page_range,
        include_images=include_images,
        include_tables=include_tables,
    )

    # Resolve OCR engine lazily (only if some page actually needs it).
    engine = None
    engine_name = ""
    if ocr_engine_instance is not None:
        engine = ocr_engine_instance
        engine_name = engine.label
    else:
        wanted = choose_auto_engine(tesseract_cmd) if ocr_engine == "auto" else ocr_engine
        if wanted:
            ok, _reason = engine_available(wanted, tesseract_cmd=tesseract_cmd)
            if ok:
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

    total = len(pages_struct)
    ocr_pages_used = 0
    block_count = 0
    used_ocr_forced = False

    src = fitz.open(input_path)
    try:
        body_parts: list[str] = []
        for idx, ps in enumerate(pages_struct):
            if progress:
                progress(idx, total)
            needs_ocr = force_ocr or not any(
                b.kind in ("paragraph", "heading", "list", "quote", "pre", "table")
                for b in ps.blocks
            )
            blocks = ps.blocks
            if needs_ocr:
                if engine is None and ocr_engine_instance is None:
                    # try to create now
                    if engine_name:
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
                    img_bytes = pix.tobytes("png")
                    from PIL import Image as _Image
                    import io as _io
                    pil = _Image.open(_io.BytesIO(img_bytes))
                    ocr_blocks = engine.recognize_blocks(pil)
                    blocks = docblocks_from_ocr(
                        ocr_blocks,
                        page_width=ps.width,
                        scale=72.0 / ocr_dpi,
                    )
                    ocr_pages_used += 1
                    used_ocr_forced = used_ocr_forced or force_ocr

            block_count += len(blocks)
            fragment = render_blocks_html(blocks, body_size)
            if include_page_divs:
                body_parts.append(
                    f'<section class="page" data-page="{ps.number}">\n'
                    f'{fragment}\n</section>'
                )
            else:
                body_parts.append(fragment)
        if progress:
            progress(total, total)
    finally:
        src.close()

    generator = f"PDF Utility Tool {__version__}"
    # Print page geometry mirrors the source PDF's first page.
    page_css = ""
    if pages_struct:
        page_css = (f"@page {{ size: {pages_struct[0].width:.0f}pt "
                    f"{pages_struct[0].height:.0f}pt; }}")
    html_doc = (
        "<!DOCTYPE html>\n"
        f'<html lang="{_esc(lang)}">\n'
        "<head>\n"
        '<meta charset="utf-8">\n'
        '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
        f'<meta name="generator" content="{generator}">\n'
        f"<title>{_esc(doc_title)}</title>\n"
        f"<style>\n{DEFAULT_CSS}\n"
        f":root {{ --body-size: {body_size:.1f}pt; }}\n"
        f"{page_css}\n"
        "</style>\n"
        "</head>\n"
        "<body>\n"
        f'<main class="document" data-source="{_esc(os.path.basename(input_path))}">\n'
        + "\n".join(body_parts)
        + "\n</main>\n"
        f'<footer class="doc-footer">Converted to HTML5 by {generator}</footer>\n'
        "</body>\n</html>\n"
    )

    with open(output_path, "w", encoding="utf-8") as fh:
        fh.write(html_doc)

    return {
        "output": output_path,
        "pages": total,
        "ocr_pages": ocr_pages_used,
        "blocks": block_count,
        "body_size": body_size,
        "engine": engine_name or ("none" if ocr_pages_used == 0 else "auto"),
        "title": doc_title,
        "languages": resolved_langs,
        "language_source": lang_reason,
    }
