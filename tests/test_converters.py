"""Tests for the HTML5 and DOCX converters."""

import os
import re
import sys

import pymupdf as fitz
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from pdf_tool.converters import extract_document, pdf_to_docx, pdf_to_html  # noqa: E402
from pdf_tool.converters.structure import classify_blocks, order_blocks, DocBlock  # noqa: E402
from pdf_tool.ocr import Block as OcrBlock, Word  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))


# ---------------------------------------------------------------------------
# Fixtures: a structured PDF exercising every feature
# ---------------------------------------------------------------------------

def make_structured_pdf(path):
    doc = fitz.open()
    page = doc.new_page(width=595, height=842)  # A4

    # Title (large bold)
    page.insert_text((72, 90), "Annual Report 2026", fontsize=26,
                     fontname="hebo", color=(0.05, 0.1, 0.3))
    # Sub-heading (medium bold)
    page.insert_text((72, 130), "Executive Summary", fontsize=16, fontname="hebo")
    # Body paragraph (regular)
    body = ("The committee reviewed the programme of work and agreed the "
            "following priorities for the coming year in detail.")
    page.insert_textbox(fitz.Rect(72, 150, 523, 210), body, fontsize=11,
                        fontname="helv", align=0)
    # Bold + italic emphasis words
    page.insert_text((72, 240), "Key finding: ", fontsize=11, fontname="hebo")
    page.insert_text((152, 240), "growth remained ", fontsize=11, fontname="helv")
    page.insert_text((265, 240), "strong", fontsize=11, fontname="hebo")
    page.insert_text((305, 240), " throughout.", fontsize=11, fontname="helv")
    # Italic quote-like line
    page.insert_text((90, 285), "We must plan for the long term, not the next quarter.",
                     fontsize=11, fontname="heit")
    # List items
    page.insert_text((72, 330), "- First recommendation", fontsize=11, fontname="helv")
    page.insert_text((72, 350), "- Second recommendation", fontsize=11, fontname="helv")
    # Monospaced block
    page.insert_text((72, 400), "def compute():", fontsize=10, fontname="cour")
    page.insert_text((72, 414), "    return 42", fontsize=10, fontname="cour")
    # A real table via find_tables? draw lines + text
    x0, y0 = 72, 460
    cols = [72, 220, 360, 500]
    rows = [460, 485, 510, 535]
    for y in rows:
        page.draw_line(fitz.Point(x0, y), fitz.Point(500, y), width=0.6)
    for x in cols:
        page.draw_line(fitz.Point(x, rows[0]), fitz.Point(x, rows[-1]), width=0.6)
    headers = ["Item", "Q1", "Q2"]
    data = [
        ("Revenue", "120", "145"),
        ("Costs", "80", "90"),
    ]
    for ci, h in enumerate(headers):
        page.insert_text((cols[ci] + 6, rows[0] + 16), h, fontsize=10, fontname="hebo")
    for ri, row in enumerate(data):
        for ci, val in enumerate(row):
            page.insert_text((cols[ci] + 6, rows[ri + 1] + 16), val,
                             fontsize=10, fontname="helv")
    doc.save(path)
    doc.close()
    return path


def make_two_column_pdf(path):
    doc = fitz.open()
    page = doc.new_page(width=595, height=842)
    left = fitz.Rect(72, 90, 285, 780)
    right = fitz.Rect(310, 90, 523, 780)
    page.insert_textbox(left,
                        "Left column starts here with several lines of text. " * 8,
                        fontsize=10, fontname="helv")
    page.insert_textbox(right,
                        "Right column continues the story with more words. " * 8,
                        fontsize=10, fontname="helv")
    doc.save(path)
    doc.close()
    return path


class FakeEngine:
    label = "Fake"

    def recognize_words(self, img):
        return [Word("OCR", (10, 10, 60, 30), 1.0)]

    def recognize_blocks(self, img):
        return [
            OcrBlock(kind="heading", text="OCR Title", box=(10, 10, 200, 50), level=1),
            OcrBlock(kind="paragraph", text="Scanned paragraph text.", box=(10, 60, 300, 90)),
            OcrBlock(kind="list", text="- scanned bullet", box=(10, 100, 300, 120)),
        ]


# ---------------------------------------------------------------------------
# Structure extraction
# ---------------------------------------------------------------------------

def test_extract_document_finds_blocks(tmp_path):
    src = make_structured_pdf(str(tmp_path / "doc.pdf"))
    pages, body_size = extract_document(src)
    assert len(pages) == 1
    kinds = {b.kind for b in pages[0].blocks}
    assert "heading" in kinds
    assert "paragraph" in kinds
    assert "list" in kinds
    assert "table" in kinds
    assert 8 <= body_size <= 13


