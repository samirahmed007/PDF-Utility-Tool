"""Tests for PDF -> image extraction."""

import os
import sys

import pymupdf as fitz
import pytest
from PIL import Image

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from pdf_tool.imaging import (  # noqa: E402
    IMAGE_FORMATS,
    extract_pages_as_images,
)

HERE = os.path.dirname(os.path.abspath(__file__))
TRIM_PDF = os.path.join(HERE, "Test_Trim.pdf")


def make_pdf(path, pages=3):
    doc = fitz.open()
    for i in range(pages):
        page = doc.new_page(width=200, height=300)
        page.insert_text((20, 40), f"p{i + 1}", fontsize=20)
    doc.save(path)
    doc.close()
    return path


def test_extract_jpeg_range(tmp_path):
    src = make_pdf(str(tmp_path / "in.pdf"), pages=5)
    out_dir = str(tmp_path / "imgs")
    count, out_path = extract_pages_as_images(src, 2, 4, 96, image_format="JPEG",
                                              output_folder=out_dir)
    assert count == 3
    assert out_path == out_dir
    files = sorted(os.listdir(out_dir))
    assert files == ["in_page2.jpg", "in_page3.jpg", "in_page4.jpg"]
    with Image.open(os.path.join(out_dir, files[0])) as im:
        assert im.size == (267, 400)  # 200x300 pt at 96 dpi -> *96/72


def test_extract_dpi_metadata(tmp_path):
    src = make_pdf(str(tmp_path / "in.pdf"), pages=1)
    out_dir = str(tmp_path / "imgs")
    extract_pages_as_images(src, 1, 1, 300, image_format="PNG", output_folder=out_dir)
    with Image.open(os.path.join(out_dir, "in_page1.png")) as im:
        dpi = im.info.get("dpi")
        assert dpi and abs(dpi[0] - 300) < 1


def test_extract_multipage_tiff(tmp_path):
    src = make_pdf(str(tmp_path / "in.pdf"), pages=4)
    out_dir = str(tmp_path / "imgs")
    count, out_path = extract_pages_as_images(
        src, 1, 4, 72, image_format="TIFF", multi_page_tiff=True,
        output_folder=out_dir,
    )
    assert count == 4
    assert out_path.endswith(".tif")
    with Image.open(out_path) as im:
        assert getattr(im, "n_frames", 1) == 4


def test_extract_grayscale_and_monochrome(tmp_path):
    src = make_pdf(str(tmp_path / "in.pdf"), pages=1)
    out_dir = str(tmp_path / "g")
    extract_pages_as_images(src, 1, 1, 72, image_format="TIFF",
                            color_mode="Grayscale", tiff_compression="LZW",
                            output_folder=out_dir)
    with Image.open(os.path.join(out_dir, "in_page1.tif")) as im:
        assert im.mode == "L"


def test_extract_group4_forces_monochrome(tmp_path):
    src = make_pdf(str(tmp_path / "in.pdf"), pages=1)
    out_dir = str(tmp_path / "g4")
    extract_pages_as_images(src, 1, 1, 200, image_format="TIFF",
                            color_mode="Color (RGB)",
                            tiff_compression="CCITT Group 4 (B/W only)",
                            output_folder=out_dir)
    with Image.open(os.path.join(out_dir, "in_page1.tif")) as im:
        assert im.mode == "1"


def test_extract_invalid_range_raises(tmp_path):
    src = make_pdf(str(tmp_path / "in.pdf"), pages=2)
    with pytest.raises(ValueError, match="Invalid page range"):
        extract_pages_as_images(src, 1, 99, 72, output_folder=str(tmp_path / "x"))
    with pytest.raises(ValueError, match="Invalid page range"):
        extract_pages_as_images(src, 3, 1, 72, output_folder=str(tmp_path / "x"))


def test_extract_unknown_format_raises(tmp_path):
    src = make_pdf(str(tmp_path / "in.pdf"), pages=1)
    with pytest.raises(ValueError, match="Unsupported image format"):
        extract_pages_as_images(src, 1, 1, 72, image_format="PNGX",
                                output_folder=str(tmp_path / "x"))


def test_extract_bad_dpi_raises(tmp_path):
    src = make_pdf(str(tmp_path / "in.pdf"), pages=1)
    with pytest.raises(ValueError, match="DPI"):
        extract_pages_as_images(src, 1, 1, 0, output_folder=str(tmp_path / "x"))


def test_progress_and_status_callbacks(tmp_path):
    src = make_pdf(str(tmp_path / "in.pdf"), pages=3)
    seen_progress = []
    seen_status = []
    extract_pages_as_images(
        src, 1, 3, 72, output_folder=str(tmp_path / "cb"),
        progress=lambda d, t: seen_progress.append((d, t)),
        status=lambda s: seen_status.append(s),
    )
    assert seen_progress[0] == (0, 3)
    assert seen_progress[-1] == (3, 3)
    assert any("page 1 of 3" in s for s in seen_status)


def test_all_formats_render(tmp_path):
    """Smoke-test every advertised output format."""
    src = make_pdf(str(tmp_path / "in.pdf"), pages=1)
    for fmt, info in IMAGE_FORMATS.items():
        out_dir = str(tmp_path / f"out_{fmt}")
        count, _ = extract_pages_as_images(src, 1, 1, 72, image_format=fmt,
                                           output_folder=out_dir)
        assert count == 1, fmt
        files = os.listdir(out_dir)
        assert files and files[0].endswith("." + info["ext"]), fmt
