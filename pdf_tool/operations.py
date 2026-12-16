"""Core PDF editing operations (Acrobat-style).

Every function is a pure, Qt-free routine with the signature::

    fn(input_path, output_path, ..., progress=None) -> dict

so the whole layer can be unit-tested headlessly.  ``progress`` is an
optional ``callable(done, total)`` callback.
"""

from __future__ import annotations

import csv
import io
import os
import re
from datetime import datetime
from typing import Callable, Iterable, Optional, Sequence

import pymupdf as fitz
from PIL import Image, ImageOps
from pypdf import PdfReader, PdfWriter
from pypdf.generic import (
    ArrayObject,
    DictionaryObject,
    NameObject,
    NumberObject,
    RectangleObject,
)

Progress = Optional[Callable[[int, int], None]]

SUPPORTED_IMAGE_EXTS = (".jpg", ".jpeg", ".png", ".tif", ".tiff", ".bmp", ".gif", ".webp")


class CancelledError(RuntimeError):
    """Raised by operations when the caller's cancel callback returns True."""


# --------------------------------------------------------------------------
# Page-spec parsing ("1,3,5-7" / "all")
# --------------------------------------------------------------------------

def parse_page_spec(
    spec: str, total_pages: int, *, sort: bool = True, unique: bool = True
) -> list[int]:
    """Parse a 1-based page spec like ``"1,3,5-7"`` or ``"all"``.

    Returns a list of page numbers (sorted + de-duplicated by default; pass
    ``sort=False, unique=False`` to keep the input sequence for reordering).
    Raises ``ValueError`` with a helpful message on bad input.
    """
    text = (spec or "").strip().lower()
    if not text:
        raise ValueError("Page range is empty.")
    if text in ("all", "*"):
        return list(range(1, total_pages + 1))

    pages: list[int] = []
    for token in text.replace(" ", "").split(","):
        if not token:
            continue
        m = re.fullmatch(r"(\d+)-(\d+)", token)
        if m:
            a, b = int(m.group(1)), int(m.group(2))
            if a > b:
                raise ValueError(f"Range '{token}' is inverted (start > end).")
            pages.extend(range(a, b + 1))
        elif token.isdigit():
            pages.append(int(token))
        else:
            raise ValueError(
                f"'{token}' is not a valid page number or range (use e.g. 1,3,5-7)."
            )
    if not pages:
        raise ValueError("No pages selected.")
    bad = sorted({p for p in pages if p < 1 or p > total_pages})
    if bad:
        raise ValueError(
            f"Page(s) {', '.join(map(str, bad[:5]))} exceed the document's "
            f"{total_pages} page(s)."
        )
    if unique:
        pages = sorted(set(pages)) if sort else list(dict.fromkeys(pages))
    elif sort:
        pages = sorted(pages)
    return pages


def parse_order_spec(spec: str, total_pages: int) -> list[int]:
    """Parse a reorder spec: every page must appear exactly once, in order."""
    pages = parse_page_spec(spec, total_pages, sort=False, unique=False)
    if len(pages) != len(set(pages)):
        dupes = sorted({p for p in pages if pages.count(p) > 1})
        raise ValueError(
            "A new order must contain every page exactly once - "
            f"duplicate page(s): {', '.join(map(str, dupes[:8]))}."
        )
    expected = set(range(1, total_pages + 1))
    given = set(pages)
    missing = sorted(expected - given)
    extra = sorted(given - expected)
    if missing or extra:
        msg = []
        if missing:
            msg.append(f"missing page(s): {', '.join(map(str, missing[:8]))}")
        if extra:
            msg.append(f"invalid page(s): {', '.join(map(str, extra[:8]))}")
        raise ValueError(
            "A new order must contain every page exactly once - " + "; ".join(msg) + "."
        )
    return pages


def _report(progress: Progress, done: int, total: int) -> None:
    if progress:
        progress(done, total)


# --------------------------------------------------------------------------
# Split
# --------------------------------------------------------------------------

