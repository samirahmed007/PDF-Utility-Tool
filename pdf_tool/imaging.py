"""PDF -> raster image extraction with Adobe-Acrobat-style options.

Ported from v3.2.1 with fixes:
  * the PyMuPDF document is always closed (v3 leaked the handle),
  * per-page failures are collected and reported instead of being swallowed
    by ``print()`` (invisible in windowed builds),
  * progress/status are plain callbacks so the module stays Qt-free.
"""

from __future__ import annotations

import io
import os
from typing import Callable, Optional

import pymupdf as fitz
from PIL import Image

Progress = Optional[Callable[[int, int], None]]
Status = Optional[Callable[[str], None]]

# Supported output formats and their PIL save-format identifiers.
IMAGE_FORMATS = {
    "JPEG": {"ext": "jpg", "pil_format": "JPEG"},
    "PNG": {"ext": "png", "pil_format": "PNG"},
    "TIFF": {"ext": "tif", "pil_format": "TIFF"},
    "BMP": {"ext": "bmp", "pil_format": "BMP"},
    "GIF": {"ext": "gif", "pil_format": "GIF"},
    "WEBP": {"ext": "webp", "pil_format": "WEBP"},
    "PPM": {"ext": "ppm", "pil_format": "PPM"},
    "JPEG2000": {"ext": "jp2", "pil_format": "JPEG2000"},
}

# TIFF compression choices, mirroring Acrobat's "Save As Image" TIFF options.
TIFF_COMPRESSIONS = {
    "None (Uncompressed)": None,
    "LZW": "tiff_lzw",
    "ZIP / Deflate": "tiff_adobe_deflate",
    "PackBits": "packbits",
    "CCITT Group 4 (B/W only)": "group4",
    "JPEG (Lossy)": "jpeg",
}

# Color-mode choices, mirroring Acrobat's Color Space options (RGB/Gray/Mono).
COLOR_MODES = {
    "Color (RGB)": "RGB",
    "Grayscale": "L",
    "Monochrome (B/W, dithered)": "1",
}

# Resolution unit choices for embedded file metadata.
RESOLUTION_UNITS = {
    "Inches (dpi)": "inch",
    "Centimeters (dpcm)": "cm",
}


def _resolution_save_kwargs(dpi, resolution_unit, pil_format):
    """Build the Pillow save() kwargs embedding the correct resolution metadata.

    For TIFF, Pillow's 'dpi' shorthand overwrites the resolution-unit tag
    back to inches, so cm output must use explicit x_resolution/y_resolution
    + resolution_unit instead.  Other formats only embed inches.
    """
    if pil_format == "TIFF":
        if resolution_unit == "cm":
            ppcm = dpi / 2.54
            return {"resolution_unit": 3, "x_resolution": ppcm, "y_resolution": ppcm}
        return {"resolution_unit": 2, "x_resolution": dpi, "y_resolution": dpi}
    return {"dpi": (dpi, dpi)}


def _prepare_image_for_export(img, color_mode, image_format):
    """Convert a rendered page image to the requested colour mode and make it
    compatible with the target file format's supported pixel modes."""
    if color_mode == "1":
        img = img.convert("L").convert("1")
    elif color_mode == "L":
        img = img.convert("L")
    else:
        if img.mode != "RGB":
            img = img.convert("RGB")

    if image_format == "GIF" and img.mode not in ("P", "L", "1"):
        img = img.convert("P", palette=Image.ADAPTIVE)
    if image_format == "JPEG" and img.mode not in ("RGB", "L"):
        img = img.convert("RGB")
    return img


