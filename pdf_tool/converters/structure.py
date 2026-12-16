"""Structured PDF extraction shared by the HTML5 and DOCX converters.

Turns a PDF page into a list of semantic :class:`DocBlock` objects
(headings, paragraphs, lists, quotes, preformatted text, tables, images)
with run-level typography (font, size, bold/italic/mono, colour) preserved
for faithful re-creation in HTML and Word.
"""

from __future__ import annotations

import re
import statistics
from dataclasses import dataclass, field
from typing import Callable, Optional, Sequence

import pymupdf as fitz

Progress = Optional[Callable[[int, int], None]]

# PyMuPDF span flags (verified empirically against PyMuPDF 1.x/2.x output:
#   bit0 (1) = superscript, bit1 (2) = italic,
#   bit2 (4) = serifed,     bit3 (8) = monospaced, bit4 (16) = bold)
_FLAG_SUPERSCRIPT = 1
_FLAG_ITALIC = 2
_FLAG_SERIF = 4
_FLAG_MONO = 8
_FLAG_BOLD = 16

_MONO_FONTS = ("mono", "courier", "consolas", "menlo", "dejavu sans mono",
               "liberation mono", "typewriter", "nimbus mono")

_LIST_RE = re.compile(
    r"^\s*(?P<marker>[•◦▪‣·∙*●○■□–—-]|\(?\d{1,3}[.)]|[a-zA-Z][.)]|"
    r"[ivxIVX]{1,7}[.)]|第\s*[一二三四五六七八九十\d]+)\s*"
)
_ORDERED_RE = re.compile(r"^\s*(?:\(?\d{1,3}[.)]|[a-zA-Z][.)]|[ivxIVX]{1,7}[.)])\s+")


@dataclass
class Run:
    """One span of text with its typography."""
    text: str
    font: str = ""
    size: float = 0.0
    bold: bool = False
    italic: bool = False
    mono: bool = False
    color: str = "#000000"
    super: bool = False          # superscript (raised baseline)
    sub: bool = False            # subscript (lowered baseline)
    small_caps: bool = False     # small-capital glyph style


@dataclass
class DocBlock:
    """A semantic block of a page."""
    kind: str                       # heading|paragraph|list|quote|pre|table|image
    text: str = ""
    box: tuple = (0.0, 0.0, 0.0, 0.0)
    level: int = 0                  # heading level 1-6
    ordered: bool = False           # ordered (numbered) list
    align: str = "left"             # left|center|right
    runs: list[Run] = field(default_factory=list)
    table: Optional[list[list[str]]] = None
    html: str = ""                  # pre-rendered HTML (OCR tables)
    image_bytes: Optional[bytes] = None
    image_ext: str = "png"
    source: str = "native"          # native|ocr
    meta: dict = field(default_factory=dict)


@dataclass
class PageStructure:
    number: int                     # 1-based
    width: float
    height: float
    blocks: list[DocBlock] = field(default_factory=list)


# --------------------------------------------------------------------------
# Low-level helpers
# --------------------------------------------------------------------------

_SMALLCAPS_RE = re.compile(r"(?:^|[-_ ])SC\d*$|small\s?caps", re.IGNORECASE)


def _flags_to_attrs(span) -> tuple[bool, bool, bool, bool, bool]:
    flags = int(span.get("flags", 0))
    font = (span.get("font") or "").lower()
    bold = bool(flags & _FLAG_BOLD) or "bold" in font or "black" in font or "heavy" in font
    italic = bool(flags & _FLAG_ITALIC) or "italic" in font or "oblique" in font
    mono = bool(flags & _FLAG_MONO) or any(m in font for m in _MONO_FONTS)
    super_ = bool(flags & _FLAG_SUPERSCRIPT)
    small_caps = bool(_SMALLCAPS_RE.search(span.get("font") or ""))
    return bold, italic, mono, super_, small_caps


def _int_to_hex(color: int) -> str:
    try:
        return f"#{int(color) & 0xFFFFFF:06x}"
    except Exception:
        return "#000000"


