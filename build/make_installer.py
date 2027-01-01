#!/usr/bin/env python3
"""Build the single-file HFRCraft NSIS installer.

One exe holds app, _internal, engines, runtime, scripts and hfrcore. Stock
32-bit makensis cannot map a ~3 GB solid datablock ("error mmapping datablock"),
so installer.nsi uses non-solid zlib: every file gets its own small datablock
and the whole product still ships as one setup file.

Flags: --skip-compile  --keep-output
"""
from __future__ import annotations

import argparse
import hashlib
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STAGE = ROOT / "release" / "HFRCraft"
BUILD = ROOT / "build"
REL = ROOT / "release"
SETUP = REL / "HFRCraft-Setup-1.0.0.exe"
NSI = BUILD / "installer.nsi"
ICON = BUILD / "icon.ico"
LICENSE_TXT = BUILD / "SECURITY_license.txt"
MAKENSIS = Path(r"C:/Program Files (x86)/NSIS/makensis.exe")
FENCE = chr(96) * 3


def log(msg: str) -> None:
    print(f"[installer] {msg}", flush=True)


def clean_payload(keep_output: bool) -> None:
    for name in ("build_pkg_run2.log", "build_pkg_run.log"):
        p = STAGE / name
        if p.exists():
            p.unlink()
            log(f"removed {name}")
    out = STAGE / "output"
    if out.exists() and not keep_output:
        shutil.rmtree(out, ignore_errors=True)
        log("removed release output/")
    cache = STAGE / ".hfr-cache"
    if cache.exists():
        shutil.rmtree(cache, ignore_errors=True)


def markdown_to_text(md: str, width: int = 96) -> str:
    lines: list[str] = []
    in_code = False
    for raw in md.splitlines():
        line = raw.rstrip()
        if line.startswith(FENCE):
            in_code = not in_code
            continue
        if in_code:
            lines.append("    " + line)
            continue
        if line.startswith("#"):
            line = line.lstrip("#").strip()
            lines.append("")
            lines.append(line)
            lines.append("=" * min(len(line) * 2, 60))
            continue
        if line.startswith(">"):
            line = "  " + line.lstrip("> ").strip()
        line = line.replace("**", "").replace("*", "").replace(chr(96), "")
        if line.startswith("|"):
            cells = [c.strip() for c in line.strip("|").split("|")]
            if cells and all(set(c) <= set("-: ") for c in cells):
                continue
            line = "  ".join(c for c in cells if c and not set(c) <= set("-: "))
        lines.append(line)
    wrapped: list[str] = []
    for line in lines:
        if len(line) <= width:
            wrapped.append(line)
            continue
        cur, cur_w = "", 0
        for ch in line:
            w = 2 if ord(ch) > 0x2E80 else 1
            if cur_w + w > width:
                wrapped.append(cur)
                cur, cur_w = ch, w
            else:
                cur += ch
                cur_w += w
        wrapped.append(cur)
    return "\r\n".join(wrapped)


def write_license() -> None:
    text = markdown_to_text((ROOT / "docs" / "SECURITY.md").read_text(encoding="utf-8"))
    header = "HFRCRAFT 安全声明  /  SECURITY NOTICE\r\n官方站点: https://huafeirong.com\r\n\r\n"
    LICENSE_TXT.write_bytes(("\ufeff" + header + text).encode("utf-8"))
    log(f"license page {LICENSE_TXT.stat().st_size} bytes")


def copy_security() -> None:
    shutil.copyfile(ROOT / "docs" / "SECURITY.md", STAGE / "SECURITY.md")
    log("payload SECURITY.md refreshed")


def payload_mb(path: Path) -> int:
    total = 0
    for dirpath, _dirnames, filenames in os.walk(path):
        for fn in filenames:
            try:
                total += os.path.getsize(os.path.join(dirpath, fn))
            except OSError:
                pass
    return total // (1024 * 1024)


def compile_one(script: Path, outfile: Path) -> int:
    outfile.parent.mkdir(parents=True, exist_ok=True)
    args = [
        str(MAKENSIS), "/V3", "/INPUTCHARSET", "UTF8",
        f"-DSTAGE={STAGE}",
        f"-DICON={ICON}",
        f"-DROOT={ROOT}",
        f"-DLICENSEFILE={LICENSE_TXT}",
        f"-DOUTFILE={outfile}",
        str(script),
    ]
    log("makensis " + script.name)
    t0 = time.time()
    rc = subprocess.call(args, cwd=str(BUILD))
    log(f"{script.name} exit {rc} in {time.time() - t0:.0f}s")
    return rc


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--skip-compile", action="store_true")
    ap.add_argument("--keep-output", action="store_true")
    ns = ap.parse_args()

    if not STAGE.is_dir():
        log(f"missing payload: {STAGE}")
        return 2
    clean_payload(ns.keep_output)
    copy_security()
    write_license()
    log(f"payload {payload_mb(STAGE)} MB uncompressed")
    if ns.skip_compile:
        return 0

    rc = compile_one(NSI, SETUP)
    if rc != 0 or not SETUP.is_file():
        log("installer FAILED")
        return rc or 1

    digest = sha256(SETUP)
    log(f"{SETUP.name}  {SETUP.stat().st_size // (1024 * 1024)} MB  {digest}")
    lines = [f"{digest}  {SETUP.name}"]
    exe = STAGE / "HFRCraft.exe"
    if exe.is_file():
        lines.append(f"{sha256(exe)}  HFRCraft/HFRCraft.exe")
    sums = REL / "SHA256SUMS.txt"
    sums.write_text("\n".join(lines) + "\n", encoding="utf-8")
    log(f"wrote {sums}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
