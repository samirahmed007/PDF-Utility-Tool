"""Offscreen UI smoke tests: navigation, validation, and job execution."""

import os
import sys
import time

import pymupdf as fitz
import pytest

pytestmark = pytest.mark.skipif(
    os.environ.get("QT_QPA_PLATFORM") not in ("offscreen", "minimal")
    and sys.platform != "linux",
    reason="UI tests run with QT_QPA_PLATFORM=offscreen",
)

from PyQt5.QtWidgets import QApplication  # noqa: E402

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))


@pytest.fixture(scope="module")
def app():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    application = QApplication.instance() or QApplication(sys.argv)
    yield application


@pytest.fixture(scope="module")
def window(app):
    from pdf_tool.ui.main_window import MainWindow

    win = MainWindow()
    win.silent = True  # never block on modal dialogs in tests
    win.show()
    yield win
    win.close()


def make_pdf(path, pages=5):
    doc = fitz.open()
    for i in range(pages):
        page = doc.new_page(width=300, height=400)
        page.insert_text((30, 50), f"Page {i + 1}", fontsize=16)
    doc.save(path)
    doc.close()
    return path


def select_panel(window, class_name):
    for i in range(window.sidebar.count()):
        item = window.sidebar.item(i)
        if item.data(0x0100 + 1) == class_name:  # Qt.UserRole + 1
            window.sidebar.setCurrentRow(i)
            return window.current_panel()
    raise AssertionError(f"panel {class_name} not found in sidebar")


# ---------------------------------------------------------------------------
# Navigation
# ---------------------------------------------------------------------------

def test_window_title_and_version(window):
    assert "4.1.0" in window.windowTitle()


def test_all_panels_navigate(window):
    from pdf_tool.ui.main_window import NAVIGATION

    total = sum(len(classes) for _cat, classes in NAVIGATION)
    assert len(window._panels) == total
    seen = set()
    for i in range(window.sidebar.count()):
        item = window.sidebar.item(i)
        if item.data(0x0100) == "panel":  # Qt.UserRole == panel
            window.sidebar.setCurrentRow(i)
            panel = window.current_panel()
            assert panel.name == item.text()
            seen.add(item.data(0x0100 + 1))
    assert len(seen) == total


def test_header_rows_not_selectable(window):
    from PyQt5.QtCore import Qt

    first = window.sidebar.item(0)
    assert first.data(0x0100) == "header"
    assert not (first.flags() & Qt.ItemIsSelectable)


def test_theme_switch(window):
    for name in ("Dark", "Light", "Default"):
        window.set_theme(name)
        assert window._current_theme == name


# ---------------------------------------------------------------------------
# Validation (collect_job errors before any file exists)
# ---------------------------------------------------------------------------

def test_split_requires_input(window):
    panel = select_panel(window, "SplitPanel")
    panel.set_input_path("")
    with pytest.raises(ValueError, match="valid input"):
        panel.collect_job()


def test_trim_panel_collects_spec(window, tmp_path):
    panel = select_panel(window, "TrimPanel")
    src = make_pdf(str(tmp_path / "in.pdf"), pages=4)
    panel.set_input_path(src)
    panel.mode_combo.setCurrentText(panel.MODE_FIXED)
    panel.width_spin.setValue(165)
    panel.height_spin.setValue(235)
    panel.unit_combo.setCurrentText("Millimeters (mm)")
    job = panel.collect_job()
    assert job.kwargs["spec"].mode == "fixed"
    assert job.kwargs["spec"].width == 165
    assert job.kwargs["output_path"].endswith("_trimmed.pdf")


def test_labels_panel_collects_after_numbering(window, tmp_path):
    panel = select_panel(window, "LabelsPanel")
    src = make_pdf(str(tmp_path / "in.pdf"), pages=100)
    panel.set_input_path(src)
    # configure the user's example
    panel.table.setRowCount(0)
    panel.add_rule()
    panel.table.item(0, 0).setText("1")
    panel.table.item(0, 1).setText("10")
    panel.table.item(0, 2).setText("")
    panel.table.item(0, 3).setText("1")
    panel.table.cellWidget(0, 4).setCurrentText("Lowercase Roman")
    panel.table.item(0, 5).setText("560")
    panel.table.cellWidget(0, 6).setCurrentText("Decimal")

    panel.update_preview()
    preview = panel.preview_label.text()
    assert "1=i" in preview          # pages 1-10 -> i..x
    assert "8=viii" in preview
    assert "100=649" in preview      # pages 11-100 -> 560..649

    job = panel.collect_job()
    rule = job.kwargs["rules"][0]
    assert rule.after_start == 560
    assert rule.style == "Lowercase Roman"


