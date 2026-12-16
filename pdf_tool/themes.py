"""Application themes (polished v4 palettes).

Three professional themes applied application-wide via a single stylesheet.
Each theme defines both the Qt stylesheet and accent colours used by custom
widgets.
"""

from __future__ import annotations

# Accent colours per theme (used by custom painting / highlights)
ACCENTS = {
    "default": "#2563eb",
    "dark": "#7c8cff",
    "light": "#2563eb",
}

_COMMON = """
/* ---- shared base ---- */
QMainWindow, QDialog {
    font-family: 'Segoe UI', 'Noto Sans', 'DejaVu Sans', sans-serif;
    font-size: 13px;
}
QToolTip {
    padding: 4px 6px;
    border: 1px solid rgba(0,0,0,0.25);
}
QGroupBox {
    font-weight: 600;
    border: 1px solid;
    border-radius: 6px;
    margin-top: 10px;
    padding-top: 6px;
}
QGroupBox::title {
    subcontrol-origin: margin;
    left: 10px;
    padding: 0 4px;
}
QPushButton {
    border-radius: 5px;
    padding: 6px 14px;
    font-weight: 600;
    min-height: 20px;
}
QPushButton:disabled {
    color: rgba(128,128,128,0.7);
}
QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox, QTableWidget, QListWidget,
QTextEdit, QPlainTextEdit {
    border-radius: 5px;
    padding: 4px 6px;
    min-height: 20px;
    selection-background-color: rgba(37,99,235,0.35);
}
QComboBox::drop-down {
    border: none;
    width: 22px;
}
QHeaderView::section {
    border: none;
    border-right: 1px solid;
    border-bottom: 1px solid;
    padding: 5px 8px;
    font-weight: 600;
}
QTableWidget::item { padding: 3px 4px; }
QListWidget::item { padding: 6px 8px; border-radius: 4px; }
QProgressBar {
    border: 1px solid;
    border-radius: 5px;
    text-align: center;
    min-height: 18px;
    font-weight: 600;
}
QProgressBar::chunk { border-radius: 4px; }
QCheckBox, QRadioButton { spacing: 6px; padding: 2px; }
QCheckBox::indicator, QRadioButton::indicator { width: 15px; height: 15px; }
QScrollBar:vertical { width: 11px; margin: 0; border-radius: 5px; }
QScrollBar::handle:vertical { min-height: 24px; border-radius: 5px; }
QScrollBar::add-line, QScrollBar::sub-line { height: 0; width: 0; }
QScrollBar:horizontal { height: 11px; margin: 0; border-radius: 5px; }
QScrollBar::handle:horizontal { min-width: 24px; border-radius: 5px; }
QMenuBar { padding: 3px 6px; }
QMenuBar::item { padding: 5px 10px; border-radius: 4px; }
QMenuBar::item:selected { }
QMenu { padding: 5px; border-radius: 6px; }
QMenu::item { padding: 6px 24px 6px 14px; border-radius: 4px; margin: 1px 3px; }
QStatusBar { font-size: 12px; }
QLabel#sidebarHeader {
    font-size: 11px;
    font-weight: 700;
    letter-spacing: 1px;
    padding: 10px 10px 3px 12px;
}
QLabel#appTitle { font-size: 17px; font-weight: 700; }
QLabel#versionChip {
    font-size: 11px;
    font-weight: 700;
    border-radius: 9px;
    padding: 3px 10px;
}
QLabel#statusLabel { font-size: 12px; }
QListWidget#sidebar {
    border: none;
    border-radius: 8px;
    padding: 5px;
    outline: none;
}
QLabel#hintLabel {
    font-size: 12px;
    color: #6b7280;
}
QLabel#shortcutBadge {
    padding: 2px 9px;
    border-radius: 9px;
    background: rgba(37, 99, 235, 0.13);
    color: #2563eb;
    border: 1px solid rgba(37, 99, 235, 0.40);
    font-size: 11px;
    font-weight: 600;
}
QLabel#panelTitle { font-weight: 700; }
"""

