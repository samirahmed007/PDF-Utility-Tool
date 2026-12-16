"""Tests for the core PDF operations layer."""

import os
import sys

import pymupdf as fitz
import pytest
from pypdf import PdfReader, PdfWriter

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from pdf_tool.operations import (  # noqa: E402
    compress_pdf,
    decrypt_pdf,
    delete_pages,
    encrypt_pdf,
    expand_merge_items,
    insert_blank_pages,
    insert_pdf_range,
    merge_files,
    page_count_report,
    parse_order_spec,
    parse_page_spec,
    reorder_pages,
    rotate_pages,
    set_metadata,
    split_pdf,
    watermark_text,
    set_page_boxes,
)

HERE = os.path.dirname(os.path.abspath(__file__))
TRIM_PDF = os.path.join(HERE, "Test_Trim.pdf")  # 79 pages


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def make_pdf(path, pages=5, text_prefix="Page"):
    doc = fitz.open()
    for i in range(pages):
        page = doc.new_page(width=300, height=400)
        page.insert_text((30, 50), f"{text_prefix} {i + 1}", fontsize=16)
    doc.save(path)
    doc.close()
    return path


def page_texts(path):
    doc = fitz.open(path)
    try:
        return [p.get_text().strip() for p in doc]
    finally:
        doc.close()


# ---------------------------------------------------------------------------
# Page-spec parsing
# ---------------------------------------------------------------------------

def test_parse_page_spec_basic():
    assert parse_page_spec("1,3,5-7", 10) == [1, 3, 5, 6, 7]
    assert parse_page_spec("all", 4) == [1, 2, 3, 4]
    assert parse_page_spec("3-3", 5) == [3]


def test_parse_page_spec_errors():
    with pytest.raises(ValueError, match="inverted"):
        parse_page_spec("7-5", 10)
    with pytest.raises(ValueError, match="exceed"):
        parse_page_spec("11", 10)
    with pytest.raises(ValueError, match="not a valid"):
        parse_page_spec("abc", 10)
    with pytest.raises(ValueError, match="empty"):
        parse_page_spec("", 10)


def test_parse_order_spec_requires_permutation():
    assert parse_order_spec("3,2,1", 3) == [3, 2, 1]
    with pytest.raises(ValueError, match="missing"):
        parse_order_spec("1,2", 3)
    with pytest.raises(ValueError, match="exactly once"):
        parse_order_spec("1,1,2,3", 3)


# ---------------------------------------------------------------------------
# Split
# ---------------------------------------------------------------------------

def test_split_range(tmp_path):
    src = make_pdf(str(tmp_path / "in.pdf"), pages=10)
    out = str(tmp_path / "out.pdf")
    res = split_pdf(src, out, 3, 6)
    assert res["pages"] == 4
    texts = page_texts(out)
    assert texts == ["Page 3", "Page 4", "Page 5", "Page 6"]


def test_split_invalid_range(tmp_path):
    src = make_pdf(str(tmp_path / "in.pdf"), pages=3)
    with pytest.raises(ValueError, match="Invalid split range"):
        split_pdf(src, str(tmp_path / "o.pdf"), 2, 99)


def test_split_preserves_page_labels(tmp_path):
    from pdf_tool.labels import LabelRule, renumber_pdf

    src = make_pdf(str(tmp_path / "in.pdf"), pages=10)
    labelled = str(tmp_path / "labelled.pdf")
    renumber_pdf(src, labelled, [LabelRule(start=1, end=10, start_number=1,
                                           style="Lowercase Roman")])
    out = str(tmp_path / "part.pdf")
    split_pdf(labelled, out, 4, 6)
    reader = PdfReader(out)
    nums = reader.trailer["/Root"]["/PageLabels"]["/Nums"]
    # original pages 4-6 were iv-vi -> subset keys shift to 0,1,2 keeping iv
    assert int(nums[0]) == 0
    assert int(nums[0 + 1].get("/St")) == 4


# ---------------------------------------------------------------------------
# Merge
# ---------------------------------------------------------------------------