def test_labels_panel_rejects_overlap(window, tmp_path):
    from pdf_tool.labels import LabelRule, validate_rules

    rules = [LabelRule(1, 10), LabelRule(10, 20)]
    assert any("overlap" in e for e in validate_rules(rules, 100))


def test_watermark_requires_text(window, tmp_path):
    panel = select_panel(window, "WatermarkPanel")
    src = make_pdf(str(tmp_path / "in.pdf"))
    panel.set_input_path(src)
    panel.text_edit.setText("")
    with pytest.raises(ValueError, match="watermark text"):
        panel.collect_job()


def test_security_requires_password(window, tmp_path):
    panel = select_panel(window, "SecurityPanel")
    src = make_pdf(str(tmp_path / "in.pdf"))
    panel.set_input_path(src)
    panel.mode_combo.setCurrentText(panel.MODE_ENC)
    panel.user_pw.setText("")
    with pytest.raises(ValueError, match="password"):
        panel.collect_job()


def test_report_requires_folder(window):
    panel = select_panel(window, "ReportPanel")
    panel.folder_row.edit.setText("")
    with pytest.raises(ValueError, match="folder"):
        panel.collect_job()


def test_reorder_panel_validates_spec(window, tmp_path):
    panel = select_panel(window, "ReorderPanel")
    src = make_pdf(str(tmp_path / "in.pdf"), pages=3)
    panel.set_input_path(src)
    panel.spec_edit.setText("1,2")  # missing page 3
    with pytest.raises(ValueError, match="exactly once"):
        panel.collect_job()


# ---------------------------------------------------------------------------
# Worker thread end-to-end
# ---------------------------------------------------------------------------

def test_worker_runs_job(window, tmp_path):
    """Run a real split job through the background worker."""
    from PyQt5.QtTest import QTest
    from pdf_tool.ui.panels_organize import SplitPanel

    panel = select_panel(window, "SplitPanel")
    src = make_pdf(str(tmp_path / "in.pdf"), pages=6)
    panel.set_input_path(src)
    panel.range_row.start_spin.setValue(2)
    panel.range_row.end_spin.setValue(4)
    panel.output_row.edit.setText(str(tmp_path / "out.pdf"))

    job = panel.collect_job()
    window._start_job(job, panel)

    deadline = time.time() + 15
    while window._worker is not None and window._worker.isRunning():
        QTest.qWait(50)
        assert time.time() < deadline, "worker did not finish in time"
    QTest.qWait(100)

    assert os.path.exists(tmp_path / "out.pdf")
    out = fitz.open(str(tmp_path / "out.pdf"))
    try:
        assert len(out) == 3
        assert "Page 2" in out[0].get_text()
    finally:
        out.close()
    # UI re-enabled
    assert window.process_btn.isEnabled()
    assert window.sidebar.isEnabled()


def test_worker_reports_failure(window, tmp_path):
    from PyQt5.QtTest import QTest

    panel = select_panel(window, "SplitPanel")
    panel.set_input_path(str(tmp_path / "missing.pdf"))
    # collect_job catches missing file first
    with pytest.raises(ValueError):
        panel.collect_job()

    # force a failing job through the worker (bad range on a real file)
    src = make_pdf(str(tmp_path / "in.pdf"), pages=2)
    panel.set_input_path(src)
    panel.range_row.start_spin.setValue(1)
    panel.range_row.end_spin.setValue(2)
    panel.output_row.edit.setText(str(tmp_path / "o.pdf"))
    job = panel.collect_job()
    job.kwargs["start"] = 5  # corrupt the job to force a failure
    window._start_job(job, panel)
    deadline = time.time() + 15
    while window._worker is not None and window._worker.isRunning():
        QTest.qWait(50)
        assert time.time() < deadline
    QTest.qWait(100)
    assert window.process_btn.isEnabled()


# ---------------------------------------------------------------------------
# Drag & drop routing
# ---------------------------------------------------------------------------

