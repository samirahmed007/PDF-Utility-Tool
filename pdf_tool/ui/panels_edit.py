"""EDIT PAGES category: Trim, Rotate, Delete, Reorder, Insert, Labels, Watermark."""

from __future__ import annotations

import os

from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFormLayout,
    QFrame,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QRadioButton,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ..labels import (
    STYLE_NAMES,
    LabelRule,
    apply_rules,
    compute_orig_labels,
    format_preview,
    read_orig_nums,
    renumber_pdf,
    validate_rules,
)
from ..operations import (
    BOX_NAMES,
    BOX_UNIT_PT,
    PAGE_SIZE_PRESETS,
    WATERMARK_POSITIONS,
    delete_pages,
    insert_blank_pages,
    insert_pdf_range,
    reorder_pages,
    rotate_pages,
    set_page_boxes,
    watermark_text,
)
from ..trim import ANCHORS, TARGETS, TrimSpec, describe_sizes, trim_document, UNITS
from ..widgets import FileInputRow, OutputRow, PageRangeRow
from .base import BasePanel, Job, bind_shortcut


def _read_total(path: str) -> int:
    from pypdf import PdfReader

    return len(PdfReader(path).pages)


# ---------------------------------------------------------------------------
# Trim / Crop Pages  (Acrobat-grade)
# ---------------------------------------------------------------------------

class TrimPanel(BasePanel):
    name = "Trim / Crop Pages"

    MODE_FIXED = "Fixed size (Width x Height)"
    MODE_MARGINS = "Trim margins (from each edge)"
    MODE_CONTENT = "Auto trim to content"

    def _build(self):
        hint = QLabel(
            "Crop pages like Adobe Acrobat: exact trim size (e.g. 165 x 235 mm), "
            "fixed margins, or automatic content detection."
        )
        hint.setObjectName("hintLabel")
        hint.setWordWrap(True)
        self._layout.addWidget(hint)

        self.input_row = FileInputRow()
        self._layout.addWidget(self.input_row)
        self.input_row.fileChanged.connect(lambda _p: self._update_preview())

        # Mode
        mode_row = QHBoxLayout()
        mode_row.setSpacing(6)
        mode_row.addWidget(QLabel("Mode:"))
        self.mode_combo = QComboBox()
        self.mode_combo.addItems([self.MODE_FIXED, self.MODE_MARGINS, self.MODE_CONTENT])
        self.mode_combo.currentTextChanged.connect(lambda _t: self._mode_changed())
        mode_row.addWidget(self.mode_combo, 1)
        self._layout.addLayout(mode_row)

        # --- fixed size row
        self.fixed_widget = QWidget()
        fl = QHBoxLayout(self.fixed_widget)
        fl.setContentsMargins(0, 0, 0, 0)
        fl.setSpacing(6)
        self.unit_combo = QComboBox()
        self.unit_combo.addItems(list(UNITS.keys()))
        self.unit_combo.setCurrentText("Millimeters (mm)")
        self.unit_combo.currentTextChanged.connect(lambda _t: self._update_preview())
        self.width_spin = QDoubleSpinBox()
        self.width_spin.setRange(0.1, 10000.0)
        self.width_spin.setDecimals(2)
        self.width_spin.setValue(165.0)
        self.width_spin.setSuffix(" W")
        self.height_spin = QDoubleSpinBox()
        self.height_spin.setRange(0.1, 10000.0)
        self.height_spin.setDecimals(2)
        self.height_spin.setValue(235.0)
        self.height_spin.setSuffix(" H")
        self.anchor_combo = QComboBox()
        self.anchor_combo.addItems(ANCHORS)
        self.anchor_combo.setCurrentText("Center")
        for w in (self.width_spin, self.height_spin):
            w.valueChanged.connect(lambda _v: self._update_preview())
        self.anchor_combo.currentTextChanged.connect(lambda _t: self._update_preview())
        fl.addWidget(QLabel("Size:"))
        fl.addWidget(self.unit_combo)
        fl.addWidget(self.width_spin)
        fl.addWidget(self.height_spin)
        fl.addWidget(QLabel("Anchor:"))
        fl.addWidget(self.anchor_combo)
        fl.addStretch()
        self._layout.addWidget(self.fixed_widget)

        # --- margins row
        self.margins_widget = QWidget()
        ml = QHBoxLayout(self.margins_widget)
        ml.setContentsMargins(0, 0, 0, 0)
        ml.setSpacing(6)
        self.margin_spins = {}
        for key, lab in (("margin_top", "Top"), ("margin_bottom", "Bottom"),
                         ("margin_left", "Left"), ("margin_right", "Right")):
            spin = QDoubleSpinBox()
            spin.setRange(0.0, 10000.0)
            spin.setDecimals(2)
            spin.setValue(0.0)
            spin.valueChanged.connect(lambda _v: self._update_preview())
            self.margin_spins[key] = spin
            ml.addWidget(QLabel(f"{lab}:"))
            ml.addWidget(spin)
        ml.addStretch()
        self._layout.addWidget(self.margins_widget)

        # --- content row
        self.content_widget = QWidget()
        cl = QHBoxLayout(self.content_widget)
        cl.setContentsMargins(0, 0, 0, 0)
        cl.setSpacing(6)
        self.threshold_spin = QSpinBox()
        self.threshold_spin.setRange(0, 255)
        self.threshold_spin.setValue(245)
        self.threshold_spin.setToolTip("Pixels lighter than this are treated as paper.")
        self.padding_spin = QDoubleSpinBox()
        self.padding_spin.setRange(0.0, 500.0)
        self.padding_spin.setDecimals(1)
        self.padding_spin.setValue(0.0)
        self.padding_spin.setSuffix(" pt")
        self.padding_spin.setToolTip("Extra space kept around the detected content.")
        cl.addWidget(QLabel("Threshold:"))
        cl.addWidget(self.threshold_spin)
        cl.addWidget(QLabel("Padding:"))
        cl.addWidget(self.padding_spin)
        cl.addStretch()
        self._layout.addWidget(self.content_widget)

        # Target box + range
        common = QHBoxLayout()
        common.setSpacing(6)
        common.addWidget(QLabel("Target box:"))
        self.target_combo = QComboBox()
        self.target_combo.addItem("CropBox (Acrobat default)", "crop")
        self.target_combo.addItem("Crop + Trim + Bleed + Art", "boxes")
        self.target_combo.addItem("MediaBox (replace page size)", "media")
        common.addWidget(self.target_combo)
        common.addStretch()
        self._layout.addLayout(common)

        self.range_row = PageRangeRow("Apply from:", "Apply to:")
        self._layout.addWidget(self.range_row)
        self.input_row.fileChanged.connect(self._sync_total)

        self.preview_label = QLabel("")
        self.preview_label.setObjectName("hintLabel")
        self.preview_label.setWordWrap(True)
        self._layout.addWidget(self.preview_label)

        self.output_row = OutputRow(default_suffix="_trimmed.pdf")
        self._layout.addWidget(self.output_row)
        self._layout.addWidget(self._error_label())
        self.add_stretch()

        self._mode_changed()

    def _error_label(self):
        self.err_label = QLabel("")
        self.err_label.setStyleSheet("color:#dc2626; font-size:12px;")
        self.err_label.setWordWrap(True)
        return self.err_label

    def _mode_changed(self):
        mode = self.mode_combo.currentText()
        self.fixed_widget.setVisible(mode == self.MODE_FIXED)
        self.margins_widget.setVisible(mode == self.MODE_MARGINS)
        self.content_widget.setVisible(mode == self.MODE_CONTENT)
        self._update_preview()

    def _sync_total(self, path: str):
        if path and os.path.isfile(path):
            try:
                self.range_row.set_total(_read_total(path))
            except Exception:
                pass
        self._update_preview()

    def _spec(self) -> TrimSpec:
        mode = self.mode_combo.currentText()
        spec = TrimSpec(
            unit=self.unit_combo.currentText(),
            anchor=self.anchor_combo.currentText(),
            threshold=self.threshold_spin.value(),
            padding=self.padding_spin.value(),
            target=self.target_combo.currentData(),
            start_page=self.range_row.start_spin.value(),
            end_page=self.range_row.end_spin.value(),
        )
        if mode == self.MODE_FIXED:
            spec.mode = "fixed"
            spec.width = self.width_spin.value()
            spec.height = self.height_spin.value()
        elif mode == self.MODE_MARGINS:
            spec.mode = "margins"
            for key, spin in self.margin_spins.items():
                setattr(spec, key, spin.value())
        else:
            spec.mode = "content"
        return spec

    def _update_preview(self):
        self.err_label.setText("")
        src = self.input_row.path
        if not src or not os.path.isfile(src):
            self.preview_label.setText("")
            return
        try:
            import pymupdf as fitz

            spec = self._spec()
            doc = fitz.open(src)
            try:
                pno = min(max(spec.start_page, 1), len(doc)) - 1
                base = doc[pno].cropbox
                self.preview_label.setText(describe_sizes(spec, base))
            finally:
                doc.close()
        except Exception as exc:
            self.preview_label.setText(f"(preview unavailable: {exc})")

    def set_input_path(self, path: str):
        self.input_row.set_path(path)

    def input_path(self) -> str:
        return self.input_row.path

    def collect_job(self) -> Job:
        src = self.input_row.path
        self.require(src and os.path.isfile(src), "Please choose a valid input PDF.")
        try:
            total = _read_total(src)
        except Exception as exc:
            raise ValueError(f"Could not read the PDF: {exc}") from exc
        spec = self._spec()
        end = spec.end_page if spec.end_page > 0 else total
        self.require(spec.start_page >= 1, "Start page must be >= 1.")
        self.require(end <= total, f"End page exceeds the document ({total} pages).")
        self.require(spec.start_page <= end, "Start page must be <= end page.")
        out = self.output_row.resolve(
            src, os.path.splitext(os.path.basename(src))[0] + "_trimmed.pdf"
        )
        return Job(
            fn=trim_document,
            kwargs=dict(input_path=src, output_path=out, spec=spec),
            title="Trim Pages",
            success_title="Trim complete",
        )