def split_pdf(
    input_path: str,
    output_path: str,
    start: int,
    end: int,
    *,
    keep_labels: bool = True,
    progress: Progress = None,
) -> dict:
    """Extract the 1-based inclusive range ``start..end`` into a new PDF."""
    reader = PdfReader(input_path)
    total = len(reader.pages)
    if start < 1 or end < start or end > total:
        raise ValueError(f"Invalid split range {start}-{end} (document has {total} pages).")

    writer = PdfWriter()
    count = end - start + 1
    for i, pno in enumerate(range(start - 1, end)):
        writer.add_page(reader.pages[pno])
        _report(progress, i + 1, count)

    if keep_labels:
        orig_nums = _read_page_labels(reader)
        if orig_nums is not None:
            subset = ArrayObject()
            # The label range *containing* the start page must be carried over
            # with its starting number continued to the first extracted page.
            containing_key = None
            containing_val = None
            for i in range(0, len(orig_nums) - 1, 2):
                key = int(orig_nums[i])
                if key <= start - 1:
                    containing_key, containing_val = key, orig_nums[i + 1]
            if containing_val is not None:
                val = containing_val
                if hasattr(val, "get_object"):
                    val = val.get_object()
                st = int(val.get("/St", 1)) + ((start - 1) - containing_key)
                first = DictionaryObject()
                first[NameObject("/S")] = NameObject(str(val.get("/S", "/D")))
                first[NameObject("/St")] = NumberObject(st)
                if val.get("/P") is not None:
                    first[NameObject("/P")] = val.get("/P")
                subset.append(NumberObject(0))
                subset.append(first)
            # Then any label ranges that begin inside the extracted range.
            for i in range(0, len(orig_nums) - 1, 2):
                key = int(orig_nums[i])
                if start - 1 < key <= end - 1:
                    val = orig_nums[i + 1]
                    if hasattr(val, "get_object"):
                        val = val.get_object()
                    subset.append(NumberObject(key - (start - 1)))
                    subset.append(val)
            if len(subset):
                d = DictionaryObject()
                d[NameObject("/Nums")] = subset
                writer._root_object[NameObject("/PageLabels")] = d

    with open(output_path, "wb") as fh:
        writer.write(fh)
    return {"pages": count, "output": output_path}


def _read_page_labels(reader: PdfReader):
    """Return the /PageLabels /Nums array, dereferencing indirect objects."""
    try:
        root = reader.trailer["/Root"]
        if hasattr(root, "get_object"):
            root = root.get_object()
        page_labels = root.get("/PageLabels")
        if page_labels is None:
            return None
        if hasattr(page_labels, "get_object"):
            page_labels = page_labels.get_object()
        return page_labels.get("/Nums")
    except Exception:
        return None


# --------------------------------------------------------------------------
# Merge / combine
# --------------------------------------------------------------------------

def _natural_key(path: str):
    """Case-insensitive, numeric-aware sort key so 'file2' < 'file10'."""
    name = os.path.basename(path).lower()
    return [int(t) if t.isdigit() else t for t in re.split(r"(\d+)", name)]


def expand_merge_items(items: Sequence[str]) -> tuple[list[str], list[str]]:
    """Expand a mixed list of files/folders into an ordered file list.

    Folders are expanded recursively; every file inside a folder is sorted
    together with ``natural`` ordering (fixes v3, which grouped files by
    extension first: all .jpg, then .png, ...).
    Returns (files, warnings).
    """
    files: list[str] = []
    warnings: list[str] = []
    for item in items:
        if os.path.isdir(item):
            collected = []
            for root, _dirs, names in os.walk(item):
                for n in names:
                    if n.lower().endswith(SUPPORTED_IMAGE_EXTS + (".pdf",)):
                        collected.append(os.path.join(root, n))
            if not collected:
                warnings.append(f"No supported files in folder: {item}")
            files.extend(sorted(collected, key=_natural_key))
        elif os.path.isfile(item):
            if item.lower().endswith(".pdf") or item.lower().endswith(SUPPORTED_IMAGE_EXTS):
                files.append(item)
            else:
                warnings.append(f"Unsupported file skipped: {item}")
        else:
            warnings.append(f"Path not found: {item}")
    return files, warnings


def _image_to_pdf_pages(writer: PdfWriter, image_path: str) -> int:
    """Append every frame of an image file to ``writer``; returns page count."""
    added = 0
    with Image.open(image_path) as img:
        # EXIF orientation fix (photos taken sideways).
        img = ImageOps.exif_transpose(img) or img
        frame = 0
        while True:
            try:
                img.seek(frame)
            except EOFError:
                break
            current = img.convert("RGB")
            dpi = img.info.get("dpi")
            if isinstance(dpi, tuple) and dpi and dpi[0]:
                px_per_pt = float(dpi[0]) / 72.0
            else:
                px_per_pt = 1.0  # Acrobat default: 72 dpi -> 1px = 1pt
            w_pt = current.width / px_per_pt
            h_pt = current.height / px_per_pt
            with io.BytesIO() as buf:
                current.save(buf, format="PDF", resolution=72.0)
                buf.seek(0)
                reader = PdfReader(buf)
                page = reader.pages[0]
                # Resize the page to the intended physical size.
                page.mediabox = RectangleObject([0, 0, float(w_pt), float(h_pt)])
                writer.add_page(page)
            added += 1
            frame += 1
            if frame > 10000:  # safety against corrupt infinite frames
                break
    return added


