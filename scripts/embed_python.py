#!/usr/bin/env python3
"""Rebuild runtime/python as a relocatable CPython (no venv).

Why: runtime/python used to be a venv whose pyvenv.cfg pointed at an absolute
uv install (C:\Users\<user>\AppData\Roaming\uv\python\...), so the packaged
product only worked on the build machine. This script replaces it with the
standalone CPython that uv downloaded (a python-build-standalone build, fully
relocatable: python.exe, python312.dll, Lib/ and DLLs/ travel together) and
copies the packages installed in the old venv into its Lib/site-packages.

    runtime/python/python.exe scripts/embed_python.py --base <uv python dir>
    runtime/python/python.exe scripts/embed_python.py --base <dir> --keep-old

After running, engines resolve python through engines.default_python(), which
prefers runtime/python/python.exe.
"""
from __future__ import annotations

import argparse
import os
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RUNTIME = ROOT / "runtime"
NEW = RUNTIME / "python"
OLD = RUNTIME / "python-venv-old"

# .pth entries must be relative to Lib/site-packages so the bundle survives
# being copied to another drive or machine.
PTH = {
    "_virtualenv.pth": None,
    "hfrcraft-engines.pth": "../../../../engines/enjarify\n../../../../engines/unrpyc\n",
    "hfrcraft-ghidra.pth": "../../../../engines/ghidra\n",
}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", required=True, help="uv-managed standalone CPython directory")
    ap.add_argument("--keep-old", action="store_true", help="keep runtime/python-venv-old")
    args = ap.parse_args()
    base = Path(args.base)
    if not (base / "python.exe").is_file():
        raise SystemExit(f"not a standalone CPython: {base}")

    if NEW.exists() and not OLD.exists():
        os.rename(NEW, OLD)
    old_sp = OLD / "Lib" / "site-packages"
    if NEW.exists():
        shutil.rmtree(NEW)
    shutil.copytree(base, NEW)
    if old_sp.is_dir():
        shutil.copytree(old_sp, NEW / "Lib" / "site-packages", dirs_exist_ok=True)
    site = NEW / "Lib" / "site-packages"
    for name, body in PTH.items():
        path = site / name
        if body is None:
            path.unlink(missing_ok=True)
        else:
            path.write_text(body, encoding="utf-8")
    (NEW / "pyvenv.cfg").unlink(missing_ok=True)
    if not args.keep_old and OLD.exists():
        shutil.rmtree(OLD)
    print("standalone python ready:", NEW)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