def test_heading_levels_ranked(tmp_path):
    src = make_structured_pdf(str(tmp_path / "doc.pdf"))
    pages, _ = extract_document(src)
    headings = [b for b in pages[0].blocks if b.kind == "heading"]
    assert headings, "expected headings"
    texts = [h.text for h in headings]
    assert any("Annual Report" in t for t in texts)
    # largest heading must be level 1
    title = next(h for h in headings if "Annual Report" in h.text)
    assert title.level == 1


def test_list_detection(tmp_path):
    src = make_structured_pdf(str(tmp_path / "doc.pdf"))
    pages, _ = extract_document(src)
    lists = [b for b in pages[0].blocks if b.kind == "list"]
    assert len(lists) >= 2
    assert all(not b.ordered for b in lists)  # "-" bullets are unordered


def test_preformatted_detection(tmp_path):
    src = make_structured_pdf(str(tmp_path / "doc.pdf"))
    pages, _ = extract_document(src)
    pres = [b for b in pages[0].blocks if b.kind == "pre"]
    assert pres, "monospaced block should become <pre>"
    assert "compute" in pres[0].text


def test_table_extraction(tmp_path):
    src = make_structured_pdf(str(tmp_path / "doc.pdf"))
    pages, _ = extract_document(src)
    tables = [b for b in pages[0].blocks if b.kind == "table"]
    assert tables, "drawn table should be detected"
    flat = " ".join(c for row in tables[0].table for c in row)
    assert "Item" in flat and "Revenue" in flat


def test_two_column_reading_order(tmp_path):
    src = make_two_column_pdf(str(tmp_path / "two.pdf"))
    pages, _ = extract_document(src)
    texts = [b.text for b in pages[0].blocks if b.kind == "paragraph"]
    joined = " ".join(texts)
    li = joined.find("Left column")
    ri = joined.find("Right column")
    assert li != -1 and ri != -1
    assert li < ri, "left column must be read before right column"


def test_order_blocks_single_column():
    blocks = [
        DocBlock(kind="paragraph", text="second", box=(72, 200, 400, 220)),
        DocBlock(kind="paragraph", text="first", box=(72, 100, 400, 120)),
    ]
    ordered = order_blocks(blocks, 595)
    assert [b.text for b in ordered] == ["first", "second"]


def test_classify_quote_detection(tmp_path):
    src = make_structured_pdf(str(tmp_path / "doc.pdf"))
    pages, body = extract_document(src)
    # The indented italic line should be promoted to a quote
    quotes = [b for b in pages[0].blocks if b.kind == "quote"]
    assert any("long term" in q.text for q in quotes)


# ---------------------------------------------------------------------------
# HTML output
# ---------------------------------------------------------------------------

def test_html_structure_and_styles(tmp_path):
    src = make_structured_pdf(str(tmp_path / "doc.pdf"))
    out = str(tmp_path / "doc.html")
    res = pdf_to_html(src, out)
    content = open(out, encoding="utf-8").read()

    assert content.startswith("<!DOCTYPE html>")
    assert '<meta charset="utf-8">' in content
    assert "<title>" in content
    # semantics
    assert re.search(r"<h1[^>]*>.*Annual Report", content, re.S)
    assert re.search(r"<h2[^>]*>.*Executive Summary", content, re.S)
    assert "<ul>" in content
    assert "<li>" in content
    assert "<table>" in content and "<th>" in content
    assert re.search(r"<blockquote[ >]", content)
    assert "<pre>" in content
    # typography
    assert "<strong>" in content          # bold runs preserved
    assert re.search(r"<em>", content) or "italic" in content
    assert "font-size" in content         # size deviation preserved
    assert "color:#" in content.lower() or "color: #" in content.lower()
    # page wrapper + print css
    assert 'class="page" data-page="1"' in content
    assert "@media print" in content
    assert res["pages"] == 1
    assert res["blocks"] > 5


def test_html_escapes_special_chars(tmp_path):
    doc = fitz.open()
    page = doc.new_page(width=300, height=200)
    page.insert_text((20, 40), "<script>alert('x')</script> & more", fontsize=11)
    src = str(tmp_path / "esc.pdf")
    doc.save(src)
    doc.close()
    out = str(tmp_path / "esc.html")
    pdf_to_html(src, out, include_page_divs=False)
    content = open(out, encoding="utf-8").read()
    assert "<script>alert" not in content
    assert "&lt;script&gt;" in content
    assert "&amp; more" in content


def test_html_ocr_fallback(tmp_path):
    """A page with no text layer must go through the OCR engine."""
    doc = fitz.open()
    for _ in range(2):
        page = doc.new_page(width=300, height=200)
        page.draw_rect(fitz.Rect(20, 20, 280, 180), width=1)
    src = str(tmp_path / "scan.pdf")
    doc.save(src)
    doc.close()
    out = str(tmp_path / "scan.html")
    res = pdf_to_html(src, out, ocr_engine_instance=FakeEngine())
    content = open(out, encoding="utf-8").read()
    assert res["ocr_pages"] == 2
    assert "OCR Title" in content
    assert "<h1" in content
    assert "Scanned paragraph text." in content