def merge_files(
    input_items: Sequence[str],
    output_path: str,
    progress: Progress = None,
) -> dict:
    """Merge files/folders (PDFs + images) into a single PDF, in list order."""
    files, warnings = expand_merge_items(input_items)
    if not files:
        raise ValueError("No compatible files to merge.")

    writer = PdfWriter()
    pages = 0
    for i, path in enumerate(files):
        low = path.lower()
        if low.endswith(".pdf"):
            try:
                reader = PdfReader(path)
                if reader.is_encrypted:
                    try:
                        ok = reader.decrypt("")
                    except Exception:
                        ok = False
                    if not ok:
                        warnings.append(f"Encrypted PDF skipped: {path}")
                        continue
                writer.append_pages_from_reader(reader)
                pages += len(reader.pages)
            except Exception as exc:
                warnings.append(f"Failed to read PDF '{os.path.basename(path)}': {exc}")
        else:
            try:
                pages += _image_to_pdf_pages(writer, path)
            except Exception as exc:
                warnings.append(f"Failed to read image '{os.path.basename(path)}': {exc}")
        _report(progress, i + 1, len(files))

    if pages == 0:
        raise ValueError("Nothing could be merged:\n" + "\n".join(warnings))

    with open(output_path, "wb") as fh:
        writer.write(fh)
    return {"files": len(files), "pages": pages, "output": output_path, "warnings": warnings}


# --------------------------------------------------------------------------
# Rotate / Delete / Reorder / Insert
# --------------------------------------------------------------------------

def rotate_pages(
    input_path: str,
    output_path: str,
    degrees: int,
    page_spec: str = "all",
    progress: Progress = None,
) -> dict:
    """Rotate pages (relative) by 90/180/270 degrees."""
    if degrees % 90 != 0:
        raise ValueError("Rotation must be a multiple of 90 degrees.")
    doc = fitz.open(input_path)
    try:
        total = len(doc)
        pages = parse_page_spec(page_spec, total)
        for i, pno in enumerate(pages):
            page = doc[pno - 1]
            page.set_rotation((page.rotation + degrees) % 360)
            _report(progress, i + 1, len(pages))
        doc.save(output_path, deflate=True, garbage=3)
        return {"pages": len(pages), "output": output_path}
    finally:
        doc.close()


def delete_pages(
    input_path: str,
    output_path: str,
    page_spec: str,
    progress: Progress = None,
) -> dict:
    """Delete the pages given by ``page_spec`` (e.g. "2,5-7")."""
    reader = PdfReader(input_path)
    total = len(reader.pages)
    doomed = set(parse_page_spec(page_spec, total))
    if len(doomed) >= total:
        raise ValueError("Cannot delete every page - at least one page must remain.")
    keep = [p for p in range(total) if p not in {d - 1 for d in doomed}]
    writer = PdfWriter()
    for i, idx in enumerate(keep):
        writer.add_page(reader.pages[idx])
        _report(progress, i + 1, len(keep))
    _copy_page_labels_subset(reader, writer, keep)
    with open(output_path, "wb") as fh:
        writer.write(fh)
    return {"deleted": len(doomed), "kept": len(keep), "output": output_path}


def reorder_pages(
    input_path: str,
    output_path: str,
    order_spec: str,
    progress: Progress = None,
) -> dict:
    """Reorder pages to the exact sequence given by ``order_spec``."""
    reader = PdfReader(input_path)
    total = len(reader.pages)
    order = parse_order_spec(order_spec, total)
    writer = PdfWriter()
    for i, pno in enumerate(order):
        writer.add_page(reader.pages[pno - 1])
        _report(progress, i + 1, len(order))
    with open(output_path, "wb") as fh:
        writer.write(fh)
    return {"pages": len(order), "output": output_path}


def insert_blank_pages(
    input_path: str,
    output_path: str,
    *,
    after_page: int = 0,
    count: int = 1,
    width: Optional[float] = None,
    height: Optional[float] = None,
    progress: Progress = None,
) -> dict:
    """Insert ``count`` blank pages after ``after_page`` (0 = at the start).

    ``width``/``height`` in points; defaults to the size of the first page.
    """
    reader = PdfReader(input_path)
    total = len(reader.pages)
    if count < 1:
        raise ValueError("Count must be >= 1.")
    if after_page < 0 or after_page > total:
        raise ValueError(f"After-page must be between 0 and {total}.")
    if width is None or height is None:
        box = reader.pages[0].mediabox
        width = float(box.width)
        height = float(box.height)
    if width <= 0 or height <= 0:
        raise ValueError("Blank page size must be greater than zero.")

    writer = PdfWriter()
    inserted = 0
    for idx in range(total + 1):
        if idx == after_page:
            for _ in range(count):
                writer.add_blank_page(width=width, height=height)
                inserted += 1
                _report(progress, inserted, count)
        if idx < total:
            writer.add_page(reader.pages[idx])
    with open(output_path, "wb") as fh:
        writer.write(fh)
    return {"inserted": inserted, "total": total + inserted, "output": output_path}


