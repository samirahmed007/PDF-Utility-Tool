"""Reusable UI widgets shared by all feature panels."""

from __future__ import annotations

import os
from typing import Optional

from PyQt5.QtCore import Qt, pyqtSignal
from PyQt5.QtGui import QDragEnterEvent, QDropEvent, QIntValidator
from PyQt5.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFileDialog,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QAbstractItemView,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from .imaging import COLOR_MODES, IMAGE_FORMATS, RESOLUTION_UNITS, TIFF_COMPRESSIONS

# ---------------------------------------------------------------------------
# Drag & drop list
# ---------------------------------------------------------------------------

class DropListWidget(QListWidget):
    """List that accepts drag-and-drop of files and folders."""

    pathsDropped = pyqtSignal(list)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAcceptDrops(True)
        self.setDragEnabled(True)
        self.setDefaultDropAction(Qt.CopyAction)
        self.setSelectionMode(QAbstractItemView.ExtendedSelection)

    def dragEnterEvent(self, event: QDragEnterEvent):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragMoveEvent(self, event):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
        else:
            event.ignore()

    def dropEvent(self, event: QDropEvent):
        if event.mimeData().hasUrls():
            event.setDropAction(Qt.CopyAction)
            event.acceptProposedAction()
            links = [str(u.toLocalFile()) for u in event.mimeData().urls()
                     if u.toLocalFile()]
            existing = {self.item(i).text() for i in range(self.count())}
            new = [p for p in links if p not in existing]
            self.addItems(new)
            if new:
                self.pathsDropped.emit(new)
        else:
            event.ignore()


# ---------------------------------------------------------------------------
# Checkable combo box (multi-select languages)
# ---------------------------------------------------------------------------

class CheckableComboBox(QComboBox):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setEditable(True)
        self.lineEdit().setReadOnly(True)
        self.view().pressed.connect(self.handle_item_pressed)
        self.setModel(self.view().model())
        self._changed = False
        self._select_all_text = "(Select All)"
        self._select_none_text = "(Select None)"

    def handle_item_pressed(self, index):
        item = self.model().itemFromIndex(index)
        item_text = item.text()
        if item_text == self._select_all_text:
            for i in range(2, self.model().rowCount()):
                self.model().item(i).setCheckState(Qt.Checked)
            self._changed = True
        elif item_text == self._select_none_text:
            for i in range(2, self.model().rowCount()):
                self.model().item(i).setCheckState(Qt.Unchecked)
            self._changed = True
        else:
            item.setCheckState(
                Qt.Unchecked if item.checkState() == Qt.Checked else Qt.Checked
            )
            self._changed = True
        self.update_text()

    def hidePopup(self):
        if not self._changed:
            super().hidePopup()
        self._changed = False
        self.update_text()

    def add_items(self, lang_codes, default_checked=None):
        from PyQt5.QtGui import QStandardItem

        self.clear()
        if default_checked is None:
            default_checked = ["eng"]

        all_item = QStandardItem(self._select_all_text)
        all_item.setFlags(Qt.ItemIsEnabled)
        self.model().appendRow(all_item)
        none_item = QStandardItem(self._select_none_text)
        none_item.setFlags(Qt.ItemIsEnabled)
        self.model().appendRow(none_item)

        from .langmap import display_name

        for code in lang_codes:
            display_text = display_name(code)
            item = QStandardItem(display_text)
            item.setFlags(Qt.ItemIsUserCheckable | Qt.ItemIsEnabled)
            item.setData(code, Qt.UserRole)
            item.setData(
                Qt.Checked if code in default_checked else Qt.Unchecked,
                Qt.CheckStateRole,
            )
            self.model().appendRow(item)
        self.update_text()

    def update_text(self):
        checked = self.current_checked()
        if not checked:
            text = "Select Language(s)..."
        elif len(checked) == 1:
            from .langmap import display_name

            text = display_name(checked[0])
        else:
            text = f"{len(checked)} languages selected"
        self.lineEdit().setText(text)

    def current_checked(self) -> list[str]:
        out = []
        for i in range(2, self.model().rowCount()):
            item = self.model().item(i)
            if item.checkState() == Qt.Checked:
                out.append(item.data(Qt.UserRole))
        return out