DEFAULT_THEME = _COMMON + """
QMainWindow, QDialog { background-color: #eef1f6; color: #1f2430; }
QGroupBox { color: #1f2430; border-color: #d3d9e4; background: #f7f9fc; }
QGroupBox::title { color: #334155; }
QLabel { color: #1f2430; background: transparent; }
QLabel#hintLabel { color: #64748b; }
QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox, QTableWidget, QListWidget,
QTextEdit, QPlainTextEdit {
    background-color: #ffffff;
    color: #1f2430;
    border: 1px solid #cfd6e4;
    selection-background-color: rgba(37,99,235,0.25);
}
QComboBox QAbstractItemView {
    background-color: #ffffff;
    color: #1f2430;
    border: 1px solid #cfd6e4;
    selection-background-color: #dbe7ff;
    selection-color: #101418;
}
QHeaderView::section {
    background-color: #e8edf5;
    color: #334155;
    border-right-color: #d3d9e4;
    border-bottom-color: #d3d9e4;
}
QTableWidget { gridline-color: #e3e8f0; }
QListWidget#sidebar { background-color: #e4e9f2; color: #334155; }
QListWidget#sidebar::item { color: #334155; }
QListWidget#sidebar::item:selected {
    background-color: #2563eb;
    color: #ffffff;
}
QListWidget#sidebar::item:hover:!selected { background-color: #d7e1f3; }
QLabel#sidebarHeader { color: #8b95a8; }
QPushButton {
    background-color: #2563eb;
    color: #ffffff;
    border: 1px solid #1d4ed8;
}
QPushButton:hover { background-color: #1d4ed8; }
QPushButton:pressed { background-color: #1e40af; }
QPushButton:disabled { background-color: #cbd5e1; border-color: #cbd5e1; color: #94a3b8; }
QPushButton[secondary="true"] {
    background-color: #ffffff;
    color: #334155;
    border: 1px solid #cfd6e4;
    font-weight: 500;
}
QPushButton[secondary="true"]:hover { background-color: #f1f5f9; }
QProgressBar { background-color: #ffffff; border-color: #cfd6e4; color: #1f2430; }
QProgressBar::chunk { background-color: #2563eb; }
QCheckBox, QRadioButton { color: #1f2430; }
QMenuBar { background-color: #e8edf5; color: #1f2430; }
QMenuBar::item:selected { background-color: #d7e1f3; }
QMenu { background-color: #ffffff; color: #1f2430; border: 1px solid #d3d9e4; }
QMenu::item:selected { background-color: #dbe7ff; }
QStatusBar { background-color: #e8edf5; color: #475569; }
QLabel#appTitle { color: #0f172a; }
QLabel#versionChip { background-color: #dbe7ff; color: #1d4ed8; }
"""

DARK_THEME = _COMMON + """
QMainWindow, QDialog { background-color: #171a21; color: #e6e9ef; }
QGroupBox { color: #e6e9ef; border-color: #3a4150; background: #1e222b; }
QGroupBox::title { color: #aab3c5; }
QLabel { color: #e6e9ef; background: transparent; }
QLabel#hintLabel { color: #8b93a5; }
QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox, QTableWidget, QListWidget,
QTextEdit, QPlainTextEdit {
    background-color: #232833;
    color: #e6e9ef;
    border: 1px solid #3a4150;
    selection-background-color: rgba(124,140,255,0.35);
}
QComboBox QAbstractItemView {
    background-color: #232833;
    color: #e6e9ef;
    border: 1px solid #3a4150;
    selection-background-color: #35406b;
    selection-color: #ffffff;
}
QHeaderView::section {
    background-color: #2a303d;
    color: #c6ccda;
    border-right-color: #3a4150;
    border-bottom-color: #3a4150;
}
QTableWidget { gridline-color: #2f3542; }
QListWidget#sidebar { background-color: #1e222b; color: #aab3c5; }
QListWidget#sidebar::item { color: #aab3c5; }
QListWidget#sidebar::item:selected {
    background-color: #4653c8;
    color: #ffffff;
}
QListWidget#sidebar::item:hover:!selected { background-color: #2a3040; }
QLabel#sidebarHeader { color: #667085; }
QPushButton {
    background-color: #4653c8;
    color: #ffffff;
    border: 1px solid #5a67e8;
}
QPushButton:hover { background-color: #5a67e8; }
QPushButton:pressed { background-color: #3b46b0; }
QPushButton:disabled { background-color: #2a303d; border-color: #3a4150; color: #6b7280; }
QPushButton[secondary="true"] {
    background-color: #232833;
    color: #c6ccda;
    border: 1px solid #3a4150;
    font-weight: 500;
}
QPushButton[secondary="true"]:hover { background-color: #2a303d; }
QProgressBar { background-color: #232833; border-color: #3a4150; color: #e6e9ef; }
QProgressBar::chunk { background-color: #7c8cff; }
QCheckBox, QRadioButton { color: #e6e9ef; }
QMenuBar { background-color: #1e222b; color: #e6e9ef; }
QMenuBar::item:selected { background-color: #2a3040; }
QMenu { background-color: #232833; color: #e6e9ef; border: 1px solid #3a4150; }
QMenu::item:selected { background-color: #35406b; }
QStatusBar { background-color: #1e222b; color: #8b93a5; }
QLabel#appTitle { color: #ffffff; }
QLabel#versionChip { background-color: #2a3040; color: #9fabff; }
"""

