"""Mixed-project analysis: scan a folder, group files by code kind, run each group.

A folder that contains several code families at once (a game build with managed
assemblies and asset bundles, a dump with jars + dlls + pyc, an unpacked APK with
native libs, ...) cannot be described by a single detection kind. This module
classifies every interesting file, groups them, and drives the existing per-kind
pipelines for each group so one drag of a folder decompiles and unpacks all of it.
"""

from __future__ import annotations

import os
import shutil
import time
from typing import Any, Optional

from .detect import parse_pe, scan_rust
from .util import ensure_dir, extract_zip, is_cancelled, safe_slug, spawn_run, timestamp, walk

SKIP_DIRS = {
    ".git",
    ".svn",
    ".hg",
    "node_modules",
    "__pycache__",
    ".venv",
    "venv",
    ".idea",
    ".vscode",
    ".gradle",
    ".nuget",
    ".hfr-cache",
    "caches",
}

JAVA_EXTS = {".jar", ".war", ".aar", ".apk", ".xapk", ".apks", ".dex", ".class", ".smali"}
DOTNET_EXTS = {".dll", ".exe", ".winmd", ".netmodule"}
PY_EXTS = {".pyc", ".pyo"}
ARCHIVE_EXTS = {".zip", ".7z", ".rar", ".tar", ".gz", ".tgz", ".bz2", ".xz", ".zst"}
UNITY_EXTS = {".assets", ".bundle", ".unity3d", ".ab", ".resource"}
UNREAL_EXTS = {".pak", ".utoc", ".ucas", ".uasset", ".uexp", ".ubulk", ".umap"}
GODOT_EXTS = {".pck"}
RENPY_EXTS = {".rpyc", ".rpymc", ".rpa"}
GM_EXTS = {".win", ".unx"}
AUDIO_EXTS = {
    ".wav", ".ogg", ".mp3", ".flac", ".opus", ".m4a", ".aac", ".wem", ".bnk",
    ".fsb", ".xwb", ".xma", ".at9", ".adx", ".hca", ".awb", ".acb", ".sab", ".bgm",
}
MEDIA_EXTS = {
    ".png", ".jpg", ".jpeg", ".bmp", ".tga", ".dds", ".gif", ".webp", ".tif", ".tiff", ".ico",
    ".usm", ".bk2", ".mp4", ".webm", ".avi", ".wmv",
    ".ttf", ".otf", ".woff", ".woff2", ".fnt",
}
TEXT_EXTS = {
    ".txt", ".csv", ".tsv", ".json", ".xml", ".ini", ".cfg", ".conf", ".po", ".pot",
    ".lang", ".locres", ".locmeta", ".strings", ".resx", ".srt", ".vtt", ".ass",
    ".xliff", ".xlf", ".yaml", ".yml", ".html", ".htm", ".md",
}
SOURCE_EXTS = {
    ".java", ".cs", ".py", ".c", ".h", ".cpp", ".hpp", ".cc", ".go", ".rs",
    ".js", ".ts", ".tsx", ".jsx", ".gd", ".lua", ".rb", ".php", ".kt", ".swift",
}

# How many targets per family are actually executed (the rest is listed in the report).
BUDGET = {"java": 600, "dotnet": 480, "native": 420, "rust": 300, "python": 240, "archive": 300, "unity": 420, "unreal": 900, "godot": 300, "renpy": 300, "gamemaker": 240, "cocos": 240, "audio": 240, "text": 120, "media": 180, "source": 0}
CAPS = {
    "java": 16,
    "dotnet": 16,
    "native": 20,
    "rust": 4,
    "python": 48,
    "archive": 12,
    "unity": 12,
    "unreal": 8,
    "godot": 6,
    "renpy": 24,
    "gamemaker": 6,
    "audio": 400,
    "text": 400,
    "media": 300,
    "source": 0,
}

