# PDF Utility Tool v4.2.0

A professional-grade desktop suite for organising, editing, converting and
recognising PDF documents. Version 4.2.0 adds **Acrobat-grade Set Page Boxes, a live document
preview pane with search, collapsible panels and a rebuilt page-labels
Numbering editor**, on top of the dedicated keyboard shortcuts
for every tool and action**, **automatic OCR language detection for any mix
of languages**, and major **fidelity upgrades to the DOCX/HTML5 converters**
(fonts, small-caps, super/subscripts, justification, indents, spacing,
nested lists, table columns, source-matched page geometry).

![Python](https://img.shields.io/badge/Python-3.10%2B-blue)
![PyQt5](https://img.shields.io/badge/UI-PyQt5-green)
![Tests](https://img.shields.io/badge/tests-173%20passed-brightgreen)

---

## Features

### Organise
| Tool | Description |
|---|---|
| **Split PDF** | Extract a page range (`1,3,5-7`) into a new file, preserving its page labels |
| **Merge Files** | Combine PDFs, images (JPEG/PNG/TIFF/BMP/GIF/WEBP) and whole folders in list order with drag & drop, up/down reordering and natural sort |
| **Extract as Image (Single)** | Acrobat-style raster export: JPEG, PNG, TIFF, BMP, GIF, WEBP, PPM, JPEG 2000 with DPI, colour mode, quality, TIFF compression, resolution unit and multi-page TIFF |
| **Extract as Image (Batch)** | Folder-wide export of every PDF page with the same options |

### Edit pages
| Tool | Description |
|---|---|
| **Trim / Crop Pages** | Crop like Adobe Acrobat: exact trim size (e.g. 165 × 235 mm), fixed margins per edge, or automatic content detection — with 9 anchor positions, CropBox / Crop+Trim+Bleed+Art / MediaBox targets and a live size preview |
| **Rotate / Delete / Reorder / Insert** | Page organisation with specs like `1,3,5-7`; insert blank pages or a range from another PDF at any position |
| **Page Labels (Renumber)** | Per-range prefix, style and start number **plus "Label After #"**: number the pages *after* a range continuing from any value (e.g. pages 1–10 as `i..x`, pages 11–100 as `560..649`) |
| **Watermark** | Text watermarks with size, colour, opacity, rotation and 9 positions |

### Convert
| Tool | Description |
|---|---|
| **PDF → DOCX** | Structured Word document: headings, paragraphs, bold/italic, **superscript/subscript, small-caps**, lists (**nested levels**), tables (**column widths**), blockquotes, preformatted text, fonts, colours, **justification, indents, source line-height/spacing** and **page geometry matching the source PDF** |
| **PDF → HTML5** | Clean, semantic, self-contained HTML5 with the same structure and typography, `<sup>/<sub>`, `font-variant:small-caps`, justified/indented blocks, nested lists, table `<colgroup>` widths, embedded images (base64), print CSS **`@page` size** and per-page `<section>` elements |
| **Searchable PDF (OCR)** | Adds an invisible text layer over the original content using **Tesseract**, **PaddleOCR** or **Pix2Text** — with **auto language detection** |

### Tools
| Tool | Description |
|---|---|
| **Page Count Report** | Recursive folder scan → TXT or CSV report |
| **Document Metadata** | Edit title / author / subject / keywords / creator |
| **Security** | AES-256 or RC4-128 encryption with print/modify/extract permissions, or password removal |
| **Compress / Optimize** | Object-stream compression plus image downsampling (72–300 dpi) with quality control |

---

## Automatic OCR language detection

The OCR settings default to **“Auto-detect language”** — no manual
multi-language selection needed:

* **Native text** is classified by Unicode script + stop-word scoring
  (English, French, German, Spanish, Italian, Portuguese, Dutch, Polish,
  Turkish, Vietnamese, Indonesian, Czech, Romanian, Nordic, Hungarian,
  Greek, Cyrillic → Russian/Ukrainian, Arabic, Hindi, Thai, Hebrew, Chinese
  Simplified/Traditional, Japanese, Korean — including **mixed** documents).
* **Scanned pages** are identified via Tesseract OSD script detection.
* Detected codes are filtered to what the selected engine actually has
  installed, with sensible fallbacks.
* **Manual override** stays available: uncheck the box and pick languages.

---

## Keyboard shortcuts

Every tool and action has a dedicated shortcut; tooltips show the key next
to each control and each panel's header shows its jump key in a badge.

| Key | Action |
|---|---|
| `Ctrl+Enter` | Process (run the current tool) |
| `Alt+1…9`, `Ctrl+Alt+1…9` | Jump to any of the 18 tools |
| `Ctrl+O` | Open input PDF |
| `Ctrl+B` | Browse for input file |
| `Ctrl+Shift+S` | Choose output location |
| `Ctrl+Shift+D` | Choose folder (report / image output) |
| `Ctrl+Shift+O` | Choose source PDF (Insert) |
| `Ctrl+Shift+F` | Add files (Merge / Extract Batch) |
| `Delete` | Remove selected list entries |
| `Alt+Up/Down` | Move list entry (Merge) |
| `Ctrl+Shift+N / R / V` | Add / Remove rule, Preview labels |
| `F5` | Refresh installed OCR languages |
| `Ctrl+Shift+T` | Browse for Tesseract executable |
| `F1` / `Alt+F4` | Help / Exit |

---

## Installation

```bash
git clone https://github.com/samirahmed007/PDF-Utility-Tool.git
cd PDF-Utility-Tool
pip install -r requirements.txt
```

Run it:

```bash
python pdf_utility_tool_v4.2.0.py
```

### Optional OCR engines

```bash
pip install paddleocr paddlepaddle   # PaddleOCR deep-learning engine
pip install pix2text                 # Pix2Text layout-aware engine
# Tesseract additionally needs the Tesseract-OCR binary
```

---

## Testing

The full automated suite (**173 tests**) runs headless:

```bash
QT_QPA_PLATFORM=offscreen python -m pytest tests/ -q
```

Coverage: page-label logic (verified against a reference renumbering
oracle), the trim engine (165 × 235 mm reference), split/merge/extract/
rotate/delete/reorder/insert/watermark/metadata/security/compress
operations, image export, OCR engine plumbing, **language auto-detection**,
**flow/fidelity helpers (hyphen healing, super/subscripts, small-caps,
justification, list nesting, OCR reading order)**, DOCX/HTML5 structure
(including page geometry) and UI navigation/job/shortcut smoke tests.

---

## Project structure

```
PDF-Utility-Tool/
├── pdf_utility_tool_v4.2.0.py    # entry point
├── pdf_tool/                     # application package
│   ├── app.py                    # QApplication bootstrap
│   ├── labels.py                 # page-label engine (renumber)
│   ├── trim.py                   # Acrobat-grade trim/crop engine
│   ├── operations.py             # split/merge/rotate/delete/...
│   ├── imaging.py                # image export engine
│   ├── ocr.py                    # Tesseract/PaddleOCR/Pix2Text engines
│   ├── langdetect.py             # automatic language detection
│   ├── converters/               # DOCX + HTML5 + structure analysis
│   ├── themes.py                 # Default/Dark/Light stylesheets
│   ├── widgets.py                # reusable input widgets
│   └── ui/                       # sidebar shell + feature panels
├── tests/                        # pytest suite (173 tests)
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
ISCC pdf_utility_tool_v4.iss           # → install_setup/PDF_Utility_Tool_v4.2.0_Setup.exe
```

---

## Changelog

### 4.2.0 (2026-12-15)
- **Set Page Boxes** (new tool, Ctrl+Alt+2): Acrobat-style margin controls with
  unit conversion, constrain proportions, remove-white-margins, change page
  size (fixed presets / custom with centre and offsets), page range and
  even/odd filtering.
- **Live PDF preview pane**: right-hand document viewer with thumbnails,
  page navigation, zoom / fit modes, in-document search with hit highlighting
  and keyboard shortcuts (PageUp/PageDown, F3, Ctrl+0, Ctrl+/, Ctrl+F).
- **Collapsible panels**: tools sidebar (F9) and preview pane (F10) collapse
  and expand; jump shortcuts reveal a hidden sidebar automatically.
- **Page Labels rebuilt**: Acrobat-style big Numbering editor (label style,
  prefix, starting number, extend from preceding section, only-change-listed
  ranges, Label After # + after style) with a live sample line, driving the
  selected range of the rules table.
- Preview follows the active tool's input file automatically.

### 4.1.0 (2026-12-16)
* **Dedicated shortcut for every UI function** — panel jump keys (Alt/Ctrl+Alt),
  per-action keys with tooltips that display the key, shortcut badges in panel
  headers, sidebar tooltips, updated Help
* **Automatic OCR language detection** for all three engines — native-text
  script/stop-word analysis + scanned-page OSD; handles mixed languages;
  manual selection remains as an option
* **DOCX/HTML5 fidelity** — superscript/subscript/small-caps, hyphenated
  line-break healing, justified alignment, indents, line-height & vertical
  spacing, nested list levels, table column widths, source page geometry
  (DOCX sections + HTML `@page`), OCR reading order restored for
  two-column pages with scaled font sizes

### 4.0.0 (2026-12-15)
* Complete UI overhaul — sidebar navigation, 18 tools, three themes, drag & drop
* **New:** Trim / Crop Pages (fixed size, margins, auto-content, anchors, live preview)
* **New:** PDF → DOCX and PDF → HTML5 structured converters
* **New:** Searchable-PDF OCR with pluggable engines (Tesseract / PaddleOCR / Pix2Text)
* **New:** Watermark, Security (AES-256), Compress/Optimize, Document Metadata
* **Enhanced:** Renumber Page Labels — "Start number Label after Labelling" continuation field
* Project restructured into the `pdf_tool` package with a 126-test suite

### 3.2.1
* Original single-file release: split, renumber, extract, report, OCR, merge

---

## Author

**Samir Uddin Ahmed** — support & feedback:
[samirahmed007@gmail.com](mailto:samirahmed007@gmail.com)
