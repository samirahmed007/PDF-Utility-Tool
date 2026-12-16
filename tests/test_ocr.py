"""Tests for the OCR layer (engine abstraction + searchable PDF).

The real PaddleOCR / Pix2Text / Tesseract binaries are optional; these tests
cover the engine contract with a fake engine (always runs) plus availability
reporting for the optional engines.
"""

import os
import sys

import pymupdf as fitz
import pytest
from PIL import Image, ImageDraw

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from pdf_tool.ocr import (  # noqa: E402
    Block,
    ENGINE_PADDLE,
    ENGINE_PIX2TEXT,
    ENGINE_TESSERACT,
    OCRError,
    TesseractEngine,
    Word,
    create_engine,
    engine_available,
    merge_lines_to_blocks,
    normalize_box,
    searchable_pdf,
)

HERE = os.path.dirname(os.path.abspath(__file__))


# ---------------------------------------------------------------------------
# Fake engine
# ---------------------------------------------------------------------------

class FakeEngine:
    """Stands in for a real OCR engine: 'reads' a known word list."""

    name = "fake"
    label = "Fake"

    def __init__(self, words=None, blocks=None):
        self.words = words or []
        self.blocks = blocks or []

    def recognize_words(self, img):
        return list(self.words)

    def recognize_blocks(self, img):
        return list(self.blocks)


def make_scanned_like_pdf(path, pages=2):
    """A PDF whose pages contain only an image (no text layer)."""
    doc = fitz.open()
    for _ in range(pages):
        page = doc.new_page(width=300, height=400)
        # white background + black rect: no text layer
        page.draw_rect(fitz.Rect(50, 50, 250, 350), color=(0, 0, 0), width=2)
        # rasterise a small text image so the page really is image-only
        img = Image.new("RGB", (300, 400), "white")
        d = ImageDraw.Draw(img)
        d.text((30, 40), "Hello OCR World", fill="black")
        d.text((30, 90), "Second line here", fill="black")
        import io as _io
        buf = _io.BytesIO()
        img.save(buf, format="PNG")
        page.insert_image(page.rect, stream=buf.getvalue())
    doc.save(path)
    doc.close()
    return path


def make_text_pdf(path, pages=1):
    doc = fitz.open()
    for i in range(pages):
        page = doc.new_page(width=300, height=400)
        page.insert_text((30, 50), f"Native text {i + 1}", fontsize=14)
    doc.save(path)
    doc.close()
    return path


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def test_normalize_box_shapes():
    assert normalize_box([1, 2, 3, 4]) == (1.0, 2.0, 3.0, 4.0)
    assert normalize_box([[1, 2], [3, 2], [3, 4], [1, 4]]) == (1.0, 2.0, 3.0, 4.0)
    assert normalize_box([1, 2, 3, 2, 3, 4, 1, 4]) == (1.0, 2.0, 3.0, 4.0)
    assert normalize_box(None) == (0.0, 0.0, 0.0, 0.0)


def test_merge_lines_builds_paragraphs():
    lines = [
        ("First line of text", (10, 10, 200, 30)),
        ("continues here", (10, 34, 180, 54)),
        ("• bullet one", (10, 80, 150, 100)),
        ("• bullet two", (10, 104, 155, 124)),
    ]
    blocks = merge_lines_to_blocks(lines)
    kinds = [b.kind for b in blocks]
    assert kinds == ["paragraph", "list", "list"]
    assert blocks[0].text == "First line of text continues here"


def test_merge_lines_promotes_tall_lines_to_heading():
    lines = [
        ("A VERY LARGE TITLE", (10, 10, 300, 40)),   # 30pt tall
        ("body text that is normal sized", (10, 60, 250, 74)),  # 14pt
    ]
    blocks = merge_lines_to_blocks(lines)
    assert blocks[0].kind == "heading"
    assert blocks[1].kind == "paragraph"


# ---------------------------------------------------------------------------
# Engine registry / availability
# ---------------------------------------------------------------------------

def test_unknown_engine_raises():
    with pytest.raises(OCRError, match="Unknown OCR engine"):
        create_engine("nope")


def test_engine_available_reports_missing_optional_engines():
    for name in (ENGINE_PADDLE, ENGINE_PIX2TEXT):
        ok, reason = engine_available(name)
        if not ok:
            assert "not installed" in reason or "Install" in reason


def test_tesseract_availability_message():
    ok, reason = TesseractEngine.available()
    # Tesseract binary is not present in CI; message must be helpful.
    if not ok:
        assert "Tesseract" in reason or "tesseract" in reason


def test_create_tesseract_engine_without_binary_raises():
    try:
        ok, _ = TesseractEngine.available()
    except Exception:
        ok = False
    if not ok:
        with pytest.raises(OCRError, match="Tesseract"):
            TesseractEngine(languages=["eng"])


# ---------------------------------------------------------------------------
# Searchable PDF
# ---------------------------------------------------------------------------

