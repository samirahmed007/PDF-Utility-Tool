import os
import sys
import io
import fitz
from PIL import Image
import subprocess
import tempfile
from datetime import datetime  # <<< CHANGE THIS LINE (from datetime import datetime)
from PyQt5.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QLineEdit, QPushButton, QFileDialog, QTableWidget, QTableWidgetItem,
    QComboBox, QMessageBox, QLabel, QHeaderView, QProgressBar, QSizePolicy,
    QShortcut, QCheckBox, QAction, QInputDialog, QListWidget, QGroupBox,
    QRadioButton, QFrame, QTextEdit, QDialog, QDialogButtonBox, QAbstractItemView,
    QSpinBox
)
from PyQt5.QtCore import Qt, QPropertyAnimation, QEasingCurve, pyqtSignal
from PyQt5.QtGui import QKeySequence, QIcon, QPalette, QIntValidator

# -------------------- PyPDF Imports --------------------
from pypdf import PdfReader, PdfWriter
from pypdf.generic import (
    DictionaryObject, NameObject, NumberObject, ArrayObject,
    create_string_object
)

# New imports for extraction via PyMuPDF + Pillow
import io
import fitz
from PIL import Image
import subprocess
import tempfile
# <<< --- ADD THESE NEW IMPORTS FOR OCR AND MERGING --- >>>
import pytesseract
import cv2
import numpy as np
import glob

# -------------- Page Label Styles --------------
STYLE_MAP = {
    "Decimal": "/D",
    "Uppercase Roman": "/R",
    "Lowercase Roman": "/r",
    "Uppercase Letters": "/A",
    "Lowercase Letters": "/a"
}

# <<< --- ADD THIS ENTIRE LANGUAGE MAP DICTIONARY HERE --- >>>
LANG_CODE_MAP = {
    'eng': 'English', 'ara': 'Arabic', 'ben': 'Bengali', 'chi_sim': 'Chinese (Simplified)',
    'chi_tra': 'Chinese (Traditional)', 'deu': 'German', 'fas': 'Persian', 'fra': 'French',
    'heb': 'Hebrew', 'hin': 'Hindi', 'ind': 'Indonesian', 'ita': 'Italian', 'jpn': 'Japanese',
    'kor': 'Korean', 'mar': 'Marathi', 'msa': 'Malay', 'nep': 'Nepali', 'nld': 'Dutch',
    'pol': 'Polish', 'por': 'Portuguese', 'pan': 'Punjabi', 'pus': 'Pushto', 'rus': 'Russian',
    'snd': 'Sindhi', 'spa': 'Spanish', 'tam': 'Tamil', 'tel': 'Telugu', 'tha': 'Thai',
    'tur': 'Turkish', 'urd': 'Urdu', 'vie': 'Vietnamese', 'afr': 'Afrikaans', 'amh': 'Amharic',
    'asm': 'Assamese', 'aze': 'Azerbaijani', 'bel': 'Belarusian', 'bos': 'Bosnian',
    'bul': 'Bulgarian', 'cat': 'Catalan', 'ceb': 'Cebuano', 'ces': 'Czech', 'cym': 'Welsh',
    'dan': 'Danish', 'dzo': 'Dzongkha', 'ell': 'Greek', 'epo': 'Esperanto', 'est': 'Estonian',
    'eus': 'Basque', 'fil': 'Filipino', 'fin': 'Finnish', 'gle': 'Irish', 'glg': 'Galician',
    'guj': 'Gujarati', 'hat': 'Haitian Creole', 'hrv': 'Croatian', 'hun': 'Hungarian',
    'hye': 'Armenian', 'isl': 'Icelandic', 'jav': 'Javanese', 'kat': 'Georgian',
    'kaz': 'Kazakh', 'khm': 'Khmer', 'kir': 'Kyrgyz', 'kur': 'Kurdish', 'lao': 'Lao',
    'lat': 'Latin', 'lav': 'Latvian', 'lit': 'Lithuanian', 'mal': 'Malayalam', 'mya': 'Burmese',
    'mkd': 'Macedonian', 'ori': 'Oriya', 'ron': 'Romanian', 'sin': 'Sinhala', 'slk': 'Slovak',
    'slv': 'Slovenian', 'sqi': 'Albanian', 'srp': 'Serbian', 'sun': 'Sundanese',
    'swa': 'Swahili', 'swe': 'Swedish', 'syr': 'Syriac', 'tgk': 'Tajik', 'tgl': 'Tagalog',
    'ukr': 'Ukrainian', 'uzb': 'Uzbek', 'yid': 'Yiddish', 'osd': 'Orientation and Script Detection'
}

# <<< --- ADD THIS ENTIRE NEW CLASS DEFINITION HERE --- >>>
class DropListWidget(QListWidget):
    """ A QListWidget that accepts drag-and-drop for files and folders. """
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAcceptDrops(True)
        self.setDragEnabled(True)
        self.setDefaultDropAction(Qt.MoveAction)
        self.setSelectionMode(QAbstractItemView.ExtendedSelection)

    def dragEnterEvent(self, event):
        # Accept the event if it contains URLs (file paths)
        if event.mimeData().hasUrls():
            event.accept()
        else:
            event.ignore()

    def dragMoveEvent(self, event):
        if event.mimeData().hasUrls():
            event.accept()
        else:
            event.ignore()

    def dropEvent(self, event):
        if event.mimeData().hasUrls():
            event.setDropAction(Qt.CopyAction)
            event.accept()
            
            links = []
            for url in event.mimeData().urls():
                links.append(str(url.toLocalFile()))
            
            # Add the dropped items to the list
            self.addItems(links)
        else:
            event.ignore()

class CheckableComboBox(QComboBox):
    def __init__(self, parent=None):
        super().__init__(parent)
        
        # --- START: Key change to fix the display issue ---
        # By making the combo box editable, we get a lineEdit to display text
        # without affecting the list items. We then make it read-only.
        self.setEditable(True)
        self.lineEdit().setReadOnly(True)
        # --- END: Key change ---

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
            if item.checkState() == Qt.Checked:
                item.setCheckState(Qt.Unchecked)
            else:
                item.setCheckState(Qt.Checked)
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
            default_checked = ['eng']

        all_item = QStandardItem(self._select_all_text)
        all_item.setFlags(Qt.ItemIsEnabled)
        self.model().appendRow(all_item)

        none_item = QStandardItem(self._select_none_text)
        none_item.setFlags(Qt.ItemIsEnabled)
        self.model().appendRow(none_item)
            
        for code in lang_codes:
            full_name = LANG_CODE_MAP.get(code, code)
            display_text = f"{full_name} ({code})"
            
            item = QStandardItem(display_text)
            item.setFlags(Qt.ItemIsUserCheckable | Qt.ItemIsEnabled)
            item.setData(code, Qt.UserRole) 
            
            if code in default_checked:
                item.setData(Qt.Checked, Qt.CheckStateRole)
            else:
                item.setData(Qt.Unchecked, Qt.CheckStateRole)
            self.model().appendRow(item)
            
        self.update_text()

    def update_text(self):
        checked_items = self.current_checked()
        display_text = ""
        if not checked_items:
            display_text = "Select Language(s)..."
        elif len(checked_items) == 1:
            code = checked_items[0]
            full_name = LANG_CODE_MAP.get(code, code)
            display_text = f"{full_name} ({code})"
        else:
            display_text = f"{len(checked_items)} languages selected"
        
        # --- Use lineEdit().setText() instead of setItemText() ---
        self.lineEdit().setText(display_text)

    def current_checked(self):
        checked_codes = []
        for i in range(2, self.model().rowCount()):
            item = self.model().item(i)
            if item.checkState() == Qt.Checked:
                checked_codes.append(item.data(Qt.UserRole))
        return checked_codes


# ==============================
# THEME STYLESHEETS
# ==============================
DEFAULT_THEME = """
QMainWindow {
    background-color: #AED5FF;
    color: #333333;
    font-family: 'Segoe UI', sans-serif;
}
QMessageBox {
    background-color: #EAF4FF;  /* Updated background color for QMessageBox in Default theme */
    color: #333333;
    font-family: 'Segoe UI', sans-serif;
}
QGroupBox {
    color: #333333;
    border: 1px solid #e0e0e0;
    border-radius: 4px;
    padding: 4px;
    margin: 2px;
    background-color: #EAF4FF;
}
QLineEdit, QTableWidget {
    background-color: #EAF4FF;
    border: 1px solid #cccccc;
    color: #333333;
    border-radius: 4px;
    padding: 4px;
    margin: 2px;
}
QHeaderView::section {
    background-color: #007acc;
    color: #ffffff;
    border: 1px solid #005f99;
    font-weight: bold;
    border-radius: 4px;
}
QPushButton {
    background-color: #007acc;
    color: #ffffff;
    border: none;
    border-radius: 4px;
    padding: 6px 12px;
    margin: 2px;
    font-weight: bold;
}
QPushButton:hover {
    background-color: #0099ff;
}
QProgressBar {
    background-color: #EAF4FF;
    border: 1px solid #cccccc;
    text-align: center;
    color: #45E4D5;  /* Progress value color for Default theme */
    border-radius: 4px;
    margin: 2px;
}
QProgressBar::chunk {
    background-color: #007acc;
    border-radius: 4px;
}
QComboBox {
    background-color: #EAF4FF;
    color: #333333;
    border: 1px solid #cccccc;
    border-radius: 4px;
    padding: 4px;
    margin: 2px;
}
QComboBox QAbstractItemView {
    background-color: #AED5FF;
    border: 1px solid #cccccc;
    color: #333333;
    selection-background-color: #007acc;
    border-radius: 4px;
}
QListWidget {
    background-color: #EAF4FF;
    color: #333333;
    border: 1px solid #cccccc;
    border-radius: 4px;
    padding: 4px;
    margin: 2px;
}
QListWidget::item {
    color: #333333;
}
QCheckBox {
    color: #333333;
    background-color: #EAF4FF;
    margin: 2px;
}
QLabel {
    color: #333333;
    margin: 2px;
}
QRadioButton {
    color: #333333;
    margin: 2px;
}
QTextEdit {
    background-color: #EAF4FF;
    color: #333333;
    border: 1px solid #cccccc;
    border-radius: 4px;
    padding: 4px;
    margin: 2px;
}
"""

DARK_THEME = """
QMainWindow {
    background-color: #2d2d2d;
    color: #ffffff;
    font-family: 'Segoe UI', sans-serif;
}
QMessageBox {
    background-color: #3a3a3a;  /* Updated to match Dark theme background, keeping contrast */
    color: #ffffff;
    font-family: 'Segoe UI', sans-serif;
}
QGroupBox {
    color: #ffffff;
    border: 1px solid #555555;
    border-radius: 4px;
    padding: 4px;
    margin: 2px;
    background-color: #3a3a3a;
}
QLineEdit, QTableWidget {
    background-color: #3a3a3a;
    border: 1px solid #555555;
    color: #eaeaea;
    border-radius: 4px;
    padding: 4px;
    margin: 2px;
}
QHeaderView::section {
    background-color: #444444;
    color: #ffffff;
    border: 1px solid #666666;
    font-weight: bold;
    border-radius: 4px;
}
QPushButton {
    background-color: #5c5cff;
    color: #ffffff;
    border: none;
    border-radius: 4px;
    padding: 6px 12px;
    margin: 2px;
    font-weight: bold;
}
QPushButton:hover {
    background-color: #7c7cff;
}
QProgressBar {
    background-color: #3a3a3e;
    border: 1px solid #555555;
    text-align: center;
    color: #FFFFFF;  /* Keep progress value color white for visibility in Dark theme */
    border-radius: 4px;
    margin: 2px;
}
QProgressBar::chunk {
    background-color: #5c5cff;
    border-radius: 4px;
}
QComboBox {
    background-color: #3a3a3a;
    color: #eaeaea;
    border: 1px solid #ffffff;
    border-radius: 4px;
    padding: 4px;
    margin: 2px;
}
QComboBox QAbstractItemView {
    background-color: #5c5cff;
    border: 1px solid #ffffff;
    color: #eaeaea;
    selection-background-color: #5c5cff;
    border-radius: 4px;
}
QListWidget {
    background-color: #3a3a3a;
    color: #FFFFFF;  /* Ensure text is white for visibility in Dark theme */
    border: 1px solid #555555;
    border-radius: 4px;
    padding: 4px;
    margin: 2px;
}
QListWidget::item {
    color: #FFFFFF;  /* Ensure individual items are also white for visibility */
}
QCheckBox {
    color: #ffffff;
    background-color: #3a3a3a;
    margin: 2px;
}
QLabel {
    color: #ffffff;
    margin: 2px;
}
QRadioButton {
    color: #ffffff;
    margin: 2px;
}
QTextEdit {
    background-color: #3a3a3a;
    color: #ffffff;
    border: 1px solid #555555;
    border-radius: 4px;
    padding: 4px;
    margin: 2px;
}
"""

LIGHT_THEME = """
QMainWindow {
    background-color: #ffffff;
    color: #000000;
    font-family: 'Segoe UI', sans-serif;
}
QMessageBox {
    background-color: #f9f9f9;  /* Updated to match Light theme background, keeping contrast */
    color: #000000;
    font-family: 'Segoe UI', sans-serif;
}
QGroupBox {
    color: #000000;
    border: 1px solid #e0e0e0;
    border-radius: 4px;
    padding: 4px;
    margin: 2px;
    background-color: #f9f9f9;
}
QLineEdit, QTableWidget {
    background-color: #f0f0f0;
    border: 1px solid #cccccc;
    color: #000000;
    border-radius: 4px;
    padding: 4px;
    margin: 2px;
}
QHeaderView::section {
    background-color: #e0e0e0;
    color: #000000;
    border: 1px solid #bbbbbb;
    font-weight: bold;
    border-radius: 4px;
}
QPushButton {
    background-color: #007acc;
    color: #ffffff;
    border: none;
    border-radius: 4px;
    padding: 6px 12px;
    margin: 2px;
    font-weight: bold;
}
QPushButton:hover {
    background-color: #0099ff;
}
QProgressBar {
    background-color: #f0f0f0;
    border: 1px solid #cccccc;
    text-align: center;
    color: #000000;  /* Keep progress value color black for visibility against light background */
    border-radius: 4px;
    margin: 2px;
}
QProgressBar::chunk {
    background-color: #007acc;
    border-radius: 4px;
}
QComboBox {
    background-color: #f0f0f0;
    color: #000000;
    border: 1px solid #cccccc;
    border-radius: 4px;
    padding: 4px;
    margin: 2px;
}
QComboBox QAbstractItemView {
    background-color: #ffffff;
    border: 1px solid #cccccc;
    color: #000000;
    selection-background-color: #007acc;
    border-radius: 4px;
}
QListWidget {
    background-color: #f0f0f0;
    color: #000000;
    border: 1px solid #cccccc;
    border-radius: 4px;
    padding: 4px;
    margin: 2px;
}
QListWidget::item {
    color: #000000;
}
QCheckBox {
    color: #000000;
    background-color: #F9F9F9;
    margin: 2px;
}
QLabel {
    color: #000000;
    margin: 2px;
}
QRadioButton {
    color: #000000;
    margin: 2px;
}
QTextEdit {
    background-color: #f0f0f0;
    color: #000000;
    border: 1px solid #cccccc;
    border-radius: 4px;
    padding: 4px;
    margin: 2px;
}
"""

