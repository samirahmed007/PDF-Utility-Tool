"""Tests for fidelity upgrades: line-flow, run attributes, layout metadata,
nested lists, page geometry and OCR reading order."""

import os
import re
import sys

import pymupdf as fitz
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from pdf_tool.converters.structure import (  # noqa: E402
    DocBlock,
    Run,
    _flags_to_attrs,
    classify_blocks,
    docblocks_from_ocr,
    flow_runs,
    flow_text,
)
from pdf_tool.converters.html import _block_style, _render_list_group, _runs_to_html  # noqa: E402
from pdf_tool.ocr import Block as OcrBlock  # noqa: E402
from pdf_tool.ocr import Word  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))


# ---------------------------------------------------------------------------
# Line flow (hard-wrapped PDF text -> reflowable HTML/Word text)
# ---------------------------------------------------------------------------

def test_flow_text_heals_hyphenated_break():
    assert flow_text("inter-\nnational trade") == "international trade"
    assert flow_text("state-of-\nthe-art") == "state-of-the-art"


def test_flow_text_joins_lines_with_spaces():
    assert flow_text("first line\nsecond line\nthird") == \
        "first line second line third"


def test_flow_text_collapses_whitespace():
    assert flow_text("a  \n  b") == "a b"


def test_flow_runs_inserts_space_at_break():
    runs = [Run("hello"), Run("\n"), Run("world")]
    out = flow_runs(runs)
    assert [r.text for r in out] == ["hello", " ", "world"]


def test_flow_runs_drops_space_when_already_present():
    runs = [Run("hello "), Run("\n"), Run("world")]
    assert [r.text for r in flow_runs(runs)] == ["hello ", "world"]


def test_flow_runs_heals_hyphen_break():
    runs = [Run("inter-"), Run("\n"), Run("national")]
    out = flow_runs(runs)
    assert out[0].text == "inter"
    assert out[1].text == "national"


# ---------------------------------------------------------------------------
# Span attribute decoding (flags + font names)
# ---------------------------------------------------------------------------

def test_flags_decode_bold_italic_mono_super():
    bold, italic, mono, super_, caps = _flags_to_attrs(
        {"flags": 16 | 2, "font": "X"})
    assert bold and italic and not mono and not super_ and not caps

    bold, italic, mono, super_, caps = _flags_to_attrs(
        {"flags": 1, "font": "X"})
    assert super_ and not bold


def test_font_name_fallbacks_bold_and_small_caps():
    _b, _i, _m, _s, caps = _flags_to_attrs(
        {"flags": 0, "font": "LegacySansStd-Book-SC700"})
    assert caps, "SC700 font must decode as small-caps"
    bold, *_ = _flags_to_attrs({"flags": 0, "font": "ABCDEF+Arial-BoldMT"})
    assert bold


# ---------------------------------------------------------------------------
# Layout metadata: justify, list nesting levels, spacing
# ---------------------------------------------------------------------------

def _page(blocks, width=595.0):
    from pdf_tool.converters.structure import PageStructure
    return PageStructure(number=1, width=width, height=842, blocks=blocks)


def test_classify_justified_blocks():
    body = DocBlock(kind="paragraph", text="a\nb\nc",
                    box=(72, 100, 523, 140),
                    runs=[Run("body", size=11)])
    pages = [_page([body])]
    classify_blocks(pages, body_size=11)
    assert body.align == "justify"


def test_classify_list_nesting_levels():
    lvl0 = DocBlock(kind="list", text="- top", box=(72, 100, 300, 112),
                    runs=[Run("- top", size=11)])
    lvl1 = DocBlock(kind="list", text="- nested", box=(100, 120, 320, 132),
                    runs=[Run("- nested", size=11)])
    lvl2 = DocBlock(kind="list", text="- deep", box=(130, 140, 340, 152),
                    runs=[Run("- deep", size=11)])
    pages = [_page([lvl0, lvl1, lvl2])]
    classify_blocks(pages, body_size=11)
    assert (lvl0.level, lvl1.level, lvl2.level) == (0, 1, 2)


def test_classify_records_spacing_and_indent():
    p1 = DocBlock(kind="paragraph", text="one\ntwo",
                  box=(72, 100, 523, 130), runs=[Run("one two", size=11)])
    p2 = DocBlock(kind="paragraph", text="three\nfour",
                  box=(72, 170, 523, 200), runs=[Run("three four", size=11)])
    pages = _page([p1, p2])
    classify_blocks([pages], body_size=11)
    assert p1.meta.get("line_height", 0) > 0
    # 40pt gap between blocks - 15pt line height -> meaningful space_before
    assert p2.meta.get("space_before", 0) > 5
    assert abs(p1.meta.get("indent_left", 0)) < 0.01


# ---------------------------------------------------------------------------
# OCR mapping: reading order + scaled font sizes
# ---------------------------------------------------------------------------

