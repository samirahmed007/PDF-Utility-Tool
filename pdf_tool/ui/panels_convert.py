"""CONVERT + TOOLS category panels."""

from __future__ import annotations

import os

from PyQt5.QtWidgets import (
    QCheckBox,
    QComboBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from ..converters import pdf_to_docx, pdf_to_html
from ..ocr import searchable_pdf
from ..operations import compress_pdf, decrypt_pdf, encrypt_pdf, page_count_report, set_metadata
from ..widgets import FileInputRow, FolderRow, OcrOptionsWidget, OutputRow, PageRangeRow
from .base import BasePanel, Job


def _read_total(path: str) -> int:
    from pypdf import PdfReader

    return len(PdfReader(path).pages)


# ---------------------------------------------------------------------------
# PDF -> DOCX / HTML
# ---------------------------------------------------------------------------

class DocxPanel(BasePanel):
    name = "PDF to DOCX"

    def _build(self):
        hint = QLabel(
            "Convert to a structured Word document: headings, paragraphs, bold/"
            "italic, lists, tables, quotes and fonts preserved. Scanned pages "
            "are recognised with the selected OCR engine."
        )
        hint.setObjectName("hintLabel")
        hint.setWordWrap(True)
        self._layout.addWidget(hint)

        self.input_row = FileInputRow()
        self._layout.addWidget(self.input_row)

        self.ocr_opts = OcrOptionsWidget("Recognition (used for scanned pages)")
        self._layout.addWidget(self.ocr_opts)

        checks = QVBoxLayout()
        checks.setSpacing(4)
        self.force_ocr = QCheckBox("Force OCR on every page (even ones with text)")
        self.page_breaks = QCheckBox("Insert page breaks between PDF pages")
        self.page_breaks.setChecked(True)
        checks.addWidget(self.force_ocr)
        checks.addWidget(self.page_breaks)
        self._layout.addLayout(checks)

        title_row = QHBoxLayout()
        title_row.setSpacing(6)
        title_row.addWidget(QLabel("Document title:"))
        self.title_edit = QLineEdit()
        self.title_edit.setPlaceholderText("(optional - defaults to file name / PDF title)")
        title_row.addWidget(self.title_edit, 1)
        self._layout.addLayout(title_row)

        self.output_row = OutputRow(label="Save As:", default_suffix=".docx",
                                    filt="Word Documents (*.docx)")
        self._layout.addWidget(self.output_row)
        self.add_stretch()

    def set_input_path(self, path: str):
        self.input_row.set_path(path)

    def input_path(self) -> str:
        return self.input_row.path

    def _common_kwargs(self, src: str, out: str) -> dict:
        return dict(
            input_path=src,
            output_path=out,
            ocr_engine=self.ocr_opts.engine(),
            languages=self.ocr_opts.languages(),
            tesseract_cmd=self.ocr_opts.tesseract_path(),
            force_ocr=self.force_ocr.isChecked(),
            title=self.title_edit.text().strip() or None,
        )

    def collect_job(self) -> Job:
        src = self.input_row.path
        self.require(src and os.path.isfile(src), "Please choose a valid input PDF.")
        base = os.path.splitext(os.path.basename(src))[0]
        out = self.output_row.resolve(src, base + ".docx")
        return Job(
            fn=pdf_to_docx,
            kwargs=dict(self._common_kwargs(src, out),
                        page_breaks=self.page_breaks.isChecked()),
            title="PDF to DOCX",
            success_title="DOCX conversion complete",
        )


class HtmlPanel(BasePanel):
    name = "PDF to HTML5"

    def _build(self):
        hint = QLabel(
            "Convert to clean, semantic HTML5 with the PDF's structure and "
            "typography preserved: headings, paragraphs, lists, tables, "
            "blockquotes, preformatted blocks, fonts and emphasis. "
            "Fully self-contained (embedded CSS + images)."
        )
        hint.setObjectName("hintLabel")
        hint.setWordWrap(True)
        self._layout.addWidget(hint)

        self.input_row = FileInputRow()
        self._layout.addWidget(self.input_row)

        self.ocr_opts = OcrOptionsWidget("Recognition (used for scanned pages)")
        self._layout.addWidget(self.ocr_opts)

        checks = QVBoxLayout()
        checks.setSpacing(4)
        self.force_ocr = QCheckBox("Force OCR on every page (even ones with text)")
        self.include_images = QCheckBox("Embed images (base64 data URIs)")
        self.include_images.setChecked(True)
        self.include_tables = QCheckBox("Detect tables")
        self.include_tables.setChecked(True)
        self.page_divs = QCheckBox("Wrap pages in <section class=\"page\">")
        self.page_divs.setChecked(True)
        for w in (self.force_ocr, self.include_images, self.include_tables, self.page_divs):
            checks.addWidget(w)
        self._layout.addLayout(checks)

        meta_row = QHBoxLayout()
        meta_row.setSpacing(6)
        meta_row.addWidget(QLabel("HTML lang:"))
        self.lang_edit = QLineEdit("en")
        self.lang_edit.setMaximumWidth(90)
        self.lang_edit.setToolTip("Value of the <html lang=...> attribute.")
        meta_row.addWidget(self.lang_edit)
        meta_row.addWidget(QLabel("Title:"))
        self.title_edit = QLineEdit()
        self.title_edit.setPlaceholderText("(optional)")
        meta_row.addWidget(self.title_edit, 1)
        self._layout.addLayout(meta_row)

        self.output_row = OutputRow(label="Save As:", default_suffix=".html",
                                    filt="HTML Files (*.html *.htm)")
        self._layout.addWidget(self.output_row)
        self.add_stretch()

    def set_input_path(self, path: str):
        self.input_row.set_path(path)

    def input_path(self) -> str:
        return self.input_row.path

    def collect_job(self) -> Job:
        src = self.input_row.path
        self.require(src and os.path.isfile(src), "Please choose a valid input PDF.")
        base = os.path.splitext(os.path.basename(src))[0]
        out = self.output_row.resolve(src, base + ".html")
        return Job(
            fn=pdf_to_html,
            kwargs=dict(
                input_path=src,
                output_path=out,
                ocr_engine=self.ocr_opts.engine(),
                languages=self.ocr_opts.languages(),
                tesseract_cmd=self.ocr_opts.tesseract_path(),
                force_ocr=self.force_ocr.isChecked(),
                include_images=self.include_images.isChecked(),
                include_tables=self.include_tables.isChecked(),
                include_page_divs=self.page_divs.isChecked(),
                title=self.title_edit.text().strip() or None,
                lang=self.lang_edit.text().strip() or "en",
            ),
            title="PDF to HTML5",
            success_title="HTML conversion complete",
        )


# ---------------------------------------------------------------------------
# Searchable PDF (OCR)
# ---------------------------------------------------------------------------

class SearchableOcrPanel(BasePanel):
    name = "Searchable PDF (OCR)"

    def _build(self):
        hint = QLabel(
            "Add an invisible text layer so scanned PDFs become searchable and "
            "copyable, while keeping the original page content untouched. "
            "Engines: Tesseract, PaddleOCR, Pix2Text."
        )
        hint.setObjectName("hintLabel")
        hint.setWordWrap(True)
        self._layout.addWidget(hint)

        self.input_row = FileInputRow()
        self._layout.addWidget(self.input_row)

        self.ocr_opts = OcrOptionsWidget("OCR Engine")
        self._layout.addWidget(self.ocr_opts)

        row = QHBoxLayout()
        row.setSpacing(6)
        row.addWidget(QLabel("Render DPI:"))
        self.dpi_spin = QSpinBox()
        self.dpi_spin.setRange(72, 1200)
        self.dpi_spin.setValue(300)
        row.addWidget(self.dpi_spin)
        self.force_ocr = QCheckBox("Force OCR on pages that already have text")
        row.addWidget(self.force_ocr)
        row.addStretch()
        self._layout.addLayout(row)

        range_row = QHBoxLayout()
        range_row.setSpacing(6)
        range_row.addWidget(QLabel("Pages:"))
        self.spec_edit = QLineEdit("all")
        self.spec_edit.setPlaceholderText("all  or  e.g. 1-20,35")
        range_row.addWidget(self.spec_edit, 1)
        self._layout.addLayout(range_row)

        self.output_row = OutputRow(default_suffix="_searchable.pdf")
        self._layout.addWidget(self.output_row)
        self.add_stretch()

    def set_input_path(self, path: str):
        self.input_row.set_path(path)

    def input_path(self) -> str:
        return self.input_row.path

    def collect_job(self) -> Job:
        src = self.input_row.path
        self.require(src and os.path.isfile(src), "Please choose a valid input PDF.")
        spec = self.spec_edit.text().strip() or "all"
        if spec.lower() != "all":
            from ..operations import parse_page_spec

            page_range = parse_page_spec(spec, _read_total(src))
        else:
            page_range = None
        out = self.output_row.resolve(
            src, os.path.splitext(os.path.basename(src))[0] + "_searchable.pdf"
        )
        return Job(
            fn=searchable_pdf,
            kwargs=dict(
                input_path=src,
                output_path=out,
                engine=self.ocr_opts.engine(),
                languages=self.ocr_opts.languages(),
                tesseract_cmd=self.ocr_opts.tesseract_path(),
                dpi=self.dpi_spin.value(),
                force_ocr=self.force_ocr.isChecked(),
                page_range=page_range,
            ),
            title="Create Searchable PDF",
            success_title="OCR complete",
        )


# ---------------------------------------------------------------------------
# Page Count Report
# ---------------------------------------------------------------------------

class ReportPanel(BasePanel):
    name = "Page Count Report"
    uses_input = False

    def _build(self):
        hint = QLabel(
            "Scan a folder (recursively) and generate a page-count report for "
            "every PDF found - as text or CSV."
        )
        hint.setObjectName("hintLabel")
        hint.setWordWrap(True)
        self._layout.addWidget(hint)

        self.folder_row = FolderRow("Scan folder:")
        self._layout.addWidget(self.folder_row)

        self.output_row = OutputRow(label="Report file:", default_suffix="_report.txt",
                                    filt="Report (*.txt *.csv)")
        self._layout.addWidget(self.output_row)

        self.result_label = QLabel("")
        self.result_label.setObjectName("hintLabel")
        self._layout.addWidget(self.result_label)
        self.add_stretch()

    def collect_job(self) -> Job:
        folder = self.folder_row.path
        self.require(folder and os.path.isdir(folder), "Please choose a valid folder.")
        chosen = self.output_row.edit.text().strip()
        if not chosen:
            chosen = os.path.join(folder, "page_count_report.txt")
            self.output_row.edit.setText(chosen)
        return Job(
            fn=page_count_report,
            kwargs=dict(folder=folder, output_path=chosen),
            title="Page Count Report",
            success_title="Report complete",
        )

    def on_finished(self, result: dict):
        self.result_label.setText(
            f"Last report: {result.get('files', 0)} files, "
            f"{result.get('pages', 0)} pages -> {result.get('output', '')}"
        )


# ---------------------------------------------------------------------------
# Document Metadata
# ---------------------------------------------------------------------------

class MetadataPanel(BasePanel):
    name = "Document Metadata"

    def _build(self):
        hint = QLabel("Edit the document information fields (File > Properties).")
        hint.setObjectName("hintLabel")
        self._layout.addWidget(hint)
        self.input_row = FileInputRow()
        self._layout.addWidget(self.input_row)

        self.fields = {}
        for key, label, placeholder in (
            ("title", "Title:", ""),
            ("author", "Author:", ""),
            ("subject", "Subject:", ""),
            ("keywords", "Keywords:", "comma, separated, terms"),
            ("creator", "Creator:", ""),
        ):
            row = QHBoxLayout()
            row.setSpacing(6)
            row.addWidget(QLabel(label))
            edit = QLineEdit()
            edit.setPlaceholderText(placeholder)
            row.addWidget(edit, 1)
            self._layout.addLayout(row)
            self.fields[key] = edit

        self.output_row = OutputRow(default_suffix="_meta.pdf")
        self._layout.addWidget(self.output_row)
        self.add_stretch()

    def set_input_path(self, path: str):
        self.input_row.set_path(path)

    def input_path(self) -> str:
        return self.input_row.path

    def collect_job(self) -> Job:
        src = self.input_row.path
        self.require(src and os.path.isfile(src), "Please choose a valid input PDF.")
        meta = {k: e.text().strip() for k, e in self.fields.items() if e.text().strip()}
        self.require(meta, "Fill in at least one metadata field.")
        out = self.output_row.resolve(
            src, os.path.splitext(os.path.basename(src))[0] + "_meta.pdf"
        )
        return Job(
            fn=set_metadata,
            kwargs=dict(input_path=src, output_path=out, meta=meta),
            title="Update Metadata",
            success_title="Metadata updated",
        )


# ---------------------------------------------------------------------------
# Security (encrypt / decrypt)
# ---------------------------------------------------------------------------

class SecurityPanel(BasePanel):
    name = "Security (Passwords)"

    MODE_ENC = "Encrypt (set passwords)"
    MODE_DEC = "Decrypt (remove password)"

    def _build(self):
        hint = QLabel(
            "Protect a PDF with AES-256 encryption, or remove an existing "
            "password."
        )
        hint.setObjectName("hintLabel")
        hint.setWordWrap(True)
        self._layout.addWidget(hint)
        self.input_row = FileInputRow()
        self._layout.addWidget(self.input_row)

        mode_row = QHBoxLayout()
        mode_row.setSpacing(6)
        mode_row.addWidget(QLabel("Mode:"))
        self.mode_combo = QComboBox()
        self.mode_combo.addItems([self.MODE_ENC, self.MODE_DEC])
        self.mode_combo.currentTextChanged.connect(lambda _t: self._mode_changed())
        mode_row.addWidget(self.mode_combo, 1)
        self._layout.addLayout(mode_row)

        # Encrypt section
        self.enc_widget = QWidget()
        el = QVBoxLayout(self.enc_widget)
        el.setContentsMargins(0, 0, 0, 0)
        el.setSpacing(6)
        r1 = QHBoxLayout()
        r1.setSpacing(6)
        r1.addWidget(QLabel("Open password:"))
        self.user_pw = QLineEdit()
        self.user_pw.setEchoMode(QLineEdit.Password)
        self.user_pw.setPlaceholderText("required to open the document")
        r1.addWidget(self.user_pw, 1)
        el.addLayout(r1)
        r2 = QHBoxLayout()
        r2.setSpacing(6)
        r2.addWidget(QLabel("Permissions password:"))
        self.owner_pw = QLineEdit()
        self.owner_pw.setEchoMode(QLineEdit.Password)
        self.owner_pw.setPlaceholderText("(defaults to the open password)")
        r2.addWidget(self.owner_pw, 1)
        el.addLayout(r2)
        r3 = QHBoxLayout()
        r3.setSpacing(6)
        r3.addWidget(QLabel("Encryption:"))
        self.algo_combo = QComboBox()
        self.algo_combo.addItems(["AES-256", "RC4-128"])
        r3.addWidget(self.algo_combo)
        r3.addStretch()
        el.addLayout(r3)
        r4 = QHBoxLayout()
        self.perm_print = QCheckBox("Allow printing")
        self.perm_print.setChecked(True)
        self.perm_modify = QCheckBox("Allow modify")
        self.perm_modify.setChecked(True)
        self.perm_extract = QCheckBox("Allow copy/extract")
        self.perm_extract.setChecked(True)
        for w in (self.perm_print, self.perm_modify, self.perm_extract):
            r4.addWidget(w)
        r4.addStretch()
        el.addLayout(r4)
        self._layout.addWidget(self.enc_widget)

        # Decrypt section
        self.dec_widget = QWidget()
        dl = QHBoxLayout(self.dec_widget)
        dl.setContentsMargins(0, 0, 0, 0)
        dl.setSpacing(6)
        dl.addWidget(QLabel("Password:"))
        self.dec_pw = QLineEdit()
        self.dec_pw.setEchoMode(QLineEdit.Password)
        dl.addWidget(self.dec_pw, 1)
        self._layout.addWidget(self.dec_widget)

        self.output_row = OutputRow(default_suffix="_secured.pdf")
        self._layout.addWidget(self.output_row)
        self._mode_changed()
        self.add_stretch()

    def _mode_changed(self):
        enc = self.mode_combo.currentText() == self.MODE_ENC
        self.enc_widget.setVisible(enc)
        self.dec_widget.setVisible(not enc)

    def set_input_path(self, path: str):
        self.input_row.set_path(path)

    def input_path(self) -> str:
        return self.input_row.path

    def collect_job(self) -> Job:
        src = self.input_row.path
        self.require(src and os.path.isfile(src), "Please choose a valid input PDF.")
        out = self.output_row.resolve(
            src, os.path.splitext(os.path.basename(src))[0] + "_secured.pdf"
        )
        if self.mode_combo.currentText() == self.MODE_ENC:
            user = self.user_pw.text()
            self.require(user.strip(), "An open password is required.")
            algorithm = "AES-256" if self.algo_combo.currentText() == "AES-256" else "RC4-128"
            return Job(
                fn=encrypt_pdf,
                kwargs=dict(
                    input_path=src, output_path=out, user_password=user,
                    owner_password=self.owner_pw.text() or None,
                    algorithm=algorithm,
                    allow_print=self.perm_print.isChecked(),
                    allow_modify=self.perm_modify.isChecked(),
                    allow_extract=self.perm_extract.isChecked(),
                ),
                title="Encrypt PDF",
                success_title="Encryption complete",
            )
        pw = self.dec_pw.text()
        self.require(pw, "Enter the document password.")
        return Job(
            fn=decrypt_pdf,
            kwargs=dict(input_path=src, output_path=out, password=pw),
            title="Decrypt PDF",
            success_title="Decryption complete",
        )


# ---------------------------------------------------------------------------
# Compress / Optimize
# ---------------------------------------------------------------------------

class CompressPanel(BasePanel):
    name = "Compress / Optimize"

    def _build(self):
        hint = QLabel(
            "Reduce file size: object-stream compression plus optional image "
            "downsampling (Acrobat-style 'save smaller')."
        )
        hint.setObjectName("hintLabel")
        hint.setWordWrap(True)
        self._layout.addWidget(hint)
        self.input_row = FileInputRow()
        self._layout.addWidget(self.input_row)

        row = QHBoxLayout()
        row.setSpacing(6)
        row.addWidget(QLabel("Downsample images to:"))
        self.dpi_combo = QComboBox()
        self.dpi_combo.addItem("Off (recompress only)", None)
        for dpi in (72, 95, 150, 200, 300):
            self.dpi_combo.addItem(f"{dpi} dpi", dpi)
        row.addWidget(self.dpi_combo)
        row.addWidget(QLabel("JPEG quality:"))
        self.quality_spin = QSpinBox()
        self.quality_spin.setRange(1, 100)
        self.quality_spin.setValue(75)
        row.addWidget(self.quality_spin)
        row.addStretch()
        self._layout.addLayout(row)

        self.output_row = OutputRow(default_suffix="_compressed.pdf")
        self._layout.addWidget(self.output_row)

        self.result_label = QLabel("")
        self.result_label.setObjectName("hintLabel")
        self._layout.addWidget(self.result_label)
        self.add_stretch()

    def set_input_path(self, path: str):
        self.input_row.set_path(path)

    def input_path(self) -> str:
        return self.input_row.path

    def collect_job(self) -> Job:
        src = self.input_row.path
        self.require(src and os.path.isfile(src), "Please choose a valid input PDF.")
        out = self.output_row.resolve(
            src, os.path.splitext(os.path.basename(src))[0] + "_compressed.pdf"
        )
        return Job(
            fn=compress_pdf,
            kwargs=dict(
                input_path=src, output_path=out,
                target_dpi=self.dpi_combo.currentData(),
                jpeg_quality=self.quality_spin.value(),
            ),
            title="Compress PDF",
            success_title="Compression complete",
        )

    def on_finished(self, result: dict):
        before, after = result.get("before", 0), result.get("after", 0)
        self.result_label.setText(
            f"Last run: {before:,} -> {after:,} bytes "
            f"({result.get('saved_pct', 0)}% saved)"
        )