def extract_pages_as_images(
    input_file: str,
    extract_start: int,
    extract_end: int,
    dpi: int,
    image_format: str = "JPEG",
    color_mode: str = "RGB",
    jpeg_quality: int = 90,
    png_compress_level: int = 6,
    webp_quality: int = 90,
    tiff_compression: str = "tiff_lzw",
    resolution_unit: str = "inch",
    multi_page_tiff: bool = False,
    output_folder: Optional[str] = None,
    progress: Progress = None,
    status: Status = None,
) -> tuple[int, str]:
    """Render a page range from a PDF into raster image file(s).

    Returns ``(extracted_count, output_path)`` where ``output_path`` is the
    output folder (per-page files) or the single combined file (multi-page
    TIFF).  Raises ``ValueError`` on bad ranges/formats and ``RuntimeError``
    when every page failed (partial failures are included in the message).
    """
    if image_format not in IMAGE_FORMATS:
        raise ValueError(f"Unsupported image format: {image_format}")
    if dpi <= 0:
        raise ValueError("DPI must be a positive integer.")
    # Accept either display names ("Grayscale") or raw values ("L").
    color_mode = COLOR_MODES.get(color_mode, color_mode)
    tiff_compression = TIFF_COMPRESSIONS.get(tiff_compression, tiff_compression)
    resolution_unit = RESOLUTION_UNITS.get(resolution_unit, resolution_unit)

    fmt_info = IMAGE_FORMATS[image_format]
    ext = fmt_info["ext"]
    pil_format = fmt_info["pil_format"]

    pdf_dir = os.path.dirname(os.path.abspath(input_file))
    pdf_name = os.path.splitext(os.path.basename(input_file))[0]
    if not output_folder:
        output_folder = os.path.join(pdf_dir, pdf_name)
    os.makedirs(output_folder, exist_ok=True)

    doc = fitz.open(input_file)
    try:
        total_pages = len(doc)
        if extract_start < 1 or extract_end > total_pages or extract_start > extract_end:
            raise ValueError(
                f"Invalid page range: {extract_start}-{extract_end}. "
                f"Total pages: {total_pages}."
            )

        extracted_count = 0
        total_to_process = extract_end - extract_start + 1
        zero_pad_width = max(len(str(extract_end)), 1)
        do_multi_tiff = bool(multi_page_tiff and image_format == "TIFF")
        multi_page_buffer = []
        output_path_result = output_folder
        errors: list[str] = []

        if progress:
            progress(0, total_to_process)

        for i in range(extract_start - 1, extract_end):
            if status:
                status(f"Extracting page {i + 1} of {extract_end} from {os.path.basename(input_file)}")
            try:
                page = doc[i]
                pix = page.get_pixmap(dpi=dpi)
                img_data = pix.tobytes("png")
                img = Image.open(io.BytesIO(img_data))
                img.load()
                img = _prepare_image_for_export(img, color_mode, image_format)

                if do_multi_tiff:
                    multi_page_buffer.append(img)
                    extracted_count += 1
                else:
                    page_no_str = str(i + 1).zfill(zero_pad_width)
                    out_path = os.path.join(
                        output_folder, f"{pdf_name}_page{page_no_str}.{ext}"
                    )
                    save_kwargs = _resolution_save_kwargs(dpi, resolution_unit, pil_format)

                    if pil_format == "JPEG":
                        save_kwargs["quality"] = jpeg_quality
                        save_kwargs["optimize"] = True
                    elif pil_format == "PNG":
                        save_kwargs["compress_level"] = png_compress_level
                    elif pil_format == "TIFF":
                        if tiff_compression:
                            save_kwargs["compression"] = tiff_compression
                        if tiff_compression == "group4" and img.mode != "1":
                            img = img.convert("L").convert("1")
                    elif pil_format == "WEBP":
                        save_kwargs["quality"] = webp_quality
                    elif pil_format == "JPEG2000":
                        save_kwargs["quality_mode"] = "rates"
                        save_kwargs["quality_layers"] = [
                            int(max(1, 100 - jpeg_quality)) or 1
                        ]

                    img.save(out_path, pil_format, **save_kwargs)
                    extracted_count += 1

                if progress:
                    progress(extracted_count, total_to_process)
            except Exception as ex:  # keep going; report at the end
                errors.append(f"page {i + 1}: {ex}")

        if do_multi_tiff and multi_page_buffer:
            out_path = os.path.join(
                output_folder, f"{pdf_name}_pages{extract_start}-{extract_end}.{ext}"
            )
            save_kwargs = _resolution_save_kwargs(dpi, resolution_unit, "TIFF")
            if tiff_compression:
                save_kwargs["compression"] = tiff_compression
            if tiff_compression == "group4":
                multi_page_buffer = [
                    im if im.mode == "1" else im.convert("L").convert("1")
                    for im in multi_page_buffer
                ]
            first_img, rest_imgs = multi_page_buffer[0], multi_page_buffer[1:]
            first_img.save(out_path, save_all=True, append_images=rest_imgs, **save_kwargs)
            output_path_result = out_path

        if errors and extracted_count == 0:
            raise RuntimeError(
                "Every page failed to extract:\n" + "\n".join(errors[:10])
            )
        if errors:
            # Partial success: surface the failures instead of hiding them.
            raise RuntimeError(
                f"Extracted {extracted_count}/{total_to_process} pages, but "
                f"{len(errors)} page(s) failed:\n" + "\n".join(errors[:10])
            )
        return extracted_count, output_path_result
    finally:
        doc.close()