LIGHT_THEME = _COMMON + """
QMainWindow, QDialog { background-color: #ffffff; color: #111827; }
QGroupBox { color: #111827; border-color: #e5e7eb; background: #ffffff; }
QGroupBox::title { color: #374151; }
QLabel { color: #111827; background: transparent; }
QLabel#hintLabel { color: #6b7280; }
QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox, QTableWidget, QListWidget,
QTextEdit, QPlainTextEdit {
    background-color: #ffffff;
    color: #111827;
    border: 1px solid #d1d5db;
    selection-background-color: rgba(37,99,235,0.22);
}
QComboBox QAbstractItemView {
    background-color: #ffffff;
    color: #111827;
    border: 1px solid #d1d5db;
    selection-background-color: #e5edff;
    selection-color: #111827;
}
QHeaderView::section {
    background-color: #f3f4f6;
    color: #374151;
    border-right-color: #e5e7eb;
    border-bottom-color: #e5e7eb;
}
QTableWidget { gridline-color: #eceff3; }
QListWidget#sidebar { background-color: #f3f4f6; color: #374151; }
QListWidget#sidebar::item { color: #374151; }
QListWidget#sidebar::item:selected {
    background-color: #2563eb;
    color: #ffffff;
}
QListWidget#sidebar::item:hover:!selected { background-color: #e5e7eb; }
QLabel#sidebarHeader { color: #9ca3af; }
QPushButton {
    background-color: #2563eb;
    color: #ffffff;
    border: 1px solid #1d4ed8;
}
QPushButton:hover { background-color: #1d4ed8; }
QPushButton:disabled { background-color: #e5e7eb; border-color: #e5e7eb; color: #9ca3af; }
QPushButton[secondary="true"] {
    background-color: #ffffff;
    color: #374151;
    border: 1px solid #d1d5db;
    font-weight: 500;
}
QPushButton[secondary="true"]:hover { background-color: #f9fafb; }
QProgressBar { background-color: #f3f4f6; border-color: #d1d5db; color: #111827; }
QProgressBar::chunk { background-color: #2563eb; }
QCheckBox, QRadioButton { color: #111827; }
QMenuBar { background-color: #f9fafb; color: #111827; }
QMenuBar::item:selected { background-color: #e5e7eb; }
QMenu { background-color: #ffffff; color: #111827; border: 1px solid #d1d5db; }
QMenu::item:selected { background-color: #e5edff; }
QStatusBar { background-color: #f9fafb; color: #6b7280; }
QLabel#appTitle { color: #111827; }
QLabel#versionChip { background-color: #e5edff; color: #1d4ed8; }
"""

THEMES = {
    "Default": DEFAULT_THEME,
    "Dark": DARK_THEME,
    "Light": LIGHT_THEME,
}
