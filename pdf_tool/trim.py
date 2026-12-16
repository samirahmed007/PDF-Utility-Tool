"""Acrobat-style page trim / crop engine.

Supports the three ways Adobe Acrobat's *Crop Pages* dialog changes the
visible page box, plus the "TRIM SIZE: 165 x 235 mm" example shipped in
``For_Test/Trim_pages``:

``fixed``
    Crop to an exact Width x Height (any unit) anchored inside the current
    box - 9 anchor positions (top-left ... bottom-right), default centred.
``margins``
    Trim a fixed amount off each edge (Top / Bottom / Left / Right).
``content``
    Auto-detect the inked content area (rendered-page threshold scan) and
    crop to it, optionally keeping extra padding around the content.

Target boxes: ``crop`` (CropBox only - Acrobat default), ``boxes`` (Crop +
Trim + Bleed + Art boxes, like Acrobat's "Trim") or ``media`` (MediaBox).
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import Callable, Optional

import numpy as np
import pymupdf as fitz

# --------------------------------------------------------------------------
# Units / anchors
# --------------------------------------------------------------------------

#: unit name -> points per unit
UNITS = {
    "Points (pt)": 1.0,
    "Inches (in)": 72.0,
    "Millimeters (mm)": 72.0 / 25.4,
    "Centimeters (cm)": 72.0 / 2.54,
}

ANCHORS = [
    "Top Left", "Top Center", "Top Right",
    "Center Left", "Center", "Center Right",
    "Bottom Left", "Bottom Center", "Bottom Right",
]

MODES = ("fixed", "margins", "content")
TARGETS = ("crop", "boxes", "media")


def to_points(value: float, unit: str) -> float:
    return float(value) * UNITS.get(unit, 1.0)


def from_points(value: float, unit: str) -> float:
    return float(value) / UNITS.get(unit, 1.0)


# --------------------------------------------------------------------------
# Spec
# --------------------------------------------------------------------------

@dataclass
class TrimSpec:
    mode: str = "fixed"              # fixed | margins | content
    unit: str = "Millimeters (mm)"
    # fixed mode
    width: float = 165.0
    height: float = 235.0
    anchor: str = "Center"
    # margins mode (values in `unit`)
    margin_top: float = 0.0
    margin_bottom: float = 0.0
    margin_left: float = 0.0
    margin_right: float = 0.0
    # content mode
    padding: float = 0.0             # extra points around detected content
    threshold: int = 245             # 0-255 luminance cut-off
    # common
    target: str = "crop"             # crop | boxes | media
    start_page: int = 1              # 1-based, inclusive
    end_page: int = 0                # 0 == last page


# --------------------------------------------------------------------------
# Rect computations (pure maths - unit tested without a PDF)
# --------------------------------------------------------------------------

def compute_fixed_rect(base: fitz.Rect, w_pt: float, h_pt: float, anchor: str) -> fitz.Rect:
    """Place a ``w_pt x h_pt`` rectangle inside ``base`` using ``anchor``."""
    w = min(float(w_pt), base.width)
    h = min(float(h_pt), base.height)

    if anchor in ("Top Left", "Center Left", "Bottom Left"):
        x0 = base.x0
    elif anchor in ("Top Right", "Center Right", "Bottom Right"):
        x0 = base.x1 - w
    else:  # centered horizontally
        x0 = base.x0 + (base.width - w) / 2.0

    if anchor in ("Top Left", "Top Center", "Top Right"):
        y0 = base.y0
    elif anchor in ("Bottom Left", "Bottom Center", "Bottom Right"):
        y0 = base.y1 - h
    else:  # centered vertically
        y0 = base.y0 + (base.height - h) / 2.0

    return fitz.Rect(x0, y0, x0 + w, y0 + h)


def compute_margins_rect(
    base: fitz.Rect, top: float, bottom: float, left: float, right: float
) -> fitz.Rect:
    """Shrink ``base`` by the given (already point-converted) margins."""
    return fitz.Rect(
        base.x0 + left,
        base.y0 + top,
        base.x1 - right,
        base.y1 - bottom,
    )


def _content_bbox_from_page(page: fitz.Page, threshold: int, padding: float) -> Optional[fitz.Rect]:
    """Detect the inked content area of ``page`` (page/cropbox coordinates).

    Renders the page at 72 dpi grayscale, finds pixels darker than
    ``threshold`` and maps the bounding box back into page coordinates,
    honouring page rotation via ``page.derotation_matrix``.
    Returns None when the page has no detectable content.
    """
    base = page.cropbox
    pix = page.get_pixmap(dpi=72, colorspace=fitz.csGRAY)
    arr = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width)
    mask = arr < int(threshold)
    if not mask.any():
        return None
    ys, xs = np.where(mask)
    display_w = page.rect.width
    display_h = page.rect.height
    sx = display_w / pix.width
    sy = display_h / pix.height
    # Bounding box in displayed (rotated) page space.
    disp = fitz.Rect(
        xs.min() * sx,
        ys.min() * sy,
        (xs.max() + 1) * sx,
        (ys.max() + 1) * sy,
    )
    # Map displayed space back to unrotated page (cropbox) space.
    m = page.derotation_matrix
    corners = [
        disp.tl * m, disp.tr * m, disp.br * m, disp.bl * m,
    ]
    xs2 = [c.x for c in corners]
    ys2 = [c.y for c in corners]
    rect = fitz.Rect(min(xs2), min(ys2), max(xs2), max(ys2))
    if padding:
        rect = fitz.Rect(
            rect.x0 - padding, rect.y0 - padding,
            rect.x1 + padding, rect.y1 + padding,
        )
    # Clamp inside the current box.
    rect &= base
    if rect.is_empty or rect.width < 1 or rect.height < 1:
        return None
    return rect


def compute_trim_rect(page: fitz.Page, spec: TrimSpec) -> fitz.Rect:
    """Compute the target box for one page according to ``spec``.

    Raises ``ValueError`` when the requested box would be empty/invalid.
    """
    base = page.cropbox

    if spec.mode == "fixed":
        w_pt = to_points(spec.width, spec.unit)
        h_pt = to_points(spec.height, spec.unit)
        if w_pt <= 0 or h_pt <= 0:
            raise ValueError("Trim width and height must be greater than zero.")
        rect = compute_fixed_rect(base, w_pt, h_pt, spec.anchor)
    elif spec.mode == "margins":
        t = to_points(spec.margin_top, spec.unit)
        b = to_points(spec.margin_bottom, spec.unit)
        l = to_points(spec.margin_left, spec.unit)
        r = to_points(spec.margin_right, spec.unit)
        if min(t, b, l, r) < 0:
            raise ValueError("Margins cannot be negative.")
        rect = compute_margins_rect(base, t, b, l, r)
    elif spec.mode == "content":
        rect = _content_bbox_from_page(page, spec.threshold, spec.padding)
        if rect is None:
            raise ValueError(
                "No content detected on this page (page is blank or purely white); "
                "increase the threshold or choose another trim mode."
            )
    else:
        raise ValueError(f"Unknown trim mode: {spec.mode}")

    if rect.is_empty or rect.width < 1 or rect.height < 1:
        raise ValueError(
            "The requested trim would leave an empty page "
            f"({rect.width:.1f} x {rect.height:.1f} pt). Check margins/size."
        )
    return rect


def validate_spec(spec: TrimSpec, total_pages: int) -> list[str]:
    errors: list[str] = []
    if spec.mode not in MODES:
        errors.append(f"Unknown trim mode '{spec.mode}'.")
    if spec.mode == "fixed" and (spec.width <= 0 or spec.height <= 0):
        errors.append("Width and height must be greater than zero.")
    if spec.mode == "margins":
        if min(spec.margin_top, spec.margin_bottom, spec.margin_left, spec.margin_right) < 0:
            errors.append("Margins cannot be negative.")
    if spec.mode == "content":
        if not (0 <= spec.threshold <= 255):
            errors.append("Threshold must be between 0 and 255.")
        if spec.padding < 0:
            errors.append("Padding cannot be negative.")
    if spec.target not in TARGETS:
        errors.append(f"Unknown target box '{spec.target}'.")
    end = spec.end_page if spec.end_page > 0 else total_pages
    if spec.start_page < 1 or spec.start_page > total_pages:
        errors.append(f"Start page must be between 1 and {total_pages}.")
    if end < spec.start_page or end > total_pages:
        errors.append(f"End page must be between {spec.start_page} and {total_pages}.")
    return errors


# --------------------------------------------------------------------------
# Document-level application
# --------------------------------------------------------------------------

def trim_document(
    input_path: str,
    output_path: str,
    spec: TrimSpec,
    progress: Optional[Callable[[int, int], None]] = None,
) -> dict:
    """Trim page boxes of ``input_path`` into ``output_path``.

    Returns stats dict: {"pages": n, "results": [(pageno, old, new), ...]}.
    """
    doc = fitz.open(input_path)
    try:
        total = len(doc)
        errors = validate_spec(spec, total)
        if errors:
            raise ValueError("\n".join(errors))
        end = spec.end_page if spec.end_page > 0 else total

        results = []
        for pno in range(spec.start_page - 1, end):
            page = doc[pno]
            old = fitz.Rect(page.cropbox)
            new = compute_trim_rect(page, spec)
            if spec.target == "media":
                page.set_mediabox(new)
                page.set_cropbox(new)
            elif spec.target == "boxes":
                page.set_cropbox(new)
                page.set_trimbox(new)
                page.set_bleedbox(new)
                page.set_artbox(new)
            else:  # crop
                page.set_cropbox(new)
            results.append((pno + 1, old, new))
            if progress:
                progress(pno - (spec.start_page - 1) + 1, end - spec.start_page + 1)

        doc.save(output_path, deflate=True, garbage=3)
        return {"pages": len(results), "results": results}
    finally:
        doc.close()


def describe_sizes(spec: TrimSpec, base: fitz.Rect) -> str:
    """Human-readable 'current -> new' size string for the UI preview."""
    if spec.mode == "fixed":
        w, h = to_points(spec.width, spec.unit), to_points(spec.height, spec.unit)
        w, h = min(w, base.width), min(h, base.height)
        new = f"{w:.1f} x {h:.1f} pt"
        extra = ""
        try:
            mm_w = from_points(w, "Millimeters (mm)")
            mm_h = from_points(h, "Millimeters (mm)")
            extra = f" ({mm_w:.1f} x {mm_h:.1f} mm)"
        except Exception:
            pass
        return f"Current: {base.width:.1f} x {base.height:.1f} pt  ->  New: {new}{extra}"
    if spec.mode == "margins":
        t = to_points(spec.margin_top, spec.unit)
        b = to_points(spec.margin_bottom, spec.unit)
        l = to_points(spec.margin_left, spec.unit)
        r = to_points(spec.margin_right, spec.unit)
        w = base.width - l - r
        h = base.height - t - b
        return (
            f"Current: {base.width:.1f} x {base.height:.1f} pt  ->  "
            f"New: {w:.1f} x {h:.1f} pt (after margins)"
        )
    return f"Current: {base.width:.1f} x {base.height:.1f} pt  ->  auto content box"