# ---------------------------------------------------------------------------
# Rotate / Delete / Reorder / Insert
# ---------------------------------------------------------------------------

class RotatePanel(BasePanel):
    name = "Rotate Pages"

    def _build(self):
        hint = QLabel("Rotate selected pages by 90 or 180 degrees.")
        hint.setObjectName("hintLabel")
        self._layout.addWidget(hint)
        self.input_row = FileInputRow()
        self._layout.addWidget(self.input_row)

        row = QHBoxLayout()
        row.setSpacing(6)
        row.addWidget(QLabel("Rotation:"))
        self.degrees_combo = QComboBox()
        self.degrees_combo.addItem("90° Clockwise", 90)
        self.degrees_combo.addItem("90° Counter-clockwise", -90)
        self.degrees_combo.addItem("180°", 180)
        row.addWidget(self.degrees_combo)
        row.addStretch()
        self._layout.addLayout(row)

        row2 = QHBoxLayout()
        row2.setSpacing(6)
        row2.addWidget(QLabel("Pages:"))
        self.spec_edit = QLineEdit("all")
        self.spec_edit.setPlaceholderText("all  or  e.g. 1,3,5-9")
        row2.addWidget(self.spec_edit, 1)
        self._layout.addLayout(row2)

        self.output_row = OutputRow(default_suffix="_rotated.pdf")
        self._layout.addWidget(self.output_row)
        self.add_stretch()

    def set_input_path(self, path: str):
        self.input_row.set_path(path)

    def input_path(self) -> str:
        return self.input_row.path

    def collect_job(self) -> Job:
        src = self.input_row.path
        self.require(src and os.path.isfile(src), "Please choose a valid input PDF.")
        out = self.output_row.resolve(
            src, os.path.splitext(os.path.basename(src))[0] + "_rotated.pdf"
        )
        return Job(
            fn=rotate_pages,
            kwargs=dict(input_path=src, output_path=out,
                        degrees=self.degrees_combo.currentData(),
                        page_spec=self.spec_edit.text().strip() or "all"),
            title="Rotate Pages",
            success_title="Rotation complete",
        )


