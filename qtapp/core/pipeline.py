"""End-to-end analysis pipeline (faithful port of src/main/pipeline.ts).

The pipeline is synchronous but fully cancellable through a threading.Event;
progress is surfaced through two callbacks:

* on_update(analysis_dict) is invoked after every step / artifact / status change.
* on_log(line) receives every engine output line.
"""

from __future__ import annotations

import json
import os
import struct
import threading
from typing import Any, Callable, Optional

from .detect import detect
from .engines import launch_engine, load_engines, repo_root, runtime_paths
from .models import Analysis, Artifact, Detection, Step
from .store import (
    lookup_cached_analysis,
    remember_cached_analysis,
    settings_signature,
    target_signature,
    write_analysis_manifest,
)
from .util import (
    ensure_dir,
    extract_strings,
    extract_zip,
    is_cancelled,
    lang_of,
    path_exists,
    safe_slug,
    spawn_run,
    timestamp,
    walk,
    zip_info,
)

DEFAULT_TIMEOUT = 20 * 60 * 1000


def _read_head(path: str, n: int = 4096) -> bytes:
    try:
        with open(path, "rb") as fh:
            return fh.read(n)
    except OSError:
        return b""


def _u16(buf: bytes, off: int) -> int:
    if off + 2 > len(buf):
        return 0
    return struct.unpack_from("<H", buf, off)[0]


def _u32(buf: bytes, off: int) -> int:
    if off + 4 > len(buf):
        return 0
    return struct.unpack_from("<I", buf, off)[0]


def _int_or_none(value: Any) -> Optional[int]:
    if value is None:
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _detection_from(value: Any) -> Detection:
    """Rebuild a Detection from the manifest JSON (cache restore)."""
    if isinstance(value, Detection):
        return value
    if not isinstance(value, dict):
        return Detection()
    evidence = value.get("evidence")
    if not isinstance(evidence, (list, tuple)):
        evidence = []
    try:
        confidence = float(value.get("confidence") or 0.0)
    except (TypeError, ValueError):
        confidence = 0.0
    return Detection(
        kind=str(value.get("kind") or "unknown"),
        label=str(value.get("label") or "Unknown"),
        confidence=confidence,
        evidence=[str(item) for item in evidence],
    )


def _step_from(value: Any) -> Step:
    if isinstance(value, Step):
        return value
    if not isinstance(value, dict):
        return Step()
    return Step(
        id=str(value.get("id") or ""),
        title=str(value.get("title") or ""),
        engine=str(value["engine"]) if value.get("engine") else None,
        status=str(value.get("status") or "pending"),
        detail=str(value["detail"]) if value.get("detail") else None,
        startedAt=_int_or_none(value.get("startedAt")),
        finishedAt=_int_or_none(value.get("finishedAt")),
    )


def _artifact_from(value: Any) -> Artifact:
    if isinstance(value, Artifact):
        return value
    if not isinstance(value, dict):
        return Artifact()
    return Artifact(
        id=str(value.get("id") or ""),
        kind=str(value.get("kind") or "report"),
        label=str(value.get("label") or ""),
        path=str(value.get("path") or ""),
        isFile=bool(value["isFile"]) if value.get("isFile") is not None else None,
        language=str(value["language"]) if value.get("language") else None,
        fileCount=_int_or_none(value.get("fileCount")),
        note=str(value["note"]) if value.get("note") else None,
    )