def insert_pdf_range(
    input_path: str,
    output_path: str,
    source_path: str,
    *,
    source_spec: str = "all",
    after_page: int = 0,
    progress: Progress = None,
) -> dict:
    """Insert pages of ``source_path`` after page ``after_page`` (0 = start)."""
    reader = PdfReader(input_path)
    total = len(reader.pages)
    src = PdfReader(source_path)
    src_total = len(src.pages)
    if after_page < 0 or after_page > total:
        raise ValueError(f"After-page must be between 0 and {total}.")
    src_pages = parse_page_spec(source_spec, src_total)

    writer = PdfWriter()
    done = 0
    for idx in range(total + 1):
        if idx == after_page:
            for pno in src_pages:
                writer.add_page(src.pages[pno - 1])
                done += 1
                _report(progress, done, len(src_pages))
        if idx < total:
            writer.add_page(reader.pages[idx])
    with open(output_path, "wb") as fh:
        writer.write(fh)
    return {"inserted": len(src_pages), "total": total + len(src_pages), "output": output_path}


def _copy_page_labels_subset(reader: PdfReader, writer: PdfWriter, keep_idx: Sequence[int]) -> None:
    """Carry page labels over when pages are deleted (renumbered by position)."""
    nums = _read_page_labels(reader)
    if not nums:
        return
    # Build per-page labels then re-map onto kept pages.
    from .labels import compute_orig_labels, labels_to_nums

    total = len(reader.pages)
    labels = compute_orig_labels(nums, total)
    kept_labels = [labels[i] for i in keep_idx]
    d = DictionaryObject()
    d[NameObject("/Nums")] = labels_to_nums(kept_labels)
    writer._root_object[NameObject("/PageLabels")] = d


# --------------------------------------------------------------------------
# Watermark (text)
# --------------------------------------------------------------------------

WATERMARK_POSITIONS = [
    "Center",
    "Top Center",
    "Bottom Center",
    "Top Left",
    "Top Right",
    "Bottom Left",
    "Bottom Right",
    "Middle Left",
    "Middle Right",
]


def watermark_text(
    input_path: str,
    output_path: str,
    text: str,
    *,
    font_size: float = 48,
    color: tuple[float, float, float] = (0.5, 0.5, 0.5),
    opacity: float = 0.3,
    rotation: int = 0,
    position: str = "Center",
    page_spec: str = "all",
    fontname: str = "helv",
    progress: Progress = None,
) -> dict:
    """Stamp a text watermark onto the selected pages (Acrobat-style)."""
    if not text.strip():
        raise ValueError("Watermark text must not be empty.")
    if not (0.0 < opacity <= 1.0):
        raise ValueError("Opacity must be between 0 and 1 (exclusive of 0).")
    if font_size <= 0:
        raise ValueError("Font size must be greater than zero.")

    doc = fitz.open(input_path)
    try:
        total = len(doc)
        pages = parse_page_spec(page_spec, total)
        tw = fitz.get_text_length(text, fontname=fontname, fontsize=font_size)
        th = font_size
        rot = fitz.Matrix(rotation)
        for i, pno in enumerate(pages):
            page = doc[pno - 1]
            rect = page.rect
            # Desired unrotated top-left origin so text centres on `anchor`.
            pos = position
            if pos == "Center":
                ax = rect.x0 + (rect.width - tw) / 2
                ay = rect.y0 + (rect.height + th) / 2
            elif pos == "Top Center":
                ax = rect.x0 + (rect.width - tw) / 2
                ay = rect.y0 + th * 1.5
            elif pos == "Bottom Center":
                ax = rect.x0 + (rect.width - tw) / 2
                ay = rect.y1 - th * 0.5
            elif pos == "Top Left":
                ax, ay = rect.x0 + th, rect.y0 + th * 1.5
            elif pos == "Top Right":
                ax, ay = rect.x1 - tw - th, rect.y0 + th * 1.5
            elif pos == "Bottom Left":
                ax, ay = rect.x0 + th, rect.y1 - th * 0.5
            elif pos == "Bottom Right":
                ax, ay = rect.x1 - tw - th, rect.y1 - th * 0.5
            elif pos == "Middle Left":
                ax, ay = rect.x0 + th, rect.y0 + (rect.height + th) / 2
            elif pos == "Middle Right":
                ax, ay = rect.x1 - tw - th, rect.y0 + (rect.height + th) / 2
            else:
                raise ValueError(f"Unknown watermark position '{position}'.")

            if rotation:
                # Rotate around the watermark's own centre.
                cx, cy = ax + tw / 2, ay - th / 2
                morph = (fitz.Point(cx, cy), rot)
                page.insert_text(
                    fitz.Point(ax, ay),
                    text,
                    fontname=fontname,
                    fontsize=font_size,
                    color=color,
                    fill_opacity=opacity,
                    morph=morph,
                    overlay=True,
                )
            else:
                page.insert_text(
                    fitz.Point(ax, ay),
                    text,
                    fontname=fontname,
                    fontsize=font_size,
                    color=color,
                    fill_opacity=opacity,
                    overlay=True,
                )
            _report(progress, i + 1, len(pages))
        doc.save(output_path, deflate=True, garbage=3)
        return {"pages": len(pages), "output": output_path}
    finally:
        doc.close()


