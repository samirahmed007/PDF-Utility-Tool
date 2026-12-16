"""PDF preview pane, collapsible panels, Set Page Boxes and Labels editor."""

from __future__ import annotations

import os
import sys

import pytest
from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import QApplication

from pdf_tool.ui.main_window import MainWindow


@pytest.fixture(scope="module", autouse=True)
def _qapp():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    application = QApplication.instance() or QApplication(sys.argv)
    yield application


def _select_panel(w: MainWindow, class_name: str):
    for i in range(w.sidebar.count()):
        item = w.sidebar.item(i)
        if item.data(Qt.UserRole + 1) == class_name:
            w.sidebar.setCurrentRow(i)
            return w.current_panel()
    raise AssertionError(f"{class_name} not registered in the sidebar")


# ---------------------------------------------------------------------------
# Preview pane
# ---------------------------------------------------------------------------

def test_preview_loads_and_renders():
    w = MainWindow()
    try:
        w.preview.load("For_Test/renumbered/Test.pdf")
        assert w.preview._doc is not None
        assert w.preview._doc.page_count == 100
        assert w.preview.thumbs.count() == 100
        assert w.preview._current_page == 0
        w.preview.goto_page(7)
        assert w.preview._current_page == 6
        w.preview.clear()
        assert w.preview._doc is None
        assert w.preview.thumbs.count() == 0
    finally:
        w.close()


def test_preview_search_and_zoom():
    w = MainWindow()
    try:
        w.preview.load("For_Test/renumbered/Test.pdf")
        w.preview.search("the")
        assert isinstance(w.preview._hits, list)
        if w.preview._hits:
            w.preview.next_hit()
            w.preview.prev_hit()
        base = w.preview._zoom
        w.preview.zoom_in()
        assert w.preview._zoom > base
        w.preview.zoom_out()
        w.preview.fit_width()
        w.preview.fit_page()
        w.preview.close()
    finally:
        w.close()


def test_preview_follows_panel_input():
    w = MainWindow()
    try:
        p = _select_panel(w, "LabelsPanel")
        p.set_input_path("For_Test/renumbered/Test.pdf")
        assert w.preview._doc is not None
        assert w.preview._doc.page_count == 100
        # file-list panel (Merge) follows the selected entry
        mp = _select_panel(w, "MergePanel")
        assert mp.file_list.count() == 0
        mp.file_list.addItem("For_Test/renumbered/Test.pdf")
        mp.file_list.setCurrentRow(0)
        assert w.preview._doc is not None
        assert w.preview._doc.page_count == 100
    finally:
        w.close()


# ---------------------------------------------------------------------------
# Collapsible panels
# ---------------------------------------------------------------------------

def test_sidebar_and_preview_collapse():
    w = MainWindow()
    try:
        assert w.sidebar_toggle.isChecked()
        assert w.preview_toggle.isChecked()
        w.sidebar_toggle.setChecked(False)
        sizes = w.splitter.sizes()
        assert sizes[0] == 0, sizes
        w.preview_toggle.setChecked(False)
        sizes = w.splitter.sizes()
        assert sizes[0] == 0 and sizes[2] == 0, sizes
        w.sidebar_toggle.setChecked(True)
        w.preview_toggle.setChecked(True)
        sizes = w.splitter.sizes()
        assert sizes[0] > 100 and sizes[2] > 100, sizes
    finally:
        w.close()


def test_jump_restores_hidden_sidebar():
    w = MainWindow()
    try:
        w.sidebar_toggle.setChecked(False)
        w._jump_named("SetPageBoxesPanel")
        assert w.sidebar_toggle.isChecked()
        assert w.current_panel().__class__.__name__ == "SetPageBoxesPanel"
    finally:
        w.close()


# ---------------------------------------------------------------------------
# Set Page Boxes panel
# ---------------------------------------------------------------------------