# ---------------------------------------------------------------------------
# File input / output rows
# ---------------------------------------------------------------------------

class FileInputRow(QWidget):
    """Label + path edit + Browse, with drag-and-drop support."""

    fileChanged = pyqtSignal(str)

    def __init__(self, label: str = "Input PDF:", caption: str = "Select Input PDF",
                 filt: str = "PDF Files (*.pdf)", parent=None,
                 browse_shortcut: str = "Ctrl+B"):
        super().__init__(parent)
        self.caption = caption
        self.filt = filt
        self.browse_shortcut = browse_shortcut
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)
        lbl = QLabel(label)
        self.edit = QLineEdit()
        self.edit.setPlaceholderText("Choose a file... or drag && drop")
        self.edit.setAcceptDrops(True)
        lbl.setBuddy(self.edit)
        self.browse_btn = QPushButton("Browse...")
        self.browse_btn.setProperty("secondary", True)
        self.browse_btn.setToolTip("Browse for the input file")
        self.browse_btn.clicked.connect(self._browse)
        lay.addWidget(lbl)
        lay.addWidget(self.edit, 1)
        lay.addWidget(self.browse_btn)
        self.edit.textChanged.connect(self.fileChanged.emit)

    def _browse(self):
        start = os.path.dirname(self.edit.text().strip()) or ""
        path, _ = QFileDialog.getOpenFileName(self, self.caption, start, self.filt)
        if path:
            self.edit.setText(path)

    @property
    def path(self) -> str:
        return self.edit.text().strip()

    def set_path(self, path: str):
        self.edit.setText(path)


class OutputRow(QWidget):
    """'Save As' row with a default auto-generated destination."""

    def __init__(self, label: str = "Save As:", default_suffix: str = "_out.pdf",
                 filt: str = "PDF Files (*.pdf)", parent=None,
                 browse_shortcut: str = "Ctrl+Shift+S"):
        super().__init__(parent)
        self.default_suffix = default_suffix
        self.filt = filt
        self.browse_shortcut = browse_shortcut
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)
        lbl = QLabel(label)
        self.edit = QLineEdit()
        self.edit.setPlaceholderText("Auto-generated next to the input file - or choose...")
        lbl.setBuddy(self.edit)
        self.browse_btn = QPushButton("Browse...")
        self.browse_btn.setProperty("secondary", True)
        self.browse_btn.setToolTip("Choose the output location")
        self.browse_btn.clicked.connect(self._browse)
        lay.addWidget(lbl)
        lay.addWidget(self.edit, 1)
        lay.addWidget(self.browse_btn)

    def _browse(self):
        current = self.edit.text().strip()
        start = current or ""
        path, _ = QFileDialog.getSaveFileName(self, "Save As", start, self.filt)
        if path:
            self.edit.setText(path)

    def resolve(self, input_path: str, default_name: Optional[str] = None) -> str:
        """Return the explicit path, or derive a default from the input."""
        chosen = self.edit.text().strip()
        if chosen:
            return chosen
        base, _ext = os.path.splitext(input_path)
        name = default_name or (os.path.basename(base) + self.default_suffix)
        out = os.path.join(os.path.dirname(os.path.abspath(input_path)), name)
        self.edit.setText(out)
        return out