# --------------------------------------------------------------------------
# Metadata / Security / Compression
# --------------------------------------------------------------------------

def set_metadata(
    input_path: str,
    output_path: str,
    meta: dict,
    progress: Progress = None,
) -> dict:
    """Update document information fields (title/author/subject/keywords/...)."""
    allowed = {"title", "author", "subject", "keywords", "creator", "producer"}
    unknown = set(meta) - allowed
    if unknown:
        raise ValueError(f"Unknown metadata field(s): {', '.join(sorted(unknown))}")
    if not any((meta.get(k) or "").strip() for k in allowed):
        raise ValueError("Provide at least one metadata field to update.")

    doc = fitz.open(input_path)
    try:
        info = doc.metadata or {}
        for key, value in meta.items():
            if value is not None:
                info[key] = value
        doc.set_metadata(info)
        _report(progress, 1, 1)
        doc.save(output_path, deflate=True, garbage=3)
        return {"fields": sorted(k for k in meta if meta.get(k)), "output": output_path}
    finally:
        doc.close()


def encrypt_pdf(
    input_path: str,
    output_path: str,
    user_password: str,
    *,
    owner_password: Optional[str] = None,
    algorithm: str = "AES-256",
    allow_print: bool = True,
    allow_modify: bool = True,
    allow_extract: bool = True,
    progress: Progress = None,
) -> dict:
    """Encrypt with an open password (user) and/or permissions password."""
    if not user_password:
        raise ValueError("An open (user) password is required.")
    from pypdf.constants import UserAccessPermissions as UAP

    perms = UAP(0)
    if allow_print:
        perms |= UAP.PRINT | UAP.PRINT_TO_REPRESENTATION
    if allow_modify:
        perms |= UAP.MODIFY | UAP.ADD_OR_MODIFY | UAP.ASSEMBLE_DOC | UAP.FILL_FORM_FIELDS
    if allow_extract:
        perms |= UAP.EXTRACT | UAP.EXTRACT_TEXT_AND_GRAPHICS

    reader = PdfReader(input_path)
    writer = PdfWriter()
    writer.clone_document_from_reader(reader)
    writer.encrypt(
        user_password,
        owner_password or user_password,
        permissions_flag=perms,
        algorithm=algorithm,
    )
    with open(output_path, "wb") as fh:
        writer.write(fh)
    _report(progress, 1, 1)
    return {"output": output_path, "algorithm": algorithm}


def decrypt_pdf(
    input_path: str,
    output_path: str,
    password: str,
    progress: Progress = None,
) -> dict:
    """Remove encryption using the document's password."""
    reader = PdfReader(input_path)
    if reader.is_encrypted:
        if not reader.decrypt(password):
            raise ValueError("Incorrect password.")
    writer = PdfWriter()
    writer.clone_document_from_reader(reader)
    with open(output_path, "wb") as fh:
        writer.write(fh)
    _report(progress, 1, 1)
    return {"output": output_path}