# ==============================
# MERGE LOGIC
# ==============================
def merge_page_labels(orig_nums, new_nums):
    if not new_nums:
        return orig_nums
    merged = ArrayObject()
    new_first = new_nums[0]
    if orig_nums is not None:
        for i in range(0, len(orig_nums), 2):
            key = orig_nums[i]
            if key < new_first:
                merged.append(key)
                merged.append(orig_nums[i+1])
            else:
                break
    for item in new_nums:
        merged.append(item)
    return merged

def subset_page_labels(orig_nums, start_idx, end_idx):
    if not orig_nums:
        return None
    from pypdf.generic import NumberObject
    subset = ArrayObject()
    for i in range(0, len(orig_nums), 2):
        key = orig_nums[i]
        val = orig_nums[i+1]
        if key >= start_idx and key <= end_idx:
            new_key = key - start_idx
            subset.append(NumberObject(new_key))
            if hasattr(val, "get_object"):
                val = val.get_object()
            subset.append(val)
    return subset if len(subset) else None

# ==============================
# ONLY SELECTED MODE FUNCTIONS
# ==============================
def build_labels_continuous_only_selected(custom_rules, total_pages, orig_nums):
    from pypdf.generic import NumberObject, DictionaryObject, NameObject, create_string_object
    nums = ArrayObject()
    rules_sorted = sorted(custom_rules, key=lambda r: r['start'])
    last_label_num = 0
    for rule in rules_sorted:
        nums.append(NumberObject(rule['start']))
        rule_dict = DictionaryObject()
        rule_dict[NameObject("/S")] = NameObject(rule['style'])
        rule_dict[NameObject("/St")] = NumberObject(last_label_num + 1)
        if rule['prefix'].strip():
            rule_dict[NameObject("/P")] = create_string_object(rule['prefix'].strip())
        nums.append(rule_dict)
        rule_length = (rule['end'] - rule['start'] + 1)
        last_label_num += rule_length
        if rule['end'] < total_pages - 1:
            nums.append(NumberObject(rule['end'] + 1))
            if orig_nums is not None:
                reset_label = compute_label_for_page(orig_nums, rule['end'] + 1)
            else:
                reset_label = {"S": "/D", "St": rule['end'] + 1}
            reset_dict = DictionaryObject()
            reset_dict[NameObject("/S")] = NameObject(reset_label["S"])
            reset_dict[NameObject("/St")] = NumberObject(reset_label["St"])
            if "P" in reset_label:
                reset_dict[NameObject("/P")] = create_string_object(reset_label["P"])
            nums.append(reset_dict)
    return nums

def build_labels_classic_only_selected(custom_rules, total_pages, orig_nums):
    from pypdf.generic import NumberObject, DictionaryObject, NameObject, create_string_object
    nums = ArrayObject()
    rules_sorted = sorted(custom_rules, key=lambda r: r['start'])
    for rule in rules_sorted:
        nums.append(NumberObject(rule['start']))
        rule_dict = DictionaryObject()
        rule_dict[NameObject("/S")] = NameObject(rule['style'])
        rule_dict[NameObject("/St")] = NumberObject(rule['st'])
        if rule['prefix'].strip():
            rule_dict[NameObject("/P")] = create_string_object(rule['prefix'].strip())
        nums.append(rule_dict)
        if rule['end'] < total_pages - 1:
            nums.append(NumberObject(rule['end'] + 1))
            if orig_nums is not None:
                reset_label = compute_label_for_page(orig_nums, rule['end'] + 1)
            else:
                reset_label = {"S": "/D", "St": rule['end'] + 1}
            reset_dict = DictionaryObject()
            reset_dict[NameObject("/S")] = NameObject(reset_label["S"])
            reset_dict[NameObject("/St")] = NumberObject(reset_label["St"])
            if "P" in reset_label:
                reset_dict[NameObject("/P")] = create_string_object(reset_label["P"])
            nums.append(reset_dict)
    return nums

# ==============================
# FULL-PDF MODE FUNCTIONS
# ==============================
def build_labels_continuous(total_pages, custom_rules, skip_before_first):
    from pypdf.generic import NumberObject, DictionaryObject, NameObject, create_string_object
    nums = ArrayObject()
    rules_sorted = sorted(custom_rules, key=lambda r: r['start'])
    current_index = rules_sorted[0]['start'] if (rules_sorted and skip_before_first) else 0
    last_label_num = 0
    for rule in rules_sorted:
        if rule['start'] > current_index:
            nums.append(NumberObject(current_index))
            gap_dict = DictionaryObject()
            gap_dict[NameObject("/S")] = NameObject("/D")
            gap_dict[NameObject("/St")] = NumberObject(last_label_num + 1)
            nums.append(gap_dict)
            gap_len = rule['start'] - current_index
            last_label_num += gap_len
        nums.append(NumberObject(rule['start']))
        rule_dict = DictionaryObject()
        rule_dict[NameObject("/S")] = NameObject(rule['style'])
        rule_dict[NameObject("/St")] = NumberObject(last_label_num + 1)
        if rule['prefix'].strip():
            rule_dict[NameObject("/P")] = create_string_object(rule['prefix'].strip())
        nums.append(rule_dict)
        rule_length = (rule['end'] - rule['start'] + 1)
        last_label_num += rule_length
        current_index = rule['end'] + 1
    if current_index < total_pages:
        nums.append(NumberObject(current_index))
        gap_dict = DictionaryObject()
        gap_dict[NameObject("/S")] = NameObject("/D")
        gap_dict[NameObject("/St")] = NumberObject(last_label_num + 1)
        nums.append(gap_dict)
    return nums

def build_labels_classic(total_pages, custom_rules, skip_before_first):
    from pypdf.generic import NumberObject, DictionaryObject, NameObject, create_string_object
    nums_array = ArrayObject()
    rules_sorted = sorted(custom_rules, key=lambda r: r['start'])
    current_index = rules_sorted[0]['start'] if (rules_sorted and skip_before_first) else 0
    for rule in rules_sorted:
        if rule['start'] > current_index:
            nums_array.append(NumberObject(current_index))
            gap_dict = DictionaryObject()
            gap_dict[NameObject("/S")] = NameObject("/D")
            gap_dict[NameObject("/St")] = NumberObject(1)
            nums_array.append(gap_dict)
        nums_array.append(NumberObject(rule['start']))
        rule_dict = DictionaryObject()
        rule_dict[NameObject("/S")] = NameObject(rule['style'])
        rule_dict[NameObject("/St")] = NumberObject(rule['st'])
        if rule['prefix'].strip():
            rule_dict[NameObject("/P")] = create_string_object(rule['prefix'].strip())
        nums_array.append(rule_dict)
        current_index = rule['end'] + 1
    if current_index < total_pages:
        nums_array.append(NumberObject(current_index))
        gap_dict = DictionaryObject()
        gap_dict[NameObject("/S")] = NameObject("/D")
        gap_dict[NameObject("/St")] = NumberObject(1)
        nums_array.append(gap_dict)
    return nums_array

def build_labels_mixed(total_pages, custom_rules, extend, skip_before_first, only_selected=False, orig_nums=None, progress_bar=None):
    if progress_bar:
        progress_bar.setRange(0, total_pages)
        progress_bar.setValue(0)

    if only_selected:
        if extend:
            labels = build_labels_continuous_only_selected(custom_rules, total_pages, orig_nums)
        else:
            labels = build_labels_classic_only_selected(custom_rules, total_pages, orig_nums)
    else:
        if extend:
            labels = build_labels_continuous(total_pages, custom_rules, skip_before_first)
        else:
            labels = build_labels_classic(total_pages, custom_rules, skip_before_first)

    for i in range(total_pages):
        if progress_bar:
            progress_bar.setValue(i + 1)
            QApplication.processEvents()
    
    return labels

# ==============================
# Helper: Compute Original Label for a Page
# ==============================
def compute_label_for_page(orig_nums, i):
    if orig_nums is None:
        return {"S": "/D", "St": i+1}
    current_key = 0
    label_dict = None
    for j in range(0, len(orig_nums), 2):
        key = orig_nums[j]
        if key <= i:
            current_key = key
            label_dict = orig_nums[j+1]
        else:
            break
    if label_dict is None:
        return {"S": "/D", "St": i+1}
    start_num = label_dict.get("/St", 1)
    label_num = int(start_num) + (i - current_key)
    result = {"S": label_dict.get("/S", "/D"), "St": label_num}
    if "/P" in label_dict:
        result["P"] = label_dict["/P"]
    return result

def apply_extend_rules(orig_nums, total_pages, custom_rules):
    labels = [None] * total_pages
    for i in range(total_pages):
        if orig_nums is not None:
            labels[i] = compute_label_for_page(orig_nums, i)
        else:
            labels[i] = {"S": "/D", "St": i+1}
    for rule in custom_rules:
        for i in range(rule['start'], rule['end']+1):
            new_label = {"S": rule['style'], "St": rule['st'] + (i - rule['start'])}
            if rule['prefix'].strip():
                new_label["P"] = rule['prefix'].strip()
            labels[i] = new_label
    new_nums = ArrayObject()
    new_nums.append(NumberObject(0))
    d = DictionaryObject()
    d[NameObject("/S")] = NameObject(labels[0]["S"])
    d[NameObject("/St")] = NumberObject(labels[0]["St"])
    if "P" in labels[0]:
        d[NameObject("/P")] = create_string_object(labels[0]["P"])
    new_nums.append(d)
    for i in range(1, total_pages):
        if labels[i] != labels[i-1]:
            new_nums.append(NumberObject(i))
            d = DictionaryObject()
            d[NameObject("/S")] = NameObject(labels[i]["S"])
            d[NameObject("/St")] = NumberObject(labels[i]["St"])
            if "P" in labels[i]:
                d[NameObject("/P")] = create_string_object(labels[i]["P"])
            new_nums.append(d)
    return new_nums

# ==============================
# New Functionality: Extract Pages as Image (multi-format, Acrobat-style options)
# ==============================
from pdf2image import convert_from_path

# Supported output formats and their PIL save-format identifiers.
IMAGE_FORMATS = {
    "JPEG": {"ext": "jpg", "pil_format": "JPEG"},
    "PNG": {"ext": "png", "pil_format": "PNG"},
    "TIFF": {"ext": "tif", "pil_format": "TIFF"},
    "BMP": {"ext": "bmp", "pil_format": "BMP"},
    "GIF": {"ext": "gif", "pil_format": "GIF"},
    "WEBP": {"ext": "webp", "pil_format": "WEBP"},
    "PPM": {"ext": "ppm", "pil_format": "PPM"},
    "JPEG2000": {"ext": "jp2", "pil_format": "JPEG2000"},
}

# TIFF compression choices, mirroring Adobe Acrobat's "Save As Image" TIFF options.
TIFF_COMPRESSIONS = {
    "None (Uncompressed)": None,
    "LZW": "tiff_lzw",
    "ZIP / Deflate": "tiff_adobe_deflate",
    "PackBits": "packbits",
    "CCITT Group 4 (B/W only)": "group4",
    "JPEG (Lossy)": "jpeg",
}

# Color-mode choices, mirroring Acrobat's Color Space options (RGB/Gray/Mono).
COLOR_MODES = {
    "Color (RGB)": "RGB",
    "Grayscale": "L",
    "Monochrome (B/W, dithered)": "1",
}

# Resolution unit choices for embedded file metadata. Pillow only exposes a
# genuine, independently-settable resolution-unit tag for TIFF (JPEG/PNG/BMP
# always embed inches internally regardless of what's requested), so this is
# applied for TIFF output; other formats always embed inches (the DPI value
# entered), which matches their native metadata conventions.
RESOLUTION_UNITS = {
    "Inches (dpi)": "inch",
    "Centimeters (dpcm)": "cm",
}


def _resolution_save_kwargs(dpi, resolution_unit, pil_format):
    """Build the Pillow save() kwargs that embed the correct resolution metadata.

    For TIFF, Pillow's 'dpi' shorthand unconditionally overwrites the
    resolution-unit tag back to inches, so cm output must be expressed via
    explicit x_resolution/y_resolution + resolution_unit instead of 'dpi'.
    Other formats only support inches natively via Pillow, so 'dpi' is used
    directly for them (resolution_unit is ignored there).
    """
    if pil_format == "TIFF":
        if resolution_unit == "cm":
            ppcm = dpi / 2.54
            return {"resolution_unit": 3, "x_resolution": ppcm, "y_resolution": ppcm}
        return {"resolution_unit": 2, "x_resolution": dpi, "y_resolution": dpi}
    return {"dpi": (dpi, dpi)}


def _prepare_image_for_export(img, color_mode, image_format):
    """Convert a rendered page image to the requested color mode and make it
    compatible with the target file format's supported pixel modes."""
    if color_mode == "1":
        img = img.convert("L").convert("1")
    elif color_mode == "L":
        img = img.convert("L")
    else:
        if img.mode != "RGB":
            img = img.convert("RGB")

    if image_format == "GIF" and img.mode not in ("P", "L", "1"):
        img = img.convert("P", palette=Image.ADAPTIVE)
    if image_format == "JPEG" and img.mode not in ("RGB", "L"):
        img = img.convert("RGB")

    return img