def test_docblocks_from_ocr_orders_two_columns():
    left1 = OcrBlock(kind="paragraph", text="L1", box=(10, 10, 200, 30))
    right1 = OcrBlock(kind="paragraph", text="R1", box=(310, 12, 500, 32))
    left2 = OcrBlock(kind="paragraph", text="L2", box=(10, 40, 200, 60))
    right2 = OcrBlock(kind="paragraph", text="R2", box=(310, 42, 500, 62))
    right3 = OcrBlock(kind="paragraph", text="R3", box=(310, 72, 500, 92))
    blocks = docblocks_from_ocr([left1, right1, left2, right2, right3],
                                page_width=510)
    texts = [b.text for b in blocks]
    assert texts == ["L1", "L2", "R1", "R2", "R3"]


def test_docblocks_from_ocr_scales_font_size():
    ob = OcrBlock(kind="paragraph", text="x", box=(0, 0, 100, 20),
                  meta={"line_height": 24})  # 24px at 150 dpi
    [db] = docblocks_from_ocr([ob], scale=72.0 / 150)
    # 24px * (72/150) * 0.75 = 8.64pt
    assert 7.5 <= db.meta["font_size"] <= 9.5


# ---------------------------------------------------------------------------
# HTML rendering: sup/sub/small-caps, nested lists, @page size
# ---------------------------------------------------------------------------

def test_runs_to_html_sup_sub_small_caps():
    html = _runs_to_html(
        [Run("x", super=True), Run("2", super=False), Run("y", small_caps=True)],
        body_size=11)
    assert re.search(r"<sup>.*x.*</sup>", html)
    assert "font-variant:small-caps" in html


def test_runs_to_html_flows_line_breaks():
    html = _runs_to_html([Run("line one"), Run("\n"), Run("line two")], 11)
    assert re.sub(r"<[^>]+>", "", html) == "line one line two"


def test_render_list_group_nests_levels():
    items = [
        DocBlock(kind="list", text="- one", level=0, runs=[Run("one")]),
        DocBlock(kind="list", text="- nested", level=1, runs=[Run("nested")]),
        DocBlock(kind="list", text="- two", level=0, runs=[Run("two")]),
    ]
    html = _render_list_group(items, body_size=11)
    flat = re.sub(r"<[^>]+>", "|", html)
    assert html.count("<ul>") == 2           # outer + one nested
    assert html.count("</ul>") == 2
    # nesting: outer li contains a nested <ul> before its </li>
    assert re.search(r"<li>.*<ul><li>.*nested.*</li></ul>.*</li>", html, re.S)
    assert "two" in flat


def test_block_style_justify_and_spacing():
    b = DocBlock(kind="paragraph", text="a\nb", align="justify",
                 meta={"line_height": 14, "space_before": 12})
    style = _block_style(b, body_size=11)
    assert "text-align:justify" in style
    assert "line-height:" in style
    assert "margin-top:12pt" in style


def test_html_output_has_page_size_and_justify(tmp_path):
    doc = fitz.open()
    page = doc.new_page(width=400, height=700)
    # justified-looking paragraph filling the text column
    page.insert_textbox(fitz.Rect(40, 60, 360, 300),
                        "word " * 120, fontsize=11, fontname="helv", align=3)
    src = str(tmp_path / "g.pdf")
    doc.save(src)
    doc.close()
    out = str(tmp_path / "g.html")
    from pdf_tool.converters import pdf_to_html
    pdf_to_html(src, out)
    content = open(out, encoding="utf-8").read()
    assert "@page { size: 400pt 700pt;" in content
    assert "text-align:justify" in content


# ---------------------------------------------------------------------------
# DOCX: page geometry mirrors the source
# ---------------------------------------------------------------------------

def test_docx_section_matches_source_page(tmp_path):
    doc = fitz.open()
    page = doc.new_page(width=400, height=700)
    page.insert_text((40, 60), "Hello geometry", fontsize=12)
    src = str(tmp_path / "geo.pdf")
    doc.save(src)
    doc.close()
    out = str(tmp_path / "geo.docx")
    from pdf_tool.converters import pdf_to_docx
    pdf_to_docx(src, out)
    from docx import Document as OpenDocx
    d = OpenDocx(out)
    section = d.sections[0]
    # twips -> points (1 pt = 12700 EMU; python-docx Length exposes .pt)
    assert abs(section.page_width.pt - 400) < 1.0
    assert abs(section.page_height.pt - 700) < 1.0


# ---------------------------------------------------------------------------
# Searchable PDF auto-language
# ---------------------------------------------------------------------------

def test_searchable_pdf_auto_languages(tmp_path):
    from pdf_tool.ocr import searchable_pdf

    doc = fitz.open()
    page = doc.new_page(width=300, height=200)
    page.insert_text((20, 40), "The committee reviewed the programme "
                               "of work and agreed the priorities.",
                     fontsize=11)
    src = str(tmp_path / "lang.pdf")
    doc.save(src)
    doc.close()

    class FakeEngine:
        label = "Fake"

        def recognize_words(self, img):
            return [Word("hi", (10, 10, 40, 24), 1.0)]

    out = str(tmp_path / "lang_out.pdf")
    res = searchable_pdf(src, out, engine="tesseract",
                         languages=["auto"],
                         engine_instance=FakeEngine(),
                         force_ocr=True)
    assert res["languages"] == ["eng"]
    assert "auto-detected" in res["language_source"]
