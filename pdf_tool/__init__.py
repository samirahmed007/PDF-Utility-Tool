"""PDF Utility Tool - professional-grade PDF processing toolkit.

Core packages:
    labels      - PDF page-label (renumber) engine
    trim        - Acrobat-style page trim / crop engine
    operations  - split, merge, rotate, delete, reorder, insert, watermark,
                  metadata, security, compression, page-count report
    imaging     - PDF to image extraction (Acrobat-style export options)
    ocr         - pluggable OCR engines (Tesseract / PaddleOCR / Pix2Text)
    converters  - PDF to HTML5 and PDF to DOCX structured converters
"""

__version__ = "4.1.0"
APP_NAME = "PDF Utility Tool"
APP_TITLE = f"{APP_NAME} v{__version__}"
DEVELOPER = "Samir Uddin Ahmed"
CONTACT_EMAIL = "samirahmed007@gmail.com"
RELEASE_DATE = "December 16, 2026"

import os as _os  # noqa: E402
import sys as _sys  # noqa: E402


def resource_path(relative_path: str) -> str:
    """Resolve bundled assets for both source runs and PyInstaller builds."""
    if getattr(_sys, "frozen", False) and hasattr(_sys, "_MEIPASS"):
        base_path = _sys._MEIPASS
    else:
        base_path = _os.path.abspath(_os.path.join(_os.path.dirname(__file__), ".."))
    return _os.path.join(base_path, relative_path)