def _sanitize_font_name(name: str) -> str:
    """Strip subset tags (ABCDEF+FontName) and unsafe CSS characters."""
    name = name or ""
    name = re.sub(r"^[A-Z]{6}\+", "", name)
    name = re.sub(r"[^A-Za-z0-9 \-_']", "", name)
    return name.strip()


# --------------------------------------------------------------------------
# Line-join ("flow") helpers: PDF text is hard-wrapped; HTML/Word must
# re-flow it. Hyphenated line breaks are healed and line breaks become
# spaces while preformatted blocks keep their hard breaks.
# --------------------------------------------------------------------------

_SOFT_HYPHEN_WORD = re.compile(r"([A-Za-z\u00c0-\u024f0-9]{3,})-$")


def flow_text(text: str) -> str:
    """Join hard-wrapped lines.

    ``inter-\nnational`` -> ``international`` (word split by hyphenation)
    while ``state-of-\nthe-art`` -> ``state-of-the-art`` (an existing
    compound hyphen is preserved).
    """
    t = (text or "").replace("\u00ad", "")
    result = ""
    for line in (l.strip() for l in t.split("\n")):
        if not line:
            continue
        if not result:
            result = line
        elif result.endswith("-"):
            # Drop the hyphen only for long word-splits; keep compound
            # prefixes like "of-" / "up-".
            if _SOFT_HYPHEN_WORD.search(result):
                result = result[:-1] + line
            else:
                result = result + line
        else:
            result = result + " " + line
    return re.sub(r"[ \t]{2,}", " ", result).strip()


def flow_runs(runs: Sequence[Run]) -> list[Run]:
    """Apply :func:`flow_text` semantics to a run list (line breaks ->
    spaces, soft hyphens healed)."""
    out: list[Run] = []
    pending_break = False
    for r in runs:
        if r.text == "\n":
            pending_break = True
            continue
        if pending_break:
            pending_break = False
            if not out:
                out.append(r)
                continue
            prev = out[-1]
            if prev.text.endswith((" ", "\t")) or r.text.startswith(" "):
                pass  # already separated
            elif prev.text.endswith("-"):
                # Hyphen at the line end: heal long word-splits, keep
                # short compound prefixes ("of-" stays).
                if _SOFT_HYPHEN_WORD.search(prev.text):
                    prev.text = prev.text[:-1]
                out.append(r)
                continue
            else:
                out.append(Run(text=" ", font=prev.font, size=prev.size,
                               color=prev.color))
                out.append(r)
                continue
        out.append(r)
    # strip a stray leading space produced by a leading break
    while out and out[0].text == " ":
        out.pop(0)
    return out


# --------------------------------------------------------------------------
# Reading order (single + two column)
# --------------------------------------------------------------------------

def order_blocks(blocks: Sequence[DocBlock], page_width: float) -> list[DocBlock]:
    """Order blocks in reading order; detects simple two-column layouts."""
    if not blocks:
        return []
    mid = page_width / 2.0
    spanning = [b for b in blocks if (b.box[2] - b.box[0]) > 0.7 * page_width]
    others = [b for b in blocks if b not in spanning]

    def by_y(b):
        return (round(b.box[1], 1), round(b.box[0], 1))

    spanning.sort(key=by_y)
    if not others:
        return spanning

    right_starts = [b for b in others if b.box[0] >= mid - 5]
    two_col = False
    if len(right_starts) >= 3 and len(right_starts) <= 0.75 * len(others):
        # Right-half blocks must be genuinely column-sized, and left blocks
        # must not stretch across the middle (single-column false positive).
        right_widths = [b.box[2] - b.box[0] for b in right_starts]
        lefts = [b for b in others if b not in right_starts]
        if statistics.median(right_widths) < 0.55 * page_width and (
            not lefts or statistics.median([b.box[2] for b in lefts]) < mid + 0.08 * page_width
        ):
            two_col = True

    if two_col:
        left_col = sorted([b for b in others if b not in right_starts], key=by_y)
        right_col = sorted(right_starts, key=by_y)
        return spanning + left_col + right_col
    return spanning + sorted(others, key=by_y)


# --------------------------------------------------------------------------
# Page extraction (native text)
# --------------------------------------------------------------------------

