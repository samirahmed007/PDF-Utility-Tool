"""Application entry point (shared by source run and packaged build)."""

from __future__ import annotations

import sys


def main() -> int:
    from PyQt5.QtCore import Qt
    from PyQt5.QtWidgets import QApplication

    from . import APP_NAME, __version__
    from .themes import THEMES
    from .ui.main_window import MainWindow

    QApplication.setAttribute(Qt.AA_EnableHighDpiScaling, True)
    QApplication.setAttribute(Qt.AA_UseHighDpiPixmaps, True)
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setApplicationVersion(__version__)
    app.setOrganizationName(APP_NAME)
    app.setStyleSheet(THEMES["Default"])

    window = MainWindow()
    window.show()
    return app.exec_()