def compress_pdf(
    input_path: str,
    output_path: str,
    *,
    target_dpi: Optional[int] = None,
    jpeg_quality: int = 75,
    progress: Progress = None,
) -> dict:
    """Optimise a PDF: object-stream compression plus optional image
    downsampling to ``target_dpi`` (Acrobat-style "save smaller")."""
    if target_dpi is not None and target_dpi <= 0:
        raise ValueError("Target DPI must be a positive integer.")
    if not (1 <= jpeg_quality <= 100):
        raise ValueError("JPEG quality must be between 1 and 100.")

    before = os.path.getsize(input_path)
    doc = fitz.open(input_path)
    try:
        if target_dpi:
            # rewrite_images requires dpi_target < dpi_threshold: any image
            # above the target is eligible for downsampling.
            doc.rewrite_images(
                dpi_threshold=target_dpi + 1,
                dpi_target=target_dpi,
                quality=jpeg_quality,
            )
        _report(progress, 1, 2)
        doc.save(output_path, deflate=True, garbage=4, clean=True)
        _report(progress, 2, 2)
    finally:
        doc.close()
    after = os.path.getsize(output_path)
    return {
        "before": before,
        "after": after,
        "saved_pct": round(100.0 * (before - after) / before, 1) if before else 0.0,
        "output": output_path,
    }


# --------------------------------------------------------------------------
# Page-count report
# --------------------------------------------------------------------------

def page_count_report(
    folder: str,
    output_path: str,
    progress: Progress = None,
) -> dict:
    """Scan ``folder`` recursively and write a page-count report.

    ``.csv`` output writes CSV; anything else writes the classic text report.
    """
    if not os.path.isdir(folder):
        raise ValueError(f"Not a folder: {folder}")

    pdf_files = []
    for root, _dirs, names in os.walk(folder):
        for n in names:
            if n.lower().endswith(".pdf"):
                pdf_files.append(os.path.join(root, n))
    pdf_files.sort(key=_natural_key)
    if not pdf_files:
        raise ValueError("No PDF files were found in the selected folder.")

    rows = []
    folder_counts: dict[str, dict] = {}
    total_pages = 0
    errors = 0
    for i, path in enumerate(pdf_files):
        rel = os.path.relpath(path, folder)
        dir_name = os.path.dirname(rel) or "(Root Folder)"
        entry = folder_counts.setdefault(dir_name, {"files": 0, "pages": 0})
        try:
            reader = PdfReader(path)
            count = len(reader.pages)
        except Exception as exc:
            rows.append((rel, f"ERROR - {exc}"))
            entry["files"] += 1
            errors += 1
            continue
        rows.append((rel, count))
        entry["files"] += 1
        entry["pages"] += count
        total_pages += count
        _report(progress, i + 1, len(pdf_files))

    if output_path.lower().endswith(".csv"):
        with open(output_path, "w", newline="", encoding="utf-8") as fh:
            w = csv.writer(fh)
            w.writerow(["Page Count", "File Path"])
            for path, count in rows:
                w.writerow([count, path])
            w.writerow([])
            w.writerow(["Folder Summary"])
            w.writerow(["Folder", "Total Pages", "Files"])
            for name in sorted(folder_counts):
                c = folder_counts[name]
                w.writerow([name, c["pages"], c["files"]])
            w.writerow([])
            w.writerow(["Grand Total Pages", total_pages])
            w.writerow(["Grand Total Files", len(pdf_files)])
    else:
        with open(output_path, "w", encoding="utf-8") as fh:
            fh.write("PDF Page Count Report\n")
            fh.write(f"Scanned Folder: {folder}\n")
            fh.write(f"Report Generated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n")
            fh.write("=" * 80 + "\n\n")
            fh.write("--- Detailed File List ---\n")
            width = max([len(str(c)) for _p, c in rows] + [len("Page Count")])
            fh.write(f"{'Page Count':<{width}}\tFile Path\n")
            fh.write(f"{'-' * width}\t{'-' * 9}\n")
            for path, count in rows:
                fh.write(f"{str(count):<{width}}\t{path}\n")
            fh.write("\n" + "=" * 80 + "\n\n--- Sub-folder Summary ---\n")
            fh.write(f"{'Folder':<40}{'Total Pages':>12}{'Files':>8}\n")
            for name in sorted(folder_counts):
                c = folder_counts[name]
                display = name if len(name) <= 40 else name[:37] + "..."
                fh.write(f"{display:<40}{c['pages']:>12}{c['files']:>8}\n")
            fh.write("\n" + "=" * 80 + "\n\n--- Grand Total ---\n")
            fh.write(f"Total Pages Across All Files: {total_pages}\n")
            fh.write(f"Total PDF Files Found: {len(pdf_files)}\n")
            if errors:
                fh.write(f"Files That Could Not Be Read: {errors}\n")

    return {
        "files": len(pdf_files),
        "pages": total_pages,
        "errors": errors,
        "output": output_path,
    }


# --------------------------------------------------------------------------
# Set Page Boxes (Adobe Acrobat "Set Page Boxes" dialog)
# --------------------------------------------------------------------------

