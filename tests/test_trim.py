"""Tests for the trim/crop engine (Acrobat-style Trim Pages)."""

import os
import sys

import pymupdf as fitz
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from pdf_tool.trim import (  # noqa: E402
    TrimSpec,
    compute_fixed_rect,
    compute_margins_rect,
    compute_trim_rect,
    describe_sizes,
    from_points,
    to_points,
    trim_document,
    validate_spec,
)

HERE = os.path.dirname(os.path.abspath(__file__))
TRIM_PDF = os.path.join(HERE, "Test_Trim.pdf")  # 79 pages, 552.76 x 751.18 pt


# ---------------------------------------------------------------------------
# Pure maths
# ---------------------------------------------------------------------------

def test_units_roundtrip():
    assert to_points(1, "Inches (in)") == 72.0
    mm = to_points(25.4, "Millimeters (mm)")
    assert abs(mm - 72.0) < 1e-9
    assert abs(from_points(to_points(165, "Millimeters (mm)"), "Millimeters (mm)") - 165) < 1e-9


def test_fixed_rect_center_anchor():
    base = fitz.Rect(0, 0, 552.756, 751.181)
    r = compute_fixed_rect(base, 468.5, 665.2, "Center")
    assert abs(r.width - 468.5) < 1e-6
    assert abs(r.height - 665.2) < 1e-6
    # centered
    assert abs(r.x0 - (552.756 - 468.5) / 2) < 1e-6
    assert abs(r.y0 - (751.181 - 665.2) / 2) < 1e-6


def test_fixed_rect_corner_anchors():
    base = fitz.Rect(10, 20, 510, 420)
    tl = compute_fixed_rect(base, 100, 50, "Top Left")
    assert (tl.x0, tl.y0) == (10, 20)
    br = compute_fixed_rect(base, 100, 50, "Bottom Right")
    assert abs(br.x1 - 510) < 1e-9 and abs(br.y1 - 420) < 1e-9
    tr = compute_fixed_rect(base, 100, 50, "Top Right")
    assert abs(tr.x1 - 510) < 1e-9 and abs(tr.y0 - 20) < 1e-9


def test_fixed_rect_clamps_to_base():
    base = fitz.Rect(0, 0, 100, 100)
    r = compute_fixed_rect(base, 500, 500, "Center")
    assert r.width == 100 and r.height == 100


def test_margins_rect():
    base = fitz.Rect(0, 0, 400, 600)
    r = compute_margins_rect(base, 10, 20, 30, 40)
    assert (r.x0, r.y0, r.x1, r.y1) == (30, 10, 360, 580)


def test_describe_sizes_mentions_example_trim():
    base = fitz.Rect(0, 0, 552.756, 751.181)
    spec = TrimSpec(mode="fixed", unit="Millimeters (mm)", width=165, height=235)
    text = describe_sizes(spec, base)
    assert "165.0 x 235.0 mm" in text


# ---------------------------------------------------------------------------
# Validation
# ---------------------------------------------------------------------------

def test_validate_spec_ok():
    spec = TrimSpec(mode="fixed", width=165, height=235, end_page=0)
    assert validate_spec(spec, 79) == []


def test_validate_spec_bad_range():
    spec = TrimSpec(mode="fixed", start_page=5, end_page=3)
    assert any("End page" in e for e in validate_spec(spec, 79))


def test_validate_spec_negative_margin():
    spec = TrimSpec(mode="margins", margin_left=-5)
    assert any("negative" in e for e in validate_spec(spec, 79))


# ---------------------------------------------------------------------------
# Document-level behaviour
# ---------------------------------------------------------------------------

def test_trim_example_165x235mm(tmp_path):
    """The shipped example: trim 165 x 235 mm off the Test_Trim.pdf pages."""
    out = str(tmp_path / "trimmed.pdf")
    spec = TrimSpec(mode="fixed", unit="Millimeters (mm)", width=165, height=235,
                    anchor="Center", start_page=1, end_page=3)
    stats = trim_document(TRIM_PDF, out, spec)
    assert stats["pages"] == 3
    doc = fitz.open(out)
    try:
        expect_w = to_points(165, "Millimeters (mm)")
        expect_h = to_points(235, "Millimeters (mm)")
        for i in range(3):
            box = doc[i].cropbox
            assert abs(box.width - expect_w) < 0.5, box
            assert abs(box.height - expect_h) < 0.5, box
        # untouched pages keep original size
        assert abs(doc[10].cropbox.width - 552.756) < 0.5
    finally:
        doc.close()


