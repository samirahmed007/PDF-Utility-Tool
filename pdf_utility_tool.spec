# -*- mode: python ; coding: utf-8 -*-
# PyInstaller spec for PDF Utility Tool v4.0.0
# Build:  pyinstaller pdf_utility_tool.spec
# Output: ./dist/pdf_utility_tool/pdf_utility_tool(.exe) + _internal/

block_cipher = None

a = Analysis(
    ['pdf_utility_tool_v4.0.0.py'],
    pathex=[],
    binaries=[],
    datas=[
        ('utility_files/pdf_utility_tool.ico', 'utility_files'),
    ],
    hiddenimports=[
        # keep explicit so lazy imports in pdf_tool are packaged
        'pdf_tool',
        'pdf_tool.app',
        'pdf_tool.labels',
        'pdf_tool.trim',
        'pdf_tool.operations',
        'pdf_tool.imaging',
        'pdf_tool.ocr',
        'pdf_tool.themes',
        'pdf_tool.langmap',
        'pdf_tool.widgets',
        'pdf_tool.converters',
        'pdf_tool.converters.structure',
        'pdf_tool.converters.html',
        'pdf_tool.converters.docx',
        'pdf_tool.ui',
        'pdf_tool.ui.main_window',
        'pdf_tool.ui.help_dialog',
        'pypdf',
        'fitz',
        'docx',
        'PIL',
        'numpy',
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='pdf_utility_tool',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon='utility_files/pdf_utility_tool.ico',
)

coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name='pdf_utility_tool',
)
