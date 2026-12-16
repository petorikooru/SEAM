"""Compile the QML and build a native SEAM desktop bundle."""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]
PACKAGE = PROJECT / "src" / "kai_bridge_inspection"
QML = PACKAGE / "qml"


def compile_qml(output: Path) -> None:
    compiler = Path(sys.executable).with_name("pyside6-qmlcachegen")
    if os.name == "nt":
        compiler = compiler.with_suffix(".exe")
    if not compiler.is_file():
        located = shutil.which(compiler.name)
        if not located:
            raise SystemExit("Install SEAM with the [packaging] extra before building.")
        compiler = Path(located)
    for source in sorted(QML.rglob("*")):
        if source.suffix not in {".qml", ".js", ".mjs"}:
            continue
        output_path = output / source.relative_to(QML).with_suffix(source.suffix + "c")
        output_path.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(
            [str(compiler), "--only-bytecode", "-I", str(PACKAGE), "-o", str(output_path), str(source)],
            check=True,
        )
        output_path.with_name(output_path.name + ".aotstats").unlink(missing_ok=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--qml-only", action="store_true", help="Compile QML without bundling the application.")
    args = parser.parse_args()
    output = PROJECT / "build" / "seam-qml-bytecode"
    compile_qml(output)
    print(f"Compiled QML to {output}")
    if not args.qml_only:
        subprocess.run(
            [sys.executable, "-m", "PyInstaller", "--clean", "--noconfirm", "packaging/pyinstaller/gui.spec"],
            cwd=PROJECT,
            env=os.environ | {"SEAM_QML_CACHE_DIR": str(output)},
            check=True,
        )


if __name__ == "__main__":
    main()
