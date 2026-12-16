"""ORGANIZE category panels: Split, Merge, Extract as Image (single/batch)."""

from __future__ import annotations

import os

from PyQt5.QtWidgets import (
    QCheckBox,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ..imaging import extract_pages_as_images
from ..operations import merge_files, split_pdf
from ..widgets import (
    DropListWidget,
    FileInputRow,
    ImageExportOptionsWidget,
    OutputRow,
    PageRangeRow,
)
from .base import BasePanel, Job, bind_shortcut


class SplitPanel(BasePanel):
    name = "Split PDF"

    def _build(self):
        hint = QLabel(
            "Extract a page range into a brand-new PDF, keeping the original "
            "page labels of the selected range."
        )
        hint.setObjectName("hintLabel")
        hint.setWordWrap(True)
        self._layout.addWidget(hint)

        self.input_row = FileInputRow()
        self._layout.addWidget(self.input_row)

        self.range_row = PageRangeRow("Split from:", "Split to:")
        self._layout.addWidget(self.range_row)
        self.input_row.fileChanged.connect(self._sync_total)

        self.keep_labels = QCheckBox("Preserve page labels of the extracted range")
        self.keep_labels.setChecked(True)
        self._layout.addWidget(self.keep_labels)

        self.output_row = OutputRow(default_suffix="_split.pdf")
        self._layout.addWidget(self.output_row)
        self.add_stretch()

    def _sync_total(self, path: str):
        if not path or not os.path.isfile(path):
            return
        try:
            from pypdf import PdfReader

            total = len(PdfReader(path).pages)
            self.range_row.set_total(total)
        except Exception:
            pass

    def set_input_path(self, path: str):
        self.input_row.set_path(path)

    def input_path(self) -> str:
        return self.input_row.path

    def collect_job(self) -> Job:
        src = self.input_row.path
        self.require(src and os.path.isfile(src), "Please choose a valid input PDF.")
        start, end = self.range_row.get_range(1)
        try:
            from pypdf import PdfReader

            total = len(PdfReader(src).pages)
        except Exception as exc:
            raise ValueError(f"Could not read the PDF: {exc}") from exc
        self.require(1 <= start <= total, f"Start must be between 1 and {total}.")
        self.require(start <= end, f"End ({end}) must be >= start ({start}).")
        self.require(end <= total, f"End exceeds the document ({total} pages).")
        out = self.output_row.resolve(
            src, f"{os.path.splitext(os.path.basename(src))[0]}_split_{start}-{end}.pdf"
        )
        return Job(
            fn=split_pdf,
            kwargs=dict(input_path=src, output_path=out, start=start, end=end,
                        keep_labels=self.keep_labels.isChecked()),
            title="Split PDF",
            success_title="Split complete",
        )


def _batch_extract(files, opts, progress=None, status=None):
    """Extract every page of every PDF in the list (aggregated progress)."""
    from pypdf import PdfReader

    total_pages = 0
    per_file = []
    for f in files:
        n = len(PdfReader(f).pages)
        per_file.append((f, n))
        total_pages += n

    done = 0
    extracted = 0
    outputs = []
    for f, n in per_file:
        count, out_path = extract_pages_as_images(
            f, 1, n, int(opts["dpi_text"]),
            image_format=opts["image_format"],
            color_mode=opts["color_mode"],
            jpeg_quality=opts["jpeg_quality"],
            png_compress_level=opts["png_compress_level"],
            webp_quality=opts["webp_quality"],
            tiff_compression=opts["tiff_compression"],
            resolution_unit=opts["resolution_unit"],
            multi_page_tiff=opts["multi_page_tiff"],
            output_folder=opts["output_folder"],
            progress=lambda d, t, _base=done: progress and progress(_base + d, total_pages),
            status=status,
        )
        extracted += count
        done += n
        outputs.append(out_path)
        if progress:
            progress(done, total_pages)
    return {
        "files": len(files),
        "pages": extracted,
        "output": outputs[-1] if outputs else "",
        "outputs": outputs,
    }


class ExtractBatchPanel(BasePanel):
    name = "Extract as Image (Batch)"

    def _build(self):
        hint = QLabel("Convert every page of multiple PDFs into image files.")
        hint.setObjectName("hintLabel")
        hint.setWordWrap(True)
        self._layout.addWidget(hint)

        self.file_list = DropListWidget()
        self.file_list.setMinimumHeight(140)
        self.file_list.setToolTip("Drag & drop PDF files here, or use Add Files.")
        self._layout.addWidget(self.file_list)

        btns = QHBoxLayout()
        for text, slot, seq in (
            ("Add Files...", self._add_files, "Ctrl+Shift+F"),
            ("Remove Selected", self._remove, "Delete"),
        ):
            b = QPushButton(text)
            if text.startswith("Remove"):
                b.setProperty("secondary", True)
            b.setToolTip(text)
            b.clicked.connect(slot)
            btns.addWidget(b)
            bind_shortcut(self, seq, slot, target=b)
        btns.addStretch()
        self._layout.addLayout(btns)

        self.opts = ImageExportOptionsWidget()
        self._layout.addWidget(self.opts)
        self.add_stretch()

    def _add_files(self):
        from PyQt5.QtWidgets import QFileDialog

        files, _ = QFileDialog.getOpenFileNames(
            self, "Select PDF Files", "", "PDF Files (*.pdf)"
        )
        existing = {self.file_list.item(i).text() for i in range(self.file_list.count())}
        self.file_list.addItems([f for f in files if f not in existing])

    def _remove(self):
        for item in self.file_list.selectedItems():
            self.file_list.takeItem(self.file_list.row(item))

    def set_input_path(self, path: str):
        if path.lower().endswith(".pdf"):
            existing = {self.file_list.item(i).text()
                        for i in range(self.file_list.count())}
            if path not in existing:
                self.file_list.addItem(path)

    def collect_job(self) -> Job:
        files = [self.file_list.item(i).text()
                 for i in range(self.file_list.count())]
        self.require(files, "Add at least one PDF file.")
        bad = [f for f in files if not os.path.isfile(f)]
        self.require(not bad, f"File not found: {bad[0]}")
        opts = self.opts.get_settings()
        try:
            dpi = int(opts["dpi_text"])
            self.require(dpi > 0, "DPI must be a positive integer.")
        except ValueError as exc:
            raise ValueError(f"Invalid DPI value: {opts['dpi_text']!r}") from exc
        return Job(
            fn=_batch_extract,
            kwargs=dict(files=files, opts=opts),
            title="Extract as Image (Batch)",
            success_title="Extraction complete",
        )


class ExtractSinglePanel(BasePanel):
    name = "Extract as Image (Single)"

    def _build(self):
        hint = QLabel(
            "Convert a page range from one PDF into images - JPEG, PNG, TIFF, "
            "BMP, GIF, WEBP, PPM or JPEG 2000 with full Acrobat-style control."
        )
        hint.setObjectName("hintLabel")
        hint.setWordWrap(True)
        self._layout.addWidget(hint)

        self.input_row = FileInputRow()
        self._layout.addWidget(self.input_row)
        self.input_row.fileChanged.connect(self._sync_total)

        self.range_row = PageRangeRow("From:", "To:")
        self._layout.addWidget(self.range_row)

        self.opts = ImageExportOptionsWidget()
        self._layout.addWidget(self.opts)
        self.add_stretch()

    def _sync_total(self, path: str):
        if not path or not os.path.isfile(path):
            return
        try:
            from pypdf import PdfReader

            self.range_row.set_total(len(PdfReader(path).pages))
        except Exception:
            pass

    def set_input_path(self, path: str):
        self.input_row.set_path(path)

    def input_path(self) -> str:
        return self.input_row.path

    def collect_job(self) -> Job:
        src = self.input_row.path
        self.require(src and os.path.isfile(src), "Please choose a valid input PDF.")
        try:
            from pypdf import PdfReader

            total = len(PdfReader(src).pages)
        except Exception as exc:
            raise ValueError(f"Could not read the PDF: {exc}") from exc
        start, end = self.range_row.get_range(total)
        self.require(end <= total, f"Range exceeds the document ({total} pages).")
        opts = self.opts.get_settings()
        try:
            dpi = int(opts["dpi_text"])
            self.require(dpi > 0, "DPI must be a positive integer.")
        except ValueError as exc:
            raise ValueError(f"Invalid DPI value: {opts['dpi_text']!r}") from exc
        kwargs = dict(
            input_file=src,
            extract_start=start,
            extract_end=end,
            dpi=dpi,
            image_format=opts["image_format"],
            color_mode=opts["color_mode"],
            jpeg_quality=opts["jpeg_quality"],
            png_compress_level=opts["png_compress_level"],
            webp_quality=opts["webp_quality"],
            tiff_compression=opts["tiff_compression"],
            resolution_unit=opts["resolution_unit"],
            multi_page_tiff=opts["multi_page_tiff"],
            output_folder=opts["output_folder"],
        )
        return Job(
            fn=extract_pages_as_images,
            kwargs=kwargs,
            title="Extract Pages as Image",
            success_title="Extraction complete",
        )


class MergePanel(BasePanel):
    name = "Merge Files"
    uses_input = False

    def _build(self):
        hint = QLabel(
            "Combine PDFs, images (.jpg .png .tif .bmp .gif .webp) and whole "
            "folders into one PDF - order in the list is the output order."
        )
        hint.setObjectName("hintLabel")
        hint.setWordWrap(True)
        self._layout.addWidget(hint)

        self.file_list = DropListWidget()
        self.file_list.setMinimumHeight(180)
        self.file_list.setToolTip("Drag & drop files or folders here.")
        self._layout.addWidget(self.file_list)

        btns = QHBoxLayout()
        buttons = [
            ("Add Files...", self._add_files, False, "Ctrl+Shift+F"),
            ("Add Folder...", self._add_folder, False, "Ctrl+Shift+D"),
            ("Remove", self._remove, True, "Delete"),
            ("Move Up", self._up, True, "Alt+Up"),
            ("Move Down", self._down, True, "Alt+Down"),
        ]
        for text, slot, secondary, seq in buttons:
            b = QPushButton(text)
            if secondary:
                b.setProperty("secondary", True)
            b.setToolTip(text.rstrip("."))
            b.clicked.connect(slot)
            btns.addWidget(b)
            bind_shortcut(self, seq, slot, target=b)
        btns.addStretch()
        self._layout.addLayout(btns)

        self.output_row = OutputRow(default_suffix="_merged.pdf")
        self._layout.addWidget(self.output_row)
        self.add_stretch()

    def _add_files(self):
        from PyQt5.QtWidgets import QFileDialog

        files, _ = QFileDialog.getOpenFileNames(
            self, "Select Files to Merge", "",
            "Supported Files (*.pdf *.jpg *.jpeg *.png *.tif *.tiff *.bmp *.gif *.webp)",
        )
        existing = {self.file_list.item(i).text()
                    for i in range(self.file_list.count())}
        self.file_list.addItems([f for f in files if f not in existing])

    def _add_folder(self):
        from PyQt5.QtWidgets import QFileDialog

        folder = QFileDialog.getExistingDirectory(self, "Select Folder to Add")
        if folder and folder not in {
            self.file_list.item(i).text() for i in range(self.file_list.count())
        }:
            self.file_list.addItem(folder)

    def _remove(self):
        for item in self.file_list.selectedItems():
            self.file_list.takeItem(self.file_list.row(item))

    def _up(self):
        row = self.file_list.currentRow()
        if row > 0:
            item = self.file_list.takeItem(row)
            self.file_list.insertItem(row - 1, item)
            self.file_list.setCurrentRow(row - 1)

    def _down(self):
        row = self.file_list.currentRow()
        if 0 <= row < self.file_list.count() - 1:
            item = self.file_list.takeItem(row)
            self.file_list.insertItem(row + 1, item)
            self.file_list.setCurrentRow(row + 1)

    def set_input_path(self, path: str):
        existing = {self.file_list.item(i).text()
                    for i in range(self.file_list.count())}
        if path not in existing:
            self.file_list.addItem(path)

    def collect_job(self) -> Job:
        items = [self.file_list.item(i).text()
                 for i in range(self.file_list.count())]
        self.require(items, "Add files or folders to merge.")
        first = next((i for i in items if os.path.isfile(i)), None)
        if self.output_row.edit.text().strip():
            out = self.output_row.edit.text().strip()
        else:
            base = os.path.dirname(os.path.abspath(first)) if first else os.getcwd()
            out = os.path.join(base, "merged.pdf")
            self.output_row.edit.setText(out)
        return Job(
            fn=merge_files,
            kwargs=dict(input_items=items, output_path=out),
            title="Merge PDFs",
            success_title="Merge complete",
        )