def test_trim_margins_mode(tmp_path):
    out = str(tmp_path / "margins.pdf")
    spec = TrimSpec(mode="margins", unit="Points (pt)", margin_top=10, margin_bottom=20,
                    margin_left=15, margin_right=25, start_page=1, end_page=1)
    trim_document(TRIM_PDF, out, spec)
    doc = fitz.open(out)
    try:
        box = doc[0].cropbox
        assert abs(box.width - (552.756 - 40)) < 0.5
        assert abs(box.height - (751.181 - 30)) < 0.5
    finally:
        doc.close()


def test_trim_content_mode_finds_ink(tmp_path):
    """A PDF with a small black rectangle must be cropped near that rect."""
    src = str(tmp_path / "ink.pdf")
    doc = fitz.open()
    page = doc.new_page(width=400, height=600)
    page.draw_rect(fitz.Rect(100, 150, 250, 300), color=(0, 0, 0), fill=(0, 0, 0))
    doc.save(src)
    doc.close()

    out = str(tmp_path / "ink_trimmed.pdf")
    spec = TrimSpec(mode="content", threshold=200, padding=5, start_page=1, end_page=1)
    trim_document(src, out, spec)
    doc = fitz.open(out)
    try:
        box = doc[0].cropbox
        # content 100..250 x 150..300 plus 5pt padding
        assert abs(box.x0 - 95) < 3 and abs(box.y0 - 145) < 3
        assert abs(box.x1 - 255) < 3 and abs(box.y1 - 305) < 3
    finally:
        doc.close()


def test_trim_content_mode_blank_page_raises(tmp_path):
    src = str(tmp_path / "blank.pdf")
    doc = fitz.open()
    doc.new_page(width=400, height=600)
    doc.save(src)
    doc.close()
    out = str(tmp_path / "blank_out.pdf")
    spec = TrimSpec(mode="content", start_page=1, end_page=1)
    with pytest.raises(ValueError, match="No content detected"):
        trim_document(src, out, spec)


def test_trim_target_boxes_sets_all(tmp_path):
    out = str(tmp_path / "boxes.pdf")
    spec = TrimSpec(mode="fixed", unit="Points (pt)", width=200, height=200,
                    target="boxes", start_page=1, end_page=1)
    trim_document(TRIM_PDF, out, spec)
    doc = fitz.open(out)
    try:
        p = doc[0]
        for box in (p.cropbox, p.trimbox, p.bleedbox, p.artbox):
            assert abs(box.width - 200) < 0.5
    finally:
        doc.close()


def test_trim_anchored_top_left(tmp_path):
    out = str(tmp_path / "tl.pdf")
    spec = TrimSpec(mode="fixed", unit="Points (pt)", width=300, height=400,
                    anchor="Top Left", start_page=1, end_page=1)
    trim_document(TRIM_PDF, out, spec)
    doc = fitz.open(out)
    try:
        box = doc[0].cropbox
        assert abs(box.x0) < 0.01 and abs(box.y0) < 0.01
        assert abs(box.width - 300) < 0.5 and abs(box.height - 400) < 0.5
    finally:
        doc.close()


def test_trim_rotated_page_content(tmp_path):
    """Content trim must map correctly on a rotated page."""
    src = str(tmp_path / "rot.pdf")
    doc = fitz.open()
    page = doc.new_page(width=400, height=600)
    page.draw_rect(fitz.Rect(50, 60, 150, 160), color=(0, 0, 0), fill=(0, 0, 0))
    page.set_rotation(90)
    doc.save(src)
    doc.close()

    out = str(tmp_path / "rot_out.pdf")
    spec = TrimSpec(mode="content", threshold=200, padding=0, start_page=1, end_page=1)
    trim_document(src, out, spec)
    doc = fitz.open(out)
    try:
        box = doc[0].cropbox
        # After derotation the crop must cover the original ink rect (50,60)-(150,160)
        # plus stay within the page.
        assert box.x0 <= 51 and box.y0 <= 61
        assert box.x1 >= 149 and box.y1 >= 159
    finally:
        doc.close()


def test_trim_invalid_range_raises(tmp_path):
    spec = TrimSpec(mode="fixed", start_page=1, end_page=500)
    with pytest.raises(ValueError):
        trim_document(TRIM_PDF, str(tmp_path / "x.pdf"), spec)


def test_compute_trim_rect_empty_margins_raise():
    class FakePage:
        cropbox = fitz.Rect(0, 0, 100, 100)
    spec = TrimSpec(mode="margins", unit="Points (pt)",
                    margin_top=60, margin_bottom=60)
    with pytest.raises(ValueError, match="empty page"):
        compute_trim_rect(FakePage(), spec)
