# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller build specification for OpenVerse.

Bundles the QML renderer route (Phase 3+) alongside the QWidget renderer.
The packaged .exe can launch either route via OPENVERSE_RENDERER env var.
"""
import sys
from pathlib import Path

ROOT = Path(SPECPATH)
QML_DIR = ROOT / "presentation" / "qml"

# Bundle each .qml file at the same relative path it has in the source tree,
# so Path(__file__).parent / "qml" resolves inside the packaged app.
datas = [
    (str(qml), str(Path("presentation") / "qml" / qml.name))
    for qml in QML_DIR.glob("*.qml")
]

a = Analysis(
    ["main.py"],
    pathex=[str(ROOT)],
    binaries=[],
    datas=datas,
    hiddenimports=[
        "PySide6.QtQuick",
        "PySide6.QtQml",
        "presentation.qml_adapter",
        "presentation.qml_audience",
        "presentation.qml_preview_window",
    ],
    hookspath=[],
    hooksconfig={
        # Ensure Qt Quick plugins are included even if unimported statically
        "qt": {
            "exclude_plugins": [],
        }
    },
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=1,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    name="OpenVerse",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=True,
    name="OpenVerse",
)