ORDER = [
    "java",
    "dotnet",
    "native",
    "rust",
    "python",
    "unity",
    "unreal",
    "godot",
    "renpy",
    "gamemaker",
    "audio",
    "text",
    "media",
    "archive",
    "source",
]

TITLES = {
    "java": ("反编译 Java / Android 目标", "Java targets"),
    "dotnet": ("反编译 .NET 程序集", ".NET targets"),
    "native": ("反编译原生二进制", "Native binaries"),
    "rust": ("反编译 Rust 二进制", "Rust binaries"),
    "python": ("反编译 Python 字节码", "Python bytecode"),
    "unity": ("解包 Unity 资源", "Unity assets"),
    "unreal": ("解包 Unreal 资源", "Unreal assets"),
    "godot": ("解包 Godot 资源", "Godot assets"),
    "renpy": ("反编译 Ren'Py 脚本", "Ren'Py scripts"),
    "gamemaker": ("反编译 GameMaker 数据", "GameMaker data"),
    "audio": ("解包音频资源", "Audio assets"),
    "text": ("提取文本与本地化", "Text and localization"),
    "media": ("解包图片 / 视频 / 字体", "Images, video and fonts"),
    "archive": ("解包压缩归档", "Archives"),
    "source": ("源码文件（无需反编译）", "Source files"),
}

ENGINE_LABEL = {
    "java": "JADX · CFR · Vineflower · Procyon",
    "dotnet": "ILSpy · dnSpy",
    "native": "Rizin · angr · Cutter",
    "rust": "rizin Rust · angr",
    "python": "pycdc · Uncompyle6",
    "unity": "UnityPy",
    "unreal": "repak · UAssetAPI · UELib",
    "godot": "GDRE Tools",
    "renpy": "unrpyc · rpycdec",
    "gamemaker": "LibGM · OpenGMK",
    "audio": "HFRCraft 音频解包",
    "text": "HFRCraft 文本抽取",
    "media": "HFRCraft 媒体解包",
    "archive": "Built-in · bsdtar",
    "source": "",
}

ARTIFACT_LABEL = {
    "java": "Java 反编译产物",
    "dotnet": ".NET 反编译产物",
    "native": "原生反汇编产物",
    "rust": "Rust 反编译产物",
    "python": "Python 反编译产物",
    "unity": "Unity 资源",
    "unreal": "Unreal 资源",
    "godot": "Godot 资源",
    "renpy": "Ren'Py 脚本",
    "gamemaker": "GameMaker 数据",
    "audio": "音频文件",
    "text": "文本与本地化",
    "media": "图片 / 视频 / 字体",
    "archive": "解包内容",
}

CRITICAL_NAMES = {"data.win", "globalgamemanagers", "androidmanifest.xml"}


def _ext(path: str) -> str:
    return os.path.splitext(path)[1].lower()


def _head(path: str, n: int = 64) -> bytes:
    try:
        with open(path, "rb") as fh:
            return fh.read(n)
    except OSError:
        return b""


