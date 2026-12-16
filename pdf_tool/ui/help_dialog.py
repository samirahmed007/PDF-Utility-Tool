"""Help and About dialogs (v4 content)."""

from __future__ import annotations

from PyQt5.QtWidgets import QDialog, QDialogButtonBox, QTextEdit, QVBoxLayout

from .. import APP_NAME, CONTACT_EMAIL, DEVELOPER, RELEASE_DATE, __version__


def _html_dialog(parent, title: str, html: str, min_size=(720, 520)):
    dialog = QDialog(parent)
    dialog.setWindowTitle(title)
    dialog.setMinimumSize(*min_size)
    dialog.setStyleSheet(parent.styleSheet())
    layout = QVBoxLayout(dialog)
    text = QTextEdit()
    text.setReadOnly(True)
    text.setHtml(html)
    layout.addWidget(text)
    buttons = QDialogButtonBox(QDialogButtonBox.Ok)
    buttons.accepted.connect(dialog.accept)
    layout.addWidget(buttons)
    dialog.exec_()


def show_help_dialog(parent):
    _html_dialog(parent, f"Help - {APP_NAME} v{__version__}", HELP_HTML)


def show_about_dialog(parent):
    _html_dialog(parent, f"About - {APP_NAME} v{__version__}", ABOUT_HTML, (560, 480))


HELP_HTML = f"""
<h2>{APP_NAME} v{__version__} - Help</h2>

<h3>1. Overview</h3>
<p>A professional-grade suite for organising, editing, converting and
recognising PDF documents. Every operation works on a copy - your original
file is never modified.</p>
<p><strong>Global shortcuts:</strong>
<strong>Ctrl+Enter</strong> runs Process &middot;
<strong>Ctrl+O</strong> opens an input PDF &middot;
<strong>Alt+1..9</strong> jump to the first nine tools &middot;
<strong>F9</strong> collapses the tools sidebar &middot;
<strong>F10</strong> collapses the PDF preview &middot;
<strong>F1</strong> opens this help.
You can also drag &amp; drop files onto the window.</p>

<h3>2. Keyboard shortcuts</h3>
<p>Every tool and action has a dedicated shortcut. Tooltips show the key
next to each control, and each panel's header shows its jump key in a
blue badge.</p>
<table border="1" cellpadding="6" cellspacing="0" style="border-collapse:collapse">
<tr><th align="left">Key</th><th align="left">Action</th></tr>
<tr><td><b>Ctrl+Enter</b></td><td>Process (run the current tool)</td></tr>
<tr><td><b>Alt+1 ... Alt+9</b><br><b>Ctrl+Alt+1 ... Ctrl+Alt+9</b></td>
    <td>Jump to a tool (19 tools; also listed in the sidebar tooltips)</td></tr>
<tr><td><b>F9</b> / <b>F10</b></td>
    <td>Collapse or expand the tools sidebar / the PDF preview</td></tr>
<tr><td><b>PageUp / PageDown</b></td>
    <td>Preview: previous / next page</td></tr>
<tr><td><b>F3 / Shift+F3</b></td>
    <td>Preview: next / previous search match</td></tr>
<tr><td><b>Ctrl+0</b> / <b>Ctrl+/</b></td>
    <td>Preview: fit page / fit width</td></tr>
<tr><td><b>Ctrl+= / Ctrl+-</b></td>
    <td>Preview: zoom in / out</td></tr>
<tr><td><b>Ctrl+F</b></td>
    <td>Preview: find in document</td></tr>
<tr><td><b>Ctrl+O</b></td><td>Open an input PDF</td></tr>
<tr><td><b>Ctrl+B</b></td><td>Browse for the input file</td></tr>
<tr><td><b>Ctrl+Shift+S</b></td><td>Choose the output location</td></tr>
<tr><td><b>Ctrl+Shift+D</b></td><td>Choose a folder (report scan / image output)</td></tr>
<tr><td><b>Ctrl+Shift+O</b></td><td>Choose the source PDF (Insert tool)</td></tr>
<tr><td><b>Ctrl+Shift+F</b></td><td>Add files (Merge / Extract Batch)</td></tr>
<tr><td><b>Delete</b></td><td>Remove selected list entries</td></tr>
<tr><td><b>Alt+Up / Alt+Down</b></td><td>Move the selected entry (Merge)</td></tr>
<tr><td><b>Ctrl+Shift+N / R / V</b></td>
    <td>Add rule / Remove rule / Preview labels (Page Labels)</td></tr>
<tr><td><b>F5</b></td><td>Refresh installed OCR languages</td></tr>
<tr><td><b>Ctrl+Shift+T</b></td><td>Browse for the Tesseract executable</td></tr>
<tr><td><b>F1</b></td><td>This help &nbsp;&middot;&nbsp; <b>Alt+F4</b> Exit</td></tr>
</table>

<h3>3. Tools</h3>
<ul>
<li><strong>Split PDF</strong> - extract a page range into a new file, keeping its page labels.</li>
<li><strong>Merge Files</strong> - combine PDFs, images and whole folders in list order.</li>
<li><strong>Extract as Image (Single/Batch)</strong> - Acrobat-style raster export:
JPEG, PNG, TIFF, BMP, GIF, WEBP, PPM, JPEG 2000 with DPI, colour mode, quality,
TIFF compression, resolution unit and multi-page TIFF options.</li>
<li><strong>Trim / Crop Pages</strong> - crop like Acrobat: exact trim size
(165 &times; 235 mm example), fixed margins per edge, automatic content
detection, 9 anchor positions, CropBox / Trim+Bleed+Art / MediaBox targets
and a live size preview.</li>
<li><strong>Rotate / Delete / Reorder / Insert</strong> - page organisation
with specs like <code>1,3,5-7</code>.</li>
<li><strong>Page Labels (Renumber)</strong> - Acrobat-style: a big
<em>Numbering</em> editor (label style, prefix, starting number, extend from
preceding section, only-change-listed-ranges, <em>Label After #</em> and after
style) drives the selected range in the table. Number the pages <em>after</em>
a range continuing from any value (e.g. pages 1-10 as <code>i..x</code>,
pages 11-100 as <code>560..649</code>). Live sample line and preview.</li>
<li><strong>Set Page Boxes</strong> - Acrobat's Set Page Boxes: unit-aware
margin controls with constrain proportions and remove-white-margins, change
page size (fixed presets / custom with centre and offsets), page range and
even/odd filtering.</li>
<li><strong>Watermark</strong> - text watermarks with size, colour, opacity,
rotation and position.</li>
<li><strong>PDF to DOCX</strong> - structured Word output: headings, paragraphs,
bold/italic, lists, tables, quotes, preformatted text, fonts and colours;
page breaks between pages.</li>
<li><strong>PDF to HTML5</strong> - semantic, self-contained HTML5 with the
same structure and typography plus embedded images, print CSS and per-page
sections.</li>
<li><strong>Searchable PDF (OCR)</strong> - invisible text layer over the
original content using Tesseract, PaddleOCR or Pix2Text with multi-language
support.</li>
<li><strong>Page Count Report</strong> - recursive folder scan to TXT/CSV.</li>
<li><strong>Document Metadata</strong> - edit title/author/subject/keywords/creator.</li>
<li><strong>Security</strong> - AES-256 / RC4-128 encryption with permissions,
or password removal.</li>
<li><strong>Compress / Optimize</strong> - object-stream compression plus image
downsampling with quality control.</li>
</ul>

<h3>4. OCR engines</h3>
<ul>
<li><strong>Tesseract</strong> - classic, fast; needs the Tesseract-OCR binary.</li>
<li><strong>PaddleOCR</strong> - deep-learning engine (optional):
<code>pip install paddleocr paddlepaddle</code></li>
<li><strong>Pix2Text</strong> - layout-aware engine that also detects titles,
tables and lists (optional): <code>pip install pix2text</code></li>
</ul>
<p>The <em>auto</em> selection prefers PaddleOCR, then Pix2Text, then
Tesseract - whichever is installed.</p>

<h3>5. Example: renumber with continuation</h3>
<p>100-page PDF &rarr; add rule: Start <strong>1</strong>, End <strong>10</strong>,
Starting number <strong>1</strong>, Style <strong>Lowercase Roman</strong>,
Label After # <strong>560</strong>, After Style <strong>Decimal</strong> &rarr;
pages 1-10 become <code>i..x</code> and pages 11-100 become
<code>560..649</code>. Click <em>Preview Labels</em> to verify before running.</p>

<h3>6. Tips</h3>
<ul>
<li>Every operation writes a new file; choose <em>Save As</em> to control the destination.</li>
<li>Page specs accept <code>all</code> or comma lists like <code>1,3,5-7</code>.</li>
<li>Use <em>Preview Labels</em> in the renumber tool to sanity-check rules.</li>
<li>Themes: <em>View &rarr; Theme</em> (Default / Dark / Light).</li>
<li>The right-hand <em>PDF preview</em> follows the selected tool's input
file - search, zoom and page navigation are all keyboard-driven.</li>
<li>Press <b>F9</b> / <b>F10</b> to hide the sidebar or the preview for a
full-width workspace.</li>
<li>OCR language selection defaults to <em>auto-detect</em> - it reads the
document's text (and scanned-page scripts) and handles any mix of
languages; uncheck it in the OCR settings to pick languages manually.</li>
</ul>
"""