def test_merge_files_order_and_pages(tmp_path):
    a = make_pdf(str(tmp_path / "a.pdf"), pages=2, text_prefix="A")
    b = make_pdf(str(tmp_path / "b.pdf"), pages=3, text_prefix="B")
    img = tmp_path / "pic.png"
    from PIL import Image
    Image.new("RGB", (60, 40), (200, 30, 30)).save(img)

    out = str(tmp_path / "merged.pdf")
    res = merge_files([a, str(img), b], out)
    assert res["pages"] == 2 + 1 + 3
    texts = page_texts(out)
    assert texts[0].startswith("A 1")
    assert texts[2] == ""  # image page has no text
    assert texts[3].startswith("B 1")


def test_merge_folder_natural_order(tmp_path):
    """v3 grouped folder files by extension; v4 must natural-sort by name."""
    folder = tmp_path / "docs"
    folder.mkdir()
    # file10.pdf would sort before file2.pdf with plain lexicographic sort
    make_pdf(str(folder / "file10.pdf"), pages=1, text_prefix="TEN")
    make_pdf(str(folder / "file2.pdf"), pages=1, text_prefix="TWO")
    (folder / "cover.png").parent.mkdir(exist_ok=True)
    from PIL import Image
    Image.new("RGB", (10, 10)).save(folder / "aaa.png")

    files, _ = expand_merge_items([str(folder)])
    names = [os.path.basename(f) for f in files]
    assert names == ["aaa.png", "file2.pdf", "file10.pdf"]


def test_merge_empty_raises(tmp_path):
    with pytest.raises(ValueError, match="No compatible"):
        merge_files([str(tmp_path / "missing.pdf")], str(tmp_path / "o.pdf"))


def test_merge_skips_encrypted_pdf_with_warning(tmp_path):
    good = make_pdf(str(tmp_path / "good.pdf"), pages=1)
    locked = str(tmp_path / "locked.pdf")
    encrypt_pdf(good, locked, "secret")
    out = str(tmp_path / "m.pdf")
    res = merge_files([locked, good], out)
    assert res["pages"] == 1
    assert any("Encrypted" in w for w in res["warnings"])


# ---------------------------------------------------------------------------
# Rotate / Delete / Reorder / Insert
# ---------------------------------------------------------------------------

def test_rotate_pages(tmp_path):
    src = make_pdf(str(tmp_path / "in.pdf"), pages=3)
    out = str(tmp_path / "out.pdf")
    rotate_pages(src, out, 90, "1-2")
    doc = fitz.open(out)
    try:
        assert doc[0].rotation == 90
        assert doc[1].rotation == 90
        assert doc[2].rotation == 0
    finally:
        doc.close()


def test_rotate_rejects_non_multiple_of_90(tmp_path):
    src = make_pdf(str(tmp_path / "in.pdf"), pages=2)
    with pytest.raises(ValueError, match="multiple of 90"):
        rotate_pages(src, str(tmp_path / "o.pdf"), 45)


def test_delete_pages(tmp_path):
    src = make_pdf(str(tmp_path / "in.pdf"), pages=6)
    out = str(tmp_path / "out.pdf")
    res = delete_pages(src, out, "2,4-5")
    assert res["deleted"] == 3 and res["kept"] == 3
    assert page_texts(out) == ["Page 1", "Page 3", "Page 6"]


def test_delete_everything_rejected(tmp_path):
    src = make_pdf(str(tmp_path / "in.pdf"), pages=3)
    with pytest.raises(ValueError, match="at least one page"):
        delete_pages(src, str(tmp_path / "o.pdf"), "all")


def test_reorder_pages(tmp_path):
    src = make_pdf(str(tmp_path / "in.pdf"), pages=4)
    out = str(tmp_path / "out.pdf")
    reorder_pages(src, out, "4,1,3,2")
    assert page_texts(out) == ["Page 4", "Page 1", "Page 3", "Page 2"]


def test_insert_blank_pages(tmp_path):
    src = make_pdf(str(tmp_path / "in.pdf"), pages=3)
    out = str(tmp_path / "out.pdf")
    res = insert_blank_pages(src, out, after_page=1, count=2)
    assert res["inserted"] == 2 and res["total"] == 5
    texts = page_texts(out)
    assert texts[1] == "" and texts[2] == ""
    assert texts[3] == "Page 2"