class DeletePanel(BasePanel):
    name = "Delete Pages"

    def _build(self):
        hint = QLabel("Remove pages. Example spec: 2,5-7,12")
        hint.setObjectName("hintLabel")
        self._layout.addWidget(hint)
        self.input_row = FileInputRow()
        self._layout.addWidget(self.input_row)

        row = QHBoxLayout()
        row.setSpacing(6)
        row.addWidget(QLabel("Delete:"))
        self.spec_edit = QLineEdit()
        self.spec_edit.setPlaceholderText("e.g. 2,5-7,12")
        row.addWidget(self.spec_edit, 1)
        self._layout.addLayout(row)

        self.output_row = OutputRow(default_suffix="_deleted.pdf")
        self._layout.addWidget(self.output_row)
        self.add_stretch()

    def set_input_path(self, path: str):
        self.input_row.set_path(path)

    def input_path(self) -> str:
        return self.input_row.path

    def collect_job(self) -> Job:
        src = self.input_row.path
        self.require(src and os.path.isfile(src), "Please choose a valid input PDF.")
        self.require(self.spec_edit.text().strip(),
                     "Enter the page(s) to delete, e.g. 2,5-7.")
        out = self.output_row.resolve(
            src, os.path.splitext(os.path.basename(src))[0] + "_deleted.pdf"
        )
        return Job(
            fn=delete_pages,
            kwargs=dict(input_path=src, output_path=out,
                        page_spec=self.spec_edit.text().strip()),
            title="Delete Pages",
            success_title="Delete complete",
        )


class ReorderPanel(BasePanel):
    name = "Reorder Pages"

    def _build(self):
        hint = QLabel(
            "Define the new page order. Every page must appear exactly once, "
            "e.g. \"10,9,8,1-7\" or \"5,1,2,3,4\"."
        )
        hint.setObjectName("hintLabel")
        hint.setWordWrap(True)
        self._layout.addWidget(hint)
        self.input_row = FileInputRow()
        self._layout.addWidget(self.input_row)

        row = QHBoxLayout()
        row.setSpacing(6)
        row.addWidget(QLabel("New order:"))
        self.spec_edit = QLineEdit()
        self.spec_edit.setPlaceholderText("e.g. 10,9,8,1-7")
        row.addWidget(self.spec_edit, 1)
        self._layout.addLayout(row)

        self.output_row = OutputRow(default_suffix="_reordered.pdf")
        self._layout.addWidget(self.output_row)
        self.add_stretch()

    def set_input_path(self, path: str):
        self.input_row.set_path(path)

    def input_path(self) -> str:
        return self.input_row.path

    def collect_job(self) -> Job:
        src = self.input_row.path
        self.require(src and os.path.isfile(src), "Please choose a valid input PDF.")
        spec = self.spec_edit.text().strip()
        self.require(spec, "Enter the new page order.")
        # Validate eagerly so the user gets feedback before running.
        from ..operations import parse_order_spec

        parse_order_spec(spec, _read_total(src))
        out = self.output_row.resolve(
            src, os.path.splitext(os.path.basename(src))[0] + "_reordered.pdf"
        )
        return Job(
            fn=reorder_pages,
            kwargs=dict(input_path=src, output_path=out, order_spec=spec),
            title="Reorder Pages",
            success_title="Reorder complete",
        )


class InsertPanel(BasePanel):
    name = "Insert Pages"

    MODE_BLANK = "Blank pages"
    MODE_FROM_PDF = "Pages from another PDF"

    def _build(self):
        hint = QLabel("Insert blank pages, or a range from another PDF, at any position.")
        hint.setObjectName("hintLabel")
        hint.setWordWrap(True)
        self._layout.addWidget(hint)

        self.input_row = FileInputRow(label="Insert into:")
        self._layout.addWidget(self.input_row)

        row = QHBoxLayout()
        row.setSpacing(6)
        row.addWidget(QLabel("Insert:"))
        self.mode_combo = QComboBox()
        self.mode_combo.addItems([self.MODE_BLANK, self.MODE_FROM_PDF])
        self.mode_combo.currentTextChanged.connect(lambda _t: self._mode_changed())
        row.addWidget(self.mode_combo, 1)
        row.addWidget(QLabel("After page (0 = beginning):"))
        self.after_spin = QSpinBox()
        self.after_spin.setRange(0, 1_000_000)
        row.addWidget(self.after_spin)
        self._layout.addLayout(row)

        self.blank_widget = QWidget()
        self.blank_row = QHBoxLayout(self.blank_widget)
        self.blank_row.setContentsMargins(0, 0, 0, 0)
        self.blank_row.setSpacing(6)
        self.blank_row.addWidget(QLabel("How many:"))
        self.count_spin = QSpinBox()
        self.count_spin.setRange(1, 10_000)
        self.count_spin.setValue(1)
        self.blank_row.addWidget(self.count_spin)
        self.blank_row.addStretch()
        self._layout.addWidget(self.blank_widget)

        self.source_row = FileInputRow(label="Source PDF:",
                                       caption="Select Source PDF",
                                       browse_shortcut="Ctrl+Shift+O")
        self._layout.addWidget(self.source_row)
        self.src_spec_widget = QWidget()
        src_row = QHBoxLayout(self.src_spec_widget)
        src_row.setContentsMargins(0, 0, 0, 0)
        src_row.setSpacing(6)
        self.src_range = QLineEdit("all")
        self.src_range.setPlaceholderText("Pages to take: all  or  1-5,8")
        src_row.addWidget(QLabel("Source pages:"))
        src_row.addWidget(self.src_range, 1)
        self._layout.addWidget(self.src_spec_widget)

        self.output_row = OutputRow(default_suffix="_inserted.pdf")
        self._layout.addWidget(self.output_row)
        self._mode_changed()
        self.add_stretch()

    def _mode_changed(self):
        blank = self.mode_combo.currentText() == self.MODE_BLANK
        self.blank_widget.setVisible(blank)
        self.source_row.setVisible(not blank)
        self.src_spec_widget.setVisible(not blank)

    def set_input_path(self, path: str):
        self.input_row.set_path(path)

    def input_path(self) -> str:
        return self.input_row.path

    def collect_job(self) -> Job:
        src = self.input_row.path
        self.require(src and os.path.isfile(src), "Please choose a valid input PDF.")
        total = _read_total(src)
        after = self.after_spin.value()
        self.require(after <= total, f"After-page exceeds the document ({total} pages).")
        out = self.output_row.resolve(
            src, os.path.splitext(os.path.basename(src))[0] + "_inserted.pdf"
        )
        if self.mode_combo.currentText() == self.MODE_BLANK:
            return Job(
                fn=insert_blank_pages,
                kwargs=dict(input_path=src, output_path=out, after_page=after,
                            count=self.count_spin.value()),
                title="Insert Blank Pages",
                success_title="Insert complete",
            )
        source = self.source_row.path
        self.require(source and os.path.isfile(source),
                     "Please choose the source PDF to insert from.")
        spec = self.src_range.text().strip() or "all"
        return Job(
            fn=insert_pdf_range,
            kwargs=dict(input_path=src, output_path=out, source_path=source,
                        source_spec=spec, after_page=after),
            title="Insert Pages",
            success_title="Insert complete",
        )


