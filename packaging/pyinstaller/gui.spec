# -*- mode: python ; coding: utf-8 -*-
import os
import sys
from pathlib import Path

project_root = Path(SPECPATH).resolve().parent.parent
source_root = project_root / "src"
package_root = source_root / "kai_bridge_inspection"
qml_root = package_root / "qml"
icon_file = qml_root / "assets" / "KAI.ico"

qml_datas = [(str(qml_root), "kai_bridge_inspection/qml")]
if cache := os.getenv("SEAM_QML_CACHE_DIR"):
    cache_root = Path(cache)
    qml_datas += [
        (str(path), "kai_bridge_inspection/qml/" + path.parent.relative_to(cache_root).as_posix())
        for path in cache_root.rglob("*")
        if path.suffix in {".qmlc", ".jsc", ".mjsc"}
        and (qml_root / path.relative_to(cache_root)).with_suffix(path.suffix[:-1]).is_file()
    ]
flow_datas = [
    (str(package_root / "nodered" / asset), "kai_bridge_inspection/nodered")
    for asset in ("beandevice-streaming-template.json", "beandevice-diagnostics.js")
]

hidden_imports = [
    "PySide6.QtCharts",
    "PySide6.QtLocation",
    "PySide6.QtNetwork",
    "PySide6.QtPositioning",
    "PySide6.QtQml",
    "PySide6.QtQuick",
    "PySide6.QtQuickControls2",
    "PySide6.QtWebChannel",
    "PySide6.QtWebEngineCore",
    "PySide6.QtWebEngineQuick",
    "PySide6.QtWebSockets",
    "PySide6.QtWidgets",
]

analysis = Analysis(
    [str(project_root / "main.py")],
    pathex=[str(source_root)],
    binaries=[],
    datas=qml_datas + flow_datas,
    hiddenimports=hidden_imports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["tkinter", "unittest"],
    noarchive=False,
    optimize=1,
)
pyz = PYZ(analysis.pure)

exe = EXE(
    pyz,
    analysis.scripts,
    [],
    exclude_binaries=True,
    name="SEAM",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=None if sys.platform == "darwin" else str(icon_file),
)

collect = COLLECT(
    exe,
    analysis.binaries,
    analysis.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name="SEAM",
)


if sys.platform == "darwin":
    app = BUNDLE(collect, name="SEAM.app", bundle_identifier="io.github.petorikooru.seam")
