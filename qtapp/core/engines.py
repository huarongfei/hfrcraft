"""Engine catalog loader and child-process launcher (port of src/main/engines.ts)."""

from __future__ import annotations

import json
import os
import sys
from typing import Any, Optional

from . import util
from .models import Engine

JAVA_FLAGS = ["-Dfile.encoding=UTF-8", "-Dstdout.encoding=UTF-8"]


def is_packaged() -> bool:
    return bool(getattr(sys, "frozen", False))


def repo_root() -> str:
    env = os.environ.get("HFRCRAFT_ROOT")
    if env and os.path.isdir(env):
        return os.path.abspath(env)
    if is_packaged():
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            candidate = os.path.abspath(os.path.join(meipass, os.pardir))
            if os.path.isdir(os.path.join(candidate, "engines")):
                return candidate
    here = os.path.dirname(os.path.abspath(__file__))          # qtapp/core
    root = os.path.dirname(os.path.dirname(here))               # repo root
    return root


ENGINE_ROOT = os.path.join(repo_root(), "engines")


def _java_name() -> str:
    return "java.exe" if util.IS_WIN else "java"


def default_java(root: Optional[str] = None) -> str:
    root = root or repo_root()
    bundled = os.path.join(root, "runtime", "jre", "bin", _java_name())
    if os.path.isfile(bundled):
        return bundled
    java_home = os.environ.get("JAVA_HOME")
    if java_home:
        candidate = os.path.join(java_home, "bin", _java_name())
        if os.path.isfile(candidate):
            return candidate
    return util.which_sync("java") or "java"


def default_python(root: Optional[str] = None) -> str:
    root = root or repo_root()
    candidates = [
        # Standalone (relocatable) CPython shipped in runtime/python: it carries its
        # own Lib/ so the product runs on a machine without Python installed.
        os.path.join(root, "runtime", "python", "python.exe"),
        os.path.join(root, "runtime", "python", "Scripts", "python.exe"),
        os.path.join(root, "runtime", "python", "bin", "python"),
    ]
    for candidate in candidates:
        if os.path.isfile(candidate):
            return candidate
    return util.which_sync("python") or "python"


def default_dotnet() -> str:
    found = util.which_sync("dotnet")
    if found:
        return found
    if util.IS_WIN:
        candidate = r"C:\Program Files\dotnet\dotnet.exe"
        if os.path.isfile(candidate):
            return candidate
    return "dotnet"


def collect_jars(directory: str, depth: int = 2) -> list[str]:
    jars: list[str] = []
    if not os.path.isdir(directory):
        return jars

    def rec(current: str, level: int) -> None:
        try:
            names = sorted(os.listdir(current))
        except OSError:
            return
        for name in names:
            full = os.path.join(current, name)
            if os.path.isdir(full):
                if level < depth:
                    rec(full, level + 1)
            elif name.lower().endswith(".jar"):
                jars.append(full)

    rec(directory, 0)
    return jars


def _engine_from_manifest(base: str, name: str, raw: dict[str, Any]) -> Engine:
    runtime = raw.get("runtime") or "exe"
    entry_rel = str(raw.get("entry") or "").replace("\\", "/")
    entry_abs = os.path.join(base, entry_rel) if entry_rel else None
    smoke = raw.get("smoke") if isinstance(raw.get("smoke"), dict) else {}
    smoke_ok = not (isinstance(smoke, dict) and smoke.get("ok") is False)

    if runtime == "python":
        entry_ok = bool(
            (entry_abs and os.path.exists(entry_abs))
            or raw.get("module")
            or raw.get("entryCli")
            or not entry_rel
        )
    else:
        entry_ok = bool(entry_abs and os.path.exists(entry_abs))
    available = bool(smoke_ok and entry_ok)

    entry_cli = raw.get("entryCli")
    if not isinstance(entry_cli, list):
        entry_cli = None

    cp: Optional[list[str]] = None
    if runtime == "java" and entry_abs:
        cp = [entry_abs]
        if not entry_abs.lower().endswith(".jar"):
            cp = []
        cp.extend(collect_jars(os.path.join(base, "lib")))

    return Engine(
        slug=str(raw.get("slug") or name),
        name=str(raw.get("name") or name),
        category=str(raw.get("category") or "generic"),
        version=str(raw.get("version") or "unknown"),
        source=raw.get("source"),
        ref=raw.get("ref"),
        builtFromSource=bool(raw.get("builtFromSource")),
        builtAt=raw.get("builtAt"),
        runtime=str(runtime),
        entry=raw.get("entry"),
        mainClass=raw.get("mainClass") or None,
        module=raw.get("module") or None,
        entryCli=[str(x) for x in entry_cli] if entry_cli else None,
        capabilities=[str(x) for x in (raw.get("capabilities") or [])],
        smoke=smoke or None,
        notes=raw.get("notes") or None,
        dir=base,
        available=available,
        entryAbs=entry_abs,
        cp=cp,
    )


def _invalid_engine(base: str, name: str, err: str) -> Engine:
    return Engine(
        slug=name,
        name=name,
        category="generic",
        version="?",
        builtFromSource=False,
        runtime="exe",
        capabilities=[],
        dir=base,
        available=False,
        notes="Invalid engine.json: " + err,
    )


