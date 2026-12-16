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

def _flags_to_attrs(span) -> tuple[bool, bool, bool]:
    flags = int(span.get("flags", 0))
    font = (span.get("font") or "").lower()
    bold = bool(flags & _FLAG_BOLD) or "bold" in font or "black" in font or "heavy" in font
    italic = bool(flags & _FLAG_ITALIC) or "italic" in font or "oblique" in font
    mono = bool(flags & _FLAG_MONO) or any(m in font for m in _MONO_FONTS)
    return bold, italic, mono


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
            for span in line.get("spans", []):
                text = span.get("text", "")
                if not text:
                    continue
                bold, italic, mono = _flags_to_attrs(span)
                run = Run(
                    text=text,
                    font=_sanitize_font_name(span.get("font", "")),
                    size=float(span.get("size", 0)),
                    bold=bold, italic=italic, mono=mono,
                    color=_int_to_hex(int(span.get("color", 0))),
                )
                lruns.append(run)
                parts.append(text)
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
                table_blocks.append(DocBlock(
                    kind="table", box=tuple(t.bbox), table=rows, source="native",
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
            else:
                b.align = "left"
    return body_size


# --------------------------------------------------------------------------
# OCR block mapping
# --------------------------------------------------------------------------

def docblocks_from_ocr(ocr_blocks) -> list[DocBlock]:
    """Map :class:`pdf_tool.ocr.Block` objects to :class:`DocBlock`."""
    out: list[DocBlock] = []
    for ob in ocr_blocks:
        kind = ob.kind
        if kind == "heading":
            out.append(DocBlock(kind="heading", text=ob.text, box=ob.box,
                                level=max(1, min(6, ob.level or 2)), source="ocr"))
        elif kind == "list":
            out.append(DocBlock(kind="list", text=ob.text, box=ob.box,
                                ordered=bool(ob.ordered), source="ocr"))
        elif kind == "table":
            out.append(DocBlock(kind="table", text=ob.text, box=ob.box,
                                html=ob.html, source="ocr"))
        elif kind == "pre":
            out.append(DocBlock(kind="pre", text=ob.text, box=ob.box, source="ocr"))
        else:
            out.append(DocBlock(kind="paragraph", text=ob.text, box=ob.box,
                                source="ocr"))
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


def page_has_text(page: fitz.Page) -> bool:
    try:
        return len(page.get_text("text").strip()) >= 3
    except Exception:
        return False