class FolderRow(QWidget):
    """Folder picker row."""

    def __init__(self, label: str = "Folder:", caption: str = "Select Folder",
                 parent=None, browse_shortcut: str = "Ctrl+Shift+D"):
        super().__init__(parent)
        self.browse_shortcut = browse_shortcut
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)
        lbl = QLabel(label)
        self.edit = QLineEdit()
        self.edit.setPlaceholderText("Choose a folder...")
        lbl.setBuddy(self.edit)
        self.browse_btn = QPushButton("Browse...")
        self.browse_btn.setProperty("secondary", True)
        self.browse_btn.setToolTip("Browse for a folder")
        self.browse_btn.clicked.connect(self._browse)
        lay.addWidget(lbl)
        lay.addWidget(self.edit, 1)
        lay.addWidget(self.browse_btn)

    def _browse(self):
        path = QFileDialog.getExistingDirectory(self, "Select Folder",
                                                self.edit.text().strip())
        if path:
            self.edit.setText(path)

    @property
    def path(self) -> str:
        return self.edit.text().strip()


class PageRangeRow(QWidget):
    """Start / End spin boxes (1-based, inclusive)."""

    def __init__(self, start_label: str = "From:", end_label: str = "To:",
                 parent=None):
        super().__init__(parent)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)
        self.start_spin = QSpinBox()
        self.start_spin.setRange(1, 1_000_000)
        self.start_spin.setValue(1)
        self.end_spin = QSpinBox()
        self.end_spin.setRange(1, 1_000_000)
        self.end_spin.setValue(1)
        l1, l2 = QLabel(start_label), QLabel(end_label)
        l1.setBuddy(self.start_spin)
        l2.setBuddy(self.end_spin)
        lay.addWidget(l1)
        lay.addWidget(self.start_spin)
        lay.addWidget(l2)
        lay.addWidget(self.end_spin)
        lay.addStretch()

    def set_total(self, total: int):
        self.start_spin.setMaximum(max(1, total))
        self.end_spin.setMaximum(max(1, total))
        if self.end_spin.value() > total:
            self.end_spin.setValue(total)

    def get_range(self, total: int) -> tuple[int, int]:
        return self.start_spin.value(), self.end_spin.value()


# ---------------------------------------------------------------------------
# Image export options (Acrobat-style) - ported from v3
# ---------------------------------------------------------------------------

