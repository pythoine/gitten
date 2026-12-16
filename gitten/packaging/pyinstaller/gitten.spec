# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller one-folder bundle for gitten."""
from pathlib import Path
from PyInstaller.utils.hooks import collect_submodules

program_root = Path(SPECPATH).resolve().parents[1]
source_root = program_root.parent
hiddenimports = collect_submodules("gitten")
datas = [
    (str(source_root / "README.md"), "."),
    (str(source_root / "LICENSE"), "gitten"),
    (str(program_root / "docs"), "gitten/docs"),
    (str(program_root / "assets"), "gitten/assets"),
]

a = Analysis(
    [str(source_root / "main.py")],
    pathex=[str(source_root)],
    binaries=[], datas=datas, hiddenimports=hiddenimports,
    hookspath=[], hooksconfig={}, runtime_hooks=[],
    excludes=["PySide2", "PySide6", "PyQt5", "PyQt6.QtPrintSupport", "PyQt6.QtWebEngineWidgets"],
    noarchive=False, optimize=1,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz, a.scripts, [], exclude_binaries=True, name="gitten",
    debug=False, bootloader_ignore_signals=False, strip=False, upx=False,
    console=False, disable_windowed_traceback=False, argv_emulation=False,
    target_arch=None, codesign_identity=None, entitlements_file=None,
)
coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, upx_exclude=[], name="gitten")