def test_html_custom_title_and_lang(tmp_path):
    src = make_structured_pdf(str(tmp_path / "doc.pdf"))
    out = str(tmp_path / "t.html")
    pdf_to_html(src, out, title="Custom Title", lang="de")
    content = open(out, encoding="utf-8").read()
    assert "<title>Custom Title</title>" in content
    assert '<html lang="de">' in content


def test_html_page_range(tmp_path):
    src = make_structured_pdf(str(tmp_path / "doc.pdf"))
    # make 3-page doc
    doc = fitz.open(src)
    doc.new_page()
    doc.new_page()
    doc.save(src.replace(".pdf", "_3.pdf"))
    doc.close()
    out = str(tmp_path / "r.html")
    res = pdf_to_html(src.replace(".pdf", "_3.pdf"), out, page_range=[2, 3])
    assert res["pages"] == 2
    content = open(out, encoding="utf-8").read()
    assert 'data-page="2"' in content and 'data-page="3"' in content
    assert 'data-page="1"' not in content


def test_html_invalid_page_range(tmp_path):
    src = make_structured_pdf(str(tmp_path / "doc.pdf"))
    with pytest.raises(ValueError, match="out of range"):
        pdf_to_html(src, str(tmp_path / "x.html"), page_range=[9])


# ---------------------------------------------------------------------------
# DOCX output
# ---------------------------------------------------------------------------

def test_docx_structure(tmp_path):
    from docx import Document as OpenDocx

    src = make_structured_pdf(str(tmp_path / "doc.pdf"))
    out = str(tmp_path / "doc.docx")
    res = pdf_to_docx(src, out)
    d = OpenDocx(out)

    styles_used = [p.style.name for p in d.paragraphs]
    assert any(s.startswith("Heading") for s in styles_used), styles_used
    # bold run preserved
    bold_runs = [r for p in d.paragraphs for r in p.runs if r.bold]
    assert bold_runs, "expected bold runs"
    # italic quote run
    italic_runs = [r for p in d.paragraphs for r in p.runs if r.italic]
    assert italic_runs, "expected italic runs"
    # table present
    assert len(d.tables) >= 1
    if d.tables:
        flat = " ".join(c.text for row in d.tables[0].rows for c in row.cells)
        assert "Item" in flat
    assert res["pages"] == 1
    assert os.path.getsize(out) > 5000


def test_docx_lists_and_pre(tmp_path):
    from docx import Document as OpenDocx

    src = make_structured_pdf(str(tmp_path / "doc.pdf"))
    out = str(tmp_path / "doc.docx")
    pdf_to_docx(src, out)
    d = OpenDocx(out)
    styles = [p.style.name for p in d.paragraphs]
    assert "List Bullet" in styles, styles
    # preformatted text present in some run
    all_text = "\n".join(r.text for p in d.paragraphs for r in p.runs)
    assert "def compute" in all_text


def test_docx_ocr_fallback(tmp_path):
    from docx import Document as OpenDocx

    doc = fitz.open()
    for _ in range(2):
        page = doc.new_page(width=300, height=200)
        page.draw_rect(fitz.Rect(20, 20, 280, 180), width=1)
    src = str(tmp_path / "scan.pdf")
    doc.save(src)
    doc.close()
    out = str(tmp_path / "scan.docx")
    res = pdf_to_docx(src, out, ocr_engine_instance=FakeEngine())
    d = OpenDocx(out)
    all_text = "\n".join(p.text for p in d.paragraphs)
    assert res["ocr_pages"] == 2
    assert "OCR Title" in all_text
    assert "Scanned paragraph text." in all_text


def test_docx_title_property(tmp_path):
    src = make_structured_pdf(str(tmp_path / "doc.pdf"))
    out = str(tmp_path / "doc.docx")
    pdf_to_docx(src, out, title="Report X")
    from docx import Document as OpenDocx
    d = OpenDocx(out)
    assert d.core_properties.title == "Report X"


def test_docx_multipage_breaks(tmp_path):
    doc = fitz.open()
    for i in range(3):
        page = doc.new_page(width=300, height=200)
        page.insert_text((20, 40), f"Page {i + 1}", fontsize=12)
    src = str(tmp_path / "three.pdf")
    doc.save(src)
    doc.close()
    out = str(tmp_path / "three.docx")
    res = pdf_to_docx(src, out)
    assert res["pages"] == 3
    from docx import Document as OpenDocx
    d = OpenDocx(out)
    # verify a page-break element exists in the xml
    xml = d.element.xml
    assert 'w:type="page"' in xml