def extract_page_blocks(
    page: fitz.Page,
    *,
    include_images: bool = True,
    include_tables: bool = True,
) -> list[DocBlock]:
    """Extract semantic blocks from one PyMuPDF page."""
    raw = page.get_text("dict", sort=True)
    blocks: list[DocBlock] = []

    for rb in raw.get("blocks", []):
        if rb.get("type", 0) != 0:
            continue  # images handled below via get_image_info
        runs: list[Run] = []
        lines_text: list[str] = []
        line_runs: list[list[Run]] = []
        for line in rb.get("lines", []):
            parts = []
            lruns: list[Run] = []
            span_meta = []  # (run, origin_y, size, super_flag)
            for span in line.get("spans", []):
                text = span.get("text", "")
                if not text:
                    continue
                bold, italic, mono, super_flag, small_caps = _flags_to_attrs(span)
                run = Run(
                    text=text,
                    font=_sanitize_font_name(span.get("font", "")),
                    size=float(span.get("size", 0)),
                    bold=bold, italic=italic, mono=mono,
                    color=_int_to_hex(int(span.get("color", 0))),
                    super=super_flag,
                    small_caps=small_caps,
                )
                lruns.append(run)
                parts.append(text)
                origin = span.get("origin")
                oy = float(origin[1]) if origin else None
                span_meta.append((run, oy, run.size, super_flag))
            # Baseline analysis: detect subscripts (and superscripts that the
            # flag missed) by comparing each span's baseline to the line's
            # dominant baseline.
            origins = [oy for _r, oy, _s, _sf in span_meta if oy is not None]
            if origins:
                dom_y = statistics.median(origins)
                sizes = [s for _r, _oy, s, _sf in span_meta if s > 0]
                dom_size = statistics.median(sizes) if sizes else 0.0
                for run, oy, size, super_flag in span_meta:
                    if oy is None or size <= 0 or super_flag:
                        continue
                    if oy > dom_y + 0.15 * dom_size and size < 0.9 * dom_size:
                        run.sub = True
                    elif oy < dom_y - 0.28 * dom_size and size < 0.95 * dom_size:
                        run.super = True
            if parts:
                lines_text.append("".join(parts))
                line_runs.append(lruns)
        if not line_runs:
            continue
        # Flatten runs and record line boundaries so consumers can restore
        # line breaks (without them adjacent lines would concatenate).
        for li, lruns in enumerate(line_runs):
            runs.extend(lruns)
            if li < len(line_runs) - 1:
                last = lruns[-1]
                runs.append(Run(text="\n", font=last.font, size=last.size,
                                bold=False, italic=False, mono=False,
                                color=last.color))
        text = "\n".join(lines_text)
        if not text.strip():
            continue

        mono_ratio = sum(len(r.text) for r in runs if r.mono) / max(1, sum(len(r.text) for r in runs))
        first_line = lines_text[0]
        box = tuple(rb.get("bbox", (0, 0, 0, 0)))

        if mono_ratio > 0.6:
            kind = "pre"
        elif _LIST_RE.match(first_line):
            kind = "list"
        else:
            kind = "paragraph"

        blocks.append(DocBlock(
            kind=kind,
            text=text,
            box=box,
            source="native",
            ordered=bool(_ORDERED_RE.match(first_line)),
            runs=runs,
        ))

    # Images (vector PDFs store them as XObjects; get_image_info finds all).
    if include_images:
        seen = set()
        try:
            for info in page.get_image_info(xrefs=True):
                xref = info.get("xref", 0)
                bbox = tuple(info.get("bbox", (0, 0, 0, 0)))
                key = (xref, tuple(round(v, 1) for v in bbox))
                if xref <= 0 or key in seen:
                    continue
                seen.add(key)
                blocks.append(DocBlock(
                    kind="image", box=bbox, source="native", meta={"xref": xref},
                ))
        except Exception:
            pass

    # Tables via PyMuPDF's table finder.
    if include_tables:
        try:
            tf = page.find_tables()
            table_blocks: list[DocBlock] = []
            for t in tf.tables:
                matrix = t.extract()
                if not matrix:
                    continue
                # Normalise cells to strings.
                rows = [["" if c is None else str(c).strip() for c in row] for row in matrix]
                if not any(any(c for c in row) for row in rows):
                    continue
                meta: dict = {}
                try:
                    cells = t.rows[0].cells
                    xs = sorted({round(c[0], 1) for c in cells if c})
                    x1s = [c[2] for c in cells if c]
                    if xs and x1s:
                        bounds = xs + [max(x1s)]
                        widths = [bounds[i + 1] - bounds[i]
                                  for i in range(len(bounds) - 1)]
                        total_w = sum(widths) or 1.0
                        meta["col_widths"] = [round(w / total_w, 4)
                                              for w in widths]
                except Exception:
                    meta = {}
                table_blocks.append(DocBlock(
                    kind="table", box=tuple(t.bbox), table=rows,
                    source="native", meta=meta,
                ))
            if table_blocks:
                # Drop text blocks that sit inside a table (they'd duplicate).
                def inside_table(b: DocBlock) -> bool:
                    cx = (b.box[0] + b.box[2]) / 2
                    cy = (b.box[1] + b.box[3]) / 2
                    for tb in table_blocks:
                        x0, y0, x1, y1 = tb.box
                        if x0 <= cx <= x1 and y0 <= cy <= y1:
                            return True
                    return False
                blocks = [b for b in blocks if not inside_table(b)]
                blocks.extend(table_blocks)
        except Exception:
            pass

    # Resolve image bytes (needs the document handle).
    doc = page.parent
    for b in blocks:
        if b.kind == "image":
            xref = b.meta.get("xref")
            if xref:
                try:
                    img = doc.extract_image(xref)
                    b.image_bytes = img.get("image")
                    b.image_ext = img.get("ext", "png")
                except Exception:
                    b.image_bytes = None

    return order_blocks(blocks, page.rect.width)