ABOUT_HTML = f"""
<h2>About {APP_NAME}</h2>
<h3>Overview</h3>
<p><strong>Version:</strong> {__version__}<br>
<strong>Developer:</strong> {DEVELOPER}<br>
<strong>Release date:</strong> {RELEASE_DATE}</p>
<p>Version 4.2.0 adds the Acrobat-style Set Page Boxes tool, a live
document preview pane with search, collapsible panels and the rebuilt
page-labels Numbering editor on top of the 4.1 keyboard-shortcut redesign.
It builds on the 4.0 redesign with dedicated keyboard
shortcuts for every tool and action (shown in tooltips), automatic OCR
language detection for any mix of languages, and fidelity upgrades to the
DOCX/HTML5 converters: original fonts, small-caps, super/subscripts,
justification, indents, spacing, nested lists, table column widths and
source-matched page geometry.</p>

<h3>Built with</h3>
<ul>
<li><strong>PyQt5</strong> - user interface</li>
<li><strong>PyMuPDF</strong> - rendering, cropping, structure extraction</li>
<li><strong>pypdf</strong> - page operations, labels, encryption</li>
<li><strong>python-docx</strong> - Word output</li>
<li><strong>Pillow</strong> - image export</li>
<li><strong>Tesseract / PaddleOCR / Pix2Text</strong> - OCR engines</li>
</ul>

<h3>Contact</h3>
<p>Support &amp; feedback:
<a href="mailto:{CONTACT_EMAIL}">{CONTACT_EMAIL}</a></p>
"""