#: Unit name -> points per unit
BOX_UNIT_PT = {
    "Points (pt)": 1.0,
    "Millimeters (mm)": 72.0 / 25.4,
    "Centimeters (cm)": 72.0 / 2.54,
    "Inches (in)": 72.0,
}

#: Boxes, in Acrobat's "Apply to" order
BOX_NAMES = ("MediaBox", "CropBox", "TrimBox", "BleedBox", "ArtBox")

#: Acrobat page-size presets -> (width, height) in points
PAGE_SIZE_PRESETS: dict[str, Optional[tuple[float, float]]] = {
    "None": None,
    "Letter": (612.0, 792.0),
    "Legal": (612.0, 1008.0),
    "Executive": (522.0, 756.0),
    "Ledger": (792.0, 1224.0),
    "Tabloid": (792.0, 1224.0),
    "Screen": (800.0, 600.0),
    "AnsiA": (720.0, 540.0),
    "AnsiB": (792.0, 612.0),
    "AnsiC": (1080.0, 810.0),
    "AnsiD": (1584.0, 1224.0),
    "AnsiE": (2340.0, 1800.0),
    "A0": (2384.0, 3370.0),
    "A1": (1684.0, 2384.0),
    "A2": (1191.0, 1684.0),
    "A3": (842.0, 1191.0),
    "A4": (595.0, 842.0),
    "A5": (420.0, 595.0),
    "A6": (298.0, 420.0),
}

EVEN_ODD_CHOICES = ("Even and Odd Pages", "Even Pages", "Odd Pages")


def _box_xyxy(page, name: str) -> list[float]:
    rect = getattr(page, name.lower())
    return [float(rect[0]), float(rect[1]), float(rect[2]), float(rect[3])]


def _set_box(page, name: str, xyxy: Sequence[float]) -> None:
    page.__setattr__(name.lower(), RectangleObject(
        [float(xyxy[0]), float(xyxy[1]), float(xyxy[2]), float(xyxy[3])]
    ))


def _select_targets(total: int, page_range, even_odd: str) -> list[int]:
    """0-based page indices to modify."""
    if page_range:
        start, end = int(page_range[0]), int(page_range[1])
        if start < 1 or end > total or start > end:
            raise ValueError(f"Page range {start}-{end} invalid for {total} pages.")
        idxs = list(range(start - 1, end))
    else:
        idxs = list(range(total))
    if even_odd == "Even Pages":
        idxs = [i for i in idxs if (i + 1) % 2 == 0]
    elif even_odd == "Odd Pages":
        idxs = [i for i in idxs if (i + 1) % 2 == 1]
    if not idxs:
        raise ValueError("The page range selects no pages.")
    return idxs


def compute_box_rect(
    media: Sequence[float],
    *,
    top: float = 0.0,
    bottom: float = 0.0,
    left: float = 0.0,
    right: float = 0.0,
    constrain: bool = False,
) -> list[float]:
    """Inset a rectangle (usually the MediaBox) by margin values.

    Margins are distances from the page edges (Acrobat semantics). With
    ``constrain`` the original aspect ratio is preserved by adjusting the
    bottom edge.
    """
    x0, y0, x1, y1 = (float(v) for v in media)
    for v in (top, bottom, left, right):
        if v < 0:
            raise ValueError("Margins must be >= 0.")
    nx0, ny0 = x0 + left, y0 + bottom
    nx1, ny1 = x1 - right, y1 - top
    if nx1 <= nx0 or ny1 <= ny0:
        raise ValueError("Margins leave no page area - reduce the values.")
    if constrain:
        ratio = (x1 - x0) / (y1 - y0)
        w, h = nx1 - nx0, ny1 - ny0
        if w / h > ratio:          # too wide -> grow height (keep top edge)
            new_h = w / ratio
            ny0 = ny1 - new_h
            if ny0 < y0:
                ny0 = y0
                ny1 = ny0 + (x1 - x0) / ratio
        else:                      # too tall -> grow width (keep left edge)
            new_w = h * ratio
            nx1 = nx0 + new_w
            if nx1 > x1:
                nx1 = x1
                nx0 = nx1 - (y1 - y0) * ratio
    return [nx0, ny0, nx1, ny1]


def _resize_rect(media: Sequence[float], rect: Sequence[float],
                 width: float, height: float,
                 center: bool, x_off: float, y_off: float) -> list[float]:
    """Resize ``rect`` to width x height, centered in (or offset within) media."""
    mx0, my0, mx1, my1 = (float(v) for v in media)
    if center:
        x = mx0 + ((mx1 - mx0) - width) / 2.0
        y = my0 + ((my1 - my0) - height) / 2.0
    else:
        x = mx0 + x_off
        y = my0 + y_off
    return [x, y, x + width, y + height]