def classify(path: str, ext: Optional[str] = None) -> Optional[str]:
    """Map one file to a code family, or None when it is not interesting."""
    if ext is None:
        ext = _ext(path)
    name = os.path.basename(path).lower()
    if name in CRITICAL_NAMES:
        return "gamemaker" if name == "data.win" else "unity"
    if ext in SOURCE_EXTS:
        return "source"
    if ext in AUDIO_EXTS:
        return "audio"
    if ext in TEXT_EXTS:
        return "text"
    if ext in MEDIA_EXTS:
        return "media"
    if ext in JAVA_EXTS:
        return "java"
    if ext in PY_EXTS:
        return "python"
    if ext in UNITY_EXTS:
        return "unity"
    if ext in UNREAL_EXTS:
        return "unreal"
    if ext in GODOT_EXTS:
        return "godot"
    if ext in RENPY_EXTS:
        return "renpy"
    if ext in GM_EXTS:
        return "gamemaker"
    if ext in ARCHIVE_EXTS:
        return "archive"
    if ext in DOTNET_EXTS or ext in (".bin", ".dump", ".img", ".so", ".dylib", ".sys", ".elf", ""):
        head = _head(path, 4096)
        if head[:2] == b"MZ":
            try:
                pe = parse_pe(head)
            except Exception:
                pe = {"isPe": False, "isDotnet": False}
            if pe.get("isDotnet"):
                return "dotnet"
            if pe.get("isPe"):
                return "native"
            return "native"  # unparsable PE header: treat as native, never as .NET
        if head[:4] == b"\x7fELF":
            return "native"
        if head[:4].hex() in ("feedface", "feedfacf", "cefaedfe", "cffaedfe", "cafebabe"):
            return "native"
        if head[:2] == b"PK":
            return "archive"
        if head[:7] == b"UnityFS":
            return "unity"
        if head[:4] == b"GDPC":
            return "godot"
        if head[:7] in (b"RPA-3.0", b"RPA-2.0", b"RPA-3.2") or head[:10] == b"RENPY RPC2":
            return "renpy"
        if len(head) >= 12 and head[:4] == b"FORM" and head[8:12] == b"GEN8":
            return "gamemaker"
        return None
    return None


def scan(root: str, max_files: int = 20000, max_depth: int = 16) -> dict[str, Any]:
    """Walk a folder and bucket every interesting file by code family."""
    groups: dict[str, list[str]] = {}
    scanned = 0
    skipped = 0
    total_bytes = 0
    root_len = len(os.path.abspath(root).rstrip("\\/")) + 1
    for base, dirs, files in os.walk(root):
        depth = base[len(os.path.abspath(root)):].count(os.sep)
        if depth >= max_depth:
            dirs[:] = []
        dirs[:] = sorted(d for d in dirs if d.lower() not in SKIP_DIRS and not d.startswith("."))
        for name in sorted(files):
            scanned += 1
            if scanned > max_files:
                skipped += 1
                continue
            path = os.path.join(base, name)
            try:
                if not os.path.isfile(path):
                    continue
                size = os.path.getsize(path)
            except OSError:
                continue
            kind = classify(path)
            if kind is None:
                continue
            total_bytes += size
            groups.setdefault(kind, []).append(path)
    # Rust binaries hide inside the native bucket: peek at a few of them.
    natives = groups.get("native") or []
    rust_files: list[str] = []
    for path in natives[:16]:
        try:
            if scan_rust(path, _head(path, 4096)):
                rust_files.append(path)
        except Exception:
            continue
    if rust_files:
        groups["native"] = [p for p in natives if p not in rust_files]
        if not groups["native"]:
            groups.pop("native", None)
        groups["rust"] = rust_files
    groups = {k: v for k, v in groups.items() if v or k == "source"}
    return {
        "root": os.path.abspath(root),
        "groups": groups,
        "scanned": scanned,
        "seen": min(scanned, max_files),
        "skipped": skipped,
        "bytes": total_bytes,
        "relative": lambda p: os.path.relpath(p, root) if False else p,
        "root_len": root_len,
    }


def plan(root: str) -> dict[str, Any]:
    """Scan a folder and describe how the mixed analysis should run."""
    info = scan(root)
    groups: dict[str, list[str]] = info["groups"]
    runnable = {k: v for k, v in groups.items() if k != "source" and v}
    counts = {k: len(v) for k, v in groups.items()}
    total = sum(counts.values())
    parts = []
    for kind in ORDER:
        if counts.get(kind):
            parts.append(TITLES[kind][0].split(" ")[0] + " " + str(counts[kind]))
    summary = " · ".join(
        "%s %d" % (TITLES[kind][0].replace("反编译 ", "").replace("解包 ", ""), counts[kind])
        for kind in ORDER
        if counts.get(kind)
    )
    evidence = ["%s: %d" % (kind, counts[kind]) for kind in ORDER if counts.get(kind)]
    label = "混合项目 (%d 类 / %d 文件)" % (len(runnable), total)
    meta = {"混合类型": str(len(runnable))}
    return {
        "run": bool(runnable),
        "label": label,
        "summary": summary,
        "evidence": evidence,
        "meta": meta,
        "groups": groups,
        "counts": counts,
        "total": total,
        "scanned": info["scanned"],
        "skipped": info["skipped"],
    }