# --------------------------------------------------------------------------
# Document-level classification (headings / quotes / alignment)
# --------------------------------------------------------------------------

def _dominant_body_size(pages: Sequence[PageStructure]) -> float:
    weights: dict[float, float] = {}
    for page in pages:
        for b in page.blocks:
            if b.kind in ("table", "image"):
                continue
            for r in b.runs:
                if r.size > 0:
                    weights[round(r.size, 1)] = weights.get(round(r.size, 1), 0) + len(r.text)
    if not weights:
        return 11.0
    return max(weights.items(), key=lambda kv: kv[1])[0]


def classify_blocks(pages: Sequence[PageStructure], body_size: Optional[float] = None) -> float:
    """Promote headings/quotes and compute alignment in place.

    Returns the detected body font size.
    """
    if body_size is None:
        body_size = _dominant_body_size(pages)

    # Body text bounds (used for indentation/alignment decisions).
    body_blocks = [
        b for p in pages for b in p.blocks
        if b.kind in ("paragraph", "list") and b.runs
        and any(abs(r.size - body_size) < 0.6 for r in b.runs)
    ]
    body_left = min((b.box[0] for b in body_blocks), default=0.0)
    body_right = max((b.box[2] for b in body_blocks), default=0.0)

    # Paragraph metrics: line height + spacing between blocks (used by the
    # DOCX/HTML renderers to reproduce the source's vertical rhythm).
    for p in pages:
        flow = sorted(
            (b for b in p.blocks if b.kind not in ("table", "image")),
            key=lambda b: (round(b.box[1], 1), b.box[0]),
        )
        prev = None
        for b in flow:
            n_lines = max(1, b.text.count("\n") + 1)
            line_h = (b.box[3] - b.box[1]) / n_lines
            b.meta["line_height"] = round(line_h, 2)
            b.meta["space_before"] = 0.0
            if prev is not None:
                gap = b.box[1] - prev.box[3]
                overlap = min(prev.box[2], b.box[2]) - max(prev.box[0], b.box[0])
                if overlap > 0 and gap > 0.55 * line_h:
                    b.meta["space_before"] = round(gap - line_h, 1)
            prev = b
        # left indent relative to the body column (set later once known)
        for b in flow:
            b.meta["indent_left"] = round(b.box[0] - body_left, 1)

    # First pass: candidate headings.
    candidates = []
    for p in pages:
        for b in p.blocks:
            if b.kind not in ("paragraph", "list"):
                continue
            if not b.runs:
                continue
            text = b.text.strip()
            if not text or len(text) > 120:
                continue
            dominant = max(set(round(r.size, 1) for r in b.runs),
                           key=lambda s: sum(len(r.text) for r in b.runs if round(r.size, 1) == s))
            bold_chars = sum(len(r.text) for r in b.runs if r.bold)
            total_chars = max(1, sum(len(r.text) for r in b.runs))
            bold_ratio = bold_chars / total_chars
            n_lines = b.text.count("\n") + 1
            bigger = dominant > body_size * 1.15
            # Same-size bold short line (very common heading style).
            same_size_bold = (
                dominant >= body_size * 0.95
                and bold_ratio >= 0.55
                and n_lines <= 2
                and len(text) <= 90
                and not text.endswith((".", ",", ";", ":", "?", "!", "…"))
            )
            if (bigger or same_size_bold) and n_lines <= 3:
                candidates.append((p, b, dominant))

    # Heading levels by distinct size (largest -> h1).
    sizes = sorted({round(c[2], 1) for c in candidates}, reverse=True)
    for p, b, dominant in candidates:
        b.kind = "heading"
        b.level = min(6, sizes.index(round(dominant, 1)) + 1)

    # Quotes: modestly indented, normal-size, non-heading text that stays
    # within the body column (a bounded indent keeps right-hand *columns*
    # from being mistaken for quotes).
    body_width = max(1.0, body_right - body_left)
    for p in pages:
        for b in p.blocks:
            if b.kind != "paragraph":
                continue
            if not b.runs:
                continue
            if any(r.size > body_size * 1.05 for r in b.runs):
                continue
            indent = b.box[0] - body_left
            if (
                10 < indent <= 45
                and b.box[2] <= body_right + 5
                and (b.box[2] - b.box[0]) < 0.92 * body_width
            ):
                b.kind = "quote"

    # List nesting levels (indent depth relative to the body column).
    for p in pages:
        for b in p.blocks:
            if b.kind == "list":
                indent = b.box[0] - body_left
                b.level = 0 if indent < 14 else (1 if indent < 36 else 2)

    # Alignment.
    page_centers = {p.number: p.width / 2 for p in pages}
    for p in pages:
        pc = page_centers[p.number]
        for b in p.blocks:
            if b.kind in ("table", "image"):
                continue
            width = b.box[2] - b.box[0]
            bc = (b.box[0] + b.box[2]) / 2
            if width < 0.9 * (body_right - body_left) and abs(bc - pc) < 14 and b.box[0] > body_left + 12:
                b.align = "center"
            elif b.box[2] >= body_right - 6 and b.box[0] > body_left + 24 and width < 0.9 * (body_right - body_left):
                b.align = "right"
            elif (
                b.text.count("\n") >= 1
                and abs(b.box[0] - body_left) <= 8
                and b.box[2] >= body_right - 8
            ):
                # Both edges flush with the body column over multiple lines.
                b.align = "justify"
            else:
                b.align = "left"
    return body_size


