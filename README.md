# PDF Utility Tool v4.0.0

A professional-grade desktop suite for organising, editing, converting and
recognising PDF documents. Version 4.0.0 is a complete upgrade: a redesigned
premium interface, an Acrobat-grade trim/crop engine, enhanced page-label
renumbering, structured DOCX/HTML5 converters and multi-engine OCR.

![Python](https://img.shields.io/badge/Python-3.10%2B-blue)
![PyQt5](https://img.shields.io/badge/UI-PyQt5-green)
![License](https://img.shields.io/badge/license-MIT-yellow)

---

## Features

### Organise
| Tool | Description |
|---|---|
| **Split PDF** | Extract a page range (`1,3,5-7`) into a new file, preserving its page labels |
| **Merge Files** | Combine PDFs, images (JPEG/PNG/TIFF/BMP/GIF/WEBP) and whole folders in list order with drag & drop, up/down reordering and natural sort |
| **Extract as Image (Single)** | Acrobat-style raster export with full control over format, DPI, colour mode, quality, compression and resolution units |
| **Extract as Image (Batch)** | Folder-wide export of every PDF page with the same options |

### Edit pages
| Tool | Description |
|---|---|
| **Trim / Crop Pages** | Crop like Adobe Acrobat: exact trim size (e.g. 165 × 235 mm), fixed margins per edge, or automatic content detection — with 9 anchor positions, CropBox / Crop+Trim+Bleed+Art / MediaBox targets and a live size preview |
| **Rotate / Delete / Reorder / Insert** | Page organisation with specs like `1,3,5-7`; insert blank pages or a range from another PDF at any position |
| **Page Labels (Renumber)** | Per-range prefix, style and start number **plus "Label After #"**: number the pages *after* a range continuing from any value |
| **Watermark** | Text watermarks with size, colour, opacity, rotation and 9 positions |

#### Renumber example (the "Label After #" enhancement)

100-page PDF → rule: Start **1**, End **10**, Starting number **1**,
Style **Lowercase Roman**, **Label After # = 560**, After Style **Decimal**:

* pages 1–10 → `i, ii, iii … x`
* pages 11–100 → `560, 561 … 649`

Click **Preview Labels** to verify before running. The tool reads the
document's original label scheme, keeps untouched ranges intact, and offers
*Extend numbering* and *Only change the listed ranges* modes.

### Convert
| Tool | Description |
|---|---|
| **PDF → DOCX** | Structured Word document: headings, paragraphs, bold/italic, lists, tables, blockquotes, preformatted blocks, fonts, colours and page breaks |
| **PDF → HTML5** | Clean, semantic, self-contained HTML5 with the same structure and typography, embedded images (base64), print CSS and per-page `<section>` elements |
| **Searchable PDF (OCR)** | Adds an invisible text layer over the original content using **Tesseract**, **PaddleOCR** or **Pix2Text** — multi-language and mixed-language supported |

### Tools
| Tool | Description |
|---|---|
| **Page Count Report** | Recursive folder scan → TXT or CSV report |
| **Document Metadata** | Edit title / author / subject / keywords / creator |
| **Security** | AES-256 or RC4-128 encryption with print/modify/extract permissions, or password removal |
| **Compress / Optimize** | Object-stream compression plus image downsampling (72–300 dpi) with quality control and a saved-size summary |

---

## Installation

```bash
git clone https://github.com/samirahmed007/PDF-Utility-Tool.git
cd PDF-Utility-Tool
pip install -r requirements.txt
```

Run it:

```bash
python pdf_utility_tool_v4.0.0.py
```

### Optional OCR engines

The **Searchable PDF**, **DOCX** and **HTML5** tools auto-detect installed
engines (preference order: PaddleOCR → Pix2Text → Tesseract):

```bash
pip install paddleocr paddlepaddle   # PaddleOCR deep-learning engine
pip install pix2text                 # Pix2Text layout-aware engine
# Tesseract additionally needs the Tesseract-OCR binary (tesseract-ocr package
# on Linux, or the installer bundled by pdf_utility_tool_v4.iss on Windows)
```

---

## Interface

* **Sidebar navigation** grouped into *Organise · Edit Pages · Convert · Tools*
* **Themes**: View → Theme → Default / Dark / Light
* **Drag & drop** files straight onto a tool
* **Shortcuts**: `Ctrl+Enter` process · `Ctrl+O` open input · `Alt+1..9` jump
  to a tool · `F1` help
* Every operation writes a **new file** — originals are never modified

---

## Testing

The full automated suite (126 tests) runs headless:

```bash
# Linux/CI (offscreen Qt)
QT_QPA_PLATFORM=offscreen python -m pytest tests/ -q
```

Coverage includes page-label logic (verified against a reference
renumbering oracle), the trim engine (against a 165 × 235 mm reference),
split/merge/extract/rotate/delete/reorder/insert/watermark/metadata/security/
compress operations, image export, OCR engine plumbing (with fake engines),
DOCX/HTML5 structure extraction (headings, lists, tables, quotes, fonts) and
UI navigation/job execution smoke tests.

---

## Project structure

```
PDF-Utility-Tool/
├── pdf_utility_tool_v4.0.0.py    # entry point
├── pdf_tool/                     # application package
│   ├── app.py                    # QApplication bootstrap
│   ├── labels.py                 # page-label engine (renumber)
│   ├── trim.py                   # Acrobat-grade trim/crop engine
│   ├── operations.py             # split/merge/rotate/delete/...
│   ├── imaging.py                # image export engine
│   ├── ocr.py                    # Tesseract/PaddleOCR/Pix2Text engines
│   ├── converters/               # DOCX + HTML5 + structure analysis
│   ├── themes.py                 # Default/Dark/Light stylesheets
│   ├── widgets.py                # reusable input widgets
│   └── ui/                       # sidebar shell + feature panels
├── tests/                        # pytest suite (126 tests)
├── utility_files/                # app icon
├── For_Test/                     # reference assets used by the tests
├── pdf_utility_tool.spec         # PyInstaller build spec
├── pdf_utility_tool_v4.iss       # Inno Setup installer script
├── requirements.txt
└── command.txt
```

---

## Building a release

```bash
pyinstaller pdf_utility_tool.spec      # → dist/pdf_utility_tool/
ISCC pdf_utility_tool_v4.iss           # → install_setup/PDF_Utility_Tool_v4.0.0_Setup.exe
```

---

## Changelog

### 4.0.0 (2026-12-15)
* Complete UI overhaul — sidebar navigation, 18 tools, three themes, drag & drop
* **New:** Trim / Crop Pages (fixed size, margins, auto-content, anchors, live preview)
* **New:** PDF → DOCX and PDF → HTML5 structured converters with typography fidelity
* **New:** Searchable-PDF OCR with pluggable engines (Tesseract / PaddleOCR / Pix2Text) and multi-language support
* **New:** Watermark, Security (AES-256), Compress/Optimize, Document Metadata tools
* **Enhanced:** Renumber Page Labels — "Start number Label after Labelling" continuation field, live preview, non-destructive rules
* **Enhanced:** Merge with folders, EXIF-aware images, multi-page TIFF; image export with 8 formats
* Project restructured into the `pdf_tool` package with a 126-test suite

### 3.2.1
* Original single-file release: split, renumber, extract, report, OCR, merge

---

## Author

**Samir Uddin Ahmed** — support & feedback:
[samirahmed007@gmail.com](mailto:samirahmed007@gmail.com)