def _tar_exe() -> Optional[str]:
    exe = shutil.which("tar")
    if exe:
        return exe
    for candidate in (
        os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "tar.exe"),
        r"C:\Windows\System32\tar.exe",
    ):
        if os.path.isfile(candidate):
            return candidate
    return None


def _extract_any(c, path: str, out: str) -> tuple[int, str]:
    """Extract a zip/7z/rar/tar/gz archive; returns (files, note)."""
    ext = _ext(path)
    ensure_dir(out)
    if ext == ".zip" or _head(path, 4)[:2] == b"PK":
        res = extract_zip(path, out, max_files=6000, cancel=c.p.cancel)
        if res.written:
            return res.written, "内置 ZIP 解包"
        # A .zip name with a tar payload is common in game dumps; fall through to bsdtar.
    tar = _tar_exe()
    if not tar:
        return 0, "没有可用的解包工具"
    res = spawn_run(
        tar,
        ["-xf", path, "-C", out],
        cancel=c.p.cancel,
        timeout_ms=10 * 60 * 1000,
        max_buffer=4 * 1024 * 1024,
    )
    if res.code != 0:
        return 0, "解包失败: " + (res.stderr or res.stdout or "")[:200]
    count = len(walk(out, 6000, 20))
    return count, "bsdtar 解包"


def _safe_dir(root: str, path: str) -> str:
    rel = os.path.relpath(path, root)
    slug = safe_slug(rel.replace("\\", "_").replace("/", "_"))
    return slug or os.path.basename(path)