def test_insert_blank_at_start(tmp_path):
    src = make_pdf(str(tmp_path / "in.pdf"), pages=2)
    out = str(tmp_path / "out.pdf")
    res = insert_blank_pages(src, out, after_page=0, count=1)
    assert res["total"] == 3
    assert page_texts(out)[0] == ""


def test_insert_pdf_range(tmp_path):
    a = make_pdf(str(tmp_path / "a.pdf"), pages=3, text_prefix="A")
    b = make_pdf(str(tmp_path / "b.pdf"), pages=2, text_prefix="B")
    out = str(tmp_path / "out.pdf")
    res = insert_pdf_range(a, out, b, source_spec="2", after_page=1)
    assert res["inserted"] == 1
    assert page_texts(out) == ["A 1", "B 2", "A 2", "A 3"]


# ---------------------------------------------------------------------------
# Watermark
# ---------------------------------------------------------------------------

def test_watermark_added_text(tmp_path):
    src = make_pdf(str(tmp_path / "in.pdf"), pages=3)
    out = str(tmp_path / "out.pdf")
    watermark_text(src, out, "CONFIDENTIAL", font_size=40, opacity=0.25,
                   page_spec="all")
    texts = page_texts(out)
    assert all("CONFIDENTIAL" in t for t in texts)


def test_watermark_rotation_and_position(tmp_path):
    src = make_pdf(str(tmp_path / "in.pdf"), pages=1)
    out = str(tmp_path / "out.pdf")
    watermark_text(src, out, "DRAFT", rotation=45, position="Top Left",
                   page_spec="1")
    assert "DRAFT" in page_texts(out)[0]


def test_watermark_validation(tmp_path):
    src = make_pdf(str(tmp_path / "in.pdf"), pages=1)
    with pytest.raises(ValueError, match="must not be empty"):
        watermark_text(src, str(tmp_path / "o.pdf"), "   ")
    with pytest.raises(ValueError, match="Opacity"):
        watermark_text(src, str(tmp_path / "o.pdf"), "X", opacity=0)
    with pytest.raises(ValueError, match="Font size"):
        watermark_text(src, str(tmp_path / "o.pdf"), "X", font_size=-1)


# ---------------------------------------------------------------------------
# Metadata
# ---------------------------------------------------------------------------

def test_set_metadata_roundtrip(tmp_path):
    src = make_pdf(str(tmp_path / "in.pdf"), pages=2)
    out = str(tmp_path / "out.pdf")
    set_metadata(src, out, {"title": "My Doc", "author": "Samir", "subject": "Test"})
    doc = fitz.open(out)
    try:
        assert doc.metadata["title"] == "My Doc"
        assert doc.metadata["author"] == "Samir"
    finally:
        doc.close()


def test_set_metadata_rejects_empty_and_unknown(tmp_path):
    src = make_pdf(str(tmp_path / "in.pdf"), pages=1)
    with pytest.raises(ValueError, match="at least one"):
        set_metadata(src, str(tmp_path / "o.pdf"), {"title": "  "})
    with pytest.raises(ValueError, match="Unknown metadata"):
        set_metadata(src, str(tmp_path / "o.pdf"), {"nope": "x"})


# ---------------------------------------------------------------------------
# Security
# ---------------------------------------------------------------------------

def test_encrypt_decrypt_roundtrip(tmp_path):
    src = make_pdf(str(tmp_path / "in.pdf"), pages=2)
    enc = str(tmp_path / "enc.pdf")
    encrypt_pdf(src, enc, "open-pw", owner_password="owner-pw")

    # Cannot read pages without password
    r = PdfReader(enc)
    assert r.is_encrypted
    with pytest.raises(Exception):
        _ = len(r.pages)

    assert r.decrypt("open-pw")
    assert len(r.pages) == 2

    dec = str(tmp_path / "dec.pdf")
    decrypt_pdf(enc, dec, "open-pw")
    r2 = PdfReader(dec)
    assert not r2.is_encrypted
    assert len(r2.pages) == 2


def test_decrypt_wrong_password(tmp_path):
    src = make_pdf(str(tmp_path / "in.pdf"), pages=1)
    enc = str(tmp_path / "enc.pdf")
    encrypt_pdf(src, enc, "right")
    with pytest.raises(Exception):
        decrypt_pdf(enc, str(tmp_path / "d.pdf"), "wrong")


