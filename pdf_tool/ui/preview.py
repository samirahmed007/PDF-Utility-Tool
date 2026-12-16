"""Right-side PDF document previewer (Acrobat reader-style).

Features: continuous page rendering (lazy), thumbnail strip, page
navigation, zoom in/out with fit-width/fit-page, text search with hit
navigation and on-page highlights, and dedicated keyboard shortcuts.
The panel itself is placed in a collapsible splitter by the main window.
"""

from __future__ import annotations

import os
from typing import Optional

import pymupdf as fitz
from PyQt5.QtCore import Qt, QRectF, pyqtSignal
from PyQt5.QtGui import QColor, QImage, QPainter, QKeySequence, QPixmap
from PyQt5.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QScrollArea,
    QShortcut,
    QSpinBox,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

PAGE_MARGIN = 14          # px between rendered pages
MIN_ZOOM, MAX_ZOOM = 0.15, 6.0


class _PageLabel(QLabel):
    """One rendered page inside the scroll area."""

    def __init__(self, pno: int):
        super().__init__()
        self.pno = pno
        self.rendered_zoom = 0.0
        self.setAlignment(Qt.AlignCenter)
        self.setMinimumSize(50, 50)
        self.setStyleSheet(
            "background:#9ca3af; border:1px solid #6b7280; color:#374151;"
        )