class _Ctx:
    """Mutation helper around one Analysis (mirrors the TS Ctx class)."""

    def __init__(self, analysis: Analysis, pipeline: "Pipeline") -> None:
        self.a = analysis
        self.p = pipeline
        self.counter = 0
        # Mixed-folder runs prefix step ids so several targets share one analysis.
        self.prefix = ""
        self.prefer = list(getattr(pipeline, "prefer", None) or [])

    def update(self) -> None:
        self.p.on_update(self.a.to_dict())

    def log(self, line: Any) -> None:
        text = str(line).rstrip()
        if not text:
            return
        self.a.logCount += 1
        self.p.on_log(text)

    def engine(self, slug: str):
        for engine in self.p.engines:
            if engine.slug == slug and engine.available:
                return engine
        return None

    def _pid(self, step_id: str) -> str:
        return (self.prefix + step_id) if self.prefix else step_id

    def step(self, step_id: str, title: str, engine: Optional[str] = None) -> Step:
        step = Step(id=self._pid(step_id), title=title, engine=engine, status="pending")
        self.a.steps.append(step)
        return step

    def _find(self, step_id: str) -> Optional[Step]:
        for step in self.a.steps:
            if step.id == self._pid(step_id):
                return step
        return None

    def begin(self, step_id: str, detail: Optional[str] = None) -> None:
        step = self._find(step_id)
        if not step:
            return
        step.status = "running"
        step.startedAt = timestamp()
        if detail:
            step.detail = detail
        self.update()

    def finish(self, step_id: str, detail: Optional[str] = None) -> None:
        step = self._find(step_id)
        if not step:
            return
        step.status = "done"
        step.finishedAt = timestamp()
        if detail:
            step.detail = detail
        self.update()

    def skip(self, step_id: str, detail: str) -> None:
        step = self._find(step_id)
        if not step:
            return
        step.status = "skip"
        step.detail = detail
        step.finishedAt = timestamp()
        self.update()

    def fail(self, step_id: str, detail: str) -> None:
        step = self._find(step_id)
        if not step:
            return
        step.status = "error"
        step.detail = str(detail)[:800]
        step.finishedAt = timestamp()
        self.update()

    def run(
        self,
        step_id: str,
        engine,
        args: list[str],
        cwd: Optional[str] = None,
        timeout_ms: Optional[int] = None,
    ):
        if is_cancelled(self.p.cancel):
            self.skip(step_id, "cancelled")
            from .util import RunResult

            return RunResult(code=-1, killed=True, stderr="cancelled")
        self.begin(step_id)
        started = timestamp()
        try:
            res = launch_engine(
                engine,
                args,
                root=self.p.root,
                cwd=cwd,
                timeout_ms=timeout_ms or DEFAULT_TIMEOUT,
                jvm_heap_mb=self.p.jvm_heap_mb,
                cancel=self.p.cancel,
                on_line=lambda line: self.log(line),
            )
            elapsed = timestamp() - started
            if res.killed:
                self.fail(step_id, "cancelled or timed out after " + str(elapsed) + " ms")
                return res
            if res.code != 0:
                tail = (res.stderr or res.stdout)[-400:]
                self.fail(step_id, "exit " + str(res.code) + " — " + tail)
            else:
                self.finish(step_id, "exit 0 in " + ("%.1f" % (elapsed / 1000.0)) + "s")
            return res
        except Exception as exc:
            self.fail(step_id, str(exc))
            from .util import RunResult

            return RunResult(code=-1, stderr=str(exc))

    def report(self, name: str, content: str) -> str:
        path = os.path.join(self.a.outDir, "reports", name)
        ensure_dir(os.path.dirname(path))
        with open(path, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(content)
        return path

    def artifact(self, kind: str, label: str, path: str, **extra: Any) -> Optional[Artifact]:
        if not path_exists(path):
            return None
        try:
            is_dir = os.path.isdir(path)
        except OSError:
            return None
        count = 1
        if is_dir:
            count = len(walk(path, 2500, 14))
            if not count:
                return None
        self.counter += 1
        artifact = Artifact(
            id="a" + str(self.counter),
            kind=kind,
            label=label,
            path=path,
            isFile=not is_dir,
            fileCount=count,
            language=lang_of(path) if not is_dir else None,
        )
        for key, value in extra.items():
            setattr(artifact, key, value)
        self.a.artifacts.append(artifact)
        self.update()
        return artifact


# ---------------------------------------------------------------------------
# shared helpers
# ---------------------------------------------------------------------------

def _extract_strings_report(c: _Ctx, input_path: str, label: str = "strings.txt") -> None:
    try:
        target = os.path.join(c.a.outDir, "reports", label)
        res = extract_strings(
            input_path,
            target,
            max_bytes=64 * 1024 * 1024,
            limit=20000,
            cancel=c.p.cancel,
        )
        if res["count"]:
            c.log(
                "extracted "
                + str(res["count"])
                + " strings"
                + (" (truncated)" if res["truncated"] else "")
            )
            c.artifact(
                "report",
                "Extracted strings (" + str(res["count"]) + ")",
                target,
                isFile=True,
                language="text",
            )
    except Exception as exc:
        c.log("string extraction failed: " + str(exc))


def _media_step(c: _Ctx, sources, budget_s: int = 240, reports_too: bool = True) -> None:
    """Extract audio, text, images, video and fonts from game data."""
    from . import gamescan

    if isinstance(sources, (str, bytes)):
        sources = [sources]
    targets = [s for s in (sources or []) if s and os.path.exists(s)]
    if not targets:
        return
    c.step("media", "Extract audio and text assets", "HFRCraft media extractor")
    c.begin("media", "scanning game assets")
    out = os.path.join(c.a.outDir, "media")
    try:
        res = gamescan.scan(targets, out, cancel=c.p.cancel, log=c.log, budget_s=budget_s)
    except Exception as exc:
        c.fail("media", str(exc)[:300])
        return
    counts = res.get("counts") or {}
    total = int(res.get("files") or 0)
    if not total:
        c.skip("media", "No audio, text or other media files found")
        return
    audio = int(counts.get("audio") or 0)
    text = int(counts.get("text") or 0)
    images = int(counts.get("images") or 0)
    video = int(counts.get("video") or 0)
    fonts = int(counts.get("font") or 0)
    detail = "%d audio, %d text, %d images, %d video, %d fonts" % (audio, text, images, video, fonts)
    if res.get("truncated"):
        detail += " (truncated)"
    c.finish("media", detail)
    if audio:
        c.a.meta["Audio files"] = str(audio)
    if text:
        c.a.meta["Text files"] = str(text)
    if images:
        c.a.meta["Images"] = str(images)
    for cat, label, lang in (
        ("audio", "Extracted audio", None),
        ("text", "Text and localization", "text"),
        ("images", "Extracted images", None),
        ("video", "Extracted video", None),
        ("fonts", "Extracted fonts", None),
    ):
        path = os.path.join(out, cat)
        try:
            has_files = os.path.isdir(path) and bool(os.listdir(path))
        except OSError:
            has_files = False
        if has_files:
            c.artifact("asset", label, path, language=lang)
    if not reports_too:
        return
    reports = res.get("reports") or {}
    for key, label in (("media", "Media inventory"), ("audio", "Audio inventory"), ("text", "Text inventory")):
        rp = reports.get(key)
        if rp and os.path.isfile(rp):
            c.artifact("report", label, rp, isFile=True, language="markdown")


def _extract_pe_info(c: _Ctx, input_path: str) -> None:
    head = _read_head(input_path, 4096)
    lines: list[str] = []
    if len(head) >= 2 and head[0] == 0x4D and head[1] == 0x5A:
        pe = _u32(head, 0x3C)
        if pe > 0 and pe + 24 <= len(head) and _u32(head, pe) == 0x4550:
            machine = _u16(head, pe + 4)
            nsec = _u16(head, pe + 6)
            magic = _u16(head, pe + 24)
            dirs = pe + 24 + (112 if magic == 0x20B else 96)
            clr = _u32(head, dirs + 14 * 8 + 4)
            lines.append("Format: PE" + ("32+" if magic == 0x20B else "32"))
            lines.append("Machine: 0x" + format(machine, "x"))
            lines.append("Sections: " + str(nsec))
            lines.append("CLR: " + ("present (.NET)" if clr > 0 else "absent"))
    target = c.report("pe-info.txt", "\n".join(lines) + "\n")
    c.artifact("report", "PE header summary", target, isFile=True, language="text")


# ---------------------------------------------------------------------------
# Java
# ---------------------------------------------------------------------------

def _add_jadx(c: _Ctx, input_path: str, out: str, skip_step: Optional[str] = None) -> bool:
    jadx = c.engine("jadx")
    if not jadx:
        c.skip("jadx", "JADX is not built yet — falling back to other decompilers")
        c.log("JADX engine is not built; using fallback decompilers")
        return False
    if skip_step:
        c.skip(skip_step, "JADX run already performed")
    res = c.run("jadx", jadx, ["-d", out, "--threads-count", "4", input_path])
    if res.code not in (0, 1):
        return False
    sources = os.path.join(out, "sources")
    c.artifact("source", "Decompiled Java sources", sources, language="java")
    c.artifact("resource", "Decoded resources", os.path.join(out, "resources"), language="xml")
    return path_exists(sources)


def _java_pipeline(c: _Ctx, input_path: str, kind: str) -> None:
    is_apk = kind == "apk"
    cfr = c.engine("cfr")
    vine = c.engine("vineflower")
    procyon = c.engine("procyon")
    dex2jar = c.engine("dex2jar")
    apktool = c.engine("apktool")

    if is_apk or kind == "jar":
        entries = zip_info(input_path, 4000)
        listing = "\n".join(
            ("d " if e.isDir else "f ") + str(e.uncompSize).rjust(10) + "  " + e.name for e in entries
        )
        report_path = c.report("archive-entries.txt", listing + "\n")
        c.artifact(
            "report",
            "Archive entries (" + str(len(entries)) + ")",
            report_path,
            isFile=True,
            language="text",
        )

    if is_apk:
        c.step("apktool", "Decode manifest & resources", apktool.name if apktool else "Apktool (not built)")
        if apktool:
            out = os.path.join(c.a.outDir, "apktool")
            res = c.run("apktool", apktool, ["d", "-f", "-o", out, input_path])
            manifest = os.path.join(out, "AndroidManifest.xml")
            if res.code == 0 or path_exists(manifest):
                c.artifact("resource", "Decoded APK (smali + res)", out)
                c.artifact("manifest", "AndroidManifest.xml", manifest, isFile=True, language="xml")
        else:
            c.skip("apktool", "Apktool is not built — install it from the Engines page")

    c.step("jadx", "Decompile to Java", "JADX")
    prefer = c.prefer
    jadx_ok = False
    if prefer and "jadx" not in prefer:
        c.skip("jadx", "Skipped — manual engine selection: " + ", ".join(prefer))
    else:
        jadx_ok = _add_jadx(c, input_path, os.path.join(c.a.outDir, "jadx"))
    winner = "JADX" if jadx_ok else None

    if is_cancelled(c.p.cancel):
        return

    if True:  # unified toolbox: always run every available Java decompiler
        if is_apk:
            c.step(
                "dex2jar",
                "Convert classes.dex to JAR",
                dex2jar.name if dex2jar else "dex2jar (not built)",
            )
            if dex2jar and not jadx_ok:
                jar = os.path.join(c.a.outDir, "dex2jar", "classes.jar")
                ensure_dir(os.path.dirname(jar))
                c.run("dex2jar", dex2jar, [input_path, "-o", jar])
                if cfr and path_exists(jar):
                    c.step("cfr", "Decompile JAR with CFR", "CFR")
                    c.run("cfr", cfr, [jar, "--outputdir", os.path.join(c.a.outDir, "cfr")])
            else:
                c.skip("dex2jar", "dex2jar is not built")

        if kind in ("jar", "class", "dex") and winner is None:
            c.step("cfr", "Decompile with CFR", cfr.name if cfr else "CFR (not built)")
            if cfr:
                out = os.path.join(c.a.outDir, "cfr")
                ensure_dir(out)
                res = c.run("cfr", cfr, [input_path, "--outputdir", out])
                if res.code == 0:
                    c.artifact("source", "CFR sources", out, language="java")
                    winner = "CFR"
            else:
                c.skip("cfr", "CFR is not built")

        if vine and kind != "apk" and winner is None:
            c.step("vineflower", "Decompile with Vineflower", "Vineflower")
            out = os.path.join(c.a.outDir, "vineflower")
            ensure_dir(out)
            res = c.run("vineflower", vine, [input_path, out])
            if res.code == 0:
                c.artifact("source", "Vineflower sources", out, language="java")
                winner = "Vineflower"

        if procyon and kind != "apk" and winner is None:
            c.step("procyon", "Decompile with Procyon", "Procyon")
            out = os.path.join(c.a.outDir, "procyon")
            ensure_dir(out)
            res = c.run("procyon", procyon, ["-o", out, input_path])
            if res.code == 0:
                c.artifact("source", "Procyon sources", out, language="java")
                winner = "Procyon"

        jdcli = c.engine("jd-cli")
        if jdcli and kind in ("jar", "class") and winner is None:
            c.step("jdcli", "Decompile with JD-Core", "jd-cli")
            out = os.path.join(c.a.outDir, "jdcli")
            ensure_dir(out)
            res = c.run("jdcli", jdcli, [input_path, "-od", out, "-r"])
            if res.code == 0:
                c.artifact("source", "JD-Core sources", out, language="java")
                winner = "JD-Core"

    for slug, title, eng in (
        ("cfr", "Decompile with CFR", cfr),
        ("vineflower", "Decompile with Vineflower", vine),
        ("procyon", "Decompile with Procyon", procyon),
        ("jdcli", "Decompile with JD-Core", c.engine("jd-cli")),
    ):
        if any(s.id == c._pid(slug) for s in c.a.steps):
            continue
        c.step(slug, title, eng.name if eng else "not built")
        if winner:
            c.skip(slug, "Already decompiled by " + winner + " — click to run it on demand")
        elif prefer and slug not in prefer:
            c.skip(slug, "Skipped — manual engine selection: " + ", ".join(prefer))
        else:
            c.skip(slug, "Not reached")

    if is_apk:
        manifest = os.path.join(c.a.outDir, "apktool", "AndroidManifest.xml")
        if path_exists(manifest):
            c.a.meta["Manifest"] = "decoded by Apktool"


# ---------------------------------------------------------------------------
# .NET
# ---------------------------------------------------------------------------

def _dotnet_pipeline(c: _Ctx, input_path: str) -> None:
    # First successful decompiler wins; the rest stay available for manual top-up.
    prefer = c.prefer
    winner = None
    ilspy = c.engine("ilspy")
    c.step("ilspy", "Decompile .NET assembly", ilspy.name if ilspy else "ILSpy (not built)")
    if prefer and "ilspy" not in prefer:
        c.skip("ilspy", "Skipped — manual engine selection: " + ", ".join(prefer))
    elif ilspy:
        out = os.path.join(c.a.outDir, "ilspy")
        res = c.run("ilspy", ilspy, ["-o", out, input_path])
        if res.code == 0:
            c.artifact("source", "Decompiled C# sources", out, language="csharp")
            winner = "ILSpy"
    else:
        c.skip("ilspy", "ILSpy is not built — see the Engines page")
    dnspy = c.engine("dnspy")
    c.step("dnspy", "Decompile with dnSpy", dnspy.name if dnspy else "dnSpy (not built)")
    if prefer and "dnspy" not in prefer:
        c.skip("dnspy", "Skipped — manual engine selection: " + ", ".join(prefer))
    elif winner is not None:
        c.skip("dnspy", "Already decompiled by " + winner + " — run it from the workspace on demand")
    elif dnspy:
        # step already registered above
        out = os.path.join(c.a.outDir, "dnspy")
        ensure_dir(out)
        res = c.run("dnspy", dnspy, ["-o", out, input_path], timeout_ms=10 * 60 * 1000)
        if res.code == 0:
            c.artifact("source", "dnSpy sources", out, language="csharp")
    _extract_pe_info(c, input_path)
    _extract_strings_report(c, input_path)


# ---------------------------------------------------------------------------
# native
# ---------------------------------------------------------------------------

def _rust_pipeline(c: _Ctx, input_path: str) -> None:
    """Rust binary: rizin symbol recovery, angr/Oxidizer pseudocode, Ghidra fallback."""
    rizin_rust = c.engine("rizin-rust")
    angr_rust = c.engine("angr-rust")
    angr_ok = False
    prefer = c.prefer

    c.step("rizinrust", "Recover Rust symbols", rizin_rust.name if rizin_rust else "rizin Rust (not built)")
    if rizin_rust:
        out = os.path.join(c.a.outDir, "rizin-rust")
        ensure_dir(out)
        res = c.run("rizinrust", rizin_rust, [input_path, "--output", out], timeout_ms=6 * 60 * 1000)
        if res.code == 0:
            sym = os.path.join(out, "rust_symbols.json")
            if path_exists(sym):
                c.artifact("report", "Rust symbols", sym, isFile=True, language="json")
                c.a.meta["Rust"] = "symbols recovered"
            dis = os.path.join(out, "rust_disasm.txt")
            if path_exists(dis):
                c.artifact("disasm", "Rust function disassembly", dis, isFile=True, language="asm")
    else:
        c.skip("rizinrust", "rizin-rust is not built")

    if is_cancelled(c.p.cancel):
        return

    c.step("angrrust", "Decompile Rust pseudocode", angr_rust.name if angr_rust else "angr + Oxidizer (not built)")
    if angr_rust and not (prefer and "angr-rust" not in prefer):
        out = os.path.join(c.a.outDir, "angr-rust")
        ensure_dir(out)
        res = c.run(
            "angrrust",
            angr_rust,
            [input_path, "--output", out, "--max-functions", "12", "--function-timeout", "120", "--analysis-timeout", "30"],
            timeout_ms=20 * 60 * 1000,
        )
        if res.code == 0:
            src = os.path.join(out, "rust_decompiled.c")
            if path_exists(src):
                c.artifact("source", "Rust pseudocode", src, isFile=True, language="rust")
                angr_ok = True
            for name, label in (("rust_functions.json", "Rust functions"), ("rust_types.json", "Rust types")):
                rep = os.path.join(out, name)
                if path_exists(rep):
                    c.artifact("report", label, rep, isFile=True, language="json")
    else:
        c.skip("angrrust", "angr-rust is unavailable or skipped")

    if not angr_ok:
        ghidra = c.engine("ghidra")
        if ghidra and not (prefer and "ghidra" not in prefer):
            c.step("ghidra", "Decompile with Ghidra (Rust demangling)", ghidra.name)
            out = os.path.join(c.a.outDir, "ghidra")
            ensure_dir(out)
            res = c.run("ghidra", ghidra, [input_path, out], timeout_ms=30 * 60 * 1000)
            if res.code == 0:
                dec = os.path.join(out, "decompiled.c")
                if path_exists(dec):
                    c.artifact("source", "Ghidra C output", dec, isFile=True, language="c")

    _extract_pe_info(c, input_path)
    _extract_strings_report(c, input_path)


def _native_pipeline(c: _Ctx, input_path: str) -> None:
    rizin = c.engine("rizin")
    pycdc = c.engine("pycdc")
    if pycdc:
        c.log("pycdc is available for Python bytecode; this target is treated as native")
    if not rizin:
        c.step("rizin", "Disassemble & inspect", "Rizin (not built)")
        c.skip("rizin", "Rizin is not built")
        _extract_pe_info(c, input_path)
        _extract_strings_report(c, input_path)
        _native_optional(c, input_path)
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
    sections: list[str] = []
    for flag, title in (("-S", "SECTIONS"), ("-i", "IMPORTS"), ("-s", "SYMBOLS"), ("-zz", "STRINGS")):
        if not rz_bin:
            break
        res = spawn_run(
            rz_bin,
            [flag, input_path],
            cancel=c.p.cancel,
            max_buffer=6 * 1024 * 1024,
        )
        sections.append("===== " + title + " =====\n" + (res.stdout or res.stderr or "(no output)"))
    if sections:
        report_path = c.report("rizin-info.txt", "\n\n".join(sections))
        c.finish("rzbin", "metadata captured")
        c.artifact(
            "report",
            "Sections, imports, symbols, strings",
            report_path,
            isFile=True,
            language="text",
        )
    else:
        c.skip("rzbin", "rz-bin.exe not found next to rizin")

    c.step("disasm", "Decompile entry point", "Rizin")
    res = c.run(
        "disasm",
        rizin,
        ["-q", "-c", "aaa; s entry0; pdf", "-c", "q", input_path],
        timeout_ms=5 * 60 * 1000,
    )
    if res.code == 0 and res.stdout.strip():
        report_path = c.report("disassembly.txt", res.stdout)
        c.artifact("disasm", "Entry-point disassembly", report_path, isFile=True, language="asm")

    _extract_pe_info(c, input_path)
    _extract_strings_report(c, input_path)
    _native_optional(c, input_path)


def _native_optional(c: _Ctx, input_path: str) -> None:
    prefer = c.prefer
    winner = None
    angr = c.engine("angr")
    if angr:
        c.step("angr", "Symbolic execution & CFG", angr.name)
        out = os.path.join(c.a.outDir, "angr")
        ensure_dir(out)
        res = c.run(
            "angr",
            angr,
            ["--binary", input_path, "--output", out],
            timeout_ms=10 * 60 * 1000,
        )
        if res.code == 0:
            summary = os.path.join(out, "angr_summary.json")
            listing = os.path.join(out, "angr_functions.txt")
            c.artifact("report", "angr summary", summary, isFile=True, language="json")
            c.artifact("report", "angr function listing", listing, isFile=True, language="text")

    retdec = c.engine("retdec")
    c.step("retdec", "Decompile with RetDec", retdec.name if retdec else "RetDec (not built)")
    if not retdec:
        c.skip("retdec", "RetDec is not built")
    elif prefer and "retdec" not in prefer:
        c.skip("retdec", "Skipped — manual engine selection: " + ", ".join(prefer))
    elif winner is not None:
        c.skip("retdec", "Already decompiled by " + winner + " — run it from the workspace on demand")
    else:
        # step registered above
        out = os.path.join(c.a.outDir, "retdec")
        ensure_dir(out)
        res = c.run(
            "retdec",
            retdec,
            ["-o", os.path.join(out, "decompiled.c"), input_path],
            timeout_ms=20 * 60 * 1000,
        )
        if res.code == 0:
            c.artifact("source", "RetDec output", out, language="c")
            winner = "RetDec"

    cutter = c.engine("cutter")
    c.step("cutter", "Decompile with Cutter (rz-ghidra)", cutter.name if cutter else "Cutter (not built)")
    if not cutter:
        c.skip("cutter", "Cutter is not built")
    elif prefer and "cutter" not in prefer:
        c.skip("cutter", "Skipped — manual engine selection: " + ", ".join(prefer))
    elif winner is not None:
        c.skip("cutter", "Already decompiled by " + winner + " — run it from the workspace on demand")
    else:
        # step registered above
        res = c.run("cutter", cutter, [input_path, "main"], timeout_ms=10 * 60 * 1000)
        if res.code == 0 and (res.stdout or "").strip():
            cutter_out = c.report("cutter-main.c", res.stdout)
            c.artifact("source", "Cutter decompiled main", cutter_out, isFile=True, language="c")
            winner = "Cutter"

    ghidra = c.engine("ghidra")
    c.step("ghidra", "Decompile with Ghidra", ghidra.name if ghidra else "Ghidra (not built)")
    if not ghidra:
        c.skip("ghidra", "Ghidra is not built")
    elif prefer and "ghidra" not in prefer:
        c.skip("ghidra", "Skipped — manual engine selection: " + ", ".join(prefer))
    elif winner is not None:
        c.skip("ghidra", "Already decompiled by " + winner + " — run it from the workspace on demand")
    else:
        # step registered above
        out = os.path.join(c.a.outDir, "ghidra")
        ensure_dir(out)
        res = c.run("ghidra", ghidra, [input_path, out], timeout_ms=30 * 60 * 1000)
        if res.code == 0:
            dec = os.path.join(out, "decompiled.c")
            if path_exists(dec):
                c.artifact("source", "Ghidra decompiled C", dec, isFile=True, language="c")
                winner = "Ghidra"
            listing = os.path.join(out, "disassembly.txt")
            if path_exists(listing):
                c.artifact("disasm", "Ghidra listing", listing, isFile=True, language="asm")

    boomerang = c.engine("boomerang")
    c.step("boomerang", "Decompile with Boomerang", boomerang.name if boomerang else "Boomerang (not built)")
    if not boomerang:
        c.skip("boomerang", "Boomerang is not built")
    elif str(c.a.meta.get("PE bits", "")) not in ("", "32"):
        c.skip("boomerang", "Boomerang on Windows only loads 32-bit PE files")
    elif prefer and "boomerang" not in prefer:
        c.skip("boomerang", "Skipped — manual engine selection: " + ", ".join(prefer))
    elif winner is not None:
        c.skip("boomerang", "Already decompiled by " + winner + " — run it from the workspace on demand")
    else:
        # step registered above
        out = os.path.join(c.a.outDir, "boomerang")
        ensure_dir(out)
        res = c.run("boomerang", boomerang, ["-o", out, input_path], timeout_ms=20 * 60 * 1000)
        if res.code == 0:
            c.artifact("source", "Boomerang output", out, language="c")
            winner = "Boomerang"


# ---------------------------------------------------------------------------
# Python
# ---------------------------------------------------------------------------

def _python_pipeline(c: _Ctx, input_path: str) -> None:
    pycdc = c.engine("pycdc")
    unc = c.engine("uncompyle6")
    out = os.path.join(c.a.outDir, "python")
    ensure_dir(out)
    base = os.path.basename(input_path)
    if base.lower().endswith(".pyc"):
        base = base[:-4] + ".py"
    ok = False

    if pycdc:
        c.step("pycdc", "Decompile bytecode", "pycdc")
        c.begin("pycdc")
        res = spawn_run(
            pycdc.entryAbs,
            [input_path],
            cancel=c.p.cancel,
            timeout_ms=120000,
            max_buffer=8 * 1024 * 1024,
        )
        if res.code == 0 and res.stdout.strip():
            with open(os.path.join(out, base), "w", encoding="utf-8", newline="\n") as fh:
                fh.write(res.stdout)
            c.finish("pycdc", "wrote " + base)
            ok = True
        else:
            c.fail("pycdc", "exit " + str(res.code) + ": " + (res.stderr or "")[:300])
    else:
        c.skip("pycdc", "pycdc is not built")

    if not ok and unc:
        c.step("uncompyle6", "Decompile bytecode", "Uncompyle6")
        c.begin("uncompyle6")
        rt = runtime_paths(c.p.root)
        res = spawn_run(
            rt["python"],
            ["-m", "uncompyle6", input_path],
            cancel=c.p.cancel,
            timeout_ms=120000,
            max_buffer=8 * 1024 * 1024,
        )
        if res.code == 0 and res.stdout.strip():
            with open(os.path.join(out, base), "w", encoding="utf-8", newline="\n") as fh:
                fh.write(res.stdout)
            c.finish("uncompyle6", "wrote " + base)
        else:
            c.fail("uncompyle6", "exit " + str(res.code) + ": " + (res.stderr or "")[:300])
    elif not unc:
        c.skip("uncompyle6", "Uncompyle6 is not installed")

    c.artifact("source", "Decompiled Python", out, language="python")


# ---------------------------------------------------------------------------
# archive
# ---------------------------------------------------------------------------

def _archive_pipeline(c: _Ctx, input_path: str) -> None:
    c.step("unzip", "Extract archive", "Built-in ZIP reader")
    c.begin("unzip")
    out = os.path.join(c.a.outDir, "extracted")
    try:
        def on_file(name: str) -> None:
            if c.a.logCount % 200 == 0:
                c.log("extracting " + name)

        res = extract_zip(
            input_path,
            out,
            max_files=4000,
            cancel=c.p.cancel,
            on_file=on_file,
        )
        c.finish("unzip", str(res.written) + " files extracted, " + str(res.skipped) + " skipped")
        c.artifact("resource", "Extracted files", out)
        if res.failures:
            c.log("extraction failures: " + "; ".join(res.failures[:5]))
    except Exception as exc:
        c.fail("unzip", str(exc))
    _extract_strings_report(c, input_path)


# ---------------------------------------------------------------------------
# Unity
# ---------------------------------------------------------------------------

def _unity_pipeline(c: _Ctx, input_path: str) -> None:
    unitypy = c.engine("unitypy")
    assetexplorer = c.engine("assetexplorer")
    c.step("unitypy", "Export Unity assets", unitypy.name if unitypy else "UnityPy (not installed)")
    out = os.path.join(c.a.outDir, "unity")
    if unitypy:
        rt = runtime_paths(c.p.root)
        bridge = os.path.join(c.p.root, "scripts", "unity_extract.py")
        c.begin("unitypy")
        res = spawn_run(
            rt["python"],
            [bridge, input_path, out],
            cancel=c.p.cancel,
            timeout_ms=30 * 60 * 1000,
            max_buffer=8 * 1024 * 1024,
            on_line=lambda line: c.log(line),
        )
        if res.code == 0:
            tail = (res.stdout or "export complete").strip().splitlines()
            c.finish("unitypy", tail[-1] if tail else "export complete")
            c.artifact("asset", "Text assets", os.path.join(out, "text"), language="text")
            c.artifact("asset", "Textures", os.path.join(out, "textures"))
            c.artifact("asset", "Audio clips", os.path.join(out, "audio"))
            c.artifact(
                "report",
                "Asset inventory",
                os.path.join(out, "inventory.json"),
                isFile=True,
                language="json",
            )
            try:
                with open(os.path.join(out, "inventory.json"), "r", encoding="utf-8") as fh:
                    inventory = json.load(fh)
                counts = inventory.get("counts") if isinstance(inventory, dict) else None
                if isinstance(counts, dict):
                    c.a.meta["Unity objects"] = str(counts.get("objects") or 0)
                    c.a.meta["Textures"] = str(counts.get("textures") or 0)
                    c.a.meta["Audio clips"] = str(counts.get("audio") or 0)
                    c.a.meta["Text assets"] = str(counts.get("text") or 0)
            except Exception:
                pass
        else:
            c.fail("unitypy", "exit " + str(res.code) + ": " + (res.stderr or res.stdout)[:500])
    else:
        c.skip("unitypy", "UnityPy is not installed in the bundled Python runtime")

    if assetexplorer and not c.a.artifacts:
        c.step("assetexplorer", "Browse Unity bundle", assetexplorer.name)
        c.skip("assetexplorer", "AssetExplorer is a GUI application; use UnityPy export instead")

    _extract_strings_report(c, input_path)


# ---------------------------------------------------------------------------
# Unreal
# ---------------------------------------------------------------------------

def _unreal_pipeline(c: _Ctx, input_path: str) -> None:
    repak = c.engine("repak")
    uassetapi = c.engine("uassetapi")
    uelib = c.engine("uelib")
    ext = os.path.splitext(input_path)[1].lower()
    handled = False

    if ext == ".pak" and repak:
        c.step("repak", "List pak contents", "repak")
        c.begin("repak")
        listing = spawn_run(
            repak.entryAbs,
            ["list", input_path],
            cancel=c.p.cancel,
            timeout_ms=300000,
            max_buffer=16 * 1024 * 1024,
        )
        if listing.code == 0:
            report_path = c.report("pak-entries.txt", listing.stdout)
            c.finish("repak", "pak inventory captured")
            c.artifact("report", "Pak entries", report_path, isFile=True, language="text")
            c.step("repak-unpack", "Extract pak contents", "repak")
            c.begin("repak-unpack")
            out = os.path.join(c.a.outDir, "unreal")
            un = spawn_run(
                repak.entryAbs,
                ["unpack", input_path, "--output", out],
                cancel=c.p.cancel,
                timeout_ms=30 * 60 * 1000,
                max_buffer=8 * 1024 * 1024,
                on_line=lambda line: c.log(line),
            )
            if un.code == 0:
                c.finish("repak-unpack", "extracted")
                c.artifact("asset", "Unreal pak contents", out)
            else:
                errtext = (un.stderr or "") + (un.stdout or "")
                if "Oodle" in errtext or "oodle" in errtext:
                    c.skip("repak-unpack", "Oodle runtime unavailable offline — pak index listed, compressed payload not extracted")
                else:
                    c.fail("repak-unpack", "exit " + str(un.code) + ": " + errtext[:300])
            handled = True
        else:
            c.fail("repak", "exit " + str(listing.code) + ": " + (listing.stderr or "")[:300])

    if not handled and ext in (".uasset", ".umap"):
        if uassetapi:
            c.step("uassetapi", "Dump UAsset to JSON", "UAssetAPI")
            c.begin("uassetapi")
            out_json = os.path.join(c.a.outDir, "reports", os.path.basename(input_path) + ".json")
            res = launch_engine(
                uassetapi,
                [input_path, out_json],
                root=c.p.root,
                timeout_ms=120000,
                cancel=c.p.cancel,
                on_line=lambda line: c.log(line),
            )
            if res.code == 0 and path_exists(out_json):
                c.finish("uassetapi", "JSON dump written")
                c.artifact("report", "UAsset JSON dump", out_json, isFile=True, language="json")
                handled = True
            else:
                c.fail("uassetapi", "exit " + str(res.code) + ": " + (res.stderr or "")[:300])
        if not handled and uelib:
            c.step("uelib", "Dump package header", "UELib")
            c.begin("uelib")
            res = launch_engine(
                uelib,
                [input_path],
                root=c.p.root,
                timeout_ms=120000,
                cancel=c.p.cancel,
                on_line=lambda line: c.log(line),
            )
            if res.code == 0 and res.stdout.strip():
                report_path = c.report("uelib-dump.txt", res.stdout)
                c.finish("uelib", "package header captured")
                c.artifact("report", "UELib package dump", report_path, isFile=True, language="text")
                handled = True
            else:
                c.fail("uelib", "exit " + str(res.code) + ": " + (res.stderr or "")[:300])

    if not handled and ext in (".utoc", ".ucas"):
        from .iostore import inventory as iostore_inventory
        from .iostore import render_report as iostore_report
        c.step("iostore", "Inventory IoStore container", "IoStore")
        c.begin("iostore")
        info = iostore_inventory(input_path)
        report_path = c.report("iostore-entries.txt", iostore_report(input_path, info))
        assets = info.get("assets") or []
        if info.get("role") == "payload":
            c.finish("iostore", "IoStore payload — " + str(len(assets)) + " asset names recovered from sibling .utoc")
        else:
            c.finish("iostore", "TOC v" + str(info.get("version")) + ", " + str(info.get("entryCount") or 0) + " entries, " + str(len(assets)) + " asset names")
        c.artifact("report", "IoStore asset listing", report_path, isFile=True, language="text")
        for name in assets[:12]:
            c.log("IoStore asset: " + name)
        handled = True

    if not handled and ext == ".pak":
        unrealrezen = c.engine("unrealrezen")
        if unrealrezen:
            c.step("unrealrezen", "Inspect pak with UnrealReZen", unrealrezen.name)
            c.skip("unrealrezen", "UnrealReZen needs an explicit CLI mapping; strings only")

    if not handled:
        c.step("unreal-fallback", "Inspect Unreal payload", "Built-in")
        c.skip("unreal-fallback", "No Unreal engine handled this input yet — strings and header only")
    _extract_strings_report(c, input_path)


# ---------------------------------------------------------------------------
# Godot
# ---------------------------------------------------------------------------

def _extract_pck(c: _Ctx, file_path: str, out_dir: str) -> dict[str, int]:
    with open(file_path, "rb") as fh:
        size = os.fstat(fh.fileno()).st_size
        head = fh.read(100)
        if len(head) < 100 or head[:4] != b"GDPC":
            raise ValueError("not a Godot PCK")
        version = struct.unpack_from("<I", head, 4)[0]
        file_base = struct.unpack_from("<Q", head, 24)[0]
        count = struct.unpack_from("<I", head, 96)[0]
        c.log("Godot PCK v" + str(version) + ", " + str(count) + " files, base=" + str(file_base))
        off = 100
        table: list[tuple[str, int, int]] = []
        for _ in range(min(count, 20000)):
            fh.seek(off)
            prefix = fh.read(4)
            if len(prefix) < 4:
                break
            path_len = struct.unpack("<I", prefix)[0]
            if not path_len or path_len > 4096:
                break
            name_buf = fh.read(path_len)
            p = off + 4 + path_len
            p = ((p + 3) // 4) * 4
            meta_len = 8 + 8 + 16 + (4 if version >= 2 else 0)
            fh.seek(p)
            meta = fh.read(meta_len)
            if len(meta) < 16:
                break
            data_off = struct.unpack_from("<Q", meta, 0)[0]
            entry_size = struct.unpack_from("<Q", meta, 8)[0]
            table.append((name_buf.decode("utf-8", "replace"), data_off, entry_size))
            off = p + meta_len

        extracted = 0
        for name, data_off, entry_size in table:
            if is_cancelled(c.p.cancel):
                break
            if entry_size > 512 * 1024 * 1024:
                continue
            parts = [s for s in name.replace("\\", "/").split("/") if s and s != ".."]
            if not parts:
                continue
            dest = os.path.join(out_dir, *parts)
            ensure_dir(os.path.dirname(dest))
            fh.seek(file_base + data_off)
            payload = fh.read(entry_size)
            with open(dest, "wb") as out:
                out.write(payload)
            extracted += 1
            if entry_size < 2 * 1024 * 1024 and name.endswith(".gdc"):
                ensure_dir(os.path.join(out_dir, "gdscript"))
        return {"extracted": extracted}


def _godot_pipeline(c: _Ctx, input_path: str) -> None:
    is_pck = input_path.lower().endswith(".pck")
    c.step("pck", "Extract PCK archive", "Built-in PCK reader")
    if is_pck:
        c.begin("pck")
        try:
            out = os.path.join(c.a.outDir, "godot")
            res = _extract_pck(c, input_path, out)
            c.finish("pck", str(res["extracted"]) + " files extracted")
            c.artifact("resource", "Godot project files", out)
            c.artifact("source", "GDScript files", os.path.join(out, "gdscript"), language="gdscript")
            gdre = c.engine("gdsdecomp")
            c.step("gdsdecomp", "Decompile GDScript bytecode", gdre.name if gdre else "gdsdecomp (not built)")
            if not gdre:
                c.skip("gdsdecomp", "Compiled .gdc scripts cannot be decompiled without gdsdecomp")
            else:
                c.log("gdsdecomp is installed but the CLI is project-specific; extraction results are available")
        except Exception as exc:
            c.fail("pck", str(exc))
    else:
        c.skip("pck", "Input is not a standalone PCK")
    _extract_strings_report(c, input_path)


# ---------------------------------------------------------------------------
# Ren'Py
# ---------------------------------------------------------------------------

def _renpy_pipeline(c: _Ctx, input_path: str) -> None:
    unrpyc = c.engine("unrpyc")
    rpycdec = c.engine("rpycdec")
    rpa2src = c.engine("rpa2src")
    out = os.path.join(c.a.outDir, "renpy")
    ensure_dir(out)

    if input_path.lower().endswith(".rpa"):
        c.step("rpa", "Extract RPA archive", rpa2src.name if rpa2src else "rpa2src (not installed)")
        if rpa2src:
            res = c.run("rpa", rpa2src, [input_path, out])
            if res.code == 0:
                c.artifact("resource", "RPA contents", out)
        else:
            c.skip("rpa", "rpa2src is not installed")
        return

    is_dir = os.path.isdir(input_path)
    if is_dir:
        files = [f for f in walk(input_path, 3000, 10) if f.lower().endswith(".rpyc")][:60]
    else:
        files = [input_path]
    c.log("Ren'Py compiled scripts found: " + str(len(files)))
    label = unrpyc.name if unrpyc else (rpycdec.name if rpycdec else "unrpyc (not installed)")
    c.step("rpyc", "Decompile rpyc scripts", label)

    if not unrpyc and not rpycdec:
        c.skip("rpyc", "No Ren'Py decompiler is installed")
        return
    c.begin("rpyc")
    ok = 0
    base = input_path if is_dir else os.path.dirname(input_path)
    for idx, f in enumerate(files):
        if is_cancelled(c.p.cancel):
            break
        rel = os.path.relpath(f, base)
        if rel.lower().endswith(".rpyc"):
            rel = rel[:-5] + ".rpy"
        target = os.path.join(out, rel)
        ensure_dir(os.path.dirname(target))
        done = False
        if unrpyc:
            # unrpyc 2.x has no -o flag: it always writes the .rpy next to its
            # input, so stage a copy and move the result into place.
            stage = os.path.join(out, ".unrpyc", str(idx))
            ensure_dir(stage)
            staged = os.path.join(stage, os.path.basename(f))
            try:
                with open(f, "rb") as src, open(staged, "wb") as dst:
                    dst.write(src.read())
            except OSError as exc:
                c.log("staging failed: " + str(exc))
                staged = f
            res = launch_engine(
                unrpyc,
                [staged],
                root=c.p.root,
                timeout_ms=60000,
                cancel=c.p.cancel,
                on_line=lambda line: c.log(line),
            )
            produced = os.path.join(stage, os.path.basename(rel))
            done = res.code == 0 and os.path.isfile(produced)
            if done:
                os.replace(produced, target)
            try:
                if staged != f:
                    os.remove(staged)
                os.rmdir(stage)
            except OSError:
                pass
        if not done and rpycdec:
            res = launch_engine(
                rpycdec,
                [f, target],
                root=c.p.root,
                timeout_ms=60000,
                cancel=c.p.cancel,
                on_line=lambda line: c.log(line),
            )
            done = res.code == 0 and path_exists(target)
        if done:
            ok += 1
    if ok:
        c.finish("rpyc", str(ok) + " script(s) decompiled")
        c.artifact("source", "Decompiled Ren'Py scripts", out, language="python")
    else:
        c.fail("rpyc", "decompiler produced no output")


# ---------------------------------------------------------------------------
# GameMaker
# ---------------------------------------------------------------------------

def _gamemaker_pipeline(c: _Ctx, input_path: str) -> None:
    libgm = c.engine("libgm")
    opengmk = c.engine("opengmk")
    label = libgm.name if libgm else (opengmk.name if opengmk else "GameMaker tool (not built)")
    c.step("gm", "Decompile data.win", label)
    out = os.path.join(c.a.outDir, "gamemaker")
    ensure_dir(out)
    if libgm:
        c.begin("gm")
        info = spawn_run(
            libgm.entryAbs,
            ["-i", input_path],
            cancel=c.p.cancel,
            timeout_ms=5 * 60 * 1000,
            max_buffer=8 * 1024 * 1024,
        )
        if info.code == 0 and info.stdout.strip():
            report_path = c.report("gamemaker-info.txt", info.stdout)
            c.finish("gm", "data.win inspected with LibGM")
            c.artifact("report", "GameMaker data summary", report_path, isFile=True, language="text")
        else:
            c.fail("gm", "exit " + str(info.code) + ": " + (info.stderr or "")[:300])
    elif opengmk:
        res = c.run("gm", opengmk, [input_path, out])
        if res.code == 0:
            c.artifact("source", "Decompiled GameMaker project", out)
    else:
        c.skip("gm", "No GameMaker decompiler is built")
    _extract_strings_report(c, input_path)


# ---------------------------------------------------------------------------
# Cocos
# ---------------------------------------------------------------------------

def _cocos_pipeline(c: _Ctx, input_path: str) -> None:
    c.step("cocos", "Inspect Cocos Creator project", "Built-in")
    if os.path.isdir(input_path):
        c.finish("cocos", "project folder indexed")
        c.artifact("resource", "Cocos assets", os.path.join(input_path, "assets"))
        c.artifact("resource", "Project settings", os.path.join(input_path, "settings"), language="json")
    else:
        c.finish("cocos", "archive input")
        out = os.path.join(c.a.outDir, "cocos")
        extract_zip(input_path, out, max_files=4000, cancel=c.p.cancel)
        c.artifact("resource", "Cocos bundle contents", out)

    ccreverse = c.engine("cc-reverse")
    if ccreverse:
        c.step("cc-reverse", "Reverse Cocos scripts", ccreverse.name)
        out = os.path.join(c.a.outDir, "cc-reverse")
        ensure_dir(out)
        res = c.run("cc-reverse", ccreverse, ["-p", input_path, "-o", out], timeout_ms=20 * 60 * 1000)
        if res.code == 0:
            c.artifact("source", "Recovered Cocos scripts", out, language="javascript")
    _extract_strings_report(c, input_path)


# ---------------------------------------------------------------------------
# Pipeline
# ---------------------------------------------------------------------------

class Pipeline:
    """Run one analysis and report progress through callbacks."""

    def __init__(
        self,
        settings: Optional[dict[str, Any]] = None,
        on_update: Optional[Callable[[dict[str, Any]], None]] = None,
        on_log: Optional[Callable[[str], None]] = None,
        cancel: Optional[threading.Event] = None,
        force: bool = False,
        prefer: Optional[list[str]] = None,
    ) -> None:
        self.root = repo_root()
        if hasattr(settings, "to_dict"):
            settings = settings.to_dict()  # type: ignore[union-attr]
        self.settings: dict[str, Any] = dict(settings or {})
        self.on_update = on_update or (lambda analysis: None)
        self.on_log = on_log or (lambda line: None)
        self.cancel = cancel if cancel is not None else threading.Event()
        # force=True always re-runs the engines and overwrites the cache entry.
        self.force = bool(force)
        # prefer=[engine-slug] runs only that engine first and keeps the rest for manual top-up.
        self.prefer: list[str] = [str(item) for item in (prefer or []) if item]
        self._engines: Optional[list] = None
        self._analysis: Optional[Analysis] = None
        self._ctx: Optional[_Ctx] = None

    @property
    def engines(self) -> list:
        if self._engines is None:
            self._engines = load_engines(self.root)
        return self._engines

    @property
    def jvm_heap_mb(self) -> int:
        try:
            return int(self.settings.get("jvmHeapMb") or 2048)
        except (TypeError, ValueError):
            return 2048

    def refresh_engines(self) -> list:
        self._engines = load_engines(self.root)
        return self._engines

    def output_root(self) -> str:
        configured = self.settings.get("outputRoot")
        if configured:
            value = str(configured)
            return value if os.path.isabs(value) else os.path.join(self.root, value)
        return os.path.join(self.root, "output")

    def run(self, input_path: str, force: Optional[bool] = None) -> Analysis:
        raw = str(input_path or "")
        resolved = os.path.abspath(os.path.expanduser(raw))
        if not os.path.exists(resolved):
            raise FileNotFoundError(resolved)
        is_dir = os.path.isdir(resolved)
        name = os.path.basename(resolved.rstrip("\\/")) or resolved
        bypass = self.force if force is None else bool(force)
        out_root = self.output_root()
        ensure_dir(out_root)
        signature = target_signature(resolved)
        settings_sig = settings_signature(self.settings, self.engines, out_root)
        if not bypass and signature and not is_cancelled(self.cancel):
            cached_manifest = lookup_cached_analysis(out_root, signature, settings_sig)
            if cached_manifest is not None:
                return self._restore_cached(cached_manifest, resolved, name)
        analysis_id = os.urandom(6).hex()
        out_dir = os.path.join(out_root, safe_slug(name) + "-" + analysis_id)
        ensure_dir(out_dir)
        ensure_dir(os.path.join(out_dir, "reports"))

        det = detect(resolved)
        primary = det["primary"]
        analysis = Analysis(
            id=analysis_id,
            input=resolved,
            name=name,
            isDir=is_dir,
            size=0 if is_dir else os.path.getsize(resolved),
            detection=primary if isinstance(primary, Detection) else Detection(**primary),
            detections=det["all"],
            enginePlan=[],
            steps=[],
            artifacts=[],
            meta=dict(det["meta"]),
            status="running",
            startedAt=timestamp(),
            outDir=out_dir,
            logCount=0,
        )
        self._analysis = analysis
        c = _Ctx(analysis, self)
        self._ctx = c
        c.log("HFRCraft analysis started: " + resolved)
        c.log(
            "Detected "
            + analysis.detection.label
            + " ("
            + str(round(analysis.detection.confidence * 100))
            + "% confidence)"
        )
        c.log("Output directory: " + out_dir)
        c.update()

        try:
            kind = analysis.detection.kind
            multi_plan = None
            if is_dir:
                try:
                    from .multi import plan as plan_mixed

                    multi_plan = plan_mixed(resolved)
                    c.log(
                        "混合项目扫描: "
                        + str(multi_plan.get("total"))
                        + " 个可分析文件 / "
                        + str(len([k for k in (multi_plan.get("counts") or {}) if k != "source"]))
                        + " 类"
                    )
                except Exception as exc:
                    c.log("混合项目扫描失败: " + str(exc))
                    multi_plan = None
            if multi_plan and multi_plan.get("run") and kind in ("archive", "unknown", "dotnet", "native"):
                from .multi import run as run_mixed

                analysis.detection = Detection(
                    "multi",
                    str(multi_plan.get("label") or "Mixed Project"),
                    0.9,
                    list(multi_plan.get("evidence") or [])[:8],
                )
                analysis.meta.update(multi_plan.get("meta") or {})
                analysis.meta["Workspace"] = str(multi_plan.get("summary") or "")
                c.log("混合项目: " + str(multi_plan.get("summary")))
                run_mixed(c, resolved, multi_plan)
            elif kind in ("apk", "jar", "class", "dex"):
                _java_pipeline(c, resolved, kind)
            elif kind == "dotnet":
                _dotnet_pipeline(c, resolved)
            elif kind == "rust":
                _rust_pipeline(c, resolved)
            elif kind == "native":
                _native_pipeline(c, resolved)
            elif kind == "python":
                _python_pipeline(c, resolved)
            elif kind == "unity":
                _unity_pipeline(c, resolved)
            elif kind == "unreal":
                _unreal_pipeline(c, resolved)
            elif kind == "godot":
                _godot_pipeline(c, resolved)
            elif kind == "renpy":
                _renpy_pipeline(c, resolved)
            elif kind == "gamemaker":
                _gamemaker_pipeline(c, resolved)
            elif kind == "cocos":
                _cocos_pipeline(c, resolved)
            elif kind in ("audio", "text"):
                _media_step(c, resolved, budget_s=600)
            elif kind == "archive":
                _archive_pipeline(c, resolved)
            else:
                c.step("fallback", "Inspect unknown binary", "Built-in")
                c.begin("fallback")
                _extract_strings_report(c, resolved)
                head = _read_head(resolved, 64)
                report_path = c.report("header.txt", "hex: " + head.hex() + "\n")
                c.finish("fallback", "header + strings captured")
                c.artifact("report", "Header hex", report_path, isFile=True, language="text")

            _media_sources = {
                "archive": [os.path.join(c.a.outDir, "extracted")],
                "unity": [os.path.join(c.a.outDir, "unity")],
                "unreal": [os.path.join(c.a.outDir, "unreal")],
                "godot": [os.path.join(c.a.outDir, "godot")],
                "renpy": [os.path.join(c.a.outDir, "renpy")],
                "gamemaker": [os.path.join(c.a.outDir, "gamemaker")],
                "cocos": [os.path.join(c.a.outDir, "cocos"), os.path.join(c.a.outDir, "cc-reverse")],
            }
            if kind in _media_sources and not is_cancelled(self.cancel):
                _media_step(c, [p for p in _media_sources[kind] if os.path.exists(p)], budget_s=300)

            for step in analysis.steps:
                if step.status in ("pending", "running"):
                    step.status = "skip"
                    step.detail = step.detail or (
                        "cancelled"
                        if is_cancelled(self.cancel)
                        else ("not reached — run it on demand from the workspace" if step.engine else "not reached")
                    )
                    step.finishedAt = timestamp()
            seen: list[str] = []
            for step in analysis.steps:
                if step.engine and step.engine not in seen:
                    seen.append(step.engine)
            analysis.enginePlan = seen
            analysis.status = "cancelled" if is_cancelled(self.cancel) else "done"
        except Exception as exc:
            analysis.status = "error"
            analysis.error = str(exc)
            c.log("FATAL: " + str(exc))
        finally:
            analysis.finishedAt = timestamp()
            analysis.meta["Duration"] = (
                "%.1f" % ((analysis.finishedAt - analysis.startedAt) / 1000.0) + "s"
            )
            analysis.meta["Artifacts"] = str(len(analysis.artifacts))
            analysis.meta["Output"] = out_dir
            analysis.meta["Cache"] = "fresh"
            try:
                write_analysis_manifest(out_dir, signature, settings_sig, analysis.to_dict())
                if analysis.status == "done" and not self.prefer:
                    remember_cached_analysis(out_root, signature, settings_sig, out_dir)
            except Exception as exc:
                c.log("cache manifest write failed: " + str(exc))
            c.update()
        return analysis

    def _restore_cached(self, manifest: dict[str, Any], resolved: str, name: str) -> Analysis:
        """Rebuild the Analysis from the stored manifest without running engines."""
        data = manifest.get("analysis") or {}
        out_dir = str(manifest.get("outDir") or data.get("outDir") or "")
        detections = data.get("detections")
        if not isinstance(detections, (list, tuple)):
            detections = []
        plan = data.get("enginePlan")
        if not isinstance(plan, (list, tuple)):
            plan = []
        steps = data.get("steps")
        if not isinstance(steps, (list, tuple)):
            steps = []
        artifacts = data.get("artifacts")
        if not isinstance(artifacts, (list, tuple)):
            artifacts = []
        meta = data.get("meta") if isinstance(data.get("meta"), dict) else {}
        analysis = Analysis(
            id=str(data.get("id") or os.urandom(6).hex()),
            input=resolved,
            name=name,
            isDir=bool(data.get("isDir") or os.path.isdir(resolved)),
            size=int(data.get("size") or 0),
            detection=_detection_from(data.get("detection")),
            detections=[_detection_from(item) for item in detections],
            enginePlan=[str(item) for item in plan],
            steps=[_step_from(item) for item in steps],
            artifacts=[_artifact_from(item) for item in artifacts],
            meta={str(key): str(value) for key, value in meta.items()},
            status="done",
            startedAt=_int_or_none(data.get("startedAt")) or timestamp(),
            finishedAt=_int_or_none(data.get("finishedAt")),
            outDir=out_dir,
            logCount=0,
            cached=True,
            cachedAt=_int_or_none(manifest.get("writtenAt")),
        )
        analysis.meta["Cache"] = "hit"
        self._analysis = analysis
        c = _Ctx(analysis, self)
        self._ctx = c
        c.log("cache hit: input signature and settings unchanged")
        c.log("reusing analysis in " + out_dir)
        c.update()
        return analysis