# ---------------------------------------------------------------------------
# Page Labels (Renumber) - flagship v4 feature
# ---------------------------------------------------------------------------

class LabelsPanel(BasePanel):
    name = "Page Labels (Renumber)"

    COL_START, COL_END, COL_PREFIX, COL_ST, COL_STYLE, COL_AFTER, COL_AFTER_STYLE = range(7)
    HEADERS = [
        "Start Page", "End Page", "Prefix", "Starting Number", "Style",
        "Label After #", "After Style",
    ]

    def _build(self):
        hint = QLabel(
            "Acrobat-style page labels. Edit the selected range with the big "
            "\"Numbering\" controls below - Style, Prefix, Starting number, "
            "\"Label after start number\" and After style - exactly like "
            "Adobe's Page Labels dialog."
        )
        hint.setObjectName("hintLabel")
        hint.setWordWrap(True)
        self._layout.addWidget(hint)

        self.input_row = FileInputRow()
        self._layout.addWidget(self.input_row)
        self.input_row.fileChanged.connect(lambda _p: self._refresh_total())

        # -- Numbering editor (mirrors the selected rule) ------------------
        num_box = QGroupBox("Numbering")
        form = QFormLayout(num_box)

        top_row = QHBoxLayout()
        self.ed_style = QComboBox()
        self.ed_style.addItems(list(STYLE_NAMES))
        self.ed_style.setMinimumWidth(160)
        self.ed_style.setToolTip(
            "Label style for the selected range (Decimal, Lowercase Roman, ...)"
        )
        self.ed_style.currentIndexChanged.connect(self._store_editor)
        top_row.addWidget(QLabel("Label style:"))
        top_row.addWidget(self.ed_style, 1)

        self.ed_prefix = QLineEdit()
        self.ed_prefix.setPlaceholderText("e.g. A- or none")
        self.ed_prefix.setMaxLength(12)
        self.ed_prefix.setToolTip("Optional text placed before every label")
        self.ed_prefix.textChanged.connect(self._store_editor)
        top_row.addWidget(QLabel("Prefix:"))
        top_row.addWidget(self.ed_prefix, 1)

        self.ed_start = QSpinBox()
        self.ed_start.setRange(-99999, 99999)
        self.ed_start.setToolTip("Number of the first page of this range")
        self.ed_start.valueChanged.connect(self._store_editor)
        top_row.addWidget(QLabel("Starting number:"))
        top_row.addWidget(self.ed_start)
        form.addRow(top_row)

        self.extend_check = QCheckBox("Extend numbering from preceding section")
        self.extend_check.setToolTip(
            "Keep counting from the previous range instead of restarting"
        )
        self.extend_check.toggled.connect(self._store_editor)
        form.addRow(self.extend_check)

        self.only_selected_check = QCheckBox("Only change the listed ranges")
        self.only_selected_check.setToolTip(
            "Pages outside the rules keep their original labels"
        )
        self.only_selected_check.toggled.connect(self._store_editor)
        form.addRow(self.only_selected_check)

        after_row = QHBoxLayout()
        self.ed_label_after = QCheckBox("Label after start number")
        self.ed_label_after.setToolTip(
            "Pages after End page continue from this value "
            "(e.g. 1-10 as i-x, then 560, 561, ...)"
        )
        self.ed_label_after.toggled.connect(self._store_editor)
        after_row.addWidget(self.ed_label_after)
        self.ed_sample = QSpinBox()
        self.ed_sample.setRange(0, 99999)
        self.ed_sample.setToolTip("Value used for the first page after End page")
        self.ed_sample.valueChanged.connect(self._store_editor)
        after_row.addWidget(QLabel("= "))
        after_row.addWidget(self.ed_sample)
        self.ed_after_style = QComboBox()
        self.ed_after_style.addItems(list(STYLE_NAMES))
        self.ed_after_style.setToolTip("Style used after the start number")
        self.ed_after_style.currentIndexChanged.connect(self._store_editor)
        after_row.addWidget(QLabel("After style:"))
        after_row.addWidget(self.ed_after_style, 1)
        after_row.addStretch()
        form.addRow(after_row)

        self.sample_label = QLabel("")
        self.sample_label.setObjectName("hintLabel")
        self.sample_label.setWordWrap(True)
        form.addRow("Sample:", self.sample_label)

        self._layout.addWidget(num_box)

        info = QLabel("Ranges (one rule per row, pages are 1-based):")
        info.setStyleSheet("font-weight:600;")
        self._layout.addWidget(info)

        self.table = QTableWidget()
        self.table.setColumnCount(len(self.HEADERS))
        self.table.setHorizontalHeaderLabels(self.HEADERS)
        self.table.setMinimumHeight(140)
        self.table.setToolTip(
            "One range per row. Select a row to edit it with the Numbering "
            "controls above. Leave 'Label After #' empty to keep normal "
            "numbering after the range."
        )
        header = self.table.horizontalHeader()
        from PyQt5.QtWidgets import QHeaderView

        header.setSectionResizeMode(QHeaderView.Stretch)
        self.table.itemSelectionChanged.connect(self._load_editor)
        self._layout.addWidget(self.table)

        btns = QHBoxLayout()
        self.add_btn = QPushButton("Add Rule")
        self.add_btn.setToolTip("Add a new page-label rule")
        self.add_btn.clicked.connect(self.add_rule)
        bind_shortcut(self, "Ctrl+Shift+N", self.add_rule, target=self.add_btn)
        self.remove_btn = QPushButton("Remove Rule")
        self.remove_btn.setProperty("secondary", True)
        self.remove_btn.setToolTip("Remove the selected rule")
        self.remove_btn.clicked.connect(self.remove_rule)
        bind_shortcut(self, "Ctrl+Shift+R", self.remove_rule, target=self.remove_btn)
        self.preview_btn = QPushButton("Preview Labels")
        self.preview_btn.setProperty("secondary", True)
        self.preview_btn.setToolTip("Preview how the page numbers will look")
        self.preview_btn.clicked.connect(self.update_preview)
        bind_shortcut(self, "Ctrl+Shift+V", self.update_preview, target=self.preview_btn)
        btns.addWidget(self.add_btn)
        btns.addWidget(self.remove_btn)
        btns.addWidget(self.preview_btn)
        btns.addStretch()
        self._layout.addLayout(btns)

        self.preview_label = QLabel("")
        self.preview_label.setObjectName("hintLabel")
        self.preview_label.setWordWrap(True)
        self._layout.addWidget(self.preview_label)

        self.output_row = OutputRow(default_suffix="_renumbered.pdf")
        self._layout.addWidget(self.output_row)

        self.err_label = QLabel("")
        self.err_label.setStyleSheet("color:#dc2626; font-size:12px;")
        self.err_label.setWordWrap(True)
        self._layout.addWidget(self.err_label)
        self.add_stretch()

        self._total = 0
        self._editor_loading = False
        self.add_rule()

    # -- numbering editor --------------------------------------------------
    def _load_editor(self):
        """Copy the selected table row into the big Numbering controls."""
        row = self.table.currentRow()
        enabled = row >= 0
        for w in (self.ed_style, self.ed_prefix, self.ed_start,
                  self.ed_label_after, self.ed_sample, self.ed_after_style,
                  self.extend_check, self.only_selected_check):
            w.setEnabled(enabled)
        if not enabled:
            return
        self._editor_loading = True
        try:
            style_w = self.table.cellWidget(row, self.COL_STYLE)
            if style_w is not None:
                self.ed_style.setCurrentIndex(style_w.currentIndex())
            self.ed_prefix.setText(self._cell_text(row, self.COL_PREFIX))
            try:
                self.ed_start.setValue(int(self._cell_text(row, self.COL_ST) or "1"))
            except ValueError:
                self.ed_start.setValue(1)
            after_text = self._cell_text(row, self.COL_AFTER)
            if after_text:
                self.ed_label_after.setChecked(True)
                try:
                    self.ed_sample.setValue(int(after_text))
                except ValueError:
                    pass
            else:
                self.ed_label_after.setChecked(False)
            after_style_w = self.table.cellWidget(row, self.COL_AFTER_STYLE)
            if after_style_w is not None:
                self.ed_after_style.setCurrentIndex(after_style_w.currentIndex())
        finally:
            self._editor_loading = False
        self._refresh_sample()

    def _store_editor(self, *_args):
        """Write the Numbering controls back into the selected table row."""
        if getattr(self, "_editor_loading", False):
            return
        row = self.table.currentRow()
        if row < 0:
            return
        style_w = self.table.cellWidget(row, self.COL_STYLE)
        if style_w is not None:
            style_w.blockSignals(True)
            style_w.setCurrentIndex(self.ed_style.currentIndex())
            style_w.blockSignals(False)
        prefix_item = self.table.item(row, self.COL_PREFIX)
        if prefix_item is not None:
            prefix_item.setText(self.ed_prefix.text())
        st_item = self.table.item(row, self.COL_ST)
        if st_item is not None:
            st_item.setText(str(self.ed_start.value()))
        after_item = self.table.item(row, self.COL_AFTER)
        if after_item is not None:
            after_item.setText(
                str(self.ed_sample.value()) if self.ed_label_after.isChecked()
                else ""
            )
        after_style_w = self.table.cellWidget(row, self.COL_AFTER_STYLE)
        if after_style_w is not None:
            after_style_w.blockSignals(True)
            after_style_w.setCurrentIndex(self.ed_after_style.currentIndex())
            after_style_w.blockSignals(False)
        self._refresh_sample()

    def _refresh_sample(self):
        """Static, file-free example of what the current settings produce."""
        style = self.ed_style.currentText()
        prefix = self.ed_prefix.text()
        start = self.ed_start.value()
        if self.ed_label_after.isChecked():
            after = self.ed_sample.value()
            after_style = self.ed_after_style.currentText()
            self.sample_label.setText(
                f"1 -> {prefix}{start} ({style}), ... then after End page: "
                f"{after} ({after_style}), {after + 1}, ..."
            )
        else:
            self.sample_label.setText(
                f"1 -> {prefix}{start} ({style}), "
                f"2 -> {prefix}{start + 1}, ..."
            )
    # -- helpers -----------------------------------------------------------
    def _refresh_total(self):
        src = self.input_row.path
        if src and os.path.isfile(src):
            try:
                self._total = _read_total(src)
            except Exception:
                self._total = 0

    @staticmethod
    def _make_style_combo():
        combo = QComboBox()
        combo.addItems(STYLE_NAMES)
        return combo

    def add_rule(self):
        row = self.table.rowCount()
        self.table.insertRow(row)
        if self._total <= 0:
            self._refresh_total()
        defaults = ["1", str(self._total or 1), "", "1"]
        for col, val in enumerate(defaults):
            self.table.setItem(row, col, QTableWidgetItem(val))
        self.table.setCellWidget(row, self.COL_STYLE, self._make_style_combo())
        self.table.setItem(row, self.COL_AFTER, QTableWidgetItem(""))
        self.table.setCellWidget(row, self.COL_AFTER_STYLE, self._make_style_combo())
        self.table.selectRow(row)

    def remove_rule(self):
        rows = sorted({i.row() for i in self.table.selectedItems()}, reverse=True)
        if not rows and self.table.rowCount():
            rows = [self.table.currentRow()] if self.table.currentRow() >= 0 else []
        for row in rows:
            self.table.removeRow(row)
        if self.table.rowCount():
            self.table.selectRow(min(rows[0], self.table.rowCount() - 1))
        else:
            self.table.clearSelection()

    def _cell_text(self, row, col) -> str:
        item = self.table.item(row, col)
        return item.text().strip() if item else ""

    def collect_rules(self) -> list[LabelRule]:
        rules: list[LabelRule] = []
        for row in range(self.table.rowCount()):
            start = self._cell_text(row, self.COL_START)
            end = self._cell_text(row, self.COL_END)
            if not start and not end:
                continue  # skip blank rows
            try:
                st_text = self._cell_text(row, self.COL_ST) or "1"
                after_text = self._cell_text(row, self.COL_AFTER)
                style_w = self.table.cellWidget(row, self.COL_STYLE)
                after_w = self.table.cellWidget(row, self.COL_AFTER_STYLE)
                rule = LabelRule(
                    start=int(start),
                    end=int(end),
                    prefix=self._cell_text(row, self.COL_PREFIX),
                    start_number=int(st_text),
                    style=style_w.currentText() if style_w else "Decimal",
                    after_start=int(after_text) if after_text else None,
                    after_style=after_w.currentText() if after_w else "Decimal",
                )
            except ValueError as exc:
                raise ValueError(
                    f"Rule {row + 1}: page numbers and starting numbers must be "
                    f"whole integers ('{start}', '{end}', '{st_text}')."
                ) from exc
            rules.append(rule)
        self.require(rules, "Add at least one rule.")
        return rules

    def update_preview(self):
        self.err_label.setText("")
        try:
            src = self.input_row.path
            self.require(src and os.path.isfile(src),
                         "Choose the input PDF first to preview labels.")
            total = _read_total(src)
            rules = [r.normalized() for r in self.collect_rules()]
            errors = validate_rules(rules, total)
            self.require(not errors, "\n".join(errors))
            reader_nums = read_orig_nums(src)
            labels = compute_orig_labels(reader_nums, total)
            labels = apply_rules(
                labels, rules,
                extend=self.extend_check.isChecked(),
                only_selected=self.only_selected_check.isChecked(),
                orig_exists=reader_nums is not None,
            )
            sample = list(range(1, min(9, total + 1)))
            if total > 9:
                sample += [total]
            shown = format_preview(labels, sample)
            parts = [f"{p}={lab}" for p, lab in zip(sample, shown)]
            more = f"  ...  ({total} pages total)" if total > 9 else ""
            self.preview_label.setText("Preview:  " + ", ".join(parts) + more)
        except ValueError as exc:
            self.err_label.setText(str(exc))
            self.preview_label.setText("")

    def set_input_path(self, path: str):
        self.input_row.set_path(path)

    def input_path(self) -> str:
        return self.input_row.path

    def collect_job(self) -> Job:
        src = self.input_row.path
        self.require(src and os.path.isfile(src), "Please choose a valid input PDF.")
        total = _read_total(src)
        rules = [r.normalized() for r in self.collect_rules()]
        errors = validate_rules(rules, total)
        self.require(not errors, "\n".join(errors))
        out = self.output_row.resolve(
            src, os.path.splitext(os.path.basename(src))[0] + "_renumbered.pdf"
        )
        return Job(
            fn=renumber_pdf,
            kwargs=dict(input_path=src, output_path=out, rules=rules,
                        only_selected=self.only_selected_check.isChecked(),
                        extend=self.extend_check.isChecked()),
            title="Renumber Page Labels",
            success_title="Renumber complete",
        )


