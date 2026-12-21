# -*- mode: python ; coding: utf-8 -*-
from pathlib import Path
from PyInstaller.utils.hooks import collect_data_files

root=Path(SPECPATH)
a = Analysis(
    [str(root/"scripts"/"launch.py")],
    pathex=[str(root/"src")],
    binaries=[],
    datas=collect_data_files("docx")+[(str(root/"src"/"hh_hunter"/"ui"/"icons"), "hh_hunter/ui/icons")],
    hiddenimports=["win32crypt","pywintypes"],
    hookspath=[],hooksconfig={},runtime_hooks=[],
    excludes=["tkinter","pytest","setuptools","PySide6.QtQml","PySide6.QtQuick","PySide6.QtWebEngineCore","PySide6.QtPdf"],
    noarchive=False, optimize=0,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,a.scripts,[],exclude_binaries=True,name="HH-Hunter",debug=False,
    bootloader_ignore_signals=False,strip=False,upx=False,console=False,
    disable_windowed_traceback=False,icon=str(root/"build"/"hunter.ico"),
)
coll = COLLECT(
    exe,a.binaries,a.datas,strip=False,upx=False,name="HH-Hunter",
)
