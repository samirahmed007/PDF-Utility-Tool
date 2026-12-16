"""PDF converters: structured HTML5 and DOCX output."""

from .docx import pdf_to_docx
from .html import pdf_to_html, choose_auto_engine
from .structure import (
    DocBlock,
    PageStructure,
    extract_document,
    extract_page_blocks,
    order_blocks,
)

__all__ = [
    "pdf_to_docx",
    "pdf_to_html",
    "choose_auto_engine",
    "DocBlock",
    "PageStructure",
    "extract_document",
    "extract_page_blocks",
    "order_blocks",
]