def test_drop_routes_to_input_panel(window, tmp_path):
    from PyQt5.QtCore import QMimeData, QUrl, Qt
    from PyQt5.QtGui import QDropEvent

    panel = select_panel(window, "TrimPanel")
    src = make_pdf(str(tmp_path / "in.pdf"))
    mime = QMimeData()
    mime.setUrls([QUrl.fromLocalFile(src)])

    class FakeDrag:
        def __init__(self, m):
            self._m = m

        def mimeData(self):
            return self._m

    class FakeDrop(FakeDrag):
        def acceptProposedAction(self):
            pass

        def setDropAction(self, _a):
            pass

    window.dropEvent(FakeDrop(mime))
    assert panel.input_path() == src


# ---------------------------------------------------------------------------
# Shortcuts & tooltips (v4.1)
# ---------------------------------------------------------------------------

def test_every_panel_has_unique_jump_shortcut(window):
    from pdf_tool.ui.main_window import NAVIGATION

    seqs = []
    for _cat, classes in NAVIGATION:
        for cls in classes:
            assert getattr(cls, "shortcut", ""), f"{cls.name} has no shortcut"
            seqs.append(cls.shortcut)
    assert len(seqs) == len(set(seqs)), "duplicate jump shortcuts"


def test_panel_header_shows_shortcut_badge(window):
    panel = select_panel(window, "TrimPanel")
    badges = panel.findChildren(type(panel))  # QLabel of any type
    from PyQt5.QtWidgets import QLabel

    badge_texts = [w.text() for w in panel.findChildren(QLabel)
                   if w.objectName() == "shortcutBadge"]
    assert TrimPanel_shortcut_in(badge_texts, panel)


def TrimPanel_shortcut_in(badge_texts, panel):
    return any(panel.shortcut in t for t in badge_texts)


def test_sidebar_tooltips_show_shortcut(window):
    found = 0
    for i in range(window.sidebar.count()):
        item = window.sidebar.item(i)
        if item.data(0x0100) == "panel":
            tip = item.toolTip() or ""
            assert "jump here with" in tip
            found += 1
    assert found == len(window._panels)


def test_process_and_exit_tooltips_show_keys(window):
    assert "Ctrl+Enter" in window.process_btn.toolTip()
    assert "Alt+F4" in window.exit_btn.toolTip()


def test_row_browse_tooltips_include_shortcut(window, tmp_path):
    panel = select_panel(window, "SplitPanel")
    from pdf_tool.widgets import FileInputRow, OutputRow

    file_rows = panel.findChildren(FileInputRow)
    out_rows = panel.findChildren(OutputRow)
    assert file_rows and "Ctrl+B" in file_rows[0].browse_btn.toolTip()
    assert out_rows and "Ctrl+Shift+S" in out_rows[0].browse_btn.toolTip()


def test_panel_scoped_shortcut_binds(window):
    """Each interactive control registers a QShortcut on its panel."""
    from PyQt5.QtWidgets import QShortcut

    panel = select_panel(window, "LabelsPanel")
    seqs = {sc.key().toString() for sc in panel.findChildren(QShortcut)}
    assert "Ctrl+Shift+N" in seqs   # Add Rule
    assert "Ctrl+Shift+R" in seqs   # Remove Rule
    assert "Ctrl+Shift+V" in seqs   # Preview

    merge = select_panel(window, "MergePanel")
    mseqs = {sc.key().toString() for sc in merge.findChildren(QShortcut)}
    assert "Ctrl+Shift+F" in mseqs  # Add Files
    assert "Alt+Up" in mseqs and "Alt+Down" in mseqs


def test_ocr_options_auto_language_default(window):
    from pdf_tool.widgets import OcrOptionsWidget

    for name in ("DocxPanel", "HtmlPanel", "SearchableOcrPanel"):
        panel = select_panel(window, name)
        opts = panel.findChildren(OcrOptionsWidget)
        assert opts, name
        assert opts[0].auto_lang.isChecked()
        assert opts[0].languages() == ["auto"]
        # manual override path
        opts[0].auto_lang.setChecked(False)
        opts[0].lang_combo.add_items(["eng", "fra"], default_checked=["eng"])
        assert opts[0].languages() == ["eng"]
        opts[0].auto_lang.setChecked(True)