# ---------------------------------------------------------------------------
# Watermark
# ---------------------------------------------------------------------------

WATERMARK_COLORS = {
    "Gray": (0.5, 0.5, 0.5),
    "Black": (0.0, 0.0, 0.0),
    "Dark Gray": (0.3, 0.3, 0.3),
    "Red": (0.85, 0.1, 0.1),
    "Blue": (0.1, 0.25, 0.85),
    "Green": (0.1, 0.6, 0.2),
}


class WatermarkPanel(BasePanel):
    name = "Watermark"

    def _build(self):
        hint = QLabel("Stamp text on selected pages - Acrobat-style watermark.")
        hint.setObjectName("hintLabel")
        self._layout.addWidget(hint)
        self.input_row = FileInputRow()
        self._layout.addWidget(self.input_row)

        row = QHBoxLayout()
        row.setSpacing(6)
        row.addWidget(QLabel("Text:"))
        self.text_edit = QLineEdit()
        self.text_edit.setPlaceholderText("e.g. DRAFT, CONFIDENTIAL")
        row.addWidget(self.text_edit, 1)
        self._layout.addLayout(row)

        opts = QHBoxLayout()
        opts.setSpacing(6)
        opts.addWidget(QLabel("Size:"))
        self.size_spin = QSpinBox()
        self.size_spin.setRange(6, 400)
        self.size_spin.setValue(48)
        self.size_spin.setSuffix(" pt")
        opts.addWidget(self.size_spin)

        opts.addWidget(QLabel("Color:"))
        self.color_combo = QComboBox()
        self.color_combo.addItems(list(WATERMARK_COLORS.keys()))
        self.color_combo.setCurrentText("Gray")
        opts.addWidget(self.color_combo)

        opts.addWidget(QLabel("Opacity:"))
        self.opacity_spin = QDoubleSpinBox()
        self.opacity_spin.setRange(0.05, 1.0)
        self.opacity_spin.setSingleStep(0.05)
        self.opacity_spin.setValue(0.3)
        opts.addWidget(self.opacity_spin)
        opts.addStretch()
        self._layout.addLayout(opts)

        opts2 = QHBoxLayout()
        opts2.setSpacing(6)
        opts2.addWidget(QLabel("Rotation:"))
        self.rotation_combo = QComboBox()
        self.rotation_combo.setEditable(True)
        self.rotation_combo.addItems(["0", "45", "90", "135", "180", "270", "315"])
        self.rotation_combo.setCurrentText("45")
        opts2.addWidget(self.rotation_combo)
        opts2.addWidget(QLabel("Position:"))
        self.position_combo = QComboBox()
        self.position_combo.addItems(WATERMARK_POSITIONS)
        opts2.addWidget(self.position_combo)
        opts2.addStretch()
        self._layout.addLayout(opts2)

        spec_row = QHBoxLayout()
        spec_row.setSpacing(6)
        spec_row.addWidget(QLabel("Pages:"))
        self.spec_edit = QLineEdit("all")
        self.spec_edit.setPlaceholderText("all  or  e.g. 1-10,20")
        spec_row.addWidget(self.spec_edit, 1)
        self._layout.addLayout(spec_row)

        self.output_row = OutputRow(default_suffix="_watermarked.pdf")
        self._layout.addWidget(self.output_row)
        self.add_stretch()

    def set_input_path(self, path: str):
        self.input_row.set_path(path)

    def input_path(self) -> str:
        return self.input_row.path

    def collect_job(self) -> Job:
        src = self.input_row.path
        self.require(src and os.path.isfile(src), "Please choose a valid input PDF.")
        text = self.text_edit.text().strip()
        self.require(text, "Enter the watermark text.")
        try:
            rotation = int(self.rotation_combo.currentText().strip())
        except ValueError as exc:
            raise ValueError("Rotation must be a whole number of degrees.") from exc
        out = self.output_row.resolve(
            src, os.path.splitext(os.path.basename(src))[0] + "_watermarked.pdf"
        )
        return Job(
            fn=watermark_text,
            kwargs=dict(
                input_path=src, output_path=out, text=text,
                font_size=float(self.size_spin.value()),
                color=WATERMARK_COLORS.get(self.color_combo.currentText(), (0.5, 0.5, 0.5)),
                opacity=float(self.opacity_spin.value()),
                rotation=rotation,
                position=self.position_combo.currentText(),
                page_spec=self.spec_edit.text().strip() or "all",
            ),
            title="Add Watermark",
            success_title="Watermark complete",
        )