# --------------------------------------------------------------------------
# OCR block mapping
# --------------------------------------------------------------------------

def docblocks_from_ocr(
    ocr_blocks,
    *,
    page_width: Optional[float] = None,
    scale: float = 1.0,
) -> list[DocBlock]:
    """Map :class:`pdf_tool.ocr.Block` objects to :class:`DocBlock`.

    ``scale`` converts OCR pixel units to points (72 / dpi) so the
    converters can reproduce the source's text sizes and spacing.
    ``page_width`` enables reading-order restoration (two-column pages).
    """
    out: list[DocBlock] = []
    for ob in ocr_blocks:
        kind = ob.kind
        line_h = float(ob.meta.get("line_height", 0) or 0)
        meta = {
            "font_size": round(line_h * scale * 0.75, 1) if line_h else 0.0,
            "line_height": round(line_h * scale, 2) if line_h else 0.0,
            "space_before": 0.0,
        }
        if kind == "heading":
            out.append(DocBlock(kind="heading", text=ob.text, box=ob.box,
                                level=max(1, min(6, ob.level or 2)),
                                source="ocr", meta=meta))
        elif kind == "list":
            out.append(DocBlock(kind="list", text=ob.text, box=ob.box,
                                ordered=bool(ob.ordered), source="ocr",
                                meta=meta))
        elif kind == "table":
            out.append(DocBlock(kind="table", text=ob.text, box=ob.box,
                                html=ob.html, source="ocr", meta=meta))
        elif kind == "pre":
            out.append(DocBlock(kind="pre", text=ob.text, box=ob.box,
                                source="ocr", meta=meta))
        else:
            out.append(DocBlock(kind="paragraph", text=ob.text, box=ob.box,
                                source="ocr", meta=meta))
    if page_width:
        out = order_blocks(out, page_width)
    return out