def load_engines(root: Optional[str] = None) -> list[Engine]:
    root = root or repo_root()
    base_dir = os.path.join(root, "engines")
    result: list[Engine] = []
    try:
        names = sorted(os.listdir(base_dir))
    except OSError:
        return result
    for name in names:
        base = os.path.join(base_dir, name)
        if not os.path.isdir(base):
            continue
        manifest = os.path.join(base, "engine.json")
        if not os.path.isfile(manifest):
            continue
        try:
            with open(manifest, "r", encoding="utf-8-sig") as fh:
                raw = json.load(fh)
            if not isinstance(raw, dict):
                raise ValueError("engine.json is not an object")
            result.append(_engine_from_manifest(base, name, raw))
        except Exception as exc:
            result.append(_invalid_engine(base, name, str(exc)))
    result.sort(key=lambda e: (e.category, e.name.lower()))
    return result


def runtime_paths(root: Optional[str] = None) -> dict[str, Any]:
    root = root or repo_root()
    jre = os.path.join(root, "runtime", "jre", "bin", _java_name())
    py_candidates = [
        os.path.join(root, "runtime", "python", "python.exe"),
        os.path.join(root, "runtime", "python", "Scripts", "python.exe"),
        os.path.join(root, "runtime", "python", "bin", "python"),
    ]
    python_bundled = any(os.path.isfile(p) for p in py_candidates)
    return {
        "java": default_java(root),
        "python": default_python(root),
        "dotnet": default_dotnet(),
        "jreBundled": os.path.isfile(jre),
        "pythonBundled": python_bundled,
    }


def engine_path_exists(engine: Engine) -> bool:
    return not engine.entryAbs or os.path.exists(engine.entryAbs)


def launch_engine(
    engine: Engine,
    args: Optional[list[str]] = None,
    root: Optional[str] = None,
    cwd: Optional[str] = None,
    timeout_ms: Optional[int] = None,
    jvm_heap_mb: Optional[int] = None,
    cancel: Any = None,
    on_line: Any = None,
):
    """Launch an engine through its declared runtime and stream its output."""
    root = root or repo_root()
    args = [str(a) for a in (args or [])]
    runtime = engine.runtime or "exe"
    rt = runtime_paths(root)

    if runtime == "java":
        if not engine.entryAbs or not engine.mainClass:
            raise ValueError(f"Java engine {engine.slug} needs entryAbs and mainClass")
        classpath_parts = [engine.entryAbs]
        if engine.cp:
            classpath_parts.extend(p for p in engine.cp if p and p != engine.entryAbs)
        classpath = os.pathsep.join(classpath_parts)
        jvm: list[str] = []
        if jvm_heap_mb:
            jvm.append(f"-Xmx{int(jvm_heap_mb)}m")
        jvm.extend(JAVA_FLAGS)
        return util.spawn_run(
            rt["java"],
            [*jvm, "-cp", classpath, engine.mainClass, *args],
            cwd=cwd or os.path.dirname(engine.entryAbs),
            timeout_ms=timeout_ms,
            cancel=cancel,
            on_line=on_line,
        )

    if runtime == "python":
        if engine.entryCli:
            argv = [*engine.entryCli, *args]
        elif engine.module:
            argv = ["-m", engine.module, *args]
        elif engine.entryAbs:
            argv = [engine.entryAbs, *args]
        else:
            raise ValueError(f"Python engine {engine.slug} has no entry, module or entryCli")
        return util.spawn_run(
            rt["python"],
            argv,
            cwd=cwd or engine.dir,
            env={"PYTHONIOENCODING": "utf-8", "PYTHONUTF8": "1"},
            timeout_ms=timeout_ms,
            cancel=cancel,
            on_line=on_line,
        )

    if runtime == "exe":
        if not engine.entryAbs:
            raise ValueError(f"Engine {engine.slug} has no executable entry")
        return util.spawn_run(
            engine.entryAbs,
            args,
            cwd=cwd or engine.dir,
            timeout_ms=timeout_ms,
            cancel=cancel,
            on_line=on_line,
        )

    if runtime == "dotnet":
        if not engine.entryAbs:
            raise ValueError(f"Engine {engine.slug} has no .NET entry")
        return util.spawn_run(
            rt["dotnet"],
            [engine.entryAbs, *args],
            cwd=cwd or engine.dir,
            timeout_ms=timeout_ms,
            cancel=cancel,
            on_line=on_line,
        )

    if runtime == "node":
        node = util.which_sync("node") or "node"
        entry = engine.entryAbs or (engine.entryCli[0] if engine.entryCli else None)
        if not entry:
            raise ValueError(f"Node engine {engine.slug} has no entry")
        return util.spawn_run(
            node,
            [entry, *args],
            cwd=cwd or engine.dir,
            timeout_ms=timeout_ms,
            cancel=cancel,
            on_line=on_line,
        )

    if runtime == "library":
        raise RuntimeError("Library engine must be driven through a bridge: " + engine.slug)

    raise ValueError(f"Unsupported engine runtime: {runtime}")