def set_page_boxes(
    input_path: str,
    output_path: str,
    *,
    unit: str = "Millimeters (mm)",
    apply_to: str = "CropBox",
    top: float = 0.0,
    bottom: float = 0.0,
    left: float = 0.0,
    right: float = 0.0,
    constrain: bool = False,
    remove_white_margins: bool = False,
    page_size_mode: str = "none",       # none | fixed | custom
    page_size_name: str = "None",
    custom_width: float = 0.0,
    custom_height: float = 0.0,
    center: bool = True,
    x_offset: float = 0.0,
    y_offset: float = 0.0,
    page_range: Optional[Sequence[int]] = None,
    even_odd: str = "Even and Odd Pages",
    progress: Progress = None,
    status: Optional[Callable[[str], None]] = None,
) -> dict:
    """Acrobat-grade "Set Page Boxes": define a box by margin controls,
    optionally resize it, for a page range with even/odd filtering.

    Margin values are given in ``unit`` and are measured from the page
    (MediaBox) edges, exactly like Adobe's dialog.
    """
    if apply_to not in BOX_NAMES:
        raise ValueError(f"Unknown box '{apply_to}'.")
    if even_odd not in EVEN_ODD_CHOICES:
        raise ValueError(f"Unknown even/odd option '{even_odd}'.")
    factor = BOX_UNIT_PT.get(unit)
    if factor is None:
        raise ValueError(f"Unknown unit '{unit}'.")

    reader = PdfReader(input_path)
    total = len(reader.pages)
    idxs = _select_targets(total, page_range, even_odd)

    # White-margin detection needs rendered pages (PyMuPDF, read-only).
    content_rects: dict[int, list[float]] = {}
    if remove_white_margins:
        import pymupdf as _fitz

        from .trim import _content_bbox_from_page

        doc = _fitz.open(input_path)
        try:
            for i in idxs:
                r = _content_bbox_from_page(doc[i], threshold=245, padding=0.0)
                if r is not None:
                    content_rects[i] = [r.x0, r.y0, r.x1, r.y1]
        finally:
            doc.close()

    width = height = None
    if page_size_mode == "fixed":
        size = PAGE_SIZE_PRESETS.get(page_size_name)
        if size is None:
            raise ValueError(f"Unknown page size preset '{page_size_name}'.")
        width, height = size
    elif page_size_mode == "custom":
        width = float(custom_width) * factor
        height = float(custom_height) * factor
        if width <= 0 or height <= 0:
            raise ValueError("Custom width and height must be positive.")

    writer = PdfWriter()
    writer.clone_document_from_reader(reader)

    cropped = None
    for n, i in enumerate(idxs):
        page = writer.pages[i]
        media = _box_xyxy(page, "MediaBox")

        if remove_white_margins and i in content_rects:
            rect = list(content_rects[i])
            # margins reported relative to the media edges (for the UI)
            top = media[3] - rect[3]
            bottom = rect[1] - media[1]
            left = rect[0] - media[0]
            right = media[2] - rect[2]
        else:
            t, b = top * factor, bottom * factor
            l, r = left * factor, right * factor
            rect = compute_box_rect(media, top=t, bottom=b, left=l, right=r,
                                    constrain=constrain)

        if width is not None and height is not None:
            rect = _resize_rect(media, rect, width, height, center,
                                x_offset * factor, y_offset * factor)

        if apply_to == "MediaBox":
            old_media = media
            _set_box(page, "MediaBox", rect)
            # keep dependent boxes inside the new page area
            for other in ("CropBox", "TrimBox", "BleedBox", "ArtBox"):
                ob = _box_xyxy(page, other)
                clipped = [max(rect[0], ob[0]), max(rect[1], ob[1]),
                           min(rect[2], ob[2]), min(rect[3], ob[3])]
                if clipped[2] <= clipped[0] or clipped[3] <= clipped[1]:
                    clipped = list(rect)
                _set_box(page, other, clipped)
        else:
            _set_box(page, apply_to, rect)

        if cropped is None:
            cropped = (rect[2] - rect[0], rect[3] - rect[1])
        if progress:
            progress(n + 1, len(idxs))
        if status and n == 0:
            status(f"Setting {apply_to} on {len(idxs)} page(s)...")

    with open(output_path, "wb") as fh:
        writer.write(fh)

    def _to_unit(v_pt: float) -> float:
        return round(v_pt / factor, 3)

    return {
        "pages": len(idxs),
        "output": output_path,
        "apply_to": apply_to,
        "cropped_size": (_to_unit(cropped[0]), _to_unit(cropped[1])) if cropped else None,
        "unit": unit,
    }