class PdfPreviewPanel(QWidget):
    """Document preview with thumbnails, navigation, zoom and search."""

    documentLoaded = pyqtSignal(str, int)     # path, page count

    def __init__(self, parent=None):
        super().__init__(parent)
        self._doc: Optional[fitz.Document] = None
        self._path = ""
        self._zoom = 1.0
        self._fit_mode = "width"              # width | page | none
        self._current_page = 0                # 0-based top visible page
        self._hits: list[tuple[int, fitz.Rect]] = []
        self._hit_index = -1
        self._searching = False
        self._build_ui()
        self._bind_shortcuts()

    # ------------------------------------------------------------------ UI
    def _build_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(6, 6, 6, 6)
        root.setSpacing(6)

        # --- toolbar row 1: navigation -----------------------------------
        nav = QHBoxLayout()
        nav.setSpacing(4)
        self.collapse_btn = QPushButton("▶")   # used by main window? kept for API
        self.collapse_btn.setVisible(False)

        self.prev_btn = QPushButton("◀")
        self.prev_btn.setToolTip("Previous page (PageUp)")
        self.prev_btn.setFixedWidth(28)
        self.prev_btn.clicked.connect(lambda: self.goto_page(self._current_page))
        self.next_btn = QPushButton("▶")
        self.next_btn.setToolTip("Next page (PageDown)")
        self.next_btn.setFixedWidth(28)
        self.next_btn.clicked.connect(lambda: self.goto_page(self._current_page + 2))
        self.page_spin = QSpinBox()
        self.page_spin.setRange(1, 1)
        self.page_spin.setToolTip("Current page - type a number to jump")
        self.page_spin.valueChanged.connect(self._page_spin_changed)
        self.total_label = QLabel("/ 0")
        self.total_label.setObjectName("hintLabel")

        nav.addWidget(self.prev_btn)
        nav.addWidget(self.page_spin)
        nav.addWidget(self.total_label)
        nav.addWidget(self.next_btn)
        nav.addSpacing(8)

        self.zoom_out_btn = QPushButton("−")
        self.zoom_out_btn.setToolTip("Zoom out (Ctrl+-)")
        self.zoom_out_btn.setFixedWidth(26)
        self.zoom_out_btn.clicked.connect(self.zoom_out)
        self.zoom_label = QLabel("100%")
        self.zoom_label.setMinimumWidth(44)
        self.zoom_label.setAlignment(Qt.AlignCenter)
        self.zoom_in_btn = QPushButton("+")
        self.zoom_in_btn.setToolTip("Zoom in (Ctrl+=)")
        self.zoom_in_btn.setFixedWidth(26)
        self.zoom_in_btn.clicked.connect(self.zoom_in)
        self.fit_btn = QPushButton("Fit")
        self.fit_btn.setToolTip("Fit width / fit page (Ctrl+0 cycles)")
        self.fit_btn.clicked.connect(self._cycle_fit)
        for w in (self.zoom_out_btn, self.zoom_label, self.zoom_in_btn, self.fit_btn):
            nav.addWidget(w)
        nav.addStretch(1)

        # --- search --------------------------------------------------------
        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText("Find in document (Ctrl+F)")
        self.search_edit.setClearButtonEnabled(True)
        self.search_edit.returnPressed.connect(self._search_from_box)
        self.search_prev = QPushButton("▲")
        self.search_prev.setToolTip("Previous match (Shift+Enter)")
        self.search_prev.setFixedWidth(24)
        self.search_prev.clicked.connect(self.prev_hit)
        self.search_next = QPushButton("▼")
        self.search_next.setToolTip("Next match (Enter)")
        self.search_next.setFixedWidth(24)
        self.search_next.clicked.connect(self.next_hit)
        self.hits_label = QLabel("")
        self.hits_label.setObjectName("hintLabel")
        nav.addWidget(self.search_edit, 2)
        nav.addWidget(self.search_prev)
        nav.addWidget(self.search_next)
        nav.addWidget(self.hits_label)
        root.addLayout(nav)

        # --- body: thumbnails | pages -------------------------------------
        body = QSplitter(Qt.Horizontal)
        body.setChildrenCollapsible(False)

        self.thumbs = QListWidget()
        self.thumbs.setFixedWidth(96)
        self.thumbs.setIconSize(QPixmap(76, 100).size())
        self.thumbs.setToolTip("Page thumbnails - click to jump")
        self.thumbs.currentRowChanged.connect(self._thumb_selected)
        body.addWidget(self.thumbs)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setAlignment(Qt.AlignHCenter | Qt.AlignTop)
        self.scroll.verticalScrollBar().valueChanged.connect(
            lambda _v: self._render_visible())
        self._pages_widget = QWidget()
        self._pages_layout = QVBoxLayout(self._pages_widget)
        self._pages_layout.setContentsMargins(8, 8, 8, 8)
        self._pages_layout.setSpacing(PAGE_MARGIN)
        self._pages_layout.addStretch(1)
        self.scroll.setWidget(self._pages_widget)
        body.addWidget(self.scroll)
        body.setStretchFactor(0, 0)
        body.setStretchFactor(1, 1)
        root.addWidget(body, 1)

        # --- status --------------------------------------------------------
        self.status_label = QLabel("No document")
        self.status_label.setObjectName("hintLabel")
        root.addWidget(self.status_label)

        self._page_labels: list[_PageLabel] = []

    def _bind_shortcuts(self):
        def bind(seq, slot, tip=None):
            QShortcut(QKeySequence(seq), self, activated=slot,
                      context=Qt.WidgetWithChildrenShortcut)

        bind("PageUp", self.prev_page)
        bind("PageDown", self.next_page)
        bind("Ctrl+=", self.zoom_in)
        bind("Ctrl++", self.zoom_in)
        bind("Ctrl+-", self.zoom_out)
        bind("Ctrl+0", self.fit_width)
        bind("Ctrl+F", self.focus_search)
        bind("F3", self.next_hit)
        bind("Shift+F3", self.prev_hit)

    # ------------------------------------------------------------ documents
    def load(self, path: str):
        """Load (or reload) a PDF; empty path clears the preview."""
        path = (path or "").strip()
        if not path or not os.path.isfile(path) or not path.lower().endswith(".pdf"):
            if path and not path.lower().endswith(".pdf"):
                self.clear()
                self.status_label.setText(f"Not a PDF: {os.path.basename(path)}")
            else:
                self.clear()
            return
        if path == self._path and self._doc is not None:
            return
        self.clear(keep_path=True)
        try:
            self._doc = fitz.open(path)
        except Exception as exc:
            self.status_label.setText(f"Cannot open PDF: {exc}")
            return
        self._path = path
        n = len(self._doc)
        self.page_spin.setRange(1, max(1, n))
        self.total_label.setText(f"/ {n}")
        self.status_label.setText(
            f"{os.path.basename(path)} - {n} page(s)"
        )
        self._build_page_labels(n)
        self._build_thumbs()
        self._zoom = 1.0
        self._fit_mode = "width"
        self._current_page = 0
        self._render_visible()
        self._apply_fit()
        self.documentLoaded.emit(path, n)

    def clear(self, keep_path: bool = False):
        for lab in self._page_labels:
            lab.setParent(None)
            lab.deleteLater()
        self._page_labels = []
        self.thumbs.clear()
        if self._doc is not None:
            try:
                self._doc.close()
            except Exception:
                pass
        self._doc = None
        if not keep_path:
            self._path = ""
        self._hits = []
        self._hit_index = -1
        self.hits_label.setText("")
        self.page_spin.setValue(1)
        self.page_spin.setRange(1, 1)
        self.total_label.setText("/ 0")
        if not keep_path:
            self.status_label.setText("No document")

    @property
    def path(self) -> str:
        return self._path

    @property
    def page_count(self) -> int:
        return len(self._doc) if self._doc is not None else 0

    def _build_page_labels(self, n: int):
        for i in range(n):
            lab = _PageLabel(i)
            lab.setMinimumHeight(120)
            self._pages_layout.insertWidget(i, lab)
            self._page_labels.append(lab)

    def _build_thumbs(self):
        self.thumbs.clear()
        if self._doc is None:
            return
        for i in range(len(self._doc)):
            item = QListWidgetItem(f"Page {i + 1}")
            item.setData(Qt.UserRole, i)
            self.thumbs.addItem(item)
        self.thumbs.setCurrentRow(0)

    # ------------------------------------------------------------- rendering
    def _matrix(self) -> fitz.Matrix:
        return fitz.Matrix(self._zoom, self._zoom)

    def _render_page(self, pno: int):
        if self._doc is None or not (0 <= pno < len(self._page_labels)):
            return
        lab = self._page_labels[pno]
        if abs(lab.rendered_zoom - self._zoom) < 1e-6 and lab.pixmap() is not None:
            return
        try:
            page = self._doc[pno]
            pix = page.get_pixmap(matrix=self._matrix(), alpha=False)
            qimage = QImage(pix.samples, pix.width, pix.height, pix.stride,
                            QImage.Format_RGB888).copy()
            img = QPixmap.fromImage(qimage)
        except Exception:
            return
        # highlight search hits on this page
        painter = QPainter(img)
        painter.setRenderHint(QPainter.Antialiasing)
        for hpno, rect in self._hits:
            if hpno != pno:
                continue
            r = QRectF(rect.x0 * self._zoom, rect.y0 * self._zoom,
                       rect.width * self._zoom, rect.height * self._zoom)
            painter.fillRect(r, QColor(255, 230, 60, 110))
            painter.setPen(QColor(210, 160, 0))
            painter.drawRect(r)
        painter.end()
        lab.setPixmap(img)
        lab.rendered_zoom = self._zoom
        lab.setFixedSize(img.size())

    def _render_visible(self):
        if self._doc is None or not self._page_labels:
            return
        bar = self.scroll.verticalScrollBar()
        top, bottom = bar.value(), bar.value() + bar.pageStep()
        # estimate visible range from label geometries
        first, last = 0, len(self._page_labels) - 1
        for i, lab in enumerate(self._page_labels):
            geo = lab.geometry()
            if geo.bottom() >= top:
                first = i
                break
        for i in range(first, len(self._page_labels)):
            if self._page_labels[i].geometry().top() > bottom:
                last = i
                break
        lo = max(0, first - 1)
        hi = min(len(self._page_labels) - 1, last + 1)
        for i in range(lo, hi + 1):
            self._render_page(i)
        # track current page
        if first != self._current_page:
            self._current_page = first
            if self.page_spin.value() != first + 1:
                self.page_spin.blockSignals(True)
                self.page_spin.setValue(first + 1)
                self.page_spin.blockSignals(False)
            if self.thumbs.currentRow() != first:
                self.thumbs.blockSignals(True)
                self.thumbs.setCurrentRow(first)
                self.thumbs.blockSignals(False)

    # ------------------------------------------------------------- navigation
    def goto_page(self, pno1: int):
        """pno1 is 1-based."""
        if self._doc is None:
            return
        pno = max(0, min(len(self._page_labels) - 1, pno1 - 1))
        lab = self._page_labels[pno]
        self._render_page(pno)
        self.scroll.ensureWidgetVisible(lab, 0, 40)
        self._current_page = pno
        self.page_spin.blockSignals(True)
        self.page_spin.setValue(pno + 1)
        self.page_spin.blockSignals(False)
        if self.thumbs.currentRow() != pno:
            self.thumbs.blockSignals(True)
            self.thumbs.setCurrentRow(pno)
            self.thumbs.blockSignals(False)

    def _page_spin_changed(self, v: int):
        self.goto_page(v)

    def _thumb_selected(self, row: int):
        if row >= 0:
            self.goto_page(row + 1)

    def prev_page(self):
        self.goto_page(self._current_page)          # scroll to current top

    def next_page(self):
        self.goto_page(self._current_page + 2)

    # ------------------------------------------------------------------ zoom
    def zoom_in(self):
        self._zoom = min(MAX_ZOOM, self._zoom * 1.25)
        self._fit_mode = "none"
        self._after_zoom()

    def zoom_out(self):
        self._zoom = max(MIN_ZOOM, self._zoom / 1.25)
        self._fit_mode = "none"
        self._after_zoom()

    def _after_zoom(self):
        self.zoom_label.setText(f"{round(self._zoom * 100)}%")
        for lab in self._page_labels:
            lab.rendered_zoom = 0.0
            lab.clear()
        self._render_visible()

    def fit_width(self):
        self._fit_mode = "width"
        self._apply_fit()

    def fit_page(self):
        self._fit_mode = "page"
        self._apply_fit()

    def _cycle_fit(self):
        if self._fit_mode == "width":
            self.fit_page()
        else:
            self.fit_width()

    def _apply_fit(self):
        if self._doc is None or not self._doc.page_count:
            return
        page = self._doc[min(self._current_page, self._doc.page_count - 1)]
        if self._fit_mode == "width":
            avail = self.scroll.viewport().width() - 3 * PAGE_MARGIN
            if avail > 50 and page.rect.width > 0:
                self._zoom = max(MIN_ZOOM, min(MAX_ZOOM, avail / page.rect.width))
        elif self._fit_mode == "page":
            avail_w = self.scroll.viewport().width() - 3 * PAGE_MARGIN
            avail_h = self.scroll.viewport().height() - 3 * PAGE_MARGIN
            if avail_w > 50 and avail_h > 50:
                self._zoom = max(MIN_ZOOM, min(
                    MAX_ZOOM,
                    min(avail_w / page.rect.width, avail_h / page.rect.height),
                ))
        self._after_zoom()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self._fit_mode != "none":
            self._apply_fit()

    # ---------------------------------------------------------------- search
    def focus_search(self):
        self.search_edit.setFocus()
        self.search_edit.selectAll()

    def _search_from_box(self):
        self.search(self.search_edit.text())

    def search(self, query: str):
        """Find all matches of ``query`` and jump to the first one."""
        query = (query or "").strip()
        if self._doc is None:
            return
        self._hits = []
        self._hit_index = -1
        if not query:
            self.hits_label.setText("")
            for lab in self._page_labels:
                lab.rendered_zoom = 0.0
                lab.clear()
            self._render_visible()
            return
        for pno in range(len(self._doc)):
            try:
                for r in self._doc[pno].search_for(query):
                    self._hits.append((pno, r))
            except Exception:
                pass
            if len(self._hits) >= 999:
                break
        if not self._hits:
            self.hits_label.setText("No matches")
            return
        self._hit_index = -1
        self.next_hit()

    def _show_hit(self, idx: int):
        if not self._hits:
            return
        idx = idx % len(self._hits)
        self._hit_index = idx
        pno, rect = self._hits[idx]
        self.hits_label.setText(f"{idx + 1} / {len(self._hits)}")
        # invalidate render to draw the highlight
        if 0 <= pno < len(self._page_labels):
            self._page_labels[pno].rendered_zoom = 0.0
            self._page_labels[pno].clear()
        self.goto_page(pno + 1)
        self._render_page(pno)
        # scroll to the hit inside the page (approximate by fraction)
        lab = self._page_labels[pno]
        if self._doc is not None:
            page = self._doc[pno]
            frac = rect.y0 / max(1.0, page.rect.height)
            target = lab.mapTo(self._pages_widget, QRectF(0, frac * lab.height(),
                                                          1, 1).toAlignedRect().topLeft())
            bar = self.scroll.verticalScrollBar()
            bar.setValue(max(0, target.y() - 60))

    def next_hit(self):
        if self._hits:
            self._show_hit(self._hit_index + 1)

    def prev_hit(self):
        if self._hits:
            self._show_hit(self._hit_index - 1 if self._hit_index > 0
                           else len(self._hits) - 1)
