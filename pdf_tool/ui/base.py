"""Panel base class and background-job plumbing."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable, Optional

from PyQt5.QtCore import Qt, QThread, pyqtSignal
from PyQt5.QtGui import QKeySequence
from PyQt5.QtWidgets import QHBoxLayout, QLabel, QShortcut, QVBoxLayout, QWidget


def bind_shortcut(panel: QWidget, seq: str, slot: Callable,
                  target=None) -> QShortcut:
    """Bind a panel-scoped keyboard shortcut and record it in a tooltip.

    The shortcut is active while the panel (or one of its children) has
    focus, so identical keys on different panels never clash. When
    ``target`` is given, `` (seq)`` is appended to its tooltip so every
    control advertises its key.
    """
    sc = QShortcut(QKeySequence(seq), panel, activated=slot,
                   context=Qt.WidgetWithChildrenShortcut)
    if target is not None:
        tip = (target.toolTip() or "").strip()
        if seq not in tip:
            target.setToolTip(f"{tip} ({seq})" if tip else f"Shortcut: {seq}")
    return sc


@dataclass
class Job:
    """A unit of work executed by the main window's worker thread."""

    fn: Callable
    kwargs: dict
    title: str = "Operation"
    success_title: str = "Success"
    output_key: str = "output"


class OpWorker(QThread):
    """Runs a Job off the UI thread and forwards progress via signals."""

    progress = pyqtSignal(int, int)
    status = pyqtSignal(str)
    done = pyqtSignal(object)
    failed = pyqtSignal(str)

    def __init__(self, job: Job, parent=None):
        super().__init__(parent)
        self.job = job

    def run(self):  # noqa: A003 - QThread API
        import inspect

        kwargs = dict(self.job.kwargs)
        sig = inspect.signature(self.job.fn)
        if "progress" in sig.parameters:
            kwargs["progress"] = lambda d, t: self.progress.emit(int(d), int(t))
        if "status" in sig.parameters:
            kwargs["status"] = lambda s: self.status.emit(str(s))
        try:
            result = self.job.fn(**kwargs)
        except Exception as exc:  # surface everything to the UI layer
            self.failed.emit(str(exc) or exc.__class__.__name__)
        else:
            self.done.emit(result)


class BasePanel(QWidget):
    """Common behaviour for every feature panel."""

    #: sidebar label, overridden
    name = "Panel"
    #: whether the panel consumes a single input file (drag-drop routing)
    uses_input = True
    #: window-level jump shortcut (assigned by the main window)
    shortcut = ""

    def __init__(self, main_window, parent=None):
        super().__init__(parent)
        self.main = main_window
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(10, 10, 10, 10)
        self._layout.setSpacing(8)
        self._build()
        self._insert_header()
        self._bind_row_shortcuts()
        preview = getattr(main_window, "preview", None)
        if preview is not None:
            self._bind_preview(preview)

    # -- preview sync ------------------------------------------------------
    def _bind_preview(self, preview):
        """Mirror this panel's input file into the document preview pane.

        ``FileInputRow.fileChanged`` fires on every path change (typing,
        Browse, drag & drop); ``preview.load`` ignores paths that do not
        exist yet, so partial input simply clears the pane.
        """
        row = getattr(self, "input_row", None)
        if row is not None:
            row.fileChanged.connect(preview.load)
        fl = getattr(self, "file_list", None)
        if fl is not None:
            fl.currentRowChanged.connect(lambda _: self._preview_from_list(preview))
            fl.itemChanged.connect(lambda _: self._preview_from_list(preview))

    def _preview_from_list(self, preview):
        fl = getattr(self, "file_list", None)
        if fl is None:
            return
        row = fl.currentRow()
        if row < 0 and fl.count():
            row = 0
        if row >= 0:
            preview.load(fl.item(row).text())
        else:
            preview.clear()

    # -- chrome ------------------------------------------------------------
    def _insert_header(self):
        """Title row showing the tool name and its jump-shortcut badge."""
        header = QWidget()
        lay = QHBoxLayout(header)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)
        title = QLabel(self.name)
        title.setObjectName("panelTitle")
        font = title.font()
        font.setPointSize(font.pointSize() + 2)
        font.setBold(True)
        title.setFont(font)
        lay.addWidget(title)
        lay.addStretch(1)
        if self.shortcut:
            badge = QLabel(self.shortcut)
            badge.setObjectName("shortcutBadge")
            badge.setToolTip(
                f"Keyboard shortcut: press {self.shortcut} from anywhere "
                f"to jump straight to {self.name}"
            )
            lay.addWidget(badge)
        self._layout.insertWidget(0, header)

    def _bind_row_shortcuts(self):
        """Auto-bind shortcuts declared by child widgets (file/folder/output
        rows, OCR & image-export option groups)."""
        for w in self.findChildren(QWidget):
            binder = getattr(w, "bind_panel_shortcuts", None)
            if callable(binder):
                binder(self)
                continue
            seq = getattr(w, "browse_shortcut", None)
            browse = getattr(w, "_browse", None)
            btn = getattr(w, "browse_btn", None)
            if seq and callable(browse) and btn is not None:
                bind_shortcut(self, seq, browse, target=btn)

    # -- UI construction ---------------------------------------------------
    def _build(self):
        raise NotImplementedError

    # -- input handling ----------------------------------------------------
    def set_input_path(self, path: str):
        """Override when the panel owns a FileInputRow."""

    def input_path(self) -> str:
        return ""

    # -- job ---------------------------------------------------------------
    def collect_job(self) -> Job:
        """Validate inputs and return the Job to run.

        Raises ValueError with a user-facing message when invalid.
        """
        raise NotImplementedError

    def on_finished(self, result: dict):
        """Called on the UI thread with the Job's result dict."""

    def on_failed(self, message: str):
        """Called on the UI thread when the Job raised."""

    # -- helpers -----------------------------------------------------------
    @staticmethod
    def require(condition: bool, message: str):
        if not condition:
            raise ValueError(message)

    def add_stretch(self):
        self._layout.addStretch(1)


def summarize_result(result) -> str:
    """Turn a Job result dict into a friendly success message."""
    if not isinstance(result, dict):
        return str(result)
    lines = []
    out = result.get("output")
    if out:
        lines.append(str(out))
    for key, label in (
        ("pages", "Pages"),
        ("inserted", "Inserted"),
        ("deleted", "Deleted"),
        ("kept", "Kept"),
        ("files", "Files"),
        ("words", "OCR words"),
        ("ocr_pages", "OCR pages"),
        ("blocks", "Blocks"),
        ("saved_pct", "Size saved"),
        ("algorithm", "Encryption"),
    ):
        if key in result and result[key] not in (None, ""):
            val = f"{result[key]}%" if key == "saved_pct" else result[key]
            lines.append(f"{label}: {val}")
    warnings = result.get("warnings")
    if warnings:
        lines.append("")
        lines.append("Warnings:")
        lines.extend(f"  - {w}" for w in warnings[:8])
    return "\n".join(lines) if lines else "Completed."