class ImageExportOptionsWidget(QGroupBox):
    """Reusable 'Save As Image' options panel (Acrobat-style)."""

    contentSizeChanged = pyqtSignal()

    def __init__(self, title: str = "Image Export Settings", parent=None):
        super().__init__(title, parent)
        self.setStyleSheet("QGroupBox { margin-top: 6px; }")
        outer = QVBoxLayout(self)
        outer.setSpacing(5)
        outer.setContentsMargins(6, 8, 6, 6)

        row1 = QHBoxLayout()
        row1.setSpacing(6)
        self.format_combo = QComboBox()
        self.format_combo.addItems(list(IMAGE_FORMATS.keys()))
        self.format_combo.setToolTip("Output image file format.")
        self.dpi_combo = QComboBox()
        self.dpi_combo.setEditable(True)
        self.dpi_combo.addItems(["72", "96", "150", "200", "300", "400", "600", "1200"])
        self.dpi_combo.setCurrentText("300")
        self.dpi_combo.setValidator(QIntValidator(1, 10000, self))
        self.dpi_combo.setToolTip(
            "Rendering resolution (DPI). Embedded in the saved file's metadata."
        )
        row1.addWidget(QLabel("Format:"))
        row1.addWidget(self.format_combo)
        row1.addWidget(QLabel("DPI:"))
        row1.addWidget(self.dpi_combo)
        outer.addLayout(row1)

        row2 = QHBoxLayout()
        row2.setSpacing(6)
        self.color_combo = QComboBox()
        self.color_combo.addItems(list(COLOR_MODES.keys()))
        self.color_combo.setToolTip("Color / Grayscale / Monochrome output.")
        row2.addWidget(QLabel("Color mode:"))
        row2.addWidget(self.color_combo)
        row2.addStretch()
        outer.addLayout(row2)

        self.quality_row = QWidget()
        ql = QHBoxLayout(self.quality_row)
        ql.setContentsMargins(0, 0, 0, 0)
        self.quality_spin = QSpinBox()
        self.quality_spin.setRange(1, 100)
        self.quality_spin.setValue(90)
        self.quality_spin.setSuffix(" %")
        ql.addWidget(QLabel("Quality (JPEG/WEBP):"))
        ql.addWidget(self.quality_spin)
        ql.addStretch()
        outer.addWidget(self.quality_row)

        self.png_row = QWidget()
        pl = QHBoxLayout(self.png_row)
        pl.setContentsMargins(0, 0, 0, 0)
        self.png_level_spin = QSpinBox()
        self.png_level_spin.setRange(0, 9)
        self.png_level_spin.setValue(6)
        pl.addWidget(QLabel("PNG compression (0-9):"))
        pl.addWidget(self.png_level_spin)
        pl.addStretch()
        outer.addWidget(self.png_row)

        self.tiff_row = QWidget()
        tl = QHBoxLayout(self.tiff_row)
        tl.setContentsMargins(0, 0, 0, 0)
        self.tiff_compression_combo = QComboBox()
        self.tiff_compression_combo.addItems(list(TIFF_COMPRESSIONS.keys()))
        self.tiff_compression_combo.setCurrentText("LZW")
        self.tiff_compression_combo.setToolTip("How TIFF pixel data is compressed.")
        tl.addWidget(QLabel("TIFF compression:"))
        tl.addWidget(self.tiff_compression_combo)
        tl.addStretch()
        outer.addWidget(self.tiff_row)

        self.resolution_unit_row = QWidget()
        rl = QHBoxLayout(self.resolution_unit_row)
        rl.setContentsMargins(0, 0, 0, 0)
        self.resolution_unit_combo = QComboBox()
        self.resolution_unit_combo.addItems(list(RESOLUTION_UNITS.keys()))
        rl.addWidget(QLabel("Resolution unit:"))
        rl.addWidget(self.resolution_unit_combo)
        rl.addStretch()
        outer.addWidget(self.resolution_unit_row)

        self.multipage_row = QWidget()
        ml = QHBoxLayout(self.multipage_row)
        ml.setContentsMargins(0, 0, 0, 0)
        self.multipage_checkbox = QCheckBox("Save all pages into one multi-page TIFF")
        ml.addWidget(self.multipage_checkbox)
        outer.addWidget(self.multipage_row)

        self.output_row = QWidget()
        ol = QHBoxLayout(self.output_row)
        ol.setContentsMargins(0, 0, 0, 0)
        self.custom_output_checkbox = QCheckBox("Save to custom folder:")
        self.custom_output_edit = QLineEdit()
        self.custom_output_edit.setEnabled(False)
        self.custom_output_browse_btn = QPushButton("Browse...")
        self.custom_output_browse_btn.setEnabled(False)
        self.custom_output_checkbox.toggled.connect(self.custom_output_edit.setEnabled)
        self.custom_output_checkbox.toggled.connect(self.custom_output_browse_btn.setEnabled)
        self.custom_output_browse_btn.clicked.connect(self._browse_output_folder)
        ol.addWidget(self.custom_output_checkbox)
        ol.addWidget(self.custom_output_edit, 1)
        ol.addWidget(self.custom_output_browse_btn)
        outer.addWidget(self.output_row)

        hint = QLabel("Default: images are saved next to the source PDF, in a folder named after it.")
        hint.setObjectName("hintLabel")
        hint.setWordWrap(True)
        outer.addWidget(hint)
        self.custom_output_browse_btn.setToolTip(
            "Enable the custom folder option and choose where images are saved"
        )
        self.format_combo.currentTextChanged.connect(self._update_visible_fields)
        self.tiff_compression_combo.currentTextChanged.connect(self._sync_color_mode)
        self._update_visible_fields(self.format_combo.currentText())

    def bind_panel_shortcuts(self, panel):
        """Panel-scoped shortcut for the custom output-folder browser."""
        from .ui.base import bind_shortcut

        def _browse_custom():
            self.custom_output_checkbox.setChecked(True)
            self._browse_output_folder()

        bind_shortcut(panel, "Ctrl+Shift+D", _browse_custom,
                      target=self.custom_output_browse_btn)

    def _browse_output_folder(self):
        folder = QFileDialog.getExistingDirectory(self, "Select Output Folder")
        if folder:
            self.custom_output_edit.setText(folder)

    def _sync_color_mode(self, text):
        if self.format_combo.currentText() != "TIFF":
            return
        if TIFF_COMPRESSIONS.get(text) == "group4":
            idx = self.color_combo.findText("Monochrome (B/W, dithered)")
            if idx != -1:
                self.color_combo.setCurrentIndex(idx)
            self.color_combo.setEnabled(False)
        else:
            self.color_combo.setEnabled(True)

    def _update_visible_fields(self, fmt):
        self.quality_row.setVisible(fmt in ("JPEG", "WEBP"))
        self.png_row.setVisible(fmt == "PNG")
        self.tiff_row.setVisible(fmt == "TIFF")
        self.resolution_unit_row.setVisible(fmt == "TIFF")
        self.multipage_row.setVisible(fmt == "TIFF")
        if fmt == "TIFF":
            self._sync_color_mode(self.tiff_compression_combo.currentText())
        else:
            self.color_combo.setEnabled(True)
        self.layout().activate()
        self.updateGeometry()
        self.contentSizeChanged.emit()

    def get_settings(self) -> dict:
        return {
            "image_format": self.format_combo.currentText(),
            "dpi_text": self.dpi_combo.currentText().strip(),
            "color_mode": self.color_combo.currentText(),
            "jpeg_quality": self.quality_spin.value(),
            "webp_quality": self.quality_spin.value(),
            "png_compress_level": self.png_level_spin.value(),
            "tiff_compression": self.tiff_compression_combo.currentText(),
            "resolution_unit": self.resolution_unit_combo.currentText(),
            "multi_page_tiff": (
                self.multipage_checkbox.isChecked()
                and self.format_combo.currentText() == "TIFF"
            ),
            "output_folder": (
                self.custom_output_edit.text().strip()
                if self.custom_output_checkbox.isChecked()
                else None
            ),
        }