# --------------------------------------------------------------------------
# Document entry point
# --------------------------------------------------------------------------

def extract_document(
    input_path: str,
    *,
    page_range: Optional[Sequence[int]] = None,
    include_images: bool = True,
    include_tables: bool = True,
    progress: Progress = None,
) -> tuple[list[PageStructure], float]:
    """Extract structured blocks for every (selected) page.

    Returns ``(pages, body_size)``.
    """
    doc = fitz.open(input_path)
    try:
        total = len(doc)
        targets = list(page_range) if page_range else list(range(1, total + 1))
        pages: list[PageStructure] = []
        for i, pno in enumerate(targets):
            if pno < 1 or pno > total:
                raise ValueError(f"Page {pno} out of range 1-{total}.")
            page = doc[pno - 1]
            blocks = extract_page_blocks(
                page, include_images=include_images, include_tables=include_tables
            )
            pages.append(PageStructure(
                number=pno, width=page.rect.width, height=page.rect.height,
                blocks=blocks,
            ))
            if progress:
                progress(i + 1, len(targets))
        body_size = classify_blocks(pages)
        return pages, body_size
    finally:
        doc.close()


# ---------------------------------------------------------------------------
# Document-level language detection (auto mode for the converters)
# ---------------------------------------------------------------------------

def _native_sample(pages: Sequence[PageStructure], max_chars: int = 40000) -> str:
    parts: list[str] = []
    total = 0
    for ps in pages:
        for b in ps.blocks:
            t = b.text or ""
            if t.strip():
                parts.append(t)
                total += len(t)
                if total >= max_chars:
                    return "\n".join(parts)[:max_chars]
    return "\n".join(parts)


def detect_document_languages(
    requested: Optional[Sequence[str]],
    input_path: str,
    pages: Sequence[PageStructure],
    *,
    force_ocr: bool = False,
    engine_name: str = "",
    tesseract_cmd: Optional[str] = None,
    ocr_dpi: int = 150,
) -> tuple[list[str], str]:
    """Resolve OCR languages for a conversion: manual codes win, otherwise
    auto-detect from the document's native text and/or a scanned-page
    sample via Tesseract OSD. Returns ``(languages, reason)``."""
    req = [str(l) for l in (requested or []) if l]
    if req and "auto" not in req:
        return req, "manual selection"

    from ..langdetect import resolve_languages
    from ..ocr import engine_languages

    available = engine_languages(engine_name, tesseract_cmd=tesseract_cmd) if engine_name else None
    sample = _native_sample(pages)

    def _needs_ocr(ps: PageStructure) -> bool:
        return force_ocr or not any(
            b.kind in ("paragraph", "heading", "list", "quote", "pre", "table")
            for b in ps.blocks
        )

    image = None
    if len(sample.strip()) < 20 and any(_needs_ocr(ps) for ps in pages):
        first = next((ps for ps in pages if _needs_ocr(ps)), None)
        if first is not None:
            try:
                doc = fitz.open(input_path)
                try:
                    pix = doc[first.number - 1].get_pixmap(dpi=ocr_dpi)
                    from PIL import Image as _Image
                    import io as _io
                    image = _Image.open(_io.BytesIO(pix.tobytes("png")))
                finally:
                    doc.close()
            except Exception:
                image = None

    return resolve_languages(
        ["auto"],
        sample_text=sample,
        image=image,
        available=available,
        tesseract_cmd=tesseract_cmd,
    )


def page_has_text(page: fitz.Page) -> bool:
    try:
        return len(page.get_text("text").strip()) >= 3
    except Exception:
        return False
