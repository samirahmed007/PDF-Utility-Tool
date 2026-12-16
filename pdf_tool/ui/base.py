"""Panel base class and background-job plumbing."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable, Optional

from PyQt5.QtCore import QThread, pyqtSignal
from PyQt5.QtWidgets import QVBoxLayout, QWidget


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

    def __init__(self, main_window, parent=None):
        super().__init__(parent)
        self.main = main_window
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(10, 10, 10, 10)
        self._layout.setSpacing(8)
        self._build()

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