def extract_pages_as_images(
    input_file,
    extract_start,
    extract_end,
    dpi,
    image_format="JPEG",
    color_mode="RGB",
    jpeg_quality=90,
    png_compress_level=6,
    webp_quality=90,
    tiff_compression="tiff_lzw",
    resolution_unit="inch",
    multi_page_tiff=False,
    output_folder=None,
    progress_bar=None,
    status_label=None,
):
    """
    Render a page range from a PDF to raster image file(s), with Adobe
    Acrobat-style export configuration:
      - image_format: one of IMAGE_FORMATS keys (JPEG, PNG, TIFF, BMP, GIF, WEBP, PPM, JPEG2000)
      - color_mode: "RGB" (Color), "L" (Grayscale), or "1" (Monochrome/B&W)
      - dpi: rendering resolution (also embedded into the saved file's metadata
        so image viewers/Explorer report the correct resolution, not a default)
      - jpeg_quality / webp_quality: 1-100 lossy quality
      - png_compress_level: 0 (none) - 9 (max)
      - tiff_compression: a value from TIFF_COMPRESSIONS (only used when image_format == "TIFF")
      - resolution_unit: "inch" or "cm" - unit the resolution metadata is embedded
        in (only independently configurable for TIFF; other formats always embed inches)
      - multi_page_tiff: if True and image_format == "TIFF", all extracted pages are
        written into a single multi-page TIFF instead of one file per page
      - output_folder: overrides the default output location (a folder named after
        the PDF, created alongside the source file)

    Returns (extracted_count, output_path) where output_path is either the
    output folder (per-page files) or the single combined file (multi-page TIFF).
    """
    if image_format not in IMAGE_FORMATS:
        raise ValueError(f"Unsupported image format: {image_format}")

    fmt_info = IMAGE_FORMATS[image_format]
    ext = fmt_info["ext"]
    pil_format = fmt_info["pil_format"]

    pdf_dir = os.path.dirname(input_file)
    pdf_name = os.path.splitext(os.path.basename(input_file))[0]
    if not output_folder:
        output_folder = os.path.join(pdf_dir, pdf_name)
    os.makedirs(output_folder, exist_ok=True)

    try:
        doc = fitz.open(input_file)
        total_pages = len(doc)
    except Exception as e:
        raise Exception("Error opening PDF with PyMuPDF: " + str(e))

    if extract_start < 1 or extract_end > total_pages or extract_start > extract_end:
        raise ValueError(f"Invalid page range: {extract_start}-{extract_end}. Total pages: {total_pages}.")

    extracted_count = 0
    total_to_process = extract_end - extract_start + 1
    zero_pad_width = max(len(str(extract_end)), 1)
    do_multi_tiff = bool(multi_page_tiff and image_format == "TIFF")
    multi_page_buffer = []
    output_path_result = output_folder

    if progress_bar:
        progress_bar.setRange(0, total_to_process)
        progress_bar.setValue(0)

    for i in range(extract_start - 1, extract_end):
        try:
            page = doc[i]
            pix = page.get_pixmap(dpi=dpi)
            img_data = pix.tobytes("png")
            img = Image.open(io.BytesIO(img_data))
            img.load()
            img = _prepare_image_for_export(img, color_mode, image_format)

            if do_multi_tiff:
                multi_page_buffer.append(img)
                extracted_count += 1
            else:
                page_no_str = str(i + 1).zfill(zero_pad_width)
                out_path = os.path.join(output_folder, f"{pdf_name}_page{page_no_str}.{ext}")
                save_kwargs = _resolution_save_kwargs(dpi, resolution_unit, pil_format)

                if pil_format == "JPEG":
                    save_kwargs["quality"] = jpeg_quality
                    save_kwargs["optimize"] = True
                elif pil_format == "PNG":
                    save_kwargs["compress_level"] = png_compress_level
                elif pil_format == "TIFF":
                    if tiff_compression:
                        save_kwargs["compression"] = tiff_compression
                    if tiff_compression == "group4" and img.mode != "1":
                        img = img.convert("L").convert("1")
                elif pil_format == "WEBP":
                    save_kwargs["quality"] = webp_quality
                elif pil_format == "JPEG2000":
                    save_kwargs["quality_mode"] = "rates"
                    save_kwargs["quality_layers"] = [int(max(1, 100 - jpeg_quality)) or 1]

                img.save(out_path, pil_format, **save_kwargs)
                print(f"Saved: {out_path}")
                extracted_count += 1

            if progress_bar:
                progress_bar.setValue(extracted_count)
                if status_label:
                    status_label.setText(f"Extracting page {i+1} of {extract_end} from {os.path.basename(input_file)}")
                QApplication.processEvents()

        except Exception as ex:
            print(f"Error processing page {i+1}: {ex}")

    if do_multi_tiff and multi_page_buffer:
        out_path = os.path.join(output_folder, f"{pdf_name}_pages{extract_start}-{extract_end}.{ext}")
        save_kwargs = _resolution_save_kwargs(dpi, resolution_unit, "TIFF")
        if tiff_compression:
            save_kwargs["compression"] = tiff_compression
        first_img, rest_imgs = multi_page_buffer[0], multi_page_buffer[1:]
        first_img.save(out_path, save_all=True, append_images=rest_imgs, **save_kwargs)
        print(f"Saved: {out_path}")
        output_path_result = out_path

    doc.close()
    return extracted_count, output_path_result

# ==============================
# Function to get the resource path (for PyInstaller)
# ==============================
def resource_path(relative_path):
    if getattr(sys, 'frozen', False):
        base_path = sys._MEIPASS
    else:
        base_path = os.path.abspath(".")
    return os.path.join(base_path, relative_path)

# ==============================
# Helper Function to Get Default DPI from PDF
# Since PDFs don't store DPI directly, we'll use 300 DPI as a reasonable default for print quality
def get_default_dpi(pdf_path):
    try:
        doc = fitz.open(pdf_path)
        # PDFs don't have a direct DPI, so we'll assume 300 DPI as a print-quality default
        return 300  # Default to 300 DPI for print quality
    except Exception as e:
        print(f"Error reading PDF for DPI: {e}")
        return 300  # Fallback to 300 DPI if there's an error

# ==============================
# Reusable "Save As Image" export options panel (Adobe Acrobat-style)
# Used by both the Extract Single File and Extract Multiple Files pages.
# ==============================
class ImageExportOptionsWidget(QGroupBox):
    # Emitted whenever a row's visibility changes (i.e. this widget's own
    # size hint changes), so a container showing this widget in an
    # animated/height-capped panel (see MainWindow._toggle_frame) can keep
    # its height cap in sync instead of clipping or leaving stale blank space.
    contentSizeChanged = pyqtSignal()

    def __init__(self, title="Image Export Settings", parent=None):
        super().__init__(title, parent)
        self.setStyleSheet("QGroupBox { margin: 2px; }")
        outer = QVBoxLayout(self)
        outer.setSpacing(4)
        outer.setContentsMargins(4, 4, 4, 4)

        # --- Row: Format + DPI ---
        row1 = QHBoxLayout()
        row1.setSpacing(4)
        self.lbl_format = QLabel("F&ormat:")
        self.format_combo = QComboBox()
        self.format_combo.addItems(list(IMAGE_FORMATS.keys()))
        self.format_combo.setToolTip("Output image file format for the extracted pages.")
        self.lbl_format.setBuddy(self.format_combo)

        self.lbl_dpi = QLabel("DP&I:")
        self.lbl_dpi.setToolTip("Choose a preset or type a custom DPI value")
        self.dpi_combo = QComboBox()
        self.dpi_combo.setEditable(True)
        self.dpi_combo.addItems(["72", "96", "150", "200", "300", "400", "600", "1200"])
        self.dpi_combo.setCurrentText("300")
        self.dpi_combo.setValidator(QIntValidator(1, 10000, self))
        self.dpi_combo.setToolTip(
            "Rendering resolution in dots per inch. Higher DPI gives sharper, larger images.\n"
            "This value is also embedded in the saved file's metadata, so image viewers\n"
            "and Windows Explorer's Properties dialog report it correctly."
        )
        self.lbl_dpi.setBuddy(self.dpi_combo)

        row1.addWidget(self.lbl_format)
        row1.addWidget(self.format_combo)
        row1.addWidget(self.lbl_dpi)
        row1.addWidget(self.dpi_combo)
        outer.addLayout(row1)

        # --- Row: Color Mode ---
        row2 = QHBoxLayout()
        row2.setSpacing(4)
        self.lbl_color = QLabel("Colo&r Mode:")
        self.color_combo = QComboBox()
        self.color_combo.addItems(list(COLOR_MODES.keys()))
        self.color_combo.setToolTip(
            "Color (RGB): full color.\n"
            "Grayscale: shades of gray, smaller files.\n"
            "Monochrome: dithered black & white, smallest files - best for text scans."
        )
        self.lbl_color.setBuddy(self.color_combo)
        row2.addWidget(self.lbl_color)
        row2.addWidget(self.color_combo)
        row2.addStretch()
        outer.addLayout(row2)

        # --- Row: JPEG/WEBP Quality (shown only for those formats) ---
        self.quality_row = QWidget()
        quality_layout = QHBoxLayout(self.quality_row)
        quality_layout.setContentsMargins(0, 0, 0, 0)
        quality_layout.setSpacing(4)
        self.lbl_quality = QLabel("&Quality:")
        self.quality_spin = QSpinBox()
        self.quality_spin.setRange(1, 100)
        self.quality_spin.setValue(90)
        self.quality_spin.setSuffix(" %")
        self.quality_spin.setToolTip("Lossy compression quality: higher = better image quality but larger file size.")
        self.lbl_quality.setBuddy(self.quality_spin)
        quality_layout.addWidget(self.lbl_quality)
        quality_layout.addWidget(self.quality_spin)
        quality_layout.addStretch()
        outer.addWidget(self.quality_row)

        # --- Row: PNG Compression Level (shown only for PNG) ---
        self.png_row = QWidget()
        png_layout = QHBoxLayout(self.png_row)
        png_layout.setContentsMargins(0, 0, 0, 0)
        png_layout.setSpacing(4)
        self.lbl_png_level = QLabel("PNG Comp&ression (0=None, 9=Max):")
        self.png_level_spin = QSpinBox()
        self.png_level_spin.setRange(0, 9)
        self.png_level_spin.setValue(6)
        self.png_level_spin.setToolTip(
            "PNG is always lossless; this only trades off save speed vs. file size.\n"
            "0 = fastest/largest file, 9 = slowest/smallest file. Image quality is unaffected."
        )
        self.lbl_png_level.setBuddy(self.png_level_spin)
        png_layout.addWidget(self.lbl_png_level)
        png_layout.addWidget(self.png_level_spin)
        png_layout.addStretch()
        outer.addWidget(self.png_row)

        # --- Row: TIFF Compression + Resolution Unit (shown only for TIFF) ---
        self.tiff_row = QWidget()
        tiff_layout = QHBoxLayout(self.tiff_row)
        tiff_layout.setContentsMargins(0, 0, 0, 0)
        tiff_layout.setSpacing(4)
        self.lbl_tiff_compression = QLabel("TIFF Compressio&n:")
        self.tiff_compression_combo = QComboBox()
        self.tiff_compression_combo.addItems(list(TIFF_COMPRESSIONS.keys()))
        self.tiff_compression_combo.setCurrentText("LZW")
        self.lbl_tiff_compression.setBuddy(self.tiff_compression_combo)
        self.tiff_compression_combo.setToolTip(
            "How TIFF pixel data is compressed.\n"
            "None: largest file, no quality loss.\n"
            "LZW / ZIP (Deflate) / PackBits: lossless, smaller files.\n"
            "CCITT Group 4: best for scanned black & white text (forces Monochrome color mode).\n"
            "JPEG: lossy, smallest file."
        )
        tiff_layout.addWidget(self.lbl_tiff_compression)
        tiff_layout.addWidget(self.tiff_compression_combo)
        tiff_layout.addStretch()
        outer.addWidget(self.tiff_row)

        self.resolution_unit_row = QWidget()
        resunit_layout = QHBoxLayout(self.resolution_unit_row)
        resunit_layout.setContentsMargins(0, 0, 0, 0)
        resunit_layout.setSpacing(4)
        self.lbl_resolution_unit = QLabel("Resolution &Unit:")
        self.resolution_unit_combo = QComboBox()
        self.resolution_unit_combo.addItems(list(RESOLUTION_UNITS.keys()))
        self.resolution_unit_combo.setCurrentText("Inches (dpi)")
        self.lbl_resolution_unit.setBuddy(self.resolution_unit_combo)
        self.resolution_unit_combo.setToolTip(
            "Unit the DPI value above is embedded in the TIFF file's metadata as.\n"
            "This is what Windows Explorer's Properties > Details tab reads, so it should\n"
            "match the DPI you set (e.g. 300 DPI = 300 pixels/inch)."
        )
        resunit_layout.addWidget(self.lbl_resolution_unit)
        resunit_layout.addWidget(self.resolution_unit_combo)
        resunit_layout.addStretch()
        outer.addWidget(self.resolution_unit_row)

        self.multipage_row = QWidget()
        multipage_layout = QHBoxLayout(self.multipage_row)
        multipage_layout.setContentsMargins(0, 0, 0, 0)
        self.multipage_checkbox = QCheckBox("Save all extracted pages into one &multi-page TIFF")
        self.multipage_checkbox.setToolTip(
            "When checked, all extracted pages are combined into a single .tif file\n"
            "instead of one image file per page."
        )
        multipage_layout.addWidget(self.multipage_checkbox)
        outer.addWidget(self.multipage_row)

        # --- Row: Custom Output Folder (optional override) ---
        self.output_row = QWidget()
        output_layout = QHBoxLayout(self.output_row)
        output_layout.setContentsMargins(0, 0, 0, 0)
        output_layout.setSpacing(4)
        self.custom_output_checkbox = QCheckBox("Sa&ve to custom folder:")
        self.custom_output_checkbox.setToolTip("Check to choose your own destination folder for the extracted images.")
        self.custom_output_edit = QLineEdit()
        self.custom_output_edit.setEnabled(False)
        self.custom_output_edit.setToolTip("Destination folder for the extracted images. Leave unchecked to use the default location.")
        self.custom_output_browse_btn = QPushButton("Bro&wse...")
        self.custom_output_browse_btn.setEnabled(False)
        self.custom_output_browse_btn.setToolTip("Choose a destination folder for the extracted images.")
        self.custom_output_checkbox.toggled.connect(self.custom_output_edit.setEnabled)
        self.custom_output_checkbox.toggled.connect(self.custom_output_browse_btn.setEnabled)
        self.custom_output_browse_btn.clicked.connect(self._browse_output_folder)
        output_layout.addWidget(self.custom_output_checkbox)
        output_layout.addWidget(self.custom_output_edit)
        output_layout.addWidget(self.custom_output_browse_btn)
        outer.addWidget(self.output_row)

        hint = QLabel("If no custom folder is chosen, images are saved next to the source PDF, in a folder named after it.")
        hint.setWordWrap(True)
        hint.setStyleSheet("color: palette(mid); font-size: 11px;")
        outer.addWidget(hint)

        self.format_combo.currentTextChanged.connect(self._update_visible_fields)
        self.tiff_compression_combo.currentTextChanged.connect(self._sync_color_mode_with_compression)
        self._update_visible_fields(self.format_combo.currentText())

    def _browse_output_folder(self):
        folder = QFileDialog.getExistingDirectory(self, "Select Output Folder")
        if folder:
            self.custom_output_edit.setText(folder)

    def _sync_color_mode_with_compression(self, text):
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
            self._sync_color_mode_with_compression(self.tiff_compression_combo.currentText())
        else:
            self.color_combo.setEnabled(True)
        # Rows just changed visibility, so this widget's own size hint is now
        # stale - tell Qt immediately rather than waiting for the next
        # deferred layout pass, so any ancestor (e.g. the mode-switch
        # accordion frame in MainWindow) picks up the new size right away.
        self.layout().activate()
        self.updateGeometry()
        self.contentSizeChanged.emit()

    def get_settings(self):
        """Return the current export configuration as a plain dict, ready to
        pass as keyword arguments to extract_pages_as_images()."""
        return {
            "image_format": self.format_combo.currentText(),
            "dpi_text": self.dpi_combo.currentText().strip(),
            "color_mode": COLOR_MODES.get(self.color_combo.currentText(), "RGB"),
            "jpeg_quality": self.quality_spin.value(),
            "webp_quality": self.quality_spin.value(),
            "png_compress_level": self.png_level_spin.value(),
            "tiff_compression": TIFF_COMPRESSIONS.get(self.tiff_compression_combo.currentText(), "tiff_lzw"),
            "resolution_unit": RESOLUTION_UNITS.get(self.resolution_unit_combo.currentText(), "inch"),
            "multi_page_tiff": self.multipage_checkbox.isChecked() and self.format_combo.currentText() == "TIFF",
            "output_folder": self.custom_output_edit.text().strip() if self.custom_output_checkbox.isChecked() else None,
        }