def test_searchable_pdf_adds_invisible_text_layer(tmp_path):
    src = make_scanned_like_pdf(str(tmp_path / "scan.pdf"), pages=2)
    out = str(tmp_path / "searchable.pdf")
    fake = FakeEngine(words=[
        Word("Hello", (30, 40, 90, 60), 0.99),
        Word("OCR", (100, 40, 150, 60), 0.98),
    ])
    res = searchable_pdf(src, out, engine_instance=fake, dpi=72)
    assert res["ocr_pages"] == 2
    assert res["words"] == 4  # 2 words x 2 pages

    doc = fitz.open(out)
    try:
        assert len(doc) == 2
        # page size preserved exactly
        assert abs(doc[0].rect.width - 300) < 0.01
        assert abs(doc[0].rect.height - 400) < 0.01
        # invisible layer is extractable -> searchable
        text = doc[0].get_text("text")
        assert "Hello" in text and "OCR" in text
        # original vector content still present (drawings kept)
        assert len(doc[0].get_drawings()) >= 1
    finally:
        doc.close()


def test_searchable_pdf_skips_pages_with_text_layer(tmp_path):
    src = make_text_pdf(str(tmp_path / "text.pdf"), pages=2)
    out = str(tmp_path / "out.pdf")
    fake = FakeEngine(words=[Word("SHOULD_NOT_APPEAR", (10, 10, 200, 30), 1.0)])
    res = searchable_pdf(src, out, engine_instance=fake, dpi=72)
    assert res["ocr_pages"] == 0  # native text pages skipped
    doc = fitz.open(out)
    try:
        assert "SHOULD_NOT_APPEAR" not in doc[0].get_text()
        assert "Native text 1" in doc[0].get_text()
    finally:
        doc.close()


def test_searchable_pdf_force_ocr(tmp_path):
    src = make_text_pdf(str(tmp_path / "text.pdf"), pages=1)
    out = str(tmp_path / "out.pdf")
    fake = FakeEngine(words=[Word("FORCED", (10, 10, 150, 30), 1.0)])
    res = searchable_pdf(src, out, engine_instance=fake, dpi=72, force_ocr=True)
    assert res["ocr_pages"] == 1
    doc = fitz.open(out)
    try:
        assert "FORCED" in doc[0].get_text()
    finally:
        doc.close()


def test_searchable_pdf_min_confidence_filter(tmp_path):
    src = make_scanned_like_pdf(str(tmp_path / "scan.pdf"), pages=1)
    out = str(tmp_path / "out.pdf")
    fake = FakeEngine(words=[
        Word("keep", (10, 10, 60, 30), 0.9),
        Word("drop", (10, 40, 60, 60), 0.2),
    ])
    res = searchable_pdf(src, out, engine_instance=fake, dpi=72, min_confidence=0.5)
    assert res["words"] == 1
    doc = fitz.open(out)
    try:
        text = doc[0].get_text()
        assert "keep" in text and "drop" not in text
    finally:
        doc.close()


def test_searchable_pdf_page_range(tmp_path):
    src = make_scanned_like_pdf(str(tmp_path / "scan.pdf"), pages=3)
    out = str(tmp_path / "out.pdf")
    fake = FakeEngine(words=[Word("onlypage2", (10, 10, 120, 30), 1.0)])
    res = searchable_pdf(src, out, engine_instance=fake, dpi=72, page_range=[2])
    assert res["ocr_pages"] == 1
    doc = fitz.open(out)
    try:
        assert "onlypage2" not in doc[0].get_text()
        assert "onlypage2" in doc[1].get_text()
    finally:
        doc.close()


def test_searchable_pdf_invalid_page_range(tmp_path):
    src = make_scanned_like_pdf(str(tmp_path / "scan.pdf"), pages=2)
    with pytest.raises(ValueError, match="out of range"):
        searchable_pdf(src, str(tmp_path / "o.pdf"),
                       engine_instance=FakeEngine(), page_range=[9])


def test_searchable_pdf_progress_and_status(tmp_path):
    src = make_scanned_like_pdf(str(tmp_path / "scan.pdf"), pages=2)
    out = str(tmp_path / "out.pdf")
    prog, stat = [], []
    searchable_pdf(
        src, out, engine_instance=FakeEngine(words=[Word("x", (1, 1, 10, 10), 1.0)]),
        dpi=72, progress=lambda d, t: prog.append((d, t)), status=stat.append,
    )
    assert prog[-1] == (2, 2)
    assert any("OCR page" in s for s in stat)


# ---------------------------------------------------------------------------
# Rotated page handling
# ---------------------------------------------------------------------------

def test_searchable_pdf_rotated_page(tmp_path):
    doc = fitz.open()
    page = doc.new_page(width=300, height=400)
    page.draw_rect(fitz.Rect(40, 40, 200, 120), color=(0, 0, 0), width=1)
    page.set_rotation(90)
    src = str(tmp_path / "rot.pdf")
    doc.save(src)
    doc.close()

    out = str(tmp_path / "out.pdf")
    fake = FakeEngine(words=[Word("ROT", (50, 50, 150, 90), 1.0)])
    searchable_pdf(src, out, engine_instance=fake, dpi=72, force_ocr=True)
    d2 = fitz.open(out)
    try:
        # text must be extractable (placed somewhere sane)
        assert "ROT" in d2[0].get_text()
    finally:
        d2.close()
