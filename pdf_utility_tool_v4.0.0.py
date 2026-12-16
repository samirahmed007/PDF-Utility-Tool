"""PDF Utility Tool v4.0.0 - application entry point.

Run from source:      python pdf_utility_tool_v4.0.0.py
Build (PyInstaller):  pyinstaller pdf_utility_tool.spec
"""

import os
import sys

# Ensure the package next to this file is importable in source runs.
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from pdf_tool.app import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