# ==============================
# MAIN WINDOW
# ==============================
class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Pdf Utility Tool v3.2.1")
        self.resize(900, 600)  # Reduced height for compactness
        self.setWindowIcon(QIcon(resource_path("utility_files/pdf_utility_tool.ico")))
        # Define mode-specific pages as instance attributes
        self.split_page = QWidget()
        self.renumber_page = QWidget()
        self.extract_single_page = QWidget()
        self.extract_multiple_page = QWidget()
        self.report_page = QWidget() # <<< ADD THIS LINE
        self.ocr_page = QWidget()
        self.merge_page = QWidget()

        self._init_ui()
        self._init_shortcuts()
        self._init_menu()

    def _init_ui(self):
        central_widget = QWidget()
        self.setCentralWidget(central_widget)
        main_layout = QVBoxLayout(central_widget)
        main_layout.setSpacing(4)  # Slight spacing for readability
        main_layout.setContentsMargins(8, 8, 8, 8)  # Minimal margins

        # Header
        header_label = QLabel("Pdf Utility Tool v3.2.1")
        header_label.setAlignment(Qt.AlignCenter)
        header_label.setStyleSheet("font-size: 18px; font-weight: bold; margin: 4px;")
        main_layout.addWidget(header_label)

        # Input PDF (Always Visible)
        self.input_group = QGroupBox("Input PDF")
        self.input_group.setToolTip("The source PDF file used by single-file operations (Split, Renumber, Extract Single, OCR).")
        self.input_group.setStyleSheet("QGroupBox { margin: 2px; }")
        self.file_layout = QHBoxLayout(self.input_group)
        self.file_layout.setSpacing(4)
        self.file_layout.setContentsMargins(4, 4, 4, 4)
        lbl_input = QLabel("Input PDF:")
        self.input_edit = QLineEdit()
        self.input_edit.setToolTip("Path to the PDF file to process. Use Browse or drag a file in.")
        lbl_input.setBuddy(self.input_edit)
        self.file_layout.addWidget(lbl_input)
        self.file_layout.addWidget(self.input_edit)
        self.browse_btn = QPushButton("&Browse")
        self.browse_btn.setShortcut("Alt+B")
        self.browse_btn.setToolTip("Select the input PDF file. (Alt+B or Ctrl+Shift+O)")
        self.browse_btn.clicked.connect(self.browse_input)
        self.file_layout.addWidget(self.browse_btn)
        main_layout.addWidget(self.input_group)

        # Mode Selection (Accordion-like Radio Buttons with Animation)
        self.mode_group = QGroupBox("Select Operation")
        self.mode_group.setToolTip("Choose which PDF operation to perform. Alt+1 through Alt+7 select a mode directly.")
        self.mode_group.setStyleSheet("QGroupBox { margin: 2px; }")
        mode_layout = QVBoxLayout(self.mode_group)
        mode_layout.setSpacing(2)
        mode_layout.setContentsMargins(4, 4, 4, 4)

        # Define radio buttons as instance attributes
        self.split_radio = QRadioButton("&1. Split PDF")
        self.split_radio.setShortcut("Alt+1")
        self.split_radio.setToolTip("Extract a page range into a brand-new PDF file. (Alt+1)")
        self.renumber_radio = QRadioButton("&2. Renumber Page Labels")
        self.renumber_radio.setShortcut("Alt+2")
        self.renumber_radio.setToolTip("Apply custom page-label numbering (prefixes, styles, start numbers) to page ranges. (Alt+2)")
        self.extract_single_radio = QRadioButton("&3. Extract Pages as Image (Single File)")
        self.extract_single_radio.setShortcut("Alt+3")
        self.extract_single_radio.setToolTip("Convert a page range from one PDF into image files (JPEG, PNG, TIFF, and more). (Alt+3)")
        self.extract_multiple_radio = QRadioButton("&4. Extract Pages as Image (Multiple Files)")
        self.extract_multiple_radio.setShortcut("Alt+4")
        self.extract_multiple_radio.setToolTip("Batch convert all pages from several PDFs into image files. (Alt+4)")
        # <<< ADD THIS NEW RADIO BUTTON DEFINITION >>>
        self.report_radio = QRadioButton("&5. Page Count Report")
        self.report_radio.setShortcut("Alt+5")
        self.report_radio.setToolTip("Scan a folder (including sub-folders) and generate a page-count report for every PDF found. (Alt+5)")
        # <<< --- ADD THESE TWO NEW RADIO BUTTON DEFINITIONS --- >>>
        self.ocr_radio = QRadioButton("&6. Create Searchable PDF (OCR)")
        self.ocr_radio.setShortcut("Alt+6")
        self.ocr_radio.setToolTip("Run OCR (via Tesseract) on a scanned PDF to make its text searchable/selectable. (Alt+6)")
        self.merge_radio = QRadioButton("&7. Create/Merge PDF from Files")
        self.merge_radio.setShortcut("Alt+7")
        self.merge_radio.setToolTip("Combine PDFs, images, and whole folders into a single merged PDF. (Alt+7)")

        self.mode_frames = []
        self.mode_animations = []
        modes = [
            (self.split_radio, self.split_radio_toggled, "split_page"),
            (self.renumber_radio, self.renumber_radio_toggled, "renumber_page"),
            (self.extract_single_radio, self.extract_single_radio_toggled, "extract_single_page"),
            (self.extract_multiple_radio, self.extract_multiple_radio_toggled, "extract_multiple_page"),
            (self.report_radio, self.report_radio_toggled, "report_page"), # <<< ADD THIS TUPLE AT THE END OF THE LIST
            (self.ocr_radio, self.ocr_radio_toggled, "ocr_page"),
            (self.merge_radio, self.merge_radio_toggled, "merge_page")
        ]

        for radio, toggled_func, page_name in modes:
            radio.toggled.connect(toggled_func)
            frame = QFrame()
            frame_layout = QVBoxLayout(frame)
            frame_layout.setSpacing(0)
            frame_layout.setContentsMargins(0, 0, 0, 0)
            frame.setVisible(False)
            frame.setStyleSheet("QFrame { background-color: transparent; }")
            getattr(self, page_name).setParent(frame)
            frame_layout.addWidget(getattr(self, page_name))
            self.mode_frames.append(frame)
            mode_layout.addWidget(radio)
            mode_layout.addWidget(frame)
            self.mode_animations.append(QPropertyAnimation(frame, b"maximumHeight"))
            self.mode_animations[-1].setEasingCurve(QEasingCurve.InOutQuad)
            self.mode_animations[-1].setDuration(200)

        main_layout.addWidget(self.mode_group)

        # Connect Radio Buttons to Update Browse Button State
        self.split_radio.toggled.connect(self.update_browse_button)
        self.renumber_radio.toggled.connect(self.update_browse_button)
        self.extract_single_radio.toggled.connect(self.update_browse_button)
        self.extract_multiple_radio.toggled.connect(self.update_browse_button)
        # <<< --- ADD THESE TWO LINES --- >>>
        self.ocr_radio.toggled.connect(self.update_browse_button)
        self.merge_radio.toggled.connect(self.update_browse_button)

        # Split PDF Page
        self.split_fields_layout = QHBoxLayout(self.split_page)
        self.split_fields_layout.setSpacing(4)
        self.split_fields_layout.setContentsMargins(4, 4, 4, 4)
        self.lbl_split_start = QLabel("Split &Start:")
        self.split_start_edit = QLineEdit()
        self.split_start_edit.setToolTip("First page number to include in the split-out PDF (1-indexed).")
        self.lbl_split_start.setBuddy(self.split_start_edit)
        self.lbl_split_end = QLabel("Split En&d:")
        self.split_end_edit = QLineEdit()
        self.split_end_edit.setToolTip("Last page number to include in the split-out PDF (1-indexed).")
        self.lbl_split_end.setBuddy(self.split_end_edit)
        self.split_fields_layout.addWidget(self.lbl_split_start)
        self.split_fields_layout.addWidget(self.split_start_edit)
        self.split_fields_layout.addWidget(self.lbl_split_end)
        self.split_fields_layout.addWidget(self.split_end_edit)

        # Renumber Page Labels Page
        renumber_layout = QVBoxLayout(self.renumber_page)
        renumber_layout.setSpacing(4)
        renumber_layout.setContentsMargins(4, 4, 4, 4)
        self.extend_checkbox = QCheckBox("Extend N&umbering from Preceding Section")
        self.extend_checkbox.setShortcut("Alt+U")
        self.extend_checkbox.setToolTip("Continue the numbering sequence from the previous rule's section instead of restarting it.")
        self.only_selected_checkbox = QCheckBox("&Only change the selected page range(s)")
        self.only_selected_checkbox.setToolTip("Apply the rules only to the page ranges defined in the table, leaving other pages' labels untouched.")
        renumber_layout.addWidget(self.extend_checkbox)
        renumber_layout.addWidget(self.only_selected_checkbox)
        info_label = QLabel("Custom Page Label Rules (pages are 1-indexed):")
        info_label.setStyleSheet("font-weight: bold; margin: 4px;")
        renumber_layout.addWidget(info_label)
        self.rules_table = QTableWidget()
        self.rules_table.setColumnCount(5)
        self.rules_table.setHorizontalHeaderLabels(["Start Page", "End Page", "Prefix", "Starting Number", "Style"])
        self.rules_table.setToolTip("Each row defines a page-label rule: page range, optional prefix text, starting number, and numbering style.")
        header = self.rules_table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.Stretch)
        renumber_layout.addWidget(self.rules_table)
        bottom_layout = QHBoxLayout()
        bottom_layout.setSpacing(4)
        bottom_layout.setContentsMargins(4, 4, 4, 4)
        self.add_rule_btn = QPushButton("Add &New Rule")
        self.add_rule_btn.setShortcut("Alt+N")
        self.add_rule_btn.setToolTip("Add a new page-label rule row to the table. (Alt+N)")
        self.add_rule_btn.clicked.connect(self.add_rule)
        bottom_layout.addWidget(self.add_rule_btn)
        self.remove_rule_btn = QPushButton("&Remove Selected Rule")
        self.remove_rule_btn.setShortcut("Alt+R")
        self.remove_rule_btn.setToolTip("Remove the selected rule row(s) from the table. (Alt+R)")
        self.remove_rule_btn.clicked.connect(self.remove_rule)
        bottom_layout.addWidget(self.remove_rule_btn)
        renumber_layout.addLayout(bottom_layout)

        # Extract Single File Page
        extract_single_layout = QVBoxLayout(self.extract_single_page)
        extract_single_layout.setSpacing(4)
        extract_single_layout.setContentsMargins(4, 4, 4, 4)
        self.extract_fields_layout = QHBoxLayout()
        self.extract_fields_layout.setSpacing(4)
        self.extract_fields_layout.setContentsMargins(4, 4, 4, 4)
        self.lbl_extract_start = QLabel("Extract &Start:")
        self.extract_start_edit = QLineEdit()
        self.extract_start_edit.setToolTip("First page number to extract as an image (1-indexed).")
        self.lbl_extract_start.setBuddy(self.extract_start_edit)
        self.lbl_extract_end = QLabel("Extract En&d:")
        self.extract_end_edit = QLineEdit()
        self.extract_end_edit.setToolTip("Last page number to extract as an image (1-indexed).")
        self.lbl_extract_end.setBuddy(self.extract_end_edit)
        self.extract_fields_layout.addWidget(self.lbl_extract_start)
        self.extract_fields_layout.addWidget(self.extract_start_edit)
        self.extract_fields_layout.addWidget(self.lbl_extract_end)
        self.extract_fields_layout.addWidget(self.extract_end_edit)
        extract_single_layout.addLayout(self.extract_fields_layout)
        self.extract_opts_single = ImageExportOptionsWidget("Image Export Settings")
        extract_single_layout.addWidget(self.extract_opts_single)
        self.extract_opts_single.contentSizeChanged.connect(lambda: self._sync_frame_height(2))

        # Extract Multiple Files Page
        extract_multiple_layout = QVBoxLayout(self.extract_multiple_page)
        extract_multiple_layout.setSpacing(4)
        extract_multiple_layout.setContentsMargins(4, 4, 4, 4)
        self.file_list = DropListWidget() # change this self.file_list = QListWidget()
        self.file_list.setSelectionMode(QAbstractItemView.MultiSelection)  # Enable multiple selection
        self.file_list.setToolTip("PDF files queued for extraction. Drag and drop files here, or use Add PDF Files.")
        self.add_file_btn = QPushButton("&Add PDF Files")
        self.add_file_btn.setToolTip("Select one or more PDF files to add to the list. (Ctrl+Shift+O)")
        self.add_file_btn.clicked.connect(self.add_pdf_files)
        self.remove_file_btn = QPushButton("&Remove Selected File(s)")
        self.remove_file_btn.setToolTip("Remove the selected file(s) from the list.")
        self.remove_file_btn.clicked.connect(self.remove_pdf_file)
        file_buttons_layout = QHBoxLayout()
        file_buttons_layout.setSpacing(4)
        file_buttons_layout.setContentsMargins(4, 4, 4, 4)
        file_buttons_layout.addWidget(self.add_file_btn)
        file_buttons_layout.addWidget(self.remove_file_btn)
        extract_multiple_layout.addWidget(QLabel("Selected PDF Files:"))
        extract_multiple_layout.addWidget(self.file_list)
        extract_multiple_layout.addLayout(file_buttons_layout)
        self.extract_opts_multiple = ImageExportOptionsWidget("Image Export Settings")
        extract_multiple_layout.addWidget(self.extract_opts_multiple)
        self.extract_opts_multiple.contentSizeChanged.connect(lambda: self._sync_frame_height(3))
        extract_multiple_layout.addStretch()  # Add stretch to push content up

        # <<< ADD THIS ENTIRE SECTION FOR THE NEW PAGE >>>
        # Page Count Report Page
        report_layout = QVBoxLayout(self.report_page)
        report_layout.setSpacing(4)
        report_layout.setContentsMargins(4, 4, 4, 4)
        report_info_label = QLabel("Select a folder to scan for all PDF files (including sub-folders) and generate a page count report.")
        report_info_label.setWordWrap(True)
        
        report_folder_layout = QHBoxLayout()
        self.report_folder_edit = QLineEdit()
        self.report_folder_edit.setPlaceholderText("Select a folder to scan...")
        self.report_folder_edit.setReadOnly(True)
        self.report_folder_edit.setToolTip("Folder that will be scanned (including all sub-folders) for PDF files.")
        self.report_browse_btn = QPushButton("&Browse Folder...")
        self.report_browse_btn.setShortcut("Alt+B")
        self.report_browse_btn.setToolTip("Select the folder to scan for PDF files. (Alt+B or Ctrl+Shift+O)")
        self.report_browse_btn.clicked.connect(self.browse_report_folder)

        report_folder_layout.addWidget(self.report_folder_edit)
        report_folder_layout.addWidget(self.report_browse_btn)

        report_layout.addWidget(report_info_label)
        report_layout.addLayout(report_folder_layout)
        report_layout.addStretch() # Pushes content to the top
        
        # <<< --- ADD THIS ENTIRE SECTION FOR THE OCR PAGE --- >>>
        # Searchable PDF (OCR) Page
        ocr_layout = QVBoxLayout(self.ocr_page)
        ocr_layout.setSpacing(4)
        ocr_layout.setContentsMargins(4, 4, 4, 4)
        ocr_info_label = QLabel("Convert a non-searchable (scanned) PDF into a searchable PDF using OCR. This uses the Tesseract engine.")
        ocr_info_label.setWordWrap(True)
        
        tesseract_path_layout = QHBoxLayout()
        self.tesseract_path_edit = QLineEdit()
        # Try to find tesseract automatically on Windows
        if sys.platform == "win32":
            # Common installation paths for Tesseract
            possible_paths = [
                "C:/Program Files/Tesseract-OCR/tesseract.exe",
                "C:/Program Files (x86)/Tesseract-OCR/tesseract.exe"
            ]
            for path in possible_paths:
                if os.path.exists(path):
                    self.tesseract_path_edit.setText(path)
                    break
        self.tesseract_path_edit.setPlaceholderText("Path to tesseract.exe (if not in system PATH)")
        self.tesseract_path_edit.setToolTip("Full path to the Tesseract OCR executable. Leave blank if tesseract is already on your system PATH.")
        self.tesseract_browse_btn = QPushButton("Browse...")
        self.tesseract_browse_btn.setToolTip("Locate the tesseract.exe executable on disk.")
        self.tesseract_browse_btn.clicked.connect(self.browse_tesseract_path)
        
        tesseract_path_layout.addWidget(QLabel("Tesseract Path:"))
        tesseract_path_layout.addWidget(self.tesseract_path_edit)
        tesseract_path_layout.addWidget(self.tesseract_browse_btn)
        
        ocr_layout.addWidget(ocr_info_label)
        ocr_layout.addLayout(tesseract_path_layout)
        
        # <<< --- REPLACE THE OLD ocr_lang_layout SECTION WITH THIS --- >>>
        ocr_lang_layout = QHBoxLayout()
        # Use our new CheckableComboBox
        self.ocr_lang_combo = CheckableComboBox()
        self.ocr_lang_combo.setToolTip("Select one or more languages for OCR. Ensure the language pack is installed for Tesseract.")
        # Add a button to auto-detect languages
        self.ocr_refresh_langs_btn = QPushButton("Refresh List")
        self.ocr_refresh_langs_btn.setToolTip("Detect installed Tesseract languages")
        self.ocr_refresh_langs_btn.clicked.connect(self.discover_tesseract_languages)
        
        ocr_lang_layout.addWidget(QLabel("Language(s):"))
        ocr_lang_layout.addWidget(self.ocr_lang_combo)
        ocr_lang_layout.addWidget(self.ocr_refresh_langs_btn)
        
        ocr_layout.addLayout(ocr_lang_layout)
        # <<< --- END OF REPLACEMENT --- >>>
        
        ocr_layout.addStretch()
        
        # <<< --- ADD THIS ENTIRE SECTION FOR THE MERGE PAGE --- >>>
        # Create/Merge PDF Page
        merge_layout = QVBoxLayout(self.merge_page)
        merge_layout.setSpacing(4)
        merge_layout.setContentsMargins(4, 4, 4, 4)
        merge_info_label = QLabel("Add files (.pdf, .jpg, .png, .tif) or folders to merge into a single PDF file. Items will be merged in the order they appear in the list.")
        merge_info_label.setWordWrap(True)
        
        self.merge_list = DropListWidget() # change this self.merge_list = QListWidget()
        self.merge_list.setToolTip("Files and folders to merge, in the order they'll appear in the output PDF. Drag and drop items here, or use the buttons below.")
        #self.merge_list.setSelectionMode(QAbstractItemView.ExtendedSelection) # Allow multi-select
        
        merge_buttons_layout = QHBoxLayout()
        self.merge_add_files_btn = QPushButton("Add Files...")
        self.merge_add_files_btn.setToolTip("Select PDF or image files (.pdf, .jpg, .png, .tif) to add to the merge list. (Ctrl+Shift+O)")
        self.merge_add_files_btn.clicked.connect(self.add_merge_files)
        self.merge_add_folder_btn = QPushButton("Add Folder...")
        self.merge_add_folder_btn.setToolTip("Add an entire folder; all supported files inside it will be merged.")
        self.merge_add_folder_btn.clicked.connect(self.add_merge_folder)
        self.merge_remove_btn = QPushButton("Remove Selected")
        self.merge_remove_btn.setToolTip("Remove the selected item(s) from the merge list.")
        self.merge_remove_btn.clicked.connect(self.remove_merge_items)
        
        # <<< --- ADD THESE NEW BUTTONS AND THEIR CONNECTIONS --- >>>
        self.merge_move_up_btn = QPushButton("Move Up")
        self.merge_move_up_btn.setToolTip("Move the selected item earlier in the merge order.")
        self.merge_move_up_btn.clicked.connect(self.move_merge_item_up)
        self.merge_move_down_btn = QPushButton("Move Down")
        self.merge_move_down_btn.setToolTip("Move the selected item later in the merge order.")
        self.merge_move_down_btn.clicked.connect(self.move_merge_item_down)
        
        merge_buttons_layout.addWidget(self.merge_add_files_btn)
        merge_buttons_layout.addWidget(self.merge_add_folder_btn)
        merge_buttons_layout.addWidget(self.merge_remove_btn)
        # <<< --- ADD THE NEW WIDGETS TO THE LAYOUT --- >>>
        merge_buttons_layout.addWidget(self.merge_move_up_btn)
        merge_buttons_layout.addWidget(self.merge_move_down_btn)
        
        merge_layout.addWidget(merge_info_label)
        merge_layout.addWidget(self.merge_list)
        merge_layout.addLayout(merge_buttons_layout)
        
        # Set default visibility and animation
        self.split_radio.setChecked(True)
        self.split_radio_toggled(True)

        # Process Button and Progress Bar
        process_layout = QHBoxLayout()
        process_layout.setSpacing(4)
        process_layout.setContentsMargins(4, 4, 4, 4)
        self.process_btn = QPushButton("&Process PDF")
        self.process_btn.setShortcut("Alt+P")
        self.process_btn.setToolTip("Run the selected operation. (Alt+P or Ctrl+Enter)")
        self.process_btn.clicked.connect(self.process_pdf)
        process_layout.addWidget(self.process_btn)
        self.exit_btn = QPushButton("E&xit")
        self.exit_btn.setShortcut("Alt+X")
        self.exit_btn.setToolTip("Close the application. (Alt+X)")
        self.exit_btn.clicked.connect(self.close)
        process_layout.addWidget(self.exit_btn)
        main_layout.addLayout(process_layout)

        self.progress_bar = QProgressBar()
        self.progress_bar.setTextVisible(True)
        self.progress_bar.setToolTip("Progress of the current operation.")
        self.progress_bar.hide()
        main_layout.addWidget(self.progress_bar)

        # Status Label for Progress Tracking
        self.status_label = QLabel("Ready")
        self.status_label.setAlignment(Qt.AlignCenter)
        self.status_label.setStyleSheet("margin: 4px;")
        main_layout.addWidget(self.status_label)

        footer_label = QLabel("Developed by Samir Uddin Ahmed")
        footer_label.setAlignment(Qt.AlignCenter)
        footer_label.setStyleSheet("font-size: 10px; margin: 4px;")
        main_layout.addWidget(footer_label)

        # <<< --- ADD THIS LINE AT THE VERY END OF THE _init_ui METHOD --- >>>
        self.discover_tesseract_languages()

    def split_radio_toggled(self, checked):
        self._toggle_frame(self.mode_frames[0], checked, 200)

    def renumber_radio_toggled(self, checked):
        self._toggle_frame(self.mode_frames[1], checked, 200)

    def extract_single_radio_toggled(self, checked):
        self._toggle_frame(self.mode_frames[2], checked, 200)

    def extract_multiple_radio_toggled(self, checked):
        self._toggle_frame(self.mode_frames[3], checked, 200)

    # <<< --- ADD THESE TWO NEW METHODS --- >>>
    def ocr_radio_toggled(self, checked):
        self._toggle_frame(self.mode_frames[5], checked, 200) # Index 5 is for the OCR page
        self.browse_btn.setEnabled(not self.merge_radio.isChecked()) # Keep main browse enabled

    def merge_radio_toggled(self, checked):
        self._toggle_frame(self.mode_frames[6], checked, 200) # Index 6 is for the Merge page
        self.browse_btn.setEnabled(not checked) # Disable the main browse button

    def _toggle_frame(self, frame, checked, duration):
        # Any 'finished' handler from a previous toggle must be cleared first,
        # otherwise repeated toggles stack up multiple connections.
        try:
            self.mode_animations[self.mode_frames.index(frame)].finished.disconnect()
        except TypeError:
            pass
        anim = self.mode_animations[self.mode_frames.index(frame)]
        if checked:
            frame.setVisible(True)
            # Force an immediate, synchronous layout pass before reading
            # sizeHint(). Without this, a frame whose content changed while
            # it was hidden (e.g. the Extract-as-Image panel left set to
            # TIFF, which shows 3 extra rows) can report a stale/too-small
            # sizeHint() the first time it's shown, clipping/squishing the
            # panel until the mode is toggled away and back. Each layout
            # level is activated bottom-up since updateGeometry() alone only
            # queues an async request the parent hasn't processed yet.
            if frame.layout() and frame.layout().count():
                page = frame.layout().itemAt(0).widget()
                if page is not None and page.layout():
                    page.layout().activate()
                    page.updateGeometry()
            frame.layout().activate()
            frame.updateGeometry()
            # Small safety margin, matching _sync_frame_height /
            # _ensure_window_fits below: sizeHint() summed across several
            # nested layouts (frame -> page -> group box -> rows) can
            # under-report by a few pixels versus the final realized
            # layout, so pad slightly rather than risk a hairline clip.
            max_height = frame.sizeHint().height() + 10
            anim.setStartValue(0)
            anim.setEndValue(max_height)
            # Once the grow animation finishes, release the height cap
            # entirely so the panel can freely resize afterwards - e.g. if
            # the user changes Format to TIFF (or back) while this page is
            # already visible, it must not stay clipped by a now-stale
            # fixed maximumHeight from this animation.
            anim.finished.connect(lambda: frame.setMaximumHeight(16777215))
            anim.finished.connect(self._ensure_window_fits)
            anim.start()
        else:
            anim.setStartValue(frame.height())
            anim.setEndValue(0)
            anim.start()
            frame.setVisible(False)

    def _ensure_window_fits(self):
        """Grow (never shrink) the window if the active mode's content needs
        more vertical room than is currently available, capped to the
        screen's available height. Without this, a panel that needs more
        space than the window currently has (e.g. TIFF's extra rows) would
        have nowhere to expand into and could be squeezed/clipped even
        though its own height cap is correctly sized."""
        # Activate every intermediate layout level bottom-up, since
        # updateGeometry() alone only queues an async request the parent
        # hasn't processed yet - without this, centralWidget().sizeHint()
        # below can report a stale value from before the active frame grew.
        if self.mode_group.layout():
            self.mode_group.layout().activate()
            self.mode_group.updateGeometry()
        central = self.centralWidget()
        if central and central.layout():
            central.layout().activate()
            central.updateGeometry()
        needed = central.sizeHint().height() if central else self.sizeHint().height()
        screen = QApplication.primaryScreen()
        max_allowed = (screen.availableGeometry().height() - 60) if screen else 1000
        # Small safety margin: sizeHint() summed across several nested
        # layouts (frame -> page -> group box -> rows) can under-report by a
        # few pixels versus the final realized layout, so pad slightly
        # rather than risk a hairline clip on the last row.
        target = min(needed + 24, max_allowed)
        if self.height() < target:
            self.resize(self.width(), target)

    def _sync_frame_height(self, frame_index):
        """Keep an accordion frame's height cap matched to its content's
        actual current size. Connected to ImageExportOptionsWidget's
        contentSizeChanged signal so that switching the Format dropdown
        while the Extract page is already open grows OR shrinks the panel
        immediately, instead of clipping (too small) or leaving stale blank
        space (too large) until the mode is toggled away and back."""
        frame = self.mode_frames[frame_index]
        if not frame.isVisible():
            return
        # updateGeometry() only queues an async LayoutRequest for the parent
        # widget - it won't have been processed yet within this same call,
        # so each layout level must be activated explicitly, bottom-up,
        # before frame.sizeHint() below can be trusted.
        if frame.layout() and frame.layout().count():
            page = frame.layout().itemAt(0).widget()
            if page is not None and page.layout():
                page.layout().activate()
                page.updateGeometry()
        frame.layout().activate()
        frame.updateGeometry()
        frame.setMaximumHeight(frame.sizeHint().height() + 10)
        self._ensure_window_fits()

    def update_browse_button(self):
        # Disable Browse button for modes that don't use the single input field
        is_disabled = self.extract_multiple_radio.isChecked() or self.merge_radio.isChecked()
        self.browse_btn.setEnabled(not is_disabled)

    def _init_shortcuts(self):
        self.shortcut_start = QShortcut(QKeySequence("Alt+S"), self)
        self.shortcut_start.activated.connect(lambda: self._focus_table_cell(0))
        self.shortcut_end = QShortcut(QKeySequence("Alt+E"), self)
        self.shortcut_end.activated.connect(lambda: self._focus_table_cell(1))
        self.shortcut_prefix = QShortcut(QKeySequence("Alt+F"), self)
        self.shortcut_prefix.activated.connect(lambda: self._focus_table_cell(2))
        self.shortcut_starting = QShortcut(QKeySequence("Alt+T"), self)
        self.shortcut_starting.activated.connect(lambda: self._focus_table_cell(3))
        self.shortcut_style = QShortcut(QKeySequence("Alt+Y"), self)
        self.shortcut_style.activated.connect(self.focus_style)

        # Universal "Browse/Open" shortcut, additional to each mode's own
        # Alt+B / mnemonic. Dispatches to whichever browse/add action is
        # relevant for the currently selected operation.
        self.shortcut_browse = QShortcut(QKeySequence("Ctrl+Shift+O"), self)
        self.shortcut_browse.activated.connect(self.context_browse)

        # Universal "Process" shortcut, additional to Alt+P and the button
        # itself. Covers both the main Enter key and the numpad Enter key.
        self.shortcut_process_return = QShortcut(QKeySequence("Ctrl+Return"), self)
        self.shortcut_process_return.activated.connect(self.process_pdf)
        self.shortcut_process_enter = QShortcut(QKeySequence("Ctrl+Enter"), self)
        self.shortcut_process_enter.activated.connect(self.process_pdf)

    def context_browse(self):
        """Ctrl+Shift+O: trigger whichever 'browse/select input' action fits
        the currently active operation, mirroring that mode's own Browse/Add
        button."""
        if self.report_radio.isChecked():
            self.browse_report_folder()
        elif self.extract_multiple_radio.isChecked():
            self.add_pdf_files()
        elif self.merge_radio.isChecked():
            self.add_merge_files()
        else:
            self.browse_input()

    def _get_target_row(self):
        row = self.rules_table.currentRow()
        if row < 0:
            if self.rules_table.rowCount() == 0:
                self.add_rule()
                row = self.rules_table.rowCount() - 1
            else:
                row = 0
        return row

    def _focus_table_cell(self, col):
        row = self._get_target_row()
        self.rules_table.setCurrentCell(row, col)
        item = self.rules_table.item(row, col)
        if item is None:
            item = QTableWidgetItem("")
            self.rules_table.setItem(row, col, item)
        self.rules_table.editItem(item)

    def focus_style(self):
        row = self._get_target_row()
        self.rules_table.setCurrentCell(row, 4)
        widget = self.rules_table.cellWidget(row, 4)
        if widget:
            widget.setFocus()

    def focus_dpi(self):
        if self.extract_single_radio.isChecked():
            self.extract_opts_single.dpi_combo.setFocus()
        elif self.extract_multiple_radio.isChecked():
            self.extract_opts_multiple.dpi_combo.setFocus()

    def _init_menu(self):
        view_menu = self.menuBar().addMenu("&View")
        theme_menu = view_menu.addMenu('Change Theme')
        default_action = QAction("Default Theme", self)
        default_action.setToolTip("Switch to the default color theme.")
        default_action.setStatusTip("Switch to the default color theme.")
        dark_action = QAction("Dark Theme", self)
        dark_action.setToolTip("Switch to a dark color theme.")
        dark_action.setStatusTip("Switch to a dark color theme.")
        light_action = QAction("Light Theme", self)
        light_action.setToolTip("Switch to a light color theme.")
        light_action.setStatusTip("Switch to a light color theme.")
        default_action.triggered.connect(lambda: self.set_theme(DEFAULT_THEME))
        dark_action.triggered.connect(lambda: self.set_theme(DARK_THEME))
        light_action.triggered.connect(lambda: self.set_theme(LIGHT_THEME))
        theme_menu.addAction(default_action)
        theme_menu.addAction(dark_action)
        theme_menu.addAction(light_action)

        help_menu = self.menuBar().addMenu("&Help")
        help_action = QAction("Help", self)
        help_action.setToolTip("Open the Help guide for this tool.")
        help_action.setStatusTip("Open the Help guide for this tool.")
        about_action = QAction("About", self)
        about_action.setToolTip("View version and developer information.")
        about_action.setStatusTip("View version and developer information.")
        help_action.triggered.connect(self.show_help)
        about_action.triggered.connect(self.show_about)
        help_menu.addAction(help_action)
        help_menu.addAction(about_action)

    def set_theme(self, stylesheet):
        self.setStyleSheet(stylesheet)

    def show_help(self):
        dialog = QDialog(self)
        dialog.setWindowTitle("Help - Pdf Utility Tool")
        dialog.setMinimumSize(600, 400)
        dialog.setStyleSheet(self.styleSheet())  # Apply the current theme

        layout = QVBoxLayout(dialog)

        text_edit = QTextEdit()
        text_edit.setReadOnly(True)  # Make text read-only but selectable
        text_edit.setHtml("""
            <h2>Pdf Utility Tool - Help</h2>
            <h3>1. Introduction</h3>
            <p>This tool provides a comprehensive suite of functions to split, renumber, count, convert, and merge PDF files. Use the following operations to manage your documents efficiently.</p>
            <p><strong>Global shortcuts</strong> (work in every mode, in addition to each mode's own shortcut): <strong>Ctrl+Shift+O</strong> triggers that mode's Browse/Add action, and <strong>Ctrl+Enter</strong> runs Process PDF.</p>

            <h3>2. Available Operations</h3>
            <ul>
                <li><strong>1. Split PDF (Alt+1)</strong>: Extract a specific page range into a new PDF.</li>
                <li><strong>2. Renumber Page Labels (Alt+2)</strong>: Customize page numbering with various styles and prefixes.</li>
                <li><strong>3. Extract Pages as Image (Single File) (Alt+3)</strong>: Convert a page range from one PDF into image files (JPEG, PNG, TIFF, BMP, GIF, WEBP, PPM, or JPEG 2000), with full control over DPI, color mode, and format-specific compression/quality.</li>
                <li><strong>4. Extract Pages as Image (Multiple Files) (Alt+4)</strong>: Batch convert all pages from multiple PDFs into image files, using the same configurable format/quality settings.</li>
                <li><strong>5. Page Count Report (Alt+5)</strong>: Scan a folder and its sub-folders to generate a detailed page count report for all PDFs found.</li>
                <li><strong>6. Create Searchable PDF (OCR) (Alt+6)</strong>: Convert a non-searchable (scanned) PDF into a fully searchable document using the Tesseract engine, with multi-language support.</li>
                <li><strong>7. Create/Merge PDF from Files (Alt+7)</strong>: Combine multiple files (PDFs, images) and entire folders into a single PDF document.</li>
            </ul>

            <h3>3. Steps to Use the Tool</h3>
            <ol>
                <li><strong>Select an Operation</strong>: Use Alt+1 to Alt+7 to choose an operation.</li>
                <li><strong>Load File(s)/Folder(s)</strong>:
                    <ul>
                        <li>For single-file operations (Split, Renumber, Extract Single, OCR): Click 'Browse' (Alt+B or Ctrl+Shift+O) to select one PDF file.</li>
                        <li>For multi-file operations (Extract Multiple, Merge): Use the 'Add' buttons (Ctrl+Shift+O also opens the Add dialog) to select files, or drag and drop files/folders directly onto the list.</li>
                        <li>For the Page Count Report: Click 'Browse Folder...' (Alt+B or Ctrl+Shift+O) to select the directory you want to scan.</li>
                    </ul>
                </li>
                <li><strong>Adjust Settings</strong>:
                    <ul>
                        <li>For Split/Extract: Enter the start and end page numbers.</li>
                        <li>For Extract as Image: Also choose an output Format (JPEG, PNG, TIFF, BMP, GIF, WEBP, PPM, JPEG 2000), DPI, Color Mode (Color/Grayscale/Monochrome), and any format-specific options (JPEG/WEBP quality, PNG compression level, TIFF compression, Resolution Unit, and multi-page TIFF), plus an optional custom output folder.</li>
                        <li>For Renumber: Add rules to the table for custom page labels.</li>
                        <li>For OCR: Verify the Tesseract path and select one or more languages for text recognition. Use 'Refresh List' to find installed languages.</li>
                        <li>For Merge: Add files and folders to the list. Use the 'Move Up' and 'Move Down' buttons to set the merge order.</li>
                    </ul>
                </li>
                <li><strong>Process PDF</strong>: Click 'Process PDF' (Alt+P or Ctrl+Enter) to execute the selected operation.</li>
            </ol>

            <h3>4. Detailed Explanation: Advanced Features</h3>
            <h4>4.1. Extract Pages as Image - Export Options</h4>
            <p>This feature works like Adobe Acrobat's "Save As Image" dialog, giving you full control over the rasterized output.
            <ul>
                <li><strong>Format</strong>: JPEG, PNG, TIFF, BMP, GIF, WEBP, PPM, or JPEG 2000.</li>
                <li><strong>DPI</strong>: Pick a preset or type any custom resolution. This value is embedded in the saved file's metadata, so Windows Explorer's Properties dialog and other viewers report the correct resolution.</li>
                <li><strong>Color Mode</strong>: Color (RGB), Grayscale, or Monochrome (dithered black &amp; white).</li>
                <li><strong>Quality</strong>: Lossy quality (1-100%) for JPEG and WEBP.</li>
                <li><strong>PNG Compression</strong>: 0 (none/fastest) to 9 (maximum/smallest file).</li>
                <li><strong>TIFF Compression</strong>: None, LZW, ZIP/Deflate, PackBits, CCITT Group 4 (monochrome only, ideal for scanned text), or JPEG. You can also combine all extracted pages into a single multi-page TIFF instead of one file per page.</li>
                <li><strong>Resolution Unit (TIFF)</strong>: Choose whether the embedded resolution is expressed in Inches (dpi) or Centimeters (dpcm). This only affects how the value is labeled in the file's metadata, not the actual pixel dimensions rendered.</li>
                <li><strong>Custom Output Folder</strong>: By default images are saved next to the source PDF in a folder named after it; check "Save to custom folder" to choose a different destination.</li>
            </ul>
            </p>

            <h4>4.2. Create Searchable PDF (OCR)</h4>
            <p>This feature analyzes images of text in your PDF and adds an invisible text layer on top, making the document searchable and its content copyable.
            <ul>
                <li><strong>Tesseract Path</strong>: The tool will try to find Tesseract automatically. If it fails, you must manually browse to the `tesseract.exe` file.</li>
                <li><strong>Language Selection</strong>: You can select multiple languages for documents that contain mixed-language text (e.g., English and German). Click 'Refresh List' to auto-detect all Tesseract language packs installed on your system. Use '(Select All)' and '(Select None)' for quick selections.</li>
            </ul>
            </p>

            <h4>4.3. Create/Merge PDF from Files</h4>
            <p>This versatile feature assembles a new PDF from various sources.
            <ul>
                <li><strong>Supported Files</strong>: You can add PDFs and common image formats like .jpg, .png, and multi-page .tif files.</li>
                <li><strong>Add Folder</strong>: When you add a folder, the tool finds all supported files within it (including in sub-folders) and adds them to the list.</li>
                <li><strong>Drag and Drop</strong>: Save time by dragging files and folders directly from your file explorer onto the list widget.</li>
                <li><strong>Order is Key</strong>: The final PDF will be created in the exact order the items appear in the list. Use 'Move Up' and 'Move Down' to arrange them before processing.</li>
            </ul>
            </p>

            <h3>5. Examples</h3>
            <p><strong>Example 1: Splitting a PDF</strong><br>
            - Select "Split PDF".<br>
            - Browse to "document.pdf", enter "5" as Start and "10" as End.<br>
            - Click "Process PDF" to create "document_split_5-10.pdf".</p>
            
            <p><strong>Example 2: Creating a Searchable PDF</strong><br>
            - Select "Create Searchable PDF (OCR)".<br>
            - Browse to your scanned "invoice.pdf".<br>
            - In the Language(s) dropdown, check both "English (eng)" and "French (fra)".<br>
            - Click "Process PDF" to create "invoice_searchable.pdf". You can now search for text in both languages.</p>

            <p><strong>Example 3: Merging a Report</strong><br>
            - Select "Create/Merge PDF from Files".<br>
            - Click 'Add Files' and select "cover_page.pdf".<br>
            - Drag and drop a folder named "Chapter_Images" onto the list.<br>
            - Add "appendix.pdf". Use the 'Move Up' button to place it before the "Chapter_Images" folder.<br>
            - Click 'Process PDF' and save the output as "Final_Report.pdf".</p>

            <h3>6. Tips</h3>
            <ul>
                <li>Use keyboard shortcuts (Alt+S/E/F/T/Y) to edit fields quickly in the Renumber table.</li>
                <li>For OCR to work with other languages, you must have the corresponding Tesseract language packs installed on your system.</li>
                <li>Drag and Drop is the fastest way to add items to the "Extract Multiple" and "Merge" lists.</li>
                <li>Monitor the progress bar and status label for real-time updates during processing.</li>
            </ul>
        """)
        layout.addWidget(text_edit)

        buttons = QDialogButtonBox(QDialogButtonBox.Ok)
        buttons.accepted.connect(dialog.accept)
        layout.addWidget(buttons)

        dialog.exec_()

    def show_about(self):
        dialog = QDialog(self)
        dialog.setWindowTitle("About - Pdf Utility Tool")
        dialog.setMinimumSize(400, 300)
        dialog.setStyleSheet(self.styleSheet())  # Apply the current theme

        layout = QVBoxLayout(dialog)

        text_edit = QTextEdit()
        text_edit.setReadOnly(True)  # Make text read-only but selectable
        text_edit.setHtml("""
            <h2>About Pdf Utility Tool</h2>
            <h3>Overview</h3>
            <p>The Pdf Utility Tool is a comprehensive utility for managing PDF files. Version 3.2.1, developed by Samir Uddin Ahmed, provides an intuitive interface for a wide range of document management tasks, from splitting and renumbering to advanced OCR and file merging.</p>

            <h3>Features</h3>
            <ul>
                <li><strong>Split PDF (Alt+1)</strong>: Extract a specific range of pages into a new PDF.</li>
                <li><strong>Renumber Page Labels (Alt+2)</strong>: Apply custom numbering styles with prefixes.</li>
                <li><strong>Extract Pages as Image (Alt+3 & 4)</strong>: Convert PDF pages to JPEG, PNG, TIFF, BMP, GIF, WEBP, PPM, or JPEG 2000 images from single or multiple files, with Acrobat-style DPI, color mode, quality/compression, and multi-page TIFF options.</li>
                <li><strong>Page Count Report (Alt+5)</strong>: Recursively scan a directory to generate a detailed report of page counts for all PDF files.</li>
                <li><strong>Create Searchable PDF (OCR) (Alt+6)</strong>: Convert scanned, non-searchable PDFs into fully searchable documents with multi-language support.</li>
                <li><strong>Create/Merge PDF from Files (Alt+7)</strong>: Combine various sources (PDFs, images like JPG/PNG/TIF, entire folders) into a single, ordered PDF. Supports drag-and-drop and item reordering.</li>
            </ul>

            <h3>Technical Details</h3>
            <p>Built using:
            <ul>
                <li><strong>PyQt5</strong> for the graphical user interface.</li>
                <li><strong>PyPDF</strong> for core PDF manipulation.</li>
                <li><strong>PyMuPDF</strong> and <strong>Pillow</strong> for PDF rendering and image handling.</li>
                <li><strong>pytesseract</strong> and <strong>OpenCV</strong> for OCR integration.</li>
                <li>Depends on the external <strong>Tesseract-OCR Engine</strong> for text recognition.</li>
            </ul></p>

            <h3>Version Information</h3>
            <p><strong>Version:</strong> 3.2.1<br>
            <strong>Developer:</strong> Samir Uddin Ahmed<br>
            <strong>Release Date:</strong> August 13, 2026</p>

            <h3>Contact</h3>
            <p>For support or feedback, contact Samir Uddin Ahmed at <a href="mailto:samirahmed007@gamil.com">samirahmed007@gamil.com</a>.</p>
        """)
        layout.addWidget(text_edit)

        buttons = QDialogButtonBox(QDialogButtonBox.Ok)
        buttons.accepted.connect(dialog.accept)
        layout.addWidget(buttons)

        dialog.exec_()

    def browse_input(self):
        filename, _ = QFileDialog.getOpenFileName(self, "Select Input PDF", "", "PDF Files (*.pdf)")
        if filename:
            self.input_edit.setText(filename)
            try:
                reader = PdfReader(filename)
                total_pages = len(reader.pages)
                if self.split_radio.isChecked():
                    self.split_start_edit.setText("1")
                    self.split_end_edit.setText(str(total_pages))
                elif self.extract_single_radio.isChecked():
                    self.extract_start_edit.setText("1")
                    self.extract_end_edit.setText(str(total_pages))
                    # Set default DPI for single file extraction
                    default_dpi = get_default_dpi(filename)
                    self.extract_opts_single.dpi_combo.setCurrentText(str(default_dpi))
            except Exception as e:
                self.split_start_edit.setText("1")
                self.split_end_edit.setText("1")
                self.extract_start_edit.setText("1")
                self.extract_end_edit.setText("1")

    def add_pdf_files(self):
        files, _ = QFileDialog.getOpenFileNames(self, "Select PDF Files", "", "PDF Files (*.pdf)")
        if files:
            self.file_list.addItems(files)
            # Set default DPI for multiple file extraction based on the first PDF
            if files:
                default_dpi = get_default_dpi(files[0])
                self.extract_opts_multiple.dpi_combo.setCurrentText(str(default_dpi))

    def add_rule(self):
        row = self.rules_table.rowCount()
        self.rules_table.insertRow(row)
        try:
            reader = PdfReader(self.input_edit.text())
            total_pages = len(reader.pages)
            self.rules_table.setItem(row, 0, QTableWidgetItem("1"))
            self.rules_table.setItem(row, 1, QTableWidgetItem(str(total_pages)))
        except Exception as e:
            self.rules_table.setItem(row, 0, QTableWidgetItem("1"))
            self.rules_table.setItem(row, 1, QTableWidgetItem("1"))
        self.rules_table.setItem(row, 2, QTableWidgetItem(""))
        self.rules_table.setItem(row, 3, QTableWidgetItem("1"))
        style_combo = QComboBox()
        style_combo.setEditable(False)
        style_combo.setToolTip("Numbering style applied to this rule's page range (e.g. 1,2,3 / i,ii,iii / A,B,C).")
        #style_combo.setStyleSheet("""
        #    QComboBox {
        #        background-color: palette(base);
        #        color: palette(text);
        #        border: 1px solid palette(mid);
        #        border-radius: 4px;
        #        padding: 4px;
        #        margin: 2px;
        #    }
        #    QComboBox QAbstractItemView {
        #        background-color: palette(base);
        #        border: 1px solid palette(mid);
        #        color: palette(text);
        #        selection-background-color: palette(highlight);
        #        border-radius: 4px;
        #    }
        #""")
        for style in STYLE_MAP.keys():
            style_combo.addItem(style)
        self.rules_table.setCellWidget(row, 4, style_combo)
        self._focus_table_cell(0)

    def remove_rule(self):
        selected = self.rules_table.selectedItems()
        if not selected:
            QMessageBox.warning(self, "Warning", "No rule selected to remove.")
            return
        rows = list(set(item.row() for item in selected))
        for row in sorted(rows, reverse=True):
            self.rules_table.removeRow(row)

    def remove_pdf_file(self):
        # Get all selected items in the file_list
        selected_items = self.file_list.selectedItems()
        if not selected_items:
            QMessageBox.warning(self, "Warning", "No file selected to remove.")
            return
        # Remove each selected item individually
        for item in selected_items:
            row = self.file_list.row(item)
            self.file_list.takeItem(row)

    # <<< --- ADD THESE NEW METHODS --- >>>
    def browse_tesseract_path(self):
        filename, _ = QFileDialog.getOpenFileName(self, "Select Tesseract Executable", "", "Executable Files (tesseract.exe)")
        if filename:
            self.tesseract_path_edit.setText(filename)
    
    def add_merge_files(self):
        files, _ = QFileDialog.getOpenFileNames(self, "Select Files to Merge", "", "Supported Files (*.pdf *.jpg *.jpeg *.png *.tif *.tiff)")
        if files:
            self.merge_list.addItems(files)
    
    def add_merge_folder(self):
        folder = QFileDialog.getExistingDirectory(self, "Select Folder to Add")
        if folder:
            self.merge_list.addItem(folder) # Add the folder path as a single item
    
    def remove_merge_items(self):
        selected_items = self.merge_list.selectedItems()
        if not selected_items:
            QMessageBox.warning(self, "Warning", "No items selected to remove.")
            return
        for item in selected_items:
            self.merge_list.takeItem(self.merge_list.row(item))

    # <<< --- ADD THESE TWO NEW METHODS --- >>>
    def move_merge_item_up(self):
        currentRow = self.merge_list.currentRow()
        if currentRow > 0: # Check if it's not the first item
            item = self.merge_list.takeItem(currentRow)
            self.merge_list.insertItem(currentRow - 1, item)
            self.merge_list.setCurrentRow(currentRow - 1)
    
    def move_merge_item_down(self):
        currentRow = self.merge_list.currentRow()
        # Check if it's not the last item
        if currentRow > -1 and currentRow < self.merge_list.count() - 1:
            item = self.merge_list.takeItem(currentRow)
            self.merge_list.insertItem(currentRow + 1, item)
            self.merge_list.setCurrentRow(currentRow + 1)

    # <<< ADD THESE THREE NEW METHODS >>>
    def report_radio_toggled(self, checked):
        self._toggle_frame(self.mode_frames[4], checked, 200)
        self.browse_btn.setEnabled(not checked) # Disable the main browse button

    def browse_report_folder(self):
        folder = QFileDialog.getExistingDirectory(self, "Select Folder to Scan")
        if folder:
            self.report_folder_edit.setText(folder)

    def generate_page_count_report(self):
        folder_path = self.report_folder_edit.text().strip()
        if not folder_path or not os.path.isdir(folder_path):
            QMessageBox.warning(self, "Input Error", "Please select a valid folder to scan.")
            self.progress_bar.hide()
            self.status_label.setText("Ready")
            return

        try:
            timestamp = datetime.now().strftime('%Y-%m-%d_%H%M%S')
            report_filename = f"page_count_report_{timestamp}.txt"
            report_file_path = os.path.join(folder_path, report_filename)
        except Exception as e:
            QMessageBox.critical(self, "Error", f"Could not create report filename: {e}")
            self.progress_bar.hide()
            self.status_label.setText("Ready")
            return
            
        self.status_label.setText("Scanning for PDF files...")
        QApplication.processEvents()
        
        pdf_files = []
        for root, _, files in os.walk(folder_path):
            for file in files:
                if file.lower().endswith('.pdf'):
                    pdf_files.append(os.path.join(root, file))

        if not pdf_files:
            QMessageBox.information(self, "No Files Found", "No PDF files were found in the selected folder or its sub-folders.")
            self.progress_bar.hide()
            self.status_label.setText("Ready")
            return
            
        self.progress_bar.setRange(0, len(pdf_files))
        
        report_data = []
        total_page_count = 0
        
        # --- START: New logic to track sub-folder counts ---
        folder_counts = {}
        # --- END: New logic ---
        
        for i, pdf_path in enumerate(pdf_files):
            self.progress_bar.setValue(i + 1)
            self.status_label.setText(f"Processing {i+1}/{len(pdf_files)}: {os.path.basename(pdf_path)}")
            QApplication.processEvents()
            
            relative_path = os.path.relpath(pdf_path, folder_path)
            
            # --- START: New logic to update sub-folder dictionary ---
            # Get the directory part of the relative path. If it's a root file, this will be empty.
            dir_name = os.path.dirname(relative_path)
            # Use a placeholder for root files to group them.
            if dir_name == '':
                dir_name = "(Root Folder)"
            
            if dir_name not in folder_counts:
                folder_counts[dir_name] = {'file_count': 0, 'page_count': 0}
            # --- END: New logic ---
            
            try:
                reader = PdfReader(pdf_path)
                page_count = len(reader.pages)
                total_page_count += page_count
                report_data.append((relative_path, page_count))
                
                # --- START: New logic to increment counts ---
                folder_counts[dir_name]['file_count'] += 1
                folder_counts[dir_name]['page_count'] += page_count
                # --- END: New logic ---
                
            except Exception as e:
                report_data.append((relative_path, f"ERROR - {e}"))
                # Also count the errored file in its folder
                folder_counts[dir_name]['file_count'] += 1

        try:
            max_count = 0
            for _, count in report_data:
                if isinstance(count, int) and count > max_count:
                    max_count = count
            
            page_count_header = "Page Count"
            column_width = max(len(str(max_count)), len(page_count_header))

            with open(report_file_path, 'w', encoding='utf-8') as f:
                f.write(f"PDF Page Count Report\n")
                f.write(f"Scanned Folder: {folder_path}\n")
                f.write(f"Report Generated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n")
                f.write("="*80 + "\n\n")

                f.write("--- Detailed File List ---\n")
                header = f"{page_count_header:<{column_width}}\tFile Path\n"
                underline = f"{'-'*column_width}\t{'---------'}\n"
                f.write(header)
                f.write(underline)
                
                for path, count in sorted(report_data, key=lambda item: str(item[0])):
                    count_str = str(count)
                    f.write(f"{count_str:<{column_width}}\t{path}\n")
                
                # --- START: New section for writing sub-folder summary ---
                f.write("\n\n" + "="*80 + "\n\n")
                f.write("--- Sub-folder Summary ---\n")
                
                # Determine padding for the summary table
                summary_page_col_width = max(len("Total Pages"), max((len(str(d['page_count'])) for d in folder_counts.values()), default=0))
                summary_file_col_width = max(len("Files"), max((len(str(d['file_count'])) for d in folder_counts.values()), default=0))

                summary_header = (
                    f"{'Folder':<40}"
                    f"{'Total Pages':>{summary_page_col_width}}"
                    f"{'Files':>{summary_file_col_width + 4}}\n" # Add extra space
                )
                summary_underline = (
                    f"{'-'*40}"
                    f"{' ' * 4}{'-'*summary_page_col_width}"
                    f"{' ' * 4}{'-'*summary_file_col_width}\n"
                )
                f.write(summary_header)
                f.write(summary_underline)

                # Write data for each folder, sorted alphabetically
                for dir_name, counts in sorted(folder_counts.items()):
                    folder_display = dir_name if len(dir_name) <= 40 else dir_name[:37] + "..."
                    f.write(
                        f"{folder_display:<40}"
                        f"{str(counts['page_count']):>{summary_page_col_width}}"
                        f"{str(counts['file_count']):>{summary_file_col_width + 4}}\n"
                    )
                # --- END: New section ---

                f.write("\n" + "="*80 + "\n\n")
                f.write("--- Grand Total ---\n")
                f.write(f"Total Pages Across All Files: {total_page_count}\n")
                f.write(f"Total PDF Files Found: {len(pdf_files)}\n")

            self.status_label.setText(f"Report generated successfully for {len(pdf_files)} files.")
            QMessageBox.information(self, "Success", f"Page count report saved automatically to:\n{report_file_path}")
        except Exception as e:
            QMessageBox.critical(self, "File Error", f"Could not save report file:\n{e}")
        
        self.progress_bar.hide()

    # <<< --- ADD THESE TWO NEW CORE LOGIC METHODS --- >>>
    def run_ocr_on_pdf(self):
        input_file = self.input_edit.text().strip()
        tesseract_path = self.tesseract_path_edit.text().strip()
    
        if tesseract_path:
            pytesseract.pytesseract.tesseract_cmd = tesseract_path
    
        try:
            # Verify Tesseract installation
            pytesseract.get_tesseract_version()
        except Exception as e:
            QMessageBox.critical(self, "Tesseract Error", f"Tesseract is not installed or the path is incorrect.\nError: {e}")
            self.progress_bar.hide()
            self.status_label.setText("Ready")
            return
    
        try:
            doc = fitz.open(input_file)
            total_pages = len(doc)
            writer = PdfWriter()
    
            self.progress_bar.setRange(0, total_pages)
            
            # <<< --- REPLACE THE OLD LANGUAGE CODE LOGIC WITH THIS NEW LOGIC --- >>>
            selected_langs = self.ocr_lang_combo.current_checked()
            if not selected_langs:
                QMessageBox.warning(self, "Input Error", "Please select at least one language for OCR.")
                self.progress_bar.hide()
                self.status_label.setText("Ready")
                return
                
            # Format for Tesseract: 'lang1+lang2+...'
            lang_code = '+'.join(selected_langs)
            # <<< --- END OF REPLACEMENT --- >>>
            
            for i, page in enumerate(doc):
                self.status_label.setText(f"Performing OCR on page {i+1}/{total_pages} (Lang: {lang_code})...")
                self.progress_bar.setValue(i + 1)
                QApplication.processEvents()
    
                # Convert page to an image
                pix = page.get_pixmap(dpi=300)
                img_bytes = pix.tobytes("png")
                nparr = np.frombuffer(img_bytes, np.uint8)
                img = cv2.imdecode(nparr, cv2.IMREAD_COLOR)
    
                # Use Tesseract to create a searchable PDF page from the image
                pdf_page_data = pytesseract.image_to_pdf_or_hocr(img, extension='pdf', lang=lang_code)# <<< --- MODIFY THIS LINE TO INCLUDE THE 'lang' PARAMETER
                
                # Add the new searchable page to our output writer
                with io.BytesIO(pdf_page_data) as temp_pdf_stream:
                    reader = PdfReader(temp_pdf_stream)
                    writer.add_page(reader.pages[0])
    
            base_name = os.path.splitext(input_file)[0]
            out_file = f"{base_name}_searchable.pdf"
            with open(out_file, "wb") as f_out:
                writer.write(f_out)
    
            self.status_label.setText(f"Successfully created searchable PDF: {out_file}")
            QMessageBox.information(self, "Success", f"Searchable PDF saved as:\n{out_file}")
    
        except Exception as e:
            QMessageBox.critical(self, "OCR Error", f"An error occurred during OCR processing: {e}")
        finally:
            self.progress_bar.hide()
            self.status_label.setText("Ready")
    
    # <<< --- ADD THIS ENTIRE NEW METHOD --- >>>
    def discover_tesseract_languages(self):
        self.status_label.setText("Detecting Tesseract languages...")
        QApplication.processEvents()
        try:
            tesseract_path = self.tesseract_path_edit.text().strip()
            if tesseract_path:
                pytesseract.pytesseract.tesseract_cmd = tesseract_path
                
            # The 'all' parameter is crucial for getting all installed languages
            installed_langs = pytesseract.get_languages(config='--list-langs')
            
            # The result includes header lines, so we filter for actual language codes (usually 3 letters)
            # Exclude 'osd' (orientation and script detection) as it's not a language.
            raw_codes = [lang for lang in installed_langs if len(lang) == 3 and lang != 'osd']
            
            # <<< FIX: Remove duplicates and sort alphabetically >>>
            lang_codes = sorted(list(set(raw_codes)))
            
            if not lang_codes:
                # Fallback if detection fails
                lang_codes = ['eng', 'deu', 'fra', 'spa']
                QMessageBox.warning(self, "Language Detection", "Could not automatically detect Tesseract languages. Displaying a default list.")
            
            # Populate our checkable combobox, keeping 'eng' checked by default
            self.ocr_lang_combo.add_items(lang_codes, default_checked=['eng'])
            self.status_label.setText(f"Found {len(lang_codes)} Tesseract languages.")
    
        except Exception as e:
            self.ocr_lang_combo.add_items(['eng'])
            QMessageBox.critical(self, "Tesseract Error", f"Could not find or communicate with Tesseract to get languages.\nMake sure the path is correct.\nError: {e}")
            self.status_label.setText("Ready")
    
    def create_and_merge_pdf(self):
        items = [self.merge_list.item(i).text() for i in range(self.merge_list.count())]
        if not items:
            QMessageBox.warning(self, "Input Error", "Please add files or folders to merge.")
            self.progress_bar.hide()
            self.status_label.setText("Ready")
            return
    
        # Ask user for output file path
        output_file, _ = QFileDialog.getSaveFileName(self, "Save Merged PDF As", "", "PDF Files (*.pdf)")
        if not output_file:
            self.progress_bar.hide()
            self.status_label.setText("Ready")
            return
    
        writer = PdfWriter()
        supported_images = ('.jpg', '.jpeg', '.png', '.tif', '.tiff')
        all_files = []
    
        # Expand folders into file lists
        for item in items:
            if os.path.isdir(item):
                # Use a sorted list for predictable order
                for ext in supported_images + ('.pdf',):
                    all_files.extend(sorted(glob.glob(os.path.join(item, f"**/*{ext}"), recursive=True)))
            elif os.path.isfile(item):
                all_files.append(item)
        
        if not all_files:
            QMessageBox.warning(self, "Input Error", "No compatible files found in the selected items.")
            return
    
        self.progress_bar.setRange(0, len(all_files))
        
        try:
            for i, file_path in enumerate(all_files):
                self.status_label.setText(f"Processing {i+1}/{len(all_files)}: {os.path.basename(file_path)}")
                self.progress_bar.setValue(i + 1)
                QApplication.processEvents()
    
                if file_path.lower().endswith('.pdf'):
                    reader = PdfReader(file_path)
                    writer.append_pages_from_reader(reader)
    
                elif file_path.lower().endswith(supported_images):
                    with Image.open(file_path) as img:
                        # <<< START OF CHANGES FOR TIF AND IMAGE HANDLING >>>
                        
                        # This loop handles multi-page TIFs. For other formats, it runs once.
                        page_num = 0
                        while True:
                            try:
                                # Move to the current page/frame in the image file
                                img.seek(page_num)
                                
                                # Convert the current page to a standard format (RGB)
                                # This is the key fix for incompatible TIF formats.
                                current_page_img = img.convert('RGB')
                                
                                with io.BytesIO() as img_byte_arr:
                                    # Save the converted page as a PDF in memory
                                    current_page_img.save(img_byte_arr, format='PDF')
                                    img_byte_arr.seek(0)
                                    
                                    # Add this single-page PDF to our main writer
                                    img_pdf_reader = PdfReader(img_byte_arr)
                                    writer.add_page(img_pdf_reader.pages[0])
                                
                                page_num += 1
    
                            except EOFError:
                                # End of file, we have processed all pages
                                break
                        # <<< END OF CHANGES FOR TIF AND IMAGE HANDLING >>>
    
            with open(output_file, "wb") as f_out:
                writer.write(f_out)
    
            self.status_label.setText(f"Successfully merged {len(all_files)} items into {os.path.basename(output_file)}")
            QMessageBox.information(self, "Success", f"Merged PDF saved as:\n{output_file}")
        
        except Exception as e:
            QMessageBox.critical(self, "Merge Error", f"An error occurred: {e}")
        finally:
            self.progress_bar.hide()
            self.status_label.setText("Ready")

    def process_pdf(self):
        self.progress_bar.setValue(0)
        self.progress_bar.show()
        self.status_label.setText("Starting processing...")
        QApplication.processEvents()

        if self.extract_multiple_radio.isChecked():
            pdf_files = [self.file_list.item(i).text() for i in range(self.file_list.count())]
            if not pdf_files:
                QMessageBox.warning(self, "Input Error", "Please select at least one PDF file.")
                self.progress_bar.hide()
                self.status_label.setText("Ready")
                return
            opts = self.extract_opts_multiple.get_settings()
            try:
                dpi = int(opts["dpi_text"])
                if dpi <= 0:
                    raise ValueError("DPI must be a positive integer.")
            except Exception as ex:
                QMessageBox.critical(self, "Extraction Error", f"Invalid DPI value: {ex}")
                self.progress_bar.hide()
                self.status_label.setText("Ready")
                return
            total_pages_all = 0
            for pdf_file in pdf_files:
                try:
                    reader = PdfReader(pdf_file)
                    total_pages_all += len(reader.pages)
                except Exception as e:
                    QMessageBox.warning(self, "Error", f"Could not read {pdf_file}: {str(e)}")
                    self.progress_bar.hide()
                    self.status_label.setText("Ready")
                    return
            self.progress_bar.setRange(0, total_pages_all)
            pages_processed = 0
            for i, pdf_file in enumerate(pdf_files):
                try:
                    reader = PdfReader(pdf_file)
                    total_pages = len(reader.pages)
                    self.status_label.setText(f"Processing file {i+1}/{len(pdf_files)}: {os.path.basename(pdf_file)}")
                    count, _ = extract_pages_as_images(
                        pdf_file, 1, total_pages, dpi,
                        image_format=opts["image_format"],
                        color_mode=opts["color_mode"],
                        jpeg_quality=opts["jpeg_quality"],
                        png_compress_level=opts["png_compress_level"],
                        webp_quality=opts["webp_quality"],
                        tiff_compression=opts["tiff_compression"],
                        resolution_unit=opts["resolution_unit"],
                        multi_page_tiff=opts["multi_page_tiff"],
                        output_folder=opts["output_folder"],
                        progress_bar=self.progress_bar,
                        status_label=self.status_label,
                    )
                    pages_processed += count
                    self.progress_bar.setValue(pages_processed)
                    QApplication.processEvents()
                except Exception as e:
                    QMessageBox.warning(self, "Extraction Error", f"Error processing {pdf_file}: {str(e)}")
            self.status_label.setText(f"Completed: Extracted {pages_processed} pages from {len(pdf_files)} files")
            QMessageBox.information(self, "Success", f"Extracted pages as {opts['image_format']} from {len(pdf_files)} PDF file(s).")
            self.progress_bar.hide()
            return
        elif self.report_radio.isChecked():
            self.generate_page_count_report()
            return

        # <<< --- ADD THESE TWO ELIF BLOCKS HERE, BEFORE THE "input_file" CHECK --- >>>
        elif self.ocr_radio.isChecked():
            self.run_ocr_on_pdf()
            return
            
        elif self.merge_radio.isChecked():
            self.create_and_merge_pdf()
            return

        input_file = self.input_edit.text().strip()
        if not input_file:
            QMessageBox.warning(self, "Input Error", "Please select an input PDF file.")
            self.progress_bar.hide()
            self.status_label.setText("Ready")
            return

        try:
            reader = PdfReader(input_file)
            total_pages = len(reader.pages)
        except Exception as e:
            QMessageBox.critical(self, "PDF Error", f"Could not open PDF:\n{e}")
            self.progress_bar.hide()
            self.status_label.setText("Ready")
            return

        if self.extract_single_radio.isChecked():
            extract_start_str = self.extract_start_edit.text().strip()
            extract_end_str = self.extract_end_edit.text().strip()
            opts = self.extract_opts_single.get_settings()
            if not extract_start_str or not extract_end_str:
                QMessageBox.warning(self, "Extraction Error", "Please enter both Extract Start and End pages.")
                self.progress_bar.hide()
                self.status_label.setText("Ready")
                return
            try:
                extract_start = int(extract_start_str)
                extract_end = int(extract_end_str)
                dpi = int(opts["dpi_text"])
                if dpi <= 0:
                    raise ValueError("DPI must be a positive integer.")
                if extract_start < 1 or extract_end < extract_start or extract_end > total_pages:
                    raise ValueError("Invalid extraction range.")
            except Exception as ex:
                QMessageBox.critical(self, "Extraction Range Error", f"Error in extraction range or DPI: {ex}")
                self.progress_bar.hide()
                self.status_label.setText("Ready")
                return
            try:
                count, out_path = extract_pages_as_images(
                    input_file, extract_start, extract_end, dpi,
                    image_format=opts["image_format"],
                    color_mode=opts["color_mode"],
                    jpeg_quality=opts["jpeg_quality"],
                    png_compress_level=opts["png_compress_level"],
                    webp_quality=opts["webp_quality"],
                    tiff_compression=opts["tiff_compression"],
                    resolution_unit=opts["resolution_unit"],
                    multi_page_tiff=opts["multi_page_tiff"],
                    output_folder=opts["output_folder"],
                    progress_bar=self.progress_bar,
                    status_label=self.status_label,
                )
            except Exception as ex:
                QMessageBox.critical(self, "Extraction Error", f"Error extracting pages:\n{ex}")
                self.progress_bar.hide()
                self.status_label.setText("Ready")
                return
            self.status_label.setText(f"Completed: Extracted {count} pages from {os.path.basename(input_file)}")
            QMessageBox.information(self, "Success", f"Extracted {count} page(s) as {opts['image_format']} image(s).\nSaved to:\n{out_path}")
            self.progress_bar.hide()
            return

        if self.split_radio.isChecked():
            s = self.split_start_edit.text().strip()
            e = self.split_end_edit.text().strip()
            if not s or not e:
                QMessageBox.warning(self, "Split Error", "No split range provided.")
                self.progress_bar.hide()
                self.status_label.setText("Ready")
                return
            try:
                start_pg = int(s)
                end_pg = int(e)
                if start_pg < 1 or end_pg < start_pg or end_pg > total_pages:
                    raise ValueError("Invalid split range.")
            except Exception as ex:
                QMessageBox.critical(self, "Split Range Error", f"Error in split range: {ex}")
                self.progress_bar.hide()
                self.status_label.setText("Ready")
                return
            writer_split = PdfWriter()
            total_to_process = end_pg - start_pg + 1
            self.progress_bar.setRange(0, total_to_process)
            for i in range(start_pg - 1, end_pg):
                writer_split.add_page(reader.pages[i])
                self.progress_bar.setValue(i - (start_pg - 1) + 1)
                self.status_label.setText(f"Splitting page {i+1} of {end_pg} from {os.path.basename(input_file)}")
                QApplication.processEvents()
            splitted_page_labels = None
            if "/PageLabels" in reader.trailer["/Root"]:
                orig_page_labels = reader.trailer["/Root"]["/PageLabels"]
                orig_nums2 = orig_page_labels.get("/Nums")
                if orig_nums2:
                    splitted_nums = ArrayObject()
                    for idx in range(0, len(orig_nums2), 2):
                        key = orig_nums2[idx]
                        val = orig_nums2[idx+1]
                        if key >= (start_pg - 1) and key <= (end_pg - 1):
                            new_key = key - (start_pg - 1)
                            splitted_nums.append(NumberObject(new_key))
                            if hasattr(val, "get_object"):
                                val = val.get_object()
                            splitted_nums.append(val)
                    if len(splitted_nums) > 0:
                        splitted_page_labels = DictionaryObject()
                        splitted_page_labels[NameObject("/Nums")] = splitted_nums
            if splitted_page_labels:
                writer_split._root_object[NameObject("/PageLabels")] = splitted_page_labels
            base_name = input_file[:-4] if input_file.lower().endswith(".pdf") else input_file
            split_outfile = f"{base_name}_split_{start_pg}-{end_pg}.pdf"
            with open(split_outfile, "wb") as split_f:
                writer_split.write(split_f)
            self.status_label.setText(f"Completed: Split {total_to_process} pages into {split_outfile}")
            QMessageBox.information(self, "Success", f"Split PDF saved as:\n{split_outfile}")
            self.progress_bar.hide()
            return

        if self.renumber_radio.isChecked():
            custom_rules = []
            for row in range(self.rules_table.rowCount()):
                try:
                    start_text = self.rules_table.item(row, 0).text().strip() if self.rules_table.item(row, 0) else ""
                    end_text = self.rules_table.item(row, 1).text().strip() if self.rules_table.item(row, 1) else ""
                    prefix = self.rules_table.item(row, 2).text() if self.rules_table.item(row, 2) else ""
                    st_text = self.rules_table.item(row, 3).text().strip() if self.rules_table.item(row, 3) else ""
                    style_widget = self.rules_table.cellWidget(row, 4)
                    style_text = style_widget.currentText().strip() if style_widget else "Decimal"

                    if not start_text.isdigit():
                        raise ValueError("Start Page must be a positive integer.")
                    start_val = int(start_text)
                    if start_val < 1:
                        raise ValueError("Start Page must be >= 1.")
                    if not end_text.isdigit():
                        raise ValueError("End Page must be a positive integer.")
                    end_val = int(end_text)
                    if end_val < 1:
                        raise ValueError("End Page must be >= 1.")
                    if not st_text.isdigit():
                        raise ValueError("Starting Number must be a positive integer.")
                    st_number = int(st_text)
                    if st_number < 1:
                        raise ValueError("Starting Number must be >= 1.")

                    start_page = start_val - 1
                    end_page = end_val - 1
                    if start_page >= end_page:
                        raise ValueError("Start Page must be less than End Page.")
                    if end_page >= total_pages:
                        raise ValueError("Page range exceeds total pages in the PDF.")

                    pdf_style = STYLE_MAP.get(style_text, "/D")
                    custom_rules.append({
                        'start': start_page,
                        'end': end_page,
                        'prefix': prefix,
                        'st': st_number,
                        'style': pdf_style
                    })
                except Exception as ex:
                    QMessageBox.critical(self, "Rule Error", f"Error in row {row+1}: {ex}")
                    self.progress_bar.hide()
                    self.status_label.setText("Ready")
                    return

            custom_rules.sort(key=lambda r: r['start'])
            for i in range(1, len(custom_rules)):
                if custom_rules[i]['start'] < custom_rules[i-1]['end']:
                    QMessageBox.critical(self, "Rule Error",
                                         f"Rule in row {i+1} overlaps with the previous rule.")
                    self.progress_bar.hide()
                    self.status_label.setText("Ready")
                    return

            writer = PdfWriter()
            writer.clone_document_from_reader(reader)
            if "/PageLabels" in writer._root_object:
                orig_dict = writer._root_object["/PageLabels"]
                orig_nums = orig_dict.get("/Nums")
            else:
                orig_nums = None

            extend = self.extend_checkbox.isChecked()
            only_selected = self.only_selected_checkbox.isChecked()
            skip_before_first = (orig_nums is not None)

            self.progress_bar.setRange(0, total_pages)
            new_nums = build_labels_mixed(
                total_pages,
                custom_rules,
                extend=extend,
                skip_before_first=skip_before_first,
                only_selected=only_selected,
                orig_nums=orig_nums,
                progress_bar=self.progress_bar
            )
            for i in range(total_pages):
                self.status_label.setText(f"Applying labels to page {i+1} of {total_pages} in {os.path.basename(input_file)}")
                QApplication.processEvents()

            merged = merge_page_labels(orig_nums, new_nums) if orig_nums is not None else new_nums

            labels_dict = DictionaryObject()
            labels_dict[NameObject("/Nums")] = merged
            writer._root_object[NameObject("/PageLabels")] = labels_dict

            base_name = input_file[:-4] if input_file.lower().endswith(".pdf") else input_file
            out_file = base_name + "_renumbered.pdf"
            with open(out_file, "wb") as f_out:
                writer.write(f_out)

            self.status_label.setText(f"Completed: Renumbered {total_pages} pages into {out_file}")
            QMessageBox.information(self, "Success", f"PDF page labels updated successfully!\nOutput saved as:\n{out_file}")
            self.progress_bar.hide()



def main():
    app = QApplication(sys.argv)
    app.setStyleSheet(DEFAULT_THEME)
    window = MainWindow()
    window.show()
    sys.exit(app.exec_())

if __name__ == "__main__":
    main()
