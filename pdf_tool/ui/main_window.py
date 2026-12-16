"""Main window: sidebar navigation + stacked feature panels + job runner."""

from __future__ import annotations

import os

from PyQt5.QtCore import Qt, QTimer
from PyQt5.QtGui import QIcon, QKeySequence
from PyQt5.QtWidgets import (
    QAction,
    QApplication,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QProgressBar,
    QShortcut,
    QSplitter,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from .. import APP_TITLE, DEVELOPER, __version__
from ..themes import THEMES
from .base import Job, OpWorker, summarize_result
from .panels_convert import (
    CompressPanel,
    DocxPanel,
    HtmlPanel,
    MetadataPanel,
    ReportPanel,
    SearchableOcrPanel,
    SecurityPanel,
)
from .panels_edit import (
    DeletePanel,
    InsertPanel,
    LabelsPanel,
    ReorderPanel,
    RotatePanel,
    SetPageBoxesPanel,
    TrimPanel,
    WatermarkPanel,
)
from .panels_organize import (
    ExtractBatchPanel,
    ExtractSinglePanel,
    MergePanel,
    SplitPanel,
)
from .preview import PdfPreviewPanel

#: (sidebar category, panel class)
NAVIGATION = [
    ("ORGANIZE", [
        SplitPanel,
        MergePanel,
        ExtractSinglePanel,
        ExtractBatchPanel,
    ]),
    ("EDIT PAGES", [
        TrimPanel,
        RotatePanel,
        DeletePanel,
        ReorderPanel,
        InsertPanel,
        LabelsPanel,
        SetPageBoxesPanel,
        WatermarkPanel,
    ]),
    ("CONVERT", [
        DocxPanel,
        HtmlPanel,
        SearchableOcrPanel,
    ]),
    ("TOOLS", [
        ReportPanel,
        MetadataPanel,
        SecurityPanel,
        CompressPanel,
    ]),
]


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(APP_TITLE)
        self.resize(1360, 840)
        self.setMinimumSize(1020, 640)
        try:
            from .. import resource_path

            self.setWindowIcon(QIcon(resource_path("utility_files/pdf_utility_tool.ico")))
        except Exception:
            pass

        self._worker: OpWorker | None = None
        self._panels = {}
        #: When True, message boxes are suppressed (used by automated tests).
        self.silent = False
        self._build_ui()
        self._init_menu()
        self._init_shortcuts()
        self.set_theme("Default")

    # ------------------------------------------------------------------ UI
    def _build_ui(self):
        central = QWidget()
        self.setCentralWidget(central)
        root = QVBoxLayout(central)
        root.setContentsMargins(12, 10, 12, 8)
        root.setSpacing(8)

        # Header
        header = QHBoxLayout()
        title = QLabel(f"{APP_TITLE.split(' v')[0]}")
        title.setObjectName("appTitle")
        chip = QLabel(f"v{__version__}")
        chip.setObjectName("versionChip")
        header.addWidget(title)
        header.addWidget(chip)
        header.addStretch()
        sub = QLabel("Professional PDF toolkit")
        sub.setObjectName("hintLabel")
        header.addWidget(sub)
        self.sidebar_toggle = QPushButton("\u2630 Tools")
        self.sidebar_toggle.setCheckable(True)
        self.sidebar_toggle.setChecked(True)
        self.sidebar_toggle.setToolTip("Show or hide the tools sidebar (F9)")
        self.sidebar_toggle.toggled.connect(self._toggle_sidebar)
        header.addWidget(self.sidebar_toggle)
        self.preview_toggle = QPushButton("\u25c9 Preview")
        self.preview_toggle.setCheckable(True)
        self.preview_toggle.setChecked(True)
        self.preview_toggle.setToolTip("Show or hide the PDF document preview (F10)")
        self.preview_toggle.toggled.connect(self._toggle_preview)
        header.addWidget(self.preview_toggle)
        root.addLayout(header)

        # Body: [tools sidebar | workspace | PDF preview] in a splitter
        body = QHBoxLayout()
        body.setSpacing(0)

        self.splitter = QSplitter(Qt.Horizontal)
        self.splitter.setChildrenCollapsible(False)

        self.sidebar = QListWidget()
        self.sidebar.setObjectName("sidebar")
        self.sidebar.setMinimumWidth(170)
        self.sidebar.setMaximumWidth(340)
        self.splitter.addWidget(self.sidebar)

        self.stack = QStackedWidget()
        self.splitter.addWidget(self.stack)

        self.preview = PdfPreviewPanel()
        self.splitter.addWidget(self.preview)

        self.splitter.setStretchFactor(0, 0)
        self.splitter.setStretchFactor(1, 1)
        self.splitter.setStretchFactor(2, 0)
        self.splitter.setCollapsible(0, True)
        self.splitter.setCollapsible(1, False)
        self.splitter.setCollapsible(2, True)
        self.splitter.setSizes([220, 700, 420])
        body.addWidget(self.splitter)
        root.addLayout(body, 1)

        # Populate navigation - every tool gets a dedicated jump shortcut:
        # Alt+1..Alt+9 for the first nine, Ctrl+Alt+1..Ctrl+Alt+9 for the rest.
        panel_index = 0
        for category, panel_classes in NAVIGATION:
            header_item = QListWidgetItem(category)
            header_item.setFlags(Qt.NoItemFlags)
            header_item.setData(Qt.UserRole, "header")
            self.sidebar.addItem(header_item)
            for cls in panel_classes:
                panel_index += 1
                seq = (f"Alt+{panel_index}" if panel_index <= 9
                       else f"Ctrl+Alt+{panel_index - 9}")
                cls.shortcut = seq  # shown in the panel header badge
                item = QListWidgetItem(cls.name)
                item.setData(Qt.UserRole, "panel")
                item.setData(Qt.UserRole + 1, cls.__name__)
                item.setToolTip(f"{cls.name} - jump here with {seq}")
                self.sidebar.addItem(item)
                panel = cls(self)
                self._panels[cls.__name__] = panel
                self.stack.addWidget(panel)
                QShortcut(QKeySequence(seq), self,
                          activated=lambda c=cls.__name__: self._jump_named(c))
        self.sidebar.currentRowChanged.connect(self._nav_changed)

        # Footer: process + progress + status
        footer = QHBoxLayout()
        footer.setSpacing(8)
        self.process_btn = QPushButton("Process")
        self.process_btn.setToolTip("Run the selected operation (Ctrl+Enter)")
        self.process_btn.setMinimumWidth(140)
        self.process_btn.clicked.connect(self.run_current)
        self.exit_btn = QPushButton("Exit")
        self.exit_btn.setProperty("secondary", True)
        self.exit_btn.setToolTip("Exit the application (Alt+F4)")
        self.exit_btn.clicked.connect(self.close)
        footer.addWidget(self.process_btn)
        footer.addWidget(self.exit_btn)

        self.progress = QProgressBar()
        self.progress.setRange(0, 1)
        self.progress.setValue(0)
        self.progress.setMinimumWidth(220)
        self.progress.hide()
        footer.addWidget(self.progress, 1)

        self.status = QLabel("Ready")
        self.status.setObjectName("statusLabel")
        self.status.setMinimumWidth(200)
        footer.addWidget(self.status)
        root.addLayout(footer)

        # Select the first feature panel (row 0 is a category header).
        self.sidebar.setCurrentRow(1)

    def _nav_changed(self, row: int):
        if row < 0:
            return
        item = self.sidebar.item(row)
        if item is None or item.data(Qt.UserRole) != "panel":
            # re-select the active panel when a header is clicked
            current = self.stack.currentWidget()
            for i in range(self.sidebar.count()):
                if (self.sidebar.item(i).data(Qt.UserRole + 1)
                        and self._panels.get(self.sidebar.item(i).data(Qt.UserRole + 1)) is current):
                    QTimer.singleShot(0, lambda i=i: self.sidebar.setCurrentRow(i))
                    return
            return
        panel = self._panels.get(item.data(Qt.UserRole + 1))
        if panel is not None:
            self.stack.setCurrentWidget(panel)
            self.status.setText(f"{panel.name} - ready")
            self._sync_preview(panel)

    def current_panel(self):
        return self.stack.currentWidget()

    # ---------------------------------------------------------------- menu
    def _init_menu(self):
        menubar = self.menuBar()

        file_menu = menubar.addMenu("&File")
        open_act = QAction("Open Input PDF...", self)
        open_act.setShortcut(QKeySequence("Ctrl+O"))
        open_act.triggered.connect(self._open_input)
        file_menu.addAction(open_act)
        file_menu.addSeparator()
        exit_act = QAction("Exit", self)
        exit_act.setShortcut(QKeySequence("Alt+F4"))
        exit_act.triggered.connect(self.close)
        file_menu.addAction(exit_act)

        view_menu = menubar.addMenu("&View")
        theme_menu = view_menu.addMenu("Theme")
        self._theme_actions = {}
        for name in THEMES:
            act = QAction(f"{name} Theme", self)
            act.triggered.connect(lambda _c, n=name: self.set_theme(n))
            theme_menu.addAction(act)
            self._theme_actions[name] = act

        help_menu = menubar.addMenu("&Help")
        docs_act = QAction("Help", self)
        docs_act.setShortcut(QKeySequence("F1"))
        docs_act.triggered.connect(self.show_help)
        about_act = QAction("About", self)
        about_act.triggered.connect(self.show_about)
        help_menu.addAction(docs_act)
        help_menu.addAction(about_act)

    def _init_shortcuts(self):
        QShortcut(QKeySequence("Ctrl+Return"), self, activated=self.run_current)
        QShortcut(QKeySequence("Ctrl+Enter"), self, activated=self.run_current)
        QShortcut(QKeySequence("F9"), self,
                  activated=lambda: self.sidebar_toggle.toggle())
        QShortcut(QKeySequence("F10"), self,
                  activated=lambda: self.preview_toggle.toggle())

    # -- collapsible panels ----------------------------------------------
    def _toggle_sidebar(self, on: bool):
        sizes = self.splitter.sizes()
        if on:
            if getattr(self, "_sidebar_prev", None):
                sizes[0] = self._sidebar_prev
            else:
                sizes[0] = 220
        else:
            self._sidebar_prev = sizes[0] or 220
            sizes[0] = 0
        self.splitter.setSizes(sizes)

    def _toggle_preview(self, on: bool):
        sizes = self.splitter.sizes()
        if on:
            if getattr(self, "_preview_prev", None):
                sizes[2] = self._preview_prev
            else:
                sizes[2] = 420
        else:
            self._preview_prev = sizes[2] or 420
            sizes[2] = 0
        self.splitter.setSizes(sizes)

    def _sync_preview(self, panel):
        """Load the panel's current input file into the preview pane."""
        path = ""
        try:
            if getattr(panel, "uses_input", True):
                path = panel.input_path() or ""
            if not path:
                fl = getattr(panel, "file_list", None)
                if fl is not None and fl.count():
                    path = fl.item(0).text()
        except Exception:
            path = ""
        self.preview.load(path)

    def _jump_named(self, class_name: str):
        """Select the panel with the given class name (jump shortcut)."""
        if not self.sidebar_toggle.isChecked():
            self.sidebar_toggle.setChecked(True)   # reveal the sidebar first
        for i in range(self.sidebar.count()):
            item = self.sidebar.item(i)
            if item.data(Qt.UserRole + 1) == class_name:
                self.sidebar.setCurrentRow(i)
                return

    def set_theme(self, name: str):
        self.setStyleSheet(THEMES.get(name, THEMES["Default"]))
        self._current_theme = name
        for n, act in self._theme_actions.items():
            act.setChecked(n == name)

    # ------------------------------------------------------------ drag/drop
    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event):
        paths = [str(u.toLocalFile()) for u in event.mimeData().urls()
                 if u.toLocalFile()]
        if not paths:
            return
        panel = self.current_panel()
        # panels with a file list handle drops themselves; route single files
        if hasattr(panel, "file_list") and panel.file_list.acceptDrops():
            return
        if hasattr(panel, "set_input_path"):
            panel.set_input_path(paths[0])

    def _open_input(self):
        path, _ = QFileDialog.getOpenFileName(self, "Open Input PDF", "",
                                              "PDF Files (*.pdf)")
        if path:
            panel = self.current_panel()
            if hasattr(panel, "set_input_path"):
                panel.set_input_path(path)

    # ------------------------------------------------------------ job run
    def run_current(self):
        if self._worker is not None and self._worker.isRunning():
            return
        panel = self.current_panel()
        try:
            job = panel.collect_job()
        except ValueError as exc:
            self.status.setText("Invalid input")
            self._alert("warning", "Input Error", str(exc))
            return
        except Exception as exc:
            self.status.setText("Error")
            self._alert("critical", "Error", str(exc))
            return

        self._start_job(job, panel)

    def _start_job(self, job: Job, panel):
        self.progress.setRange(0, 0)  # busy indicator until first progress
        self.progress.setValue(0)
        self.progress.show()
        self.process_btn.setEnabled(False)
        self.sidebar.setEnabled(False)
        self.status.setText(f"Running: {job.title}...")

        worker = OpWorker(job, self)
        worker.progress.connect(self._on_progress)
        worker.status.connect(self.status.setText)
        worker.done.connect(lambda result: self._on_done(job, panel, result))
        worker.failed.connect(lambda msg: self._on_failed(job, panel, msg))
        self._worker = worker
        worker.start()

    def _on_progress(self, done: int, total: int):
        if total > 0:
            self.progress.setRange(0, total)
            self.progress.setValue(min(done, total))
        else:
            self.progress.setRange(0, 0)

    def _finish_ui(self):
        self.progress.hide()
        self.process_btn.setEnabled(True)
        self.sidebar.setEnabled(True)

    def _on_done(self, job: Job, panel, result):
        self._finish_ui()
        try:
            panel.on_finished(result if isinstance(result, dict) else {})
        except Exception:
            pass
        self.status.setText(f"{job.title} finished")
        self._alert("information", job.success_title, summarize_result(result))

    def _on_failed(self, job: Job, panel, message: str):
        self._finish_ui()
        try:
            panel.on_failed(message)
        except Exception:
            pass
        self.status.setText(f"{job.title} failed")
        self._alert("critical", f"{job.title} failed", message)

    # ------------------------------------------------------------- dialogs
    def _alert(self, kind: str, title: str, message: str):
        if self.silent:
            return
        getattr(QMessageBox, kind)(self, title, message)

    def show_help(self):
        from .help_dialog import show_help_dialog

        show_help_dialog(self)

    def show_about(self):
        from .help_dialog import show_about_dialog

        show_about_dialog(self)