class SetPageBoxesPanel(BasePanel):
    """Adobe Acrobat 'Set Page Boxes' - set page boxes and change page size."""

    name = "Set Page Boxes"
    shortcut = "Ctrl+Alt+2"
    uses_input = True

    def _build(self):
        self.input_row = FileInputRow()
        self._layout.addWidget(self.input_row)
        self.output_row = OutputRow(default_suffix="_boxes.pdf")
        self._layout.addWidget(self.output_row)

        box = QGroupBox("Page boxes")
        lay = QFormLayout(box)
        self.units = QComboBox()
        for label, key in (
            ("Inches", "Inches (in)"),
            ("Millimeters", "Millimeters (mm)"),
            ("Centimeters", "Centimeters (cm)"),
            ("Points", "Points (pt)"),
        ):
            self.units.addItem(label, key)
        self.units.currentIndexChanged.connect(self._units_changed)
        lay.addRow("Units:", self.units)

        self.apply_to = QComboBox()
        for name in BOX_NAMES:
            self.apply_to.addItem(name, name)
        self.apply_to.setCurrentIndex(1)          # default: CropBox
        self.apply_to.currentIndexChanged.connect(self._apply_to_changed)
        lay.addRow("Apply to box:", self.apply_to)
        self.box_summary = QLabel("")
        self.box_summary.setObjectName("hintLabel")
        self.box_summary.setWordWrap(True)
        lay.addRow("", self.box_summary)
        self._layout.addWidget(box)

        box2 = QGroupBox("Margin controls")
        lay2 = QFormLayout(box2)
        self.top = QDoubleSpinBox(); self._setup_spin(self.top)
        self.bottom = QDoubleSpinBox(); self._setup_spin(self.bottom)
        self.left = QDoubleSpinBox(); self._setup_spin(self.left)
        self.right = QDoubleSpinBox(); self._setup_spin(self.right)
        lay2.addRow("Top:", self.top)
        lay2.addRow("Bottom:", self.bottom)
        lay2.addRow("Left:", self.left)
        lay2.addRow("Right:", self.right)
        self.constrain = QCheckBox("Constrain Proportions")
        self.constrain.setToolTip(
            "Keep the top/bottom and left/right margin ratios locked together"
        )
        self.top.valueChanged.connect(self._margins_changed)
        self.bottom.valueChanged.connect(self._margins_changed)
        self.left.valueChanged.connect(self._margins_changed)
        self.right.valueChanged.connect(self._margins_changed)
        self.constrain.stateChanged.connect(self._constrain_toggled)
        lay2.addRow(self.constrain)
        self.white_margins = QCheckBox("Remove White Margins")
        self.white_margins.setToolTip(
            "Crop each page to its visible content (auto-detects white borders)"
        )
        lay2.addRow(self.white_margins)
        btns = QHBoxLayout()
        b1 = QPushButton("Set To Zero"); b1.clicked.connect(self._zero)
        b2 = QPushButton("Revert To Selection"); b2.clicked.connect(self._revert)
        btns.addWidget(b1); btns.addWidget(b2); btns.addStretch()
        lay2.addRow(btns)
        self._layout.addWidget(box2)

        box3 = QGroupBox("Change page size")
        lay3 = QFormLayout(box3)
        self.mode = QComboBox()
        self.mode.addItem("None", "none")
        self.mode.addItem("Fixed", "fixed")
        self.mode.addItem("Custom", "custom")
        lay3.addRow("Mode:", self.mode)
        self.preset = QComboBox()
        for pname in PAGE_SIZE_PRESETS:
            self.preset.addItem(pname, pname)
        lay3.addRow("Preset:", self.preset)
        self.custom_w = QDoubleSpinBox(); self._setup_spin(self.custom_w)
        self.custom_h = QDoubleSpinBox(); self._setup_spin(self.custom_h)
        lay3.addRow("Width:", self.custom_w)
        lay3.addRow("Height:", self.custom_h)
        self.xcenter = QCheckBox("Center")
        self.xcenter.setToolTip("Center the page content in the new page size")
        lay3.addRow(self.xcenter)
        self.xoff = QDoubleSpinBox(); self._setup_spin(self.xoff)
        self.yoff = QDoubleSpinBox(); self._setup_spin(self.yoff)
        lay3.addRow("X Offset:", self.xoff)
        lay3.addRow("Y Offset:", self.yoff)
        self._layout.addWidget(box3)

        box4 = QGroupBox("Page range")
        lay4 = QFormLayout(box4)
        self.pr_all = QRadioButton("All")
        self.pr_sel = QRadioButton("From-To")
        self.pr_all.setChecked(True)
        pr_row = QHBoxLayout()
        pr_row.addWidget(self.pr_all)
        pr_row.addWidget(self.pr_sel)
        pr_row.addStretch()
        lay4.addRow("Pages:", pr_row)
        self.pr_start = QSpinBox(); self.pr_start.setRange(1, 99999)
        self.pr_end = QSpinBox(); self.pr_end.setRange(1, 99999)
        pr_row2 = QHBoxLayout()
        pr_row2.addWidget(QLabel("From")); pr_row2.addWidget(self.pr_start)
        pr_row2.addWidget(QLabel("To")); pr_row2.addWidget(self.pr_end)
        pr_row2.addStretch()
        lay4.addRow("", pr_row2)
        self.even_odd = QComboBox()
        self.even_odd.addItem("All Pages", "Even and Odd Pages")
        self.even_odd.addItem("Even Pages", "Even Pages")
        self.even_odd.addItem("Odd Pages", "Odd Pages")
        lay4.addRow("Apply to:", self.even_odd)
        self._layout.addWidget(box4)

        self.add_stretch()

        self.mode.currentIndexChanged.connect(self._mode_changed)
        self._mode_changed()
        self._units_changed()
        self._apply_to_changed()

    # -- helpers -----------------------------------------------------------
    def _setup_spin(self, spin: QDoubleSpinBox):
        spin.setRange(-9999.0, 9999.0)
        spin.setDecimals(3)
        spin.setSingleStep(0.1)

    def _unit(self) -> str:
        return self.units.currentData()

    def _decimals(self) -> int:
        return 3 if self._unit() == "pt" else 3

    def _units_changed(self):
        unit = self._unit()
        suffix = {"Inches (in)": " in", "Millimeters (mm)": " mm",
                  "Centimeters (cm)": " cm", "Points (pt)": " pt"}.get(unit, "")
        for spin in (self.top, self.bottom, self.left, self.right,
                     self.custom_w, self.custom_h, self.xoff, self.yoff):
            spin.setSuffix(suffix)
        self._apply_to_changed()

    def _apply_to_changed(self):
        name = self.apply_to.currentData()
        src = self.input_path()
        if not src or not os.path.exists(src):
            self.box_summary.setText(
                "Select a file to display the current box dimensions."
            )
            return
        try:
            import pymupdf as fitz

            doc = fitz.open(src)
            page = doc[0]
            rect = getattr(page, name.lower())
            conv = BOX_UNIT_PT[self._unit()]
            suffix = {"Inches (in)": " in", "Millimeters (mm)": " mm",
                      "Centimeters (cm)": " cm", "Points (pt)": " pt"}.get(
                self._unit(), "")

            def fmt(pt_value: float) -> str:
                return f"{pt_value / conv:.3f}{suffix}"

            self.box_summary.setText(
                "Page 1 {name}: {w} x {h}, origin ({x}, {y})".format(
                    name=name,
                    w=fmt(rect.width), h=fmt(rect.height),
                    x=fmt(rect.x0), y=fmt(rect.y0),
                )
            )
            doc.close()
        except Exception:
            self.box_summary.setText("Could not read box dimensions.")

    def _margins_changed(self, value: float):
        if not self.constrain.isChecked():
            return
        sender = self.sender()
        pairs = {self.top: self.bottom, self.bottom: self.top,
                 self.left: self.right, self.right: self.left}
        other = pairs.get(sender)
        if other is None:
            return
        ratio = getattr(self, "_constrain_ratio", None)
        if ratio is None:
            return
        other.blockSignals(True)
        other.setValue(value * ratio)
        other.blockSignals(False)

    def _constrain_toggled(self, state: int):
        if state:
            base = self.top.value() or 1.0
            self._constrain_ratio = (self.bottom.value() / base) if base else 1.0
        else:
            self._constrain_ratio = None

    def _zero(self):
        for spin in (self.top, self.bottom, self.left, self.right):
            spin.setValue(0.0)

    def _revert(self):
        self._zero()
        self.constrain.setChecked(False)
        self._constrain_ratio = None

    def _mode_changed(self):
        mode = self.mode.currentData()
        fixed = mode == "fixed"
        custom = mode == "custom"
        self.preset.setEnabled(fixed)
        self.custom_w.setEnabled(custom)
        self.custom_h.setEnabled(custom)
        self.xcenter.setEnabled(fixed or custom)
        self.xoff.setEnabled(fixed or custom)
        self.yoff.setEnabled(fixed or custom)

    # -- input handling ----------------------------------------------------
    def set_input_path(self, path: str):
        self.input_row.set_path(path)
        self._apply_to_changed()

    def input_path(self) -> str:
        return self.input_row.path

    # -- job ---------------------------------------------------------------
    def collect_job(self) -> Job:
        src = self.input_path()
        self.require(src and os.path.isfile(src), "Please choose a valid input PDF.")
        unit = self._unit()
        apply_to = self.apply_to.currentData()
        mode = self.mode.currentData()
        if self.pr_all.isChecked():
            page_range = None
        else:
            page_range = (self.pr_start.value(), self.pr_end.value())
            self.require(
                page_range[0] <= page_range[1],
                "Page range: the From page must be lower than or equal to the To page.",
            )
        page_size_mode = mode
        kwargs = dict(
            unit=unit,
            apply_to=apply_to,
            top=self.top.value(),
            bottom=self.bottom.value(),
            left=self.left.value(),
            right=self.right.value(),
            constrain=self.constrain.isChecked(),
            remove_white_margins=self.white_margins.isChecked(),
            page_size_mode=page_size_mode,
            page_size_name=self.preset.currentData() if mode == "fixed" else "",
            custom_width=self.custom_w.value() if mode == "custom" else 0.0,
            custom_height=self.custom_h.value() if mode == "custom" else 0.0,
            center=self.xcenter.isChecked() and mode in ("fixed", "custom"),
            x_offset=self.xoff.value(),
            y_offset=self.yoff.value(),
            page_range=page_range,
            even_odd=self.even_odd.currentData(),
        )
        out = self.output_row.resolve(
            src, os.path.splitext(os.path.basename(src))[0] + "_boxes.pdf"
        )
        return Job(
            fn=set_page_boxes,
            kwargs=dict(kwargs, input_path=src, output_path=out),
        )