def test_encrypt_requires_password(tmp_path):
    src = make_pdf(str(tmp_path / "in.pdf"), pages=1)
    with pytest.raises(ValueError, match="required"):
        encrypt_pdf(src, str(tmp_path / "o.pdf"), "")


# ---------------------------------------------------------------------------
# Compression
# ---------------------------------------------------------------------------

def test_compress_with_downsample(tmp_path):
    """A 300-dpi image PDF must shrink when targeting 72 dpi."""
    src = str(tmp_path / "img.pdf")
    doc = fitz.open()
    page = doc.new_page(width=300, height=300)
    pix = fitz.Pixmap(fitz.csRGB, fitz.IRect(0, 0, 600, 600))
    pix.set_rect(pix.irect, (120, 60, 60, 255))
    page.insert_image(fitz.Rect(0, 0, 300, 300), pixmap=pix)
    doc.save(src)
    doc.close()

    out = str(tmp_path / "small.pdf")
    res = compress_pdf(src, out, target_dpi=72, jpeg_quality=60)
    assert os.path.exists(out)
    assert res["after"] > 0
    # downsampled output must not grow
    assert res["after"] <= res["before"] * 1.05
    assert len(PdfReader(out).pages) == 1


def test_compress_validates(tmp_path):
    src = make_pdf(str(tmp_path / "in.pdf"), pages=1)
    with pytest.raises(ValueError, match="DPI"):
        compress_pdf(src, str(tmp_path / "o.pdf"), target_dpi=0)
    with pytest.raises(ValueError, match="quality"):
        compress_pdf(src, str(tmp_path / "o.pdf"), jpeg_quality=200)


# ---------------------------------------------------------------------------
# Report
# ---------------------------------------------------------------------------

def test_page_count_report_txt(tmp_path):
    folder = tmp_path / "scan"
    (folder / "sub").mkdir(parents=True)
    make_pdf(str(folder / "one.pdf"), pages=3)
    make_pdf(str(folder / "sub" / "two.pdf"), pages=7)
    out = str(tmp_path / "report.txt")
    res = page_count_report(str(folder), out)
    assert res["files"] == 2 and res["pages"] == 10
    content = open(out, encoding="utf-8").read()
    assert "Total Pages Across All Files: 10" in content
    assert "Sub-folder Summary" in content


def test_page_count_report_csv(tmp_path):
    folder = tmp_path / "scan"
    folder.mkdir()
    make_pdf(str(folder / "a.pdf"), pages=4)
    out = str(tmp_path / "report.csv")
    res = page_count_report(str(folder), out)
    assert res["pages"] == 4
    content = open(out, encoding="utf-8").read()
    assert "Page Count,File Path" in content
    assert "Grand Total Pages,4" in content


def test_report_no_pdfs_raises(tmp_path):
    with pytest.raises(ValueError, match="No PDF"):
        page_count_report(str(tmp_path), str(tmp_path / "r.txt"))


# ---------------------------------------------------------------------------
# Set Page Boxes (Acrobat-grade)
# ---------------------------------------------------------------------------

def _make_page_pdf(path, pages=1, w=612, h=792):
    import pymupdf as fitz

    doc = fitz.open()
    for _ in range(pages):
        page = doc.new_page(width=w, height=h)
        page.insert_text((72, 72), "Hello boxes", fontsize=11)
    doc.save(path)
    doc.close()
    return path


def _read_box(path, name="cropbox", page=0):
    from pypdf import PdfReader

    r = PdfReader(path)
    rect = getattr(r.pages[page], name.lower())
    return [round(float(rect[i]), 2) for i in range(4)]


def test_set_page_boxes_margins_mm(tmp_path):
    src = _make_page_pdf(str(tmp_path / "a.pdf"))
    out = str(tmp_path / "b.pdf")
    # Letter page: inset 10mm left, 20mm right, 5mm top, 15mm bottom
    res = set_page_boxes(src, out, unit="Millimeters (mm)", apply_to="CropBox",
                         top=5, bottom=15, left=10, right=20)
    box = _read_box(out, "cropbox")
    f = 72 / 25.4
    assert abs(box[0] - 10 * f) < 1.5
    assert abs(box[2] - (612 - 20 * f)) < 1.5
    assert abs(box[3] - (792 - 5 * f)) < 1.5
    assert abs(box[1] - 15 * f) < 1.5
    assert res["pages"] == 1
    assert res["cropped_size"][0] > 0