def run(c, root: str, plan_data: dict[str, Any], depth: int = 0) -> None:
    """Execute every group of a mixed plan through the per-kind pipelines."""
    from . import pipeline as P

    groups = plan_data.get("groups") or {}
    parts = os.path.join(c.a.outDir, "parts")
    ensure_dir(parts)
    stagger = "  " * depth

    inv: list[str] = []
    inv.append("HFRCraft 混合项目清单")
    inv.append("根目录: " + os.path.abspath(root))
    inv.append("扫描文件: " + str(plan_data.get("scanned")) + "（超出上限跳过 " + str(plan_data.get("skipped")) + "）")
    inv.append("")
    inv.append("| 类别 | 数量 | 上限 | 说明 |")
    inv.append("| --- | --- | --- | --- |")
    for kind in ORDER:
        files = groups.get(kind) or []
        if not files:
            continue
        cap = CAPS.get(kind, 4)
        inv.append(
            "| %s | %d | %s | %s |"
            % (kind, len(files), ("全部" if kind == "source" else str(cap)), TITLES[kind][0])
        )
    inv.append("")
    inv.append("| 文件 | 类别 | 处理 |")
    inv.append("| --- | --- | --- |")
    handled = 0
    for kind in ORDER:
        files = groups.get(kind) or []
        cap = CAPS.get(kind, 4)
        for index, path in enumerate(files):
            rel = os.path.relpath(path, root)
            if kind == "source":
                state = "源码，跳过"
            elif index < cap:
                state = "处理"
                handled += 1
            else:
                state = "超出上限，跳过"
            inv.append("| %s | %s | %s |" % (rel.replace("|", "/"), kind, state))
    inv_path = c.report("mixed-inventory.md" if depth else "mixed-inventory.md", "\n".join(inv) + "\n")
    c.artifact("report", "混合项目清单", inv_path, isFile=True, language="markdown")

    results: list[str] = ["# 混合项目处理结果", "", "根目录: " + os.path.abspath(root), ""]
    done_groups = 0
    for kind in ORDER:
        files = groups.get(kind) or []
        if not files or kind == "source":
            continue
        cap = CAPS.get(kind, 4)
        selected = files[:cap]
        deadline = time.monotonic() + BUDGET.get(kind, 600)
        budget_hit = 0
        step_id = "multi-" + kind + ("" if depth == 0 else "-d" + str(depth))
        zh, en = TITLES[kind]
        c.prefix = ""
        c.step(step_id, zh, ENGINE_LABEL.get(kind) or None)
        c.begin(step_id, "共 %d 个，处理前 %d 个" % (len(files), len(selected)))
        ok = 0
        if kind in ("audio", "text", "media"):
            sub = os.path.join(parts, kind, "batch")
            ensure_dir(sub)
            old_dir = c.a.outDir
            old_prefix = getattr(c, "prefix", "")
            c.a.outDir = sub
            c.prefix = kind + "\u00b7"
            c.log(stagger + "[" + kind + "] 批量解析 " + str(len(selected)) + " 个文件")
            try:
                P._media_step(c, selected, budget_s=min(BUDGET.get(kind, 240), 240), reports_too=False)
                ok = len(selected)
            except Exception as exc:
                c.log("[" + kind + "] 批量解析失败: " + str(exc))
            finally:
                c.a.outDir = old_dir
                c.prefix = old_prefix
            for path in selected:
                results.append(
                    "| %s | %s | 完成 |"
                    % (os.path.relpath(path, root).replace("|", "/"), kind)
                )
        for index, path in enumerate(selected):
            if kind in ("audio", "text", "media"):
                break
            if time.monotonic() > deadline:
                budget_hit = len(selected) - index
                c.log(stagger + "[" + kind + "] 时间预算用尽，跳过剩余 " + str(budget_hit) + " 个")
                break
            if is_cancelled(c.p.cancel):
                break
            sub = os.path.join(parts, kind, _safe_dir(root, path))
            ensure_dir(sub)
            old_dir = c.a.outDir
            old_prefix = getattr(c, "prefix", "")
            c.a.outDir = sub
            c.prefix = kind + "·" + os.path.basename(path) + "·"
            name = os.path.relpath(path, root)
            c.log(stagger + "[" + kind + "] " + name)
            try:
                _run_one(c, kind, path, depth)
                ok += 1
                results.append("| %s | %s | 完成 |" % (name.replace("|", "/"), kind))
            except Exception as exc:  # keep the batch going
                results.append("| %s | %s | 失败: %s |" % (name.replace("|", "/"), kind, str(exc)[:160]))
                c.log("[" + kind + "] " + name + " 失败: " + str(exc))
            finally:
                c.a.outDir = old_dir
                c.prefix = old_prefix
        _detail = "%d/%d 个目标完成" % (ok, len(selected))
        if budget_hit:
            _detail += "，另有 %d 个超出时间预算跳过" % budget_hit
        c.finish(step_id, _detail)
        suffix = "" if depth == 0 else "-d" + str(depth)
        c.artifact(
            ("source" if kind not in ("archive", "audio", "text", "media") else ("resource" if kind == "archive" else "asset")),
            ARTIFACT_LABEL.get(kind, kind) + " (" + str(ok) + ")",
            os.path.join(parts, kind),
        )
        done_groups += 1

    if not done_groups:
        c.log(stagger + "没有任何可执行的目标")
    report_path = c.report(
        "mixed-result.md" if depth == 0 else ("mixed-result-d" + str(depth) + ".md"),
        "\n".join(results) + "\n",
    )
    c.artifact("report", "混合项目处理结果", report_path, isFile=True, language="markdown")