# ---------------------------------------------------------------------------
# OCR options (engine + tesseract path + languages)
# ---------------------------------------------------------------------------

class OcrOptionsWidget(QGroupBox):
    """Engine selector, Tesseract path and multi-language picker."""

    def __init__(self, title: str = "OCR Settings", parent=None):
        super().__init__(title, parent)
        lay = QVBoxLayout(self)
        lay.setSpacing(5)
        lay.setContentsMargins(6, 8, 6, 6)

        from .ocr import ENGINE_CHOICES

        r1 = QHBoxLayout()
        self.engine_combo = QComboBox()
        for key, label in ENGINE_CHOICES:
            self.engine_combo.addItem(label, key)
        self.engine_combo.setToolTip(
            "Recognition engine.\n"
            "PaddleOCR and Pix2Text are optional installs (pip install paddleocr / pix2text); "
            "the tool falls back to Tesseract when they are missing."
        )
        r1.addWidget(QLabel("Engine:"))
        r1.addWidget(self.engine_combo, 1)
        lay.addLayout(r1)

        self.tess_row = QWidget()
        tl = QHBoxLayout(self.tess_row)
        tl.setContentsMargins(0, 0, 0, 0)
        self.tesseract_edit = QLineEdit()
        if os.name == "nt":
            for p in (
                "C:/Program Files/Tesseract-OCR/tesseract.exe",
                "C:/Program Files (x86)/Tesseract-OCR/tesseract.exe",
            ):
                if os.path.exists(p):
                    self.tesseract_edit.setText(p)
                    break
        self.tesseract_edit.setPlaceholderText("Path to tesseract (leave blank if on PATH)")
        self.tesseract_browse = QPushButton("Browse...")
        self.tesseract_browse.setProperty("secondary", True)
        self.tesseract_browse.setToolTip("Browse for the tesseract executable")
        self.tesseract_browse.clicked.connect(self._browse_tesseract)
        tl.addWidget(QLabel("Tesseract:"))
        tl.addWidget(self.tesseract_edit, 1)
        tl.addWidget(self.tesseract_browse)
        lay.addWidget(self.tess_row)

        self.auto_lang = QCheckBox(
            "Auto-detect language (recommended - handles any mix of languages)"
        )
        self.auto_lang.setChecked(True)
        self.auto_lang.setToolTip(
            "Automatically detects the document's languages from its text "
            "and, for scanned pages, from the page image (Tesseract OSD). "
            "Mixed-language documents are supported.\n"
            "Uncheck to choose the language(s) manually below."
        )
        lay.addWidget(self.auto_lang)

        r2 = QHBoxLayout()
        self.lang_combo = CheckableComboBox()
        self.lang_combo.setToolTip(
            "Languages used for recognition (only used when auto-detect is off)"
        )
        self.refresh_btn = QPushButton("Refresh")
        self.refresh_btn.setProperty("secondary", True)
        self.refresh_btn.setToolTip("Reload the languages installed in the engine")
        self.refresh_btn.clicked.connect(self.refresh_languages)
        r2.addWidget(QLabel("Language(s):"))
        r2.addWidget(self.lang_combo, 1)
        r2.addWidget(self.refresh_btn)
        lay.addLayout(r2)

        self.engine_combo.currentIndexChanged.connect(self._engine_changed)
        self.auto_lang.toggled.connect(self._auto_changed)
        self._auto_changed(self.auto_lang.isChecked())
        self.refresh_languages(silent=True)

    def _auto_changed(self, checked: bool):
        self.lang_combo.setEnabled(not checked)
        self.refresh_btn.setEnabled(not checked)

    def bind_panel_shortcuts(self, panel):
        """Panel-scoped shortcuts shared by every OCR-using tool."""
        from .ui.base import bind_shortcut

        bind_shortcut(panel, "F5", lambda: self.refresh_languages(),
                      target=self.refresh_btn)
        bind_shortcut(panel, "Ctrl+Shift+T", self._browse_tesseract,
                      target=self.tesseract_browse)

    def _browse_tesseract(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Select tesseract executable", "",
            "Executables (tesseract.exe tesseract);;All Files (*)",
        )
        if path:
            self.tesseract_edit.setText(path)

    def engine(self) -> str:
        return self.engine_combo.currentData()

    def languages(self) -> list[str]:
        if self.auto_lang.isChecked():
            return ["auto"]
        return self.lang_combo.current_checked() or ["eng"]

    def tesseract_path(self) -> Optional[str]:
        return self.tesseract_edit.text().strip() or None

    def _engine_changed(self, _idx: int):
        self.tess_row.setVisible(self.engine() == "tesseract")

    def refresh_languages(self, silent: bool = False):
        from .ocr import ENGINE_TESSERACT, engine_available

        engine = self.engine()
        codes: list[str] = []
        if engine == ENGINE_TESSERACT:
            ok, reason = engine_available(ENGINE_TESSERACT, self.tesseract_path())
            if ok:
                from .ocr import TesseractEngine

                try:
                    codes = TesseractEngine.list_languages(self.tesseract_path())
                except Exception:
                    codes = []
            if not codes:
                codes = ["eng", "deu", "fra", "spa"]
                if not silent and ok is False:
                    # not fatal: fall back to defaults
                    pass
        else:
            from .ocr import ENGINES

            cls = ENGINES.get(engine)
            if cls:
                codes = cls.list_languages()
        current = self.lang_combo.current_checked()
        self.lang_combo.add_items(codes, default_checked=current or ["eng"])