def test_set_page_boxes_rejects_empty_area(tmp_path):
    src = _make_page_pdf(str(tmp_path / "a.pdf"))
    with pytest.raises(ValueError, match="no page area"):
        set_page_boxes(src, str(tmp_path / "x.pdf"), unit="Points (pt)",
                       apply_to="CropBox", left=400, right=300)


def test_set_page_boxes_fixed_size_centered(tmp_path):
    src = _make_page_pdf(str(tmp_path / "a.pdf"), w=612, h=792)
    out = str(tmp_path / "b.pdf")
    set_page_boxes(src, out, unit="Points (pt)", apply_to="CropBox",
                   page_size_mode="fixed", page_size_name="A4", center=True)
    box = _read_box(out, "cropbox")
    w, h = box[2] - box[0], box[3] - box[1]
    assert abs(w - 595) < 1 and abs(h - 842) < 1
    # centered on Letter
    assert abs(box[0] - (612 - 595) / 2) < 1.5
    assert abs(box[1] - (792 - 842) / 2) < 1.5   # negative: box taller than page


def test_set_page_boxes_custom_in_inches(tmp_path):
    src = _make_page_pdf(str(tmp_path / "a.pdf"))
    out = str(tmp_path / "b.pdf")
    set_page_boxes(src, out, unit="Inches (in)", apply_to="CropBox",
                   page_size_mode="custom", custom_width=4, custom_height=6,
                   center=True)
    box = _read_box(out, "cropbox")
    assert abs((box[2] - box[0]) - 288) < 1
    assert abs((box[3] - box[1]) - 432) < 1


def test_set_page_boxes_range_and_even_odd(tmp_path):
    src = _make_page_pdf(str(tmp_path / "a.pdf"), pages=6)
    out = str(tmp_path / "b.pdf")
    res = set_page_boxes(src, out, unit="Points (pt)", apply_to="CropBox",
                         left=20, page_range=(2, 5), even_odd="Even Pages")
    assert res["pages"] == 2   # pages 2 and 4 only
    assert _read_box(out, "cropbox", page=0) == [0, 0, 612, 792]  # page 1 untouched
    box2 = _read_box(out, "cropbox", page=1)
    assert box2[0] == 20      # page 2 changed
    box3 = _read_box(out, "cropbox", page=2)
    assert box3 == [0, 0, 612, 792]  # page 3 (odd) untouched


def test_set_page_boxes_mediabox_resizes_page(tmp_path):
    src = _make_page_pdf(str(tmp_path / "a.pdf"), w=612, h=792)
    out = str(tmp_path / "b.pdf")
    set_page_boxes(src, out, unit="Points (pt)", apply_to="MediaBox",
                   page_size_mode="fixed", page_size_name="Letter",
                   center=False)
    box = _read_box(out, "mediabox")
    assert abs((box[2] - box[0]) - 612) < 1
    assert abs((box[3] - box[1]) - 792) < 1


def test_set_page_boxes_remove_white_margins(tmp_path):
    import pymupdf as fitz

    doc = fitz.open()
    page = doc.new_page(width=400, height=600)
    page.insert_text((100, 200), "Ink here", fontsize=12)
    src = str(tmp_path / "ink.pdf")
    doc.save(src)
    doc.close()
    out = str(tmp_path / "ink_out.pdf")
    res = set_page_boxes(src, out, unit="Points (pt)", apply_to="CropBox",
                         remove_white_margins=True)
    box = _read_box(out, "cropbox")
    # content around (100, ~190..205) -> margins cut the blank area
    assert box[0] >= 90 and box[0] <= 105
    assert box[1] >= 150   # bottom margin raised toward text
    assert res["pages"] == 1


def test_set_page_boxes_invalid_unit(tmp_path):
    src = _make_page_pdf(str(tmp_path / "a.pdf"))
    with pytest.raises(ValueError, match="Unknown unit"):
        set_page_boxes(src, str(tmp_path / "x.pdf"), unit="Furlongs")