def _native_light(c, path: str) -> None:
    """Fast native pass: rizin metadata, entry disassembly, Cutter pseudocode."""
    from . import pipeline as P

    rizin = c.engine("rizin")
    if not rizin:
        c.skip("rzbin", "Rizin is not built")
        return
    bin_dir = os.path.dirname(rizin.entryAbs) if rizin.entryAbs else rizin.dir
    rz_bin = None
    for name in ("rz-bin.exe", "rz-bin"):
        candidate = os.path.join(bin_dir, name)
        if os.path.isfile(candidate):
            rz_bin = candidate
            break
    c.step("rzbin", "Binary metadata", "Rizin")
    c.begin("rzbin")
    chunks: list[str] = []
    for flag, title in (("-S", "SECTIONS"), ("-i", "IMPORTS"), ("-s", "SYMBOLS")):
        if not rz_bin:
            break
        res = spawn_run(rz_bin, [flag, path], cancel=c.p.cancel, max_buffer=4 * 1024 * 1024)
        chunks.append("===== " + title + " =====\n" + (res.stdout or res.stderr or "(no output)"))
    if chunks:
        rp = c.report("rizin-info.txt", "\n\n".join(chunks))
        c.finish("rzbin", "metadata captured")
        c.artifact("report", "Sections, imports, symbols", rp, isFile=True, language="text")
    else:
        c.skip("rzbin", "rz-bin.exe not found")
    try:
        big = os.path.getsize(path) > 64 * 1024 * 1024
    except OSError:
        big = False
    c.step("disasm", "Decompile entry point", "Rizin")
    if big:
        c.skip("disasm", "Skipped — binary is larger than 64 MB; rizin analysis would take too long")
    else:
        res = c.run("disasm", rizin, ["-q", "-c", "aaa; s entry0; pdf", "-c", "q", path], timeout_ms=5 * 60 * 1000)
        if res.code == 0 and res.stdout.strip():
            rp = c.report("disassembly.txt", res.stdout)
            c.artifact("disasm", "Entry-point disassembly", rp, isFile=True, language="asm")
    cutter = c.engine("cutter")
    if cutter:
        c.step("cutter", "Decompile with Cutter (rz-ghidra)", cutter.name)
        if big:
            c.skip("cutter", "Skipped — binary is larger than 64 MB")
        else:
            res = c.run("cutter", cutter, [path, "main"], timeout_ms=10 * 60 * 1000)
            if res.code == 0 and (res.stdout or "").strip():
                cp = c.report("cutter-main.c", res.stdout)
                c.artifact("source", "Cutter decompiled main", cp, isFile=True, language="c")
    P._extract_pe_info(c, path)
    P._extract_strings_report(c, path)

def _run_one(c, kind: str, path: str, depth: int) -> None:
    from . import pipeline as P

    if kind == "java":
        ext = _ext(path)
        sub = {"apk": "apk", "xapk": "apk", "apks": "apk", "dex": "dex", "class": "class"}.get(ext, "jar")
        P._java_pipeline(c, path, sub)
    elif kind == "dotnet":
        P._dotnet_pipeline(c, path)
    elif kind == "native":
        _native_light(c, path)
    elif kind == "audio":
        P._media_step(c, path, budget_s=120, reports_too=False)
    elif kind == "text":
        P._media_step(c, path, budget_s=60, reports_too=False)
    elif kind == "media":
        P._media_step(c, path, budget_s=90, reports_too=False)
    elif kind == "rust":
        P._rust_pipeline(c, path)
    elif kind == "python":
        P._python_pipeline(c, path)
    elif kind == "unity":
        P._unity_pipeline(c, path)
    elif kind == "unreal":
        P._unreal_pipeline(c, path)
    elif kind == "godot":
        P._godot_pipeline(c, path)
    elif kind == "renpy":
        P._renpy_pipeline(c, path)
    elif kind == "gamemaker":
        P._gamemaker_pipeline(c, path)
    elif kind == "archive":
        out = os.path.join(c.a.outDir, "extracted")
        files, note = _extract_any(c, path, out)
        c.log("解包 " + os.path.basename(path) + ": " + str(files) + " 个文件（" + note + "）")
        if not files:
            raise RuntimeError(note)
        if depth == 0:
            nested = plan(out)
            if nested["run"]:
                c.log("解包内容包含可分析目标，继续下钻")
                run(c, out, nested, depth + 1)
    else:
        raise RuntimeError("未知类别 " + kind)
