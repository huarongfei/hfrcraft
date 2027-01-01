"""Build the portable HFRCraft Qt application.

    runtime/python/python.exe build/package_qt.py [--skip-pyi] [--skip-copy]

Output: release/HFRCraft/HFRCraft.exe plus engines/, runtime/, qtapp data.
"""
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PY = ROOT / "runtime" / "python" / "python.exe"
DIST = ROOT / "release"
APP = DIST / "HFRCraft"
WORK = ROOT / "build" / "pyi"


def run(cmd: list[str], **kw) -> None:
    print("+", " ".join(str(c) for c in cmd), flush=True)
    subprocess.run([str(c) for c in cmd], check=True, **kw)


def pyi() -> None:
    # PyInstaller --clean wipes release/HFRCraft before collecting, so a pyi
    # rebuild always needs the resource copy step afterwards (never --skip-copy
    # unless engines/runtime/hfrcore are already in place).
    if WORK.exists():
        shutil.rmtree(WORK, ignore_errors=True)
    if APP.exists():
        shutil.rmtree(APP, ignore_errors=True)
    DIST.mkdir(parents=True, exist_ok=True)
    WORK.mkdir(parents=True, exist_ok=True)
    icon = ROOT / "build" / "icon.ico"
    cmd = [
        PY, "-m", "PyInstaller", "--noconfirm", "--clean", "--windowed",
        "--name", "HFRCraft", "--distpath", DIST, "--workpath", WORK,
        "--specpath", WORK, "--paths", ROOT,
        "--add-data", str(ROOT / "qtapp" / "qml") + ";qtapp/qml",
        "--add-data", str(ROOT / "qtapp" / "ui") + ";qtapp/ui",
        "--hidden-import", "qtapp.bridge",
        "--hidden-import", "qtapp.core.pipeline",
        "--hidden-import", "qtapp.core.detect",
        "--hidden-import", "qtapp.core.engines",
        "--hidden-import", "qtapp.core.store",
        "--hidden-import", "qtapp.core.catalog",
        "--hidden-import", "qtapp.core.hfrcore",
        "--hidden-import", "qtapp.core.memedit",
        "--hidden-import", "qtapp.core.models",
        "--hidden-import", "qtapp.core.util",
        "--hidden-import", "PySide6.QtQuickControls2",
    ]
    if icon.exists():
        cmd += ["--icon", icon]
    cmd.append(ROOT / "build" / "pyi_entry.py")
    run(cmd)


def copy_tree(src: Path, dst: Path) -> None:
    if not src.exists():
        print("skip missing", src, flush=True)
        return
    print("copy", src, "->", dst, flush=True)
    shutil.copytree(src, dst, dirs_exist_ok=True)


def copy_hfrcore() -> None:
    """Bundle the HFRCore driver + client, never the WDK/pyinstaller scratch dirs."""
    src = ROOT / "hfrcore"
    if not src.exists():
        print("skip missing", src, flush=True)
        return
    dst = APP / "hfrcore"
    print("copy", src, "->", dst, flush=True)
    shutil.copytree(
        src, dst, dirs_exist_ok=True,
        ignore=shutil.ignore_patterns("build", "__pycache__", "*.obj", "*.pdb", "*.ilk", "*.exp", "*.lib"),
    )


def copy_resources() -> None:
    copy_tree(ROOT / "engines", APP / "engines")
    copy_tree(ROOT / "scripts", APP / "scripts")
    copy_hfrcore()
    copy_tree(ROOT / "runtime" / "jre", APP / "runtime" / "jre")
    copy_tree(ROOT / "runtime" / "python", APP / "runtime" / "python")
    for extra in ("ENGINE_CONTRACT.md", "README.md"):
        if (ROOT / extra).exists():
            shutil.copy2(ROOT / extra, APP / extra)
    PORTABLE = APP / "HFRCraft.bat"
    PORTABLE.write_text("@echo off\r\nstart \"\" \"%~dp0HFRCraft.exe\" %*\r\n", encoding="ascii")


def prune_payload() -> None:
    """Trim bulky, non-essential engine data so the NSIS payload stays manageable."""
    for target in (
        APP / "engines" / "retdec" / "share" / "retdec" / "support" / "generic" / "yara_patterns",
        APP / "engines" / "ghidra" / "ghidra_12.2_PUBLIC" / "Extensions",
        APP / "engines" / "ghidra" / "ghidra_12.2_PUBLIC" / "docs",
    ):
        if target.exists():
            shutil.rmtree(target, ignore_errors=True)
            print("prune", target, flush=True)
    bin_dir = APP / "engines" / "retdec" / "bin"
    if bin_dir.is_dir():
        for item in bin_dir.glob("retdec-tests-*.exe"):
            try:
                item.unlink()
            except OSError:
                pass
    py = APP / "runtime" / "python"
    if py.is_dir():
        for root_dir, dirs, _files in os.walk(py):
            for name in list(dirs):
                if name == "__pycache__":
                    shutil.rmtree(os.path.join(root_dir, name), ignore_errors=True)
                    dirs.remove(name)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--skip-pyi", action="store_true")
    ap.add_argument("--skip-copy", action="store_true")
    args = ap.parse_args()
    if not args.skip_pyi:
        pyi()
    if not args.skip_copy:
        copy_resources()
        prune_payload()
    exe = APP / "HFRCraft.exe"
    print("done:", exe, "exists" if exe.exists() else "MISSING", flush=True)
    return 0 if exe.exists() else 1


if __name__ == "__main__":
    raise SystemExit(main())