def test_boxes_panel_summary_and_job():
    w = MainWindow()
    try:
        p = _select_panel(w, "SetPageBoxesPanel")
        p.set_input_path("For_Test/Trim_pages/Test_Trim.pdf")
        assert "CropBox" in p.box_summary.text()
        p.apply_to.setCurrentIndex(0)
        assert "MediaBox" in p.box_summary.text()
        p.top.setValue(5.0)
        job = p.collect_job()
        assert job.fn.__name__ == "set_page_boxes"
        assert job.kwargs["apply_to"] == "MediaBox"
        assert job.kwargs["unit"] == "Inches (in)"
        assert job.kwargs["top"] == 5.0
        assert job.kwargs["output_path"].endswith("_boxes.pdf")
    finally:
        w.close()


def test_boxes_panel_modes_and_range():
    w = MainWindow()
    try:
        p = _select_panel(w, "SetPageBoxesPanel")
        p.set_input_path("For_Test/Trim_pages/Test_Trim.pdf")
        p.mode.setCurrentIndex(1)                     # fixed
        p.preset.setCurrentIndex(1)                   # Letter
        p.pr_sel.setChecked(True)
        p.pr_start.setValue(1)
        p.pr_end.setValue(4)
        p.even_odd.setCurrentIndex(2)                 # odd pages
        job = p.collect_job()
        assert job.kwargs["page_size_mode"] == "fixed"
        assert job.kwargs["page_size_name"] == "Letter"
        assert job.kwargs["page_range"] == (1, 4)
        assert job.kwargs["even_odd"] == "Odd Pages"
        p.mode.setCurrentIndex(2)                     # custom
        p.custom_w.setValue(200.0)
        p.custom_h.setValue(100.0)
        p.pr_all.setChecked(True)                     # range stays as chosen
        job = p.collect_job()
        assert job.kwargs["custom_width"] == 200.0
        assert job.kwargs["custom_height"] == 100.0
        assert job.kwargs["page_range"] is None
    finally:
        w.close()


def test_boxes_panel_runs_operation(tmp_path):
    from pdf_tool.operations import set_page_boxes

    out = str(tmp_path / "boxes.pdf")
    set_page_boxes(
        "For_Test/Trim_pages/Test_Trim.pdf",
        out,
        unit="Millimeters (mm)",
        apply_to="CropBox",
        top=5.0, bottom=0.0, left=0.0, right=5.0,
    )
    assert os.path.isfile(out)
    assert os.path.getsize(out) > 1000


# ---------------------------------------------------------------------------
# Labels (Renumber) Acrobat-style editor
# ---------------------------------------------------------------------------

def test_labels_editor_mirrors_selected_rule():
    w = MainWindow()
    try:
        p = _select_panel(w, "LabelsPanel")
        assert p.ed_style.count() == 5
        assert p.extend_check.isEnabled()
        assert p.only_selected_check.isEnabled()
        assert p.sample_label.text()
        # big editor -> table storage
        p.ed_style.setCurrentIndex(3)          # Uppercase Letters
        p.ed_prefix.setText("P")
        p.ed_start.setValue(4)
        rules = p.collect_rules()
        assert rules[0].style == "Uppercase Letters"
        assert rules[0].prefix == "P"
        assert rules[0].start_number == 4
    finally:
        w.close()


def test_labels_editor_label_after_example():
    w = MainWindow()
    try:
        p = _select_panel(w, "LabelsPanel")
        p.ed_label_after.setChecked(True)
        p.ed_sample.setValue(560)
        p.ed_after_style.setCurrentIndex(0)     # Decimal
        rules = p.collect_rules()
        assert rules[0].after_start == 560
        assert rules[0].after_style == "Decimal"
        assert "560" in p.sample_label.text()
        # switching selection reloads the editor from the row
        p.add_rule()
        assert p.table.rowCount() == 2
        p.ed_label_after.setChecked(False)
        p.table.selectRow(0)
        assert p.ed_label_after.isChecked() is True
        assert p.ed_sample.value() == 560
    finally:
        w.close()


def test_labels_table_edits_still_work():
    """Legacy direct table edits (used by earlier releases) keep working."""
    w = MainWindow()
    try:
        p = _select_panel(w, "LabelsPanel")
        p.table.item(0, 0).setText("2")
        p.table.item(0, 1).setText("10")
        p.table.item(0, 5).setText("560")
        rules = p.collect_rules()
        assert rules[0].start == 2
        assert rules[0].end == 10
        assert rules[0].after_start == 560
    finally:
        w.close()
