"""Qt bridge for the HFRCraft desktop shell.

This module owns the QML-facing API described in qtapp/INTERFACE.md.  All
reverse-engineering work happens in qtapp.core; the bridge only marshals data,
runs the pipeline off the GUI thread and degrades gracefully when the core is
still being built.
"""
from __future__ import annotations

import dataclasses
import enum
import json
import os
import shutil
import sys
import threading
import time
import traceback
import uuid
from pathlib import Path
from typing import Any

from PySide6.QtCore import Property, QObject, QProcess, QTimer, QUrl, Signal, Slot
from PySide6.QtGui import QDesktopServices

def resolve_bundle() -> tuple[Path, Path]:
    """Return (root, base) for both dev and PyInstaller-frozen layouts.

    root: project root in dev, or the directory holding HFRCraft.exe when frozen
          (engines/ and runtime/ are bundled next to the executable).
    base: the qtapp directory holding qml/ and ui/; when frozen those are data
          files unpacked under sys._MEIPASS/qtapp.
    """
    module_base = Path(__file__).resolve().parent
    if getattr(sys, "frozen", False):
        root = Path(sys.executable).resolve().parent
        base = Path(getattr(sys, "_MEIPASS", str(root))) / "qtapp"
    else:
        root = module_base.parent
        base = module_base
    return root, base


ROOT, BUNDLE_BASE = resolve_bundle()
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

DEFAULT_SETTINGS: dict[str, Any] = {
    "outputRoot": "",
    "jvmHeapMb": 2048,
    "maxSourceBytes": 2 * 1024 * 1024,
    "keepIntermediate": True,
}

LANGUAGE_MAP = {
    ".py": "python", ".pyw": "python", ".pyc": "python",
    ".java": "java", ".kt": "kotlin", ".kts": "kotlin", ".smali": "smali",
    ".cs": "csharp", ".vb": "vbnet", ".fs": "fsharp", ".il": "il",
    ".c": "c", ".h": "c", ".cc": "cpp", ".cpp": "cpp", ".cxx": "cpp",
    ".hpp": "cpp", ".hh": "cpp", ".rs": "rust", ".go": "go",
    ".js": "javascript", ".mjs": "javascript", ".cjs": "javascript",
    ".ts": "typescript", ".jsx": "javascript", ".tsx": "typescript",
    ".json": "json", ".xml": "xml", ".html": "html", ".htm": "html",
    ".css": "css", ".qml": "qml", ".sh": "bash", ".bat": "batch",
    ".ps1": "powershell", ".rb": "ruby", ".php": "php", ".swift": "swift",
    ".lua": "lua", ".yaml": "yaml", ".yml": "yaml", ".toml": "toml",
    ".ini": "ini", ".cfg": "ini", ".sql": "sql", ".proto": "protobuf",
    ".gradle": "groovy", ".asm": "assembly", ".s": "assembly",
    ".txt": "text", ".md": "markdown", ".csv": "csv", ".log": "text",
}

MAX_TREE_NODES = 1800
MAX_TREE_DEPTH = 6
MAX_LOG_LINES = 4000


def _plain(value: Any) -> Any:
    """Convert dataclasses / enums / paths into QML-friendly Python values."""
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        return {f.name: _plain(getattr(value, f.name)) for f in dataclasses.fields(value)}
    if isinstance(value, enum.Enum):
        return value.value
    if isinstance(value, dict):
        return {str(k): _plain(v) for k, v in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [_plain(v) for v in value]
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    return value


def _as_int(value: Any, default: int = 0) -> int:
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return default


def _as_bool(value: Any, default: bool = False) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        return value.strip().lower() in ("1", "true", "yes", "on")
    if value is None:
        return default
    return bool(value)


def _detection(value: Any) -> dict[str, Any]:
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        value = _plain(value)
    if not isinstance(value, dict):
        value = {}
    evidence = value.get("evidence") or []
    if not isinstance(evidence, (list, tuple)):
        evidence = [str(evidence)]
    return {
        "kind": str(value.get("kind") or "unknown"),
        "label": str(value.get("label") or ""),
        "confidence": float(value.get("confidence") or 0.0),
        "evidence": [str(item) for item in evidence],
    }


def _step(value: Any) -> dict[str, Any]:
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        value = _plain(value)
    if not isinstance(value, dict):
        value = {}
    out = {
        "id": str(value.get("id") or uuid.uuid4().hex[:8]),
        "title": str(value.get("title") or ""),
        "status": str(value.get("status") or "pending"),
    }
    for key in ("engine", "detail"):
        if value.get(key):
            out[key] = str(value[key])
    for key in ("startedAt", "finishedAt"):
        if value.get(key) is not None:
            out[key] = _as_int(value[key])
    return out


def _artifact(value: Any) -> dict[str, Any]:
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        value = _plain(value)
    if not isinstance(value, dict):
        value = {}
    out = {
        "id": str(value.get("id") or uuid.uuid4().hex[:8]),
        "kind": str(value.get("kind") or "resource"),
        "label": str(value.get("label") or ""),
        "path": str(value.get("path") or ""),
    }
    for key in ("language", "note"):
        if value.get(key):
            out[key] = str(value[key])
    if value.get("isFile") is not None:
        out["isFile"] = _as_bool(value.get("isFile"))
    if value.get("fileCount") is not None:
        out["fileCount"] = _as_int(value.get("fileCount"))
    return out


def _analysis(data: Any, base: dict[str, Any] | None = None) -> dict[str, Any]:
    """Normalise an Analysis-like mapping so QML can rely on every field."""
    if dataclasses.is_dataclass(data) and not isinstance(data, type):
        data = _plain(data)
    if not isinstance(data, dict):
        data = {}
    out = dict(base or {})
    out.update({str(k): v for k, v in data.items()})
    out.setdefault("id", uuid.uuid4().hex[:12])
    out.setdefault("input", "")
    out.setdefault("name", "")
    out.setdefault("isDir", False)
    out["isDir"] = _as_bool(out.get("isDir"))
    out["size"] = _as_int(out.get("size"))
    out["detection"] = _detection(out.get("detection"))
    detections = out.get("detections") or []
    if not isinstance(detections, (list, tuple)):
        detections = []
    out["detections"] = [_detection(item) for item in detections]
    plan = out.get("enginePlan") or []
    if not isinstance(plan, (list, tuple)):
        plan = []
    out["enginePlan"] = [str(item) for item in plan if item]
    steps = out.get("steps") or []
    if not isinstance(steps, (list, tuple)):
        steps = []
    out["steps"] = [_step(item) for item in steps]
    artifacts = out.get("artifacts") or []
    if not isinstance(artifacts, (list, tuple)):
        artifacts = []
    out["artifacts"] = [_artifact(item) for item in artifacts]
    meta = out.get("meta") or {}
    if not isinstance(meta, dict):
        meta = {}
    out["meta"] = {str(k): "" if v is None else str(v) for k, v in meta.items()}
    out["status"] = str(out.get("status") or "detecting")
    out["startedAt"] = _as_int(out.get("startedAt") or int(time.time() * 1000))
    out["finishedAt"] = _as_int(out.get("finishedAt"))
    out["outDir"] = str(out.get("outDir") or "")
    out["logCount"] = _as_int(out.get("logCount"))
    out["cached"] = _as_bool(out.get("cached"))
    if out.get("cachedAt") is not None:
        out["cachedAt"] = _as_int(out.get("cachedAt"))
    out["error"] = str(out.get("error") or "")
    return out


class HFRCraftBridge(QObject):
    # ---- public QML signals -------------------------------------------------
    target_changed = Signal("QVariantMap")
    log_line = Signal(str)
    app_error = Signal(str)
    toast = Signal(str)
    recent_changed = Signal("QVariantList")
    info_changed = Signal()
    language_changed = Signal(str)
    pick_requested = Signal()
    hfrcoreEnabled = Signal("QVariantMap")
    memChanged = Signal("QVariantMap")
    memScanProgress = Signal("QVariantMap")
    memScanDone = Signal("QVariantMap")

    # ---- internal cross-thread channels ------------------------------------
    _update_ready = Signal(int, object)
    _log_ready = Signal(int, str)
    _done_ready = Signal(int, object)
    _fail_ready = Signal(int, str, str)

    def __init__(self, root: str | Path | None = None, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._root = Path(root).resolve() if root else ROOT
        self._core_cache: dict[str, Any] | None = None
        self._core_error = ""
        self._language = "zh"
        self._analysis: dict[str, Any] = {}
        self._log_count = 0
        self._gen = 0
        self._thread: threading.Thread | None = None
        self._cancel = threading.Event()
        self._recent: list[dict[str, Any]] = []
        self._version = self._read_version()

        self._settings = self._load_settings()
        self._runtime = self._fallback_runtime()
        self._engines: list[dict[str, Any]] = []
        self._load_engine_data()
        self._recent = self._load_recent()
        self._mem = None
        self._mem_proc = None
        self._mem_meta: dict[str, Any] = {}
        self._mem_token = 0
        self._scan_thread: threading.Thread | None = None
        self._scan_cancel = threading.Event()
        self._scan_token = 0

        self._update_ready.connect(self._on_update_main)
        self._log_ready.connect(self._on_log_main)
        self._done_ready.connect(self._on_done_main)
        self._fail_ready.connect(self._on_fail_main)
        QTimer.singleShot(1100, self._startup_check)

    # ------------------------------------------------------------------ core
    def _core(self) -> dict[str, Any] | None:
        if self._core_cache is not None:
            return self._core_cache
        try:
            from qtapp.core import detect, engines, hfrcore, memedit, pipeline, store
            self._core_cache = {
                "detect": detect, "engines": engines, "hfrcore": hfrcore, "memedit": memedit,
                "pipeline": pipeline, "store": store,
            }
            self._core_error = ""
        except Exception as exc:  # core not landed yet -> degraded mode
            self._core_error = f"{type(exc).__name__}: {exc}"
            self._core_cache = None
        return self._core_cache

    def _load_engine_data(self) -> bool:
        mods = self._core()
        if mods is None:
            self._engines = []
            self._runtime = self._fallback_runtime()
            return False
        try:
            raw = mods["engines"].load_engines(str(self._root))
            self._engines = [_plain(item) for item in raw]
        except Exception as exc:
            self._engines = []
            self._core_error = f"{type(exc).__name__}: {exc}"
        try:
            runtime = mods["engines"].runtime_paths(str(self._root))
            if isinstance(runtime, dict):
                base = self._fallback_runtime()
                base.update({str(k): v for k, v in _plain(runtime).items()})
                self._runtime = base
        except Exception:
            self._runtime = self._fallback_runtime()
        return True

    def _fallback_runtime(self) -> dict[str, Any]:
        java = ""
        for rel in ("runtime/jre/bin/java.exe", "runtime/java/bin/java.exe",
                    "runtime/jdk/bin/java.exe"):
            cand = self._root / rel
            if cand.exists():
                java = str(cand)
                break
        dotnet = shutil.which("dotnet") or ""
        py = sys.executable or ""
        return {
            "java": java,
            "python": py,
            "dotnet": dotnet,
            "jreBundled": bool(java and str(self._root).lower() in java.lower()),
            "pythonBundled": bool(py and str(self._root).lower() in py.lower()),
        }

    def _read_version(self) -> str:
        try:
            pkg = json.loads((self._root / "package.json").read_text(encoding="utf-8"))
            version = str(pkg.get("version") or "").strip()
            if version:
                return version
        except Exception:
            pass
        return "2.0.0"

    # -------------------------------------------------------------- settings
    def _default_settings(self) -> dict[str, Any]:
        out = dict(DEFAULT_SETTINGS)
        out["outputRoot"] = str(self._root / "output")
        return out

    def _load_settings(self) -> dict[str, Any]:
        merged = self._default_settings()
        mods = self._core()
        raw: Any = None
        if mods is not None:
            try:
                raw = _plain(mods["store"].load_settings(str(self._root)))
            except Exception:
                raw = None
        if not isinstance(raw, dict):
            try:
                raw = json.loads((self._root / "settings.json").read_text(encoding="utf-8"))
            except Exception:
                raw = None
        if isinstance(raw, dict):
            merged.update({k: v for k, v in raw.items() if v is not None})
        merged["outputRoot"] = str(merged.get("outputRoot") or self._root / "output")
        merged["jvmHeapMb"] = max(256, _as_int(merged.get("jvmHeapMb"), 2048))
        merged["maxSourceBytes"] = max(65536, _as_int(merged.get("maxSourceBytes"), 2 * 1024 * 1024))
        merged["keepIntermediate"] = _as_bool(merged.get("keepIntermediate"), True)
        return merged

    def _persist_settings(self) -> None:
        errors: list[str] = []
        mods = self._core()
        if mods is not None:
            try:
                mods["store"].save_settings(str(self._root), dict(self._settings))
                return
            except Exception as exc:
                errors.append(str(exc))
        try:
            tmp = self._root / "settings.json.tmp"
            tmp.write_text(json.dumps(self._settings, ensure_ascii=False, indent=2) + "\n",
                           encoding="utf-8")
            tmp.replace(self._root / "settings.json")
        except Exception as exc:
            errors.append(str(exc))
            self.app_error.emit(f"save_settings: {'; '.join(errors)}")

    # ---------------------------------------------------------------- recent
    def _load_recent(self) -> list[dict[str, Any]]:
        mods = self._core()
        raw: Any = None
        if mods is not None:
            try:
                raw = _plain(mods["store"].load_recent(str(self._root)))
            except Exception:
                raw = None
        if not isinstance(raw, list):
            try:
                raw = json.loads((self._root / "recent.json").read_text(encoding="utf-8"))
            except Exception:
                raw = []
        items: list[dict[str, Any]] = []
        for entry in raw if isinstance(raw, list) else []:
            entry = _plain(entry)
            if not isinstance(entry, dict) or not entry.get("path"):
                continue
            items.append({
                "path": str(entry.get("path")),
                "name": str(entry.get("name") or Path(str(entry.get("path"))).name),
                "kind": str(entry.get("kind") or "unknown"),
                "label": str(entry.get("label") or ""),
                "at": _as_int(entry.get("at")),
                "outDir": str(entry.get("outDir") or ""),
            })
        items.sort(key=lambda item: item.get("at") or 0, reverse=True)
        return items[:40]

    def _persist_recent(self) -> None:
        mods = self._core()
        if mods is not None:
            try:
                mods["store"].save_recent(str(self._root), list(self._recent))
                return
            except Exception:
                pass
        try:
            tmp = self._root / "recent.json.tmp"
            tmp.write_text(json.dumps(self._recent, ensure_ascii=False, indent=2) + "\n",
                           encoding="utf-8")
            tmp.replace(self._root / "recent.json")
        except Exception as exc:
            self.app_error.emit(f"save_recent: {exc}")

    # ------------------------------------------------------------- bridge API
    def _cache_info(self) -> dict[str, Any]:
        """Analysis-cache state QML can show without importing the core."""
        info: dict[str, Any] = {"ready": False, "dir": "", "entries": 0}
        try:
            mods = self._core()
            store = mods.get("store") if mods else None
        except Exception:
            store = None
        root = str(self._settings.get("outputRoot") or "")
        if store is None or not root:
            return info
        try:
            info["dir"] = str(store.cache_dir(root))
            info["entries"] = len(store.load_cache_index(root))
            info["ready"] = True
        except Exception as exc:
            self.app_error.emit(f"cache info: {exc}")
        return info

    @Slot(result="QVariantMap")
    def info(self) -> dict[str, Any]:
        return {
            "name": "HFRCraft",
            "version": self._version,
            "root": str(self._root),
            "packaged": bool(getattr(sys, "frozen", False) or getattr(sys, "_MEIPASS", None)),
            "engines": list(self._engines),
            "settings": dict(self._settings),
            "recent": list(self._recent),
            "runtime": dict(self._runtime),
            "cache": self._cache_info(),
        }

    @Slot(result="QVariantList")
    def engines(self) -> list[dict[str, Any]]:
        return list(self._engines)

    @Slot(result="QVariantMap")
    def settings(self) -> dict[str, Any]:
        return dict(self._settings)

    @Slot(str, object)
    def set_setting(self, key: str, value: Any) -> None:
        if key not in DEFAULT_SETTINGS:
            return
        if key == "outputRoot":
            text = str(value or "").strip()
            self._settings[key] = os.path.normpath(text) if text else self._settings[key]
        elif key in ("jvmHeapMb", "maxSourceBytes"):
            number = _as_int(value, self._settings[key])
            if key == "jvmHeapMb":
                self._settings[key] = max(256, min(number, 65536))
            else:
                self._settings[key] = max(65536, min(number, 64 * 1024 * 1024))
        else:
            self._settings[key] = _as_bool(value, self._settings[key])
        self._persist_settings()
        self.info_changed.emit()

    @Slot(result="QVariantList")
    def recent(self) -> list[dict[str, Any]]:
        return list(self._recent)

    @Slot()
    def clear_recent(self) -> None:
        self._recent = []
        self._persist_recent()
        self.recent_changed.emit([])
        self.info_changed.emit()
        self.toast.emit(self._t("最近记录已清空", "Recent targets cleared"))

    @Slot(str, result="QVariantList")
    def tree(self, directory: str) -> list[dict[str, Any]]:
        if not directory:
            return []
        base = Path(directory)
        if not base.is_dir():
            return []
        budget = {"nodes": MAX_TREE_NODES}

        def scan(folder: Path, depth: int) -> list[dict[str, Any]]:
            if depth > MAX_TREE_DEPTH or budget["nodes"] <= 0:
                return []
            try:
                entries = list(os.scandir(folder))
            except OSError:
                return []
            entries.sort(key=lambda e: (not e.is_dir(follow_symlinks=False), e.name.lower()))
            out: list[dict[str, Any]] = []
            for entry in entries:
                if budget["nodes"] <= 0:
                    break
                budget["nodes"] -= 1
                try:
                    is_dir = entry.is_dir(follow_symlinks=False)
                    size = entry.stat(follow_symlinks=False).st_size if not is_dir else 0
                except OSError:
                    is_dir, size = False, 0
                node = {"name": entry.name, "path": entry.path, "dir": is_dir, "size": size}
                if is_dir:
                    node["children"] = scan(Path(entry.path), depth + 1)
                out.append(node)
            return out

        return scan(base, 0)

    @Slot(str, int, result="QVariantMap")
    def read_file(self, path: str, limit: int = 0) -> dict[str, Any]:
        result = {
            "path": path, "name": Path(path).name if path else "",
            "text": "", "language": "", "truncated": False,
            "bytes": 0, "binary": False, "error": "",
        }
        if not path:
            result["error"] = "empty path"
            return result
        file_path = Path(path)
        if not file_path.is_file():
            result["error"] = "not a file"
            return result
        limit = max(4096, min(limit if limit > 0 else self._settings["maxSourceBytes"],
                              self._settings["maxSourceBytes"]))
        try:
            size = file_path.stat().st_size
            with file_path.open("rb") as handle:
                data = handle.read(limit + 1)
        except OSError as exc:
            result["error"] = str(exc)
            return result
        result["bytes"] = size
        result["truncated"] = size > limit
        result["language"] = LANGUAGE_MAP.get(file_path.suffix.lower(), "")
        sample = data[:8192]
        if b"\x00" in sample:
            result["binary"] = True
            result["text"] = self._t(f"[二进制文件 · {size} 字节]", f"[binary file · {size} bytes]")
            return result
        result["text"] = data[:limit].decode("utf-8", errors="replace")
        return result

    @Slot(str)
    def analyze(self, path: str) -> None:
        self._start_analysis(path, False)

    @Slot(str)
    def reanalyse(self, path: str) -> None:
        """Force a full re-analysis, bypassing the analysis cache."""
        self._start_analysis(path, True)

    @Slot(str, result=bool)
    def supplement(self, engine: str) -> bool:
        """Run one extra engine against the current target; the rest stay skipped."""
        current = self._analysis or {}
        target = str(current.get("input") or "")
        if not target:
            self.toast.emit(self._t("请先分析一个目标。", "Analyze a target first."))
            return False
        if self._thread is not None and self._thread.is_alive():
            self.toast.emit(self._t("已有分析任务在运行。", "An analysis is already running."))
            return False
        self.toast.emit(self._t("正在用 " + engine + " 补跑", "Running " + engine + " on demand"))
        self._start_analysis(target, True, [engine])
        return True

    # --------------------------------------------------------------- HFRCore
    @Slot(result="QVariantMap")
    def hfrcore_status(self) -> dict[str, Any]:
        """Safety + build state used by the HFRCore warning dialog."""
        mods = self._core()
        if mods is None or "hfrcore" not in mods:
            return {"ready": False, "error": self._core_error}
        try:
            env = mods["hfrcore"].environment(str(self._root))
            env = _plain(env)
            env["ready"] = True
            env["lines"] = mods["hfrcore"].report_lines(env)
            return env
        except Exception as exc:
            return {"ready": False, "error": f"{type(exc).__name__}: {exc}"}

    def _run_elevated(self, script: Path) -> bool:
        if not script.is_file():
            self.app_error.emit(self._t(f"缺少脚本：{script}", f"Missing helper: {script}"))
            return False
        try:
            import ctypes
            code = int(ctypes.windll.shell32.ShellExecuteW(
                None, "runas", "cmd.exe", f'/c "{script}"', str(script.parent), 1))
        except Exception as exc:
            self.app_error.emit(f"elevate: {exc}")
            return False
        if code <= 32:
            self.app_error.emit(self._t(
                f"提权被拒绝或失败（代码 {code}）", f"Elevation refused or failed (code {code})"))
            return False
        self.toast.emit(self._t("已请求管理员权限，请在系统弹窗中确认。",
                                "Administrator prompt opened — confirm it in the system dialog."))
        return True

    @Slot(result=bool)
    def hfrcore_enable(self) -> bool:
        """Install the self-signed certificate + driver, in a worker thread.

        The UAC prompt is modal for the user, not for us: polling the helper log
        from a background thread keeps the window responsive and lets the dialog
        show progress while the elevated setup runs.
        """
        mods = self._core()
        if mods is None or "hfrcore" not in mods:
            self.app_error.emit(self._core_error or "hfrcore module unavailable")
            return False
        if getattr(self, "_enable_thread", None) is not None and self._enable_thread.is_alive():
            self.toast.emit(self._t("正在安装中，请稍候。", "Setup is already running."))
            return False
        self.toast.emit(self._t("已请求管理员权限：请在系统弹窗中确认证书与驱动安装。",
                                "Administrator prompt opened — confirm certificate and driver setup."))

        def worker() -> None:
            try:
                res = mods["hfrcore"].enable_ring0(str(self._root))
            except Exception as exc:  # pragma: no cover - defensive
                res = {"ok": False, "error": f"{type(exc).__name__}: {exc}", "log": ""}
            self.hfrcoreEnabled.emit(_plain(res))

        self._enable_thread = threading.Thread(target=worker, name="hfr-enable", daemon=True)
        self._enable_thread.start()
        return True

    @Slot(result=bool)
    def hfrcore_install(self) -> bool:
        return self.hfrcore_enable()

    @Slot(result=bool)
    def hfrcore_uninstall(self) -> bool:
        return self._run_elevated(self._root / "hfrcore" / "driver" / "uninstall-driver.cmd")

    @Slot(str, int, result=bool)
    def dynamic_analyze(self, path: str, wait_ms: int = 8000) -> bool:
        """Launch a target, dump it through HFRCore, then decompile the dump."""
        raw = str(path or "").strip()
        if raw.startswith("file:"):
            raw = QUrl(raw).toLocalFile()
        if not raw or not Path(raw).is_file():
            self.app_error.emit(self._t("请选择一个可执行文件。", "Choose an executable file."))
            return False
        if self._thread is not None and self._thread.is_alive():
            self.toast.emit(self._t("已有分析任务在运行。", "An analysis is already running."))
            return False
        self._gen += 1
        gen = self._gen
        self._cancel = threading.Event()
        stub = self._stub(raw)
        stub["meta"] = {"HFRCore": self._t("已排队，等待动态转储", "queued for dynamic dump")}
        self._analysis = stub
        self._log_count = 0
        self.target_changed.emit(stub)
        self.toast.emit(self._t("HFRCore 正在启动目标…", "HFRCore is launching the target…"))
        worker = threading.Thread(
            target=self._run_dynamic_worker,
            args=(gen, raw, self._cancel, max(0, int(wait_ms))),
            name="hfr-dynamic", daemon=True,
        )
        self._thread = worker
        worker.start()
        return True

    # ------------------------------------------------------- HFRCore memory
    def _mem_result(self, ok: bool, **extra: Any) -> dict[str, Any]:
        meta = dict(self._mem_meta or {})
        sess = self._mem
        freezes: list[dict[str, Any]] = []
        if sess is not None:
            try:
                freezes = sess.freeze_list()
            except Exception:
                freezes = []
        out: dict[str, Any] = {
            "ok": ok, "attached": sess is not None and bool(getattr(sess, "attached", True)),
            "pid": int(meta.get("pid") or 0), "name": str(meta.get("name") or ""),
            "path": str(meta.get("path") or ""), "driver": bool(meta.get("driver") or False),
            "launched": bool(meta.get("launched") or False), "freezes": freezes,
            "driverError": str(getattr(sess, "driver_error", "") or ""),
            "openError": str(getattr(sess, "open_error", "") or ""), "error": "",
        }
        out.update(extra)
        return out

    @staticmethod
    def _stop_proc(proc: Any) -> None:
        if proc is None:
            return
        try:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=3)
                except Exception:
                    proc.kill()
        except Exception:
            pass

    def _mem_shutdown(self) -> None:
        self._mem_token += 1
        sess = self._mem
        started = self._mem_proc
        self._mem = None
        self._mem_proc = None
        self._mem_meta = {}
        if sess is not None:
            try:
                sess.close()
            except Exception:
                pass
        self._stop_proc(started)

    @Slot(result="QVariantMap")
    def mem_status(self) -> dict[str, Any]:
        return self._mem_result(True)

    @Slot(str, int, result=bool)
    def mem_open(self, path: str, wait_ms: int = 3000) -> bool:
        """Launch an exe and attach a live memory session after wait_ms."""
        raw = str(path or "").strip()
        if raw.startswith("file:"):
            raw = QUrl(raw).toLocalFile()
        if not raw or not Path(raw).is_file():
            msg = self._t("请选择一个可执行文件。", "Choose an executable file.")
            self.app_error.emit(msg)
            self.memChanged.emit({"ok": False, "attached": False, "error": msg})
            return False
        mods = self._core()
        if mods is None or "memedit" not in mods:
            msg = self._core_error or "memory engine unavailable"
            self.app_error.emit(msg)
            self.memChanged.emit({"ok": False, "attached": False, "error": msg})
            return False
        if self._mem is not None and self._mem.attached:
            self.memChanged.emit(self._mem_result(True, reused=True))
            return True
        if self._thread is not None and self._thread.is_alive():
            msg = self._t("已有分析任务在运行，请等待其结束。", "An analysis is already running; wait for it to finish.")
            self.toast.emit(msg)
            self.memChanged.emit({"ok": False, "attached": False, "error": msg})
            return False
        try:
            env = mods["hfrcore"].environment(str(self._root))
        except Exception:
            env = {}
        hits = env.get("anticheat") or []
        if hits:
            names = ", ".join(str(item.get("name")) for item in hits if isinstance(item, dict))
            msg = self._t("检测到反作弊组件（" + names + "），HFRCore 内存会话已中止。", "Anti-cheat components detected (" + names + "); HFRCore memory session aborted.")
            self.app_error.emit(msg)
            self.memChanged.emit({"ok": False, "attached": False, "error": msg})
            return False
        self._mem_token += 1
        token = self._mem_token
        self._mem_meta = {"path": raw, "name": Path(raw).name, "pid": 0, "launched": False, "driver": False}
        self._mem = None
        self._mem_proc = None
        worker = threading.Thread(target=self._mem_open_worker, args=(token, raw, max(0, int(wait_ms))), name="hfr-mem-open", daemon=True)
        worker.start()
        self.toast.emit(self._t("HFRCore 正在启动目标，等待初始化后连接内存…", "HFRCore is launching the target and attaching to its memory…"))
        return True

    def _mem_open_worker(self, token: int, path: str, wait_ms: int) -> None:
        mods = self._core()
        started: Any = None
        try:
            if mods is None:
                raise RuntimeError(self._core_error or "core unavailable")
            hf = mods["hfrcore"]
            mem = mods["memedit"]
            started = hf.launch_target(path)
            if started is None:
                raise RuntimeError(self._t("无法启动目标进程。", "Failed to launch the target process."))
            end = time.time() + wait_ms / 1000.0
            while time.time() < end:
                if token != self._mem_token:
                    self._stop_proc(started)
                    return
                if started.poll() is not None:
                    raise RuntimeError(self._t("目标进程已退出（退出码 ", "target exited (code ") + str(started.returncode) + ")")
                time.sleep(0.05)
            if token != self._mem_token:
                self._stop_proc(started)
                return
            env = hf.environment(str(self._root))
            hits = env.get("anticheat") or []
            if hits:
                names = ", ".join(str(item.get("name")) for item in hits if isinstance(item, dict))
                raise RuntimeError(self._t("检测到反作弊组件（" + names + "），HFRCore 内存会话已中止。", "Anti-cheat components detected (" + names + "); session aborted."))
            if token != self._mem_token:
                self._stop_proc(started)
                return
            running = bool((env.get("driver") or {}).get("running"))
            sess = mem.MemorySession(int(started.pid), str(self._root), use_driver=running)
            if not sess.attached:
                detail = sess.open_error or sess.driver_error or "no handle"
                sess.close()
                raise RuntimeError(self._t("无法打开目标进程：", "Cannot open target process: ") + detail)
            if token != self._mem_token:
                sess.close()
                self._stop_proc(started)
                return
            self._mem = sess
            self._mem_proc = started
            self._mem_meta = {"path": path, "name": Path(path).name, "pid": int(started.pid), "launched": True, "driver": bool(sess.driver)}
            self.memChanged.emit(self._mem_result(True, reused=False))
        except Exception as exc:
            if token == self._mem_token:
                self._stop_proc(started)
                self._mem = None
                self._mem_proc = None
                self._mem_meta = {}
                self.memChanged.emit({"ok": False, "attached": False, "error": "%s" % (exc.args[0] if exc.args else type(exc).__name__)})

    @Slot(result="QVariantMap")
    def mem_close(self) -> dict[str, Any]:
        """Stop every freeze, close handles and stop a process we launched."""
        meta = dict(self._mem_meta or {})
        self._mem_token += 1
        self._scan_token += 1
        self._scan_cancel.set()
        sess = self._mem
        started = self._mem_proc
        self._mem = None
        self._mem_proc = None
        self._mem_meta = {}
        if sess is not None:
            try:
                sess.close()
            except Exception:
                pass
        self._stop_proc(started)
        out = {"ok": True, "attached": False, "pid": int(meta.get("pid") or 0), "name": str(meta.get("name") or ""), "error": ""}
        self.memChanged.emit(out)
        return out

    @Slot(result="QVariantList")
    def mem_regions(self) -> list:
        sess = self._mem
        if sess is None:
            return []
        try:
            raw = sess.regions()
        except Exception as exc:
            self.app_error.emit("HFRCore memory: " + str(exc))
            return []
        rows = []
        for r in raw:
            base = int(r["base"])
            size = int(r["size"])
            rows.append({
                "base": base, "baseHex": "0x%X" % base,
                "size": size, "sizeHex": "0x%X" % size,
                "protect": int(r["protect"]), "protectName": str(r["protectName"]),
                "type": str(r["type"]), "readable": bool(r["readable"]),
                "writable": bool(r["writable"]), "executable": bool(r["executable"]),
            })
        return rows

    @Slot(str, int, result="QVariantMap")
    def mem_read(self, address: str, size: int = 256) -> dict[str, Any]:
        sess = self._mem
        mods = self._core()
        if sess is None or mods is None:
            return {"ok": False, "dump": "", "hex": "", "error": self._t("未连接目标进程。", "No live memory session.")}
        try:
            mem = mods["memedit"]
            addr = mem.parse_address(address)
            size = max(1, min(int(size or 256), 65536))
            data = sess.read(addr, size)
            return {"ok": True, "address": addr, "addressHex": "0x%X" % addr, "size": len(data), "hex": data.hex(), "dump": mem.hexdump(data, addr), "error": ""}
        except Exception as exc:
            return {"ok": False, "dump": "", "hex": "", "error": str(exc)}

    @Slot(str, str, str, result="QVariantMap")
    def mem_write(self, address: str, kind: str, value: str) -> dict[str, Any]:
        sess = self._mem
        mods = self._core()
        if sess is None or mods is None:
            return {"ok": False, "error": self._t("未连接目标进程。", "No live memory session.")}
        try:
            mem = mods["memedit"]
            addr = mem.parse_address(address)
            data = mem.parse_value(kind, value)
            if not data:
                raise mem.MemEditError("value is empty")
            sess.write(addr, data)
            return {"ok": True, "address": addr, "addressHex": "0x%X" % addr, "size": len(data), "hex": data.hex(), "error": ""}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    @Slot(str, int, result="QVariantMap")
    def mem_disasm(self, address: str, count: int = 40) -> dict[str, Any]:
        sess = self._mem
        mods = self._core()
        if sess is None or mods is None:
            return {"ok": False, "text": "", "error": self._t("未连接目标进程。", "No live memory session.")}
        try:
            mem = mods["memedit"]
            addr = mem.parse_address(address)
            count = max(1, min(int(count or 40), 400))
            try:
                data = sess.read(addr, min(4096, max(64, count * 8)))
            except Exception as first:
                try:
                    data = sess.read(addr, 16)
                except Exception:
                    return {"ok": False, "text": "", "error": str(first)}
            res = mem.disassemble(str(self._root), data, addr, count=count)
            res["addressHex"] = "0x%X" % addr
            return res
        except Exception as exc:
            return {"ok": False, "text": "", "error": str(exc)}

    @Slot(str, result="QVariantMap")
    def mem_pdc(self, address: str) -> dict[str, Any]:
        sess = self._mem
        mods = self._core()
        if sess is None or mods is None:
            return {"ok": False, "text": "", "error": self._t("未连接目标进程。", "No live memory session.")}
        try:
            mem = mods["memedit"]
            addr = mem.parse_address(address)
            try:
                data = sess.read(addr, 2048)
            except Exception as first:
                try:
                    data = sess.read(addr, 64)
                except Exception:
                    return {"ok": False, "text": "", "error": str(first)}
            res = mem.decompile(str(self._root), data, addr)
            res["addressHex"] = "0x%X" % addr
            return res
        except Exception as exc:
            return {"ok": False, "text": "", "error": str(exc)}

    @Slot(str, str, result="QVariantMap")
    def mem_assemble_write(self, address: str, text: str) -> dict[str, Any]:
        sess = self._mem
        mods = self._core()
        if sess is None or mods is None:
            return {"ok": False, "error": self._t("未连接目标进程。", "No live memory session.")}
        try:
            mem = mods["memedit"]
            addr = mem.parse_address(address)
            asm = mem.assemble(str(self._root), text)
            if not asm.get("ok"):
                return {"ok": False, "error": str(asm.get("error") or "assembly failed")}
            raw = bytes(asm.get("bytes") or b"")
            if not raw:
                raise mem.MemEditError("assembler produced no bytes")
            sess.write(addr, raw)
            return {"ok": True, "address": addr, "addressHex": "0x%X" % addr, "size": len(raw), "hex": raw.hex(), "error": ""}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    @Slot(str, str, str, int, result="QVariantMap")
    def mem_freeze(self, address: str, kind: str, value: str, interval_ms: int = 100) -> dict[str, Any]:
        sess = self._mem
        mods = self._core()
        if sess is None or mods is None:
            return {"ok": False, "freezes": [], "error": self._t("未连接目标进程。", "No live memory session.")}
        try:
            mem = mods["memedit"]
            addr = mem.parse_address(address)
            data = mem.parse_value(kind, value)
            if not data:
                raise mem.MemEditError("value is empty")
            if len(data) > 4096:
                raise mem.MemEditError("a frozen value is limited to 4096 bytes")
            fid = sess.freeze(addr, data, interval_ms)
            return {"ok": True, "id": fid, "addressHex": "0x%X" % addr, "size": len(data), "freezes": sess.freeze_list(), "error": ""}
        except Exception as exc:
            return {"ok": False, "freezes": [], "error": str(exc)}

    @Slot(int, result="QVariantMap")
    def mem_unfreeze(self, fid: int) -> dict[str, Any]:
        sess = self._mem
        if sess is None:
            return {"ok": False, "freezes": [], "error": self._t("未连接目标进程。", "No live memory session.")}
        try:
            removed = sess.unfreeze(int(fid))
            return {"ok": bool(removed), "freezes": sess.freeze_list(), "error": "" if removed else "freeze entry not found"}
        except Exception as exc:
            return {"ok": False, "freezes": [], "error": str(exc)}

    @Slot(result="QVariantMap")
    def mem_unfreeze_all(self) -> dict[str, Any]:
        sess = self._mem
        if sess is None:
            return {"ok": False, "freezes": [], "error": self._t("未连接目标进程。", "No live memory session.")}
        try:
            n = sess.unfreeze_all()
            return {"ok": True, "removed": n, "freezes": sess.freeze_list(), "error": ""}
        except Exception as exc:
            return {"ok": False, "freezes": [], "error": str(exc)}

    @Slot(result="QVariantList")
    def mem_freezes(self) -> list:
        sess = self._mem
        if sess is None:
            return []
        try:
            return sess.freeze_list()
        except Exception:
            return []

    @Slot(str, str, bool, int, result=bool)
    def mem_scan(self, kind: str, value: str, writable_only: bool = True, max_hits: int = 2000) -> bool:
        """Brute-force scan the attached process for a typed value or pattern."""
        sess = self._mem
        mods = self._core()
        if sess is None or mods is None:
            self.memScanDone.emit({"ok": False, "hits": [], "count": 0, "error": self._t("未连接目标进程。", "No live memory session.")})
            return False
        if getattr(self, "_scan_thread", None) is not None and self._scan_thread.is_alive():
            self.toast.emit(self._t("已有扫描任务在运行。", "A scan is already running."))
            return False
        try:
            mem = mods["memedit"]
            spec = mem.parse_scan_pattern(kind, value)
        except Exception as exc:
            self.memScanDone.emit({"ok": False, "hits": [], "count": 0, "error": str(exc)})
            return False
        self._scan_token += 1
        token = self._scan_token
        cancel = threading.Event()
        self._scan_cancel = cancel
        self.toast.emit(self._t("正在硬扫描进程内存…", "Brute-scanning process memory…"))

        def progress(scanned: int, hits: int) -> None:
            if token != self._scan_token:
                return
            self.memScanProgress.emit({"scanned": int(scanned), "mb": round(scanned / 1048576.0, 1), "hits": int(hits)})

        def worker() -> None:
            try:
                res = sess.scan(spec["pattern"], spec.get("mask"), int(spec.get("alignment") or 1),
                                writable_only=bool(writable_only), max_hits=max(1, min(int(max_hits or 2000), 20000)),
                                cancel=cancel, progress=progress)
                rows = []
                for addr in res.get("hits", []):
                    try:
                        raw = sess.read(int(addr), int(spec.get("size") or 1))
                    except Exception:
                        raw = b""
                    rows.append({"address": int(addr), "addressHex": "0x%X" % int(addr),
                                 "bytesHex": raw.hex(), "size": len(raw),
                                 "text": mem.format_value(str(spec.get("kind") or kind), raw)})
                scanned = int(res.get("scanned") or 0)
                out = {"ok": True, "hits": rows, "count": len(rows), "truncated": bool(res.get("truncated")),
                       "scanned": scanned, "mb": round(scanned / 1048576.0, 1), "seconds": res.get("seconds"),
                       "regions": res.get("regionCount"), "kind": str(kind), "error": ""}
            except Exception as exc:
                msg = str(exc)
                if "cancelled" in msg.lower():
                    msg = self._t("扫描已取消。", "Scan cancelled.")
                out = {"ok": False, "hits": [], "count": 0, "error": msg}
            if token == self._scan_token and self._mem is sess:
                self.memScanDone.emit(out)

        thread = threading.Thread(target=worker, name="hfr-mem-scan", daemon=True)
        self._scan_thread = thread
        thread.start()
        return True

    @Slot()
    def mem_scan_cancel(self) -> None:
        try:
            self._scan_cancel.set()
        except Exception:
            pass

    @Slot(result=bool)
    def mem_decompile(self) -> bool:
        """Dump the attached process and run the real decompile pipeline on it.

        The target keeps running (and stays attached) because it was launched by
        the memory session, not by analyze_target.
        """
        sess = self._mem
        meta = dict(self._mem_meta or {})
        if sess is None or not meta.get("pid"):
            self.toast.emit(self._t("未连接目标进程。", "No live memory session."))
            return False
        if self._thread is not None and self._thread.is_alive():
            self.toast.emit(self._t("已有分析任务在运行。", "An analysis is already running."))
            return False
        target = str(meta.get("path") or "")
        pid = int(meta.get("pid") or 0)
        self._gen += 1
        gen = self._gen
        self._cancel = threading.Event()
        stub = self._stub(target)
        stub["meta"] = {"HFRCore": self._t("正在转储并反编译运行中的镜像…", "dumping and decompiling the live image…")}
        self._analysis = stub
        self._log_count = 0
        self.target_changed.emit(stub)
        self.toast.emit(self._t("HFRCore 正在转储并反编译内存镜像（保持目标运行）…", "HFRCore is dumping & decompiling while the target keeps running…"))
        worker = threading.Thread(target=self._run_dynamic_worker, args=(gen, target, self._cancel, 0), kwargs={"attach_pid": pid}, name="hfr-dynamic", daemon=True)
        self._thread = worker
        worker.start()
        return True

    def _start_analysis(self, path: str, force: bool, prefer=None) -> None:
        raw = str(path or "").strip()
        if raw.startswith("file:"):
            raw = QUrl(raw).toLocalFile()
        if not raw:
            self.toast.emit(self._t("请选择要分析的目标。", "Choose a target to analyze."))
            return
        if self._thread is not None and self._thread.is_alive():
            self.toast.emit(self._t("已有分析任务在运行。", "An analysis is already running."))
            return
        target = Path(raw)
        if not target.exists():
            message = self._t(f"路径不存在：{raw}", f"Path does not exist: {raw}")
            self.app_error.emit(message)
            self.toast.emit(message)
            return
        self._gen += 1
        gen = self._gen
        self._cancel = threading.Event()
        stub = self._stub(str(target))
        self._analysis = stub
        self._log_count = 0
        self.target_changed.emit(stub)
        self.toast.emit(self._t(f"正在分析 {stub['name']}", f"Analyzing {stub['name']}"))
        worker = threading.Thread(
            target=self._run_worker, args=(gen, str(target), self._cancel, force, prefer),
            name="hfr-analysis", daemon=True,
        )
        self._thread = worker
        worker.start()

    @Slot()
    def cancel(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            self._cancel.set()
            self.toast.emit(self._t("正在取消…", "Cancelling…"))

    @Slot()
    def clear_cache(self) -> None:
        """Drop the analysis cache so the next run re-parses every target."""
        mods = self._core()
        root = str(self._settings.get("outputRoot") or "")
        if mods is None or not root:
            return
        store = mods.get("store")
        try:
            shutil.rmtree(Path(store.cache_dir(root)), ignore_errors=True)
        except Exception as exc:
            self.app_error.emit(f"clear cache: {exc}")
            return
        self.info_changed.emit()
        self.toast.emit(self._t("已清空解析缓存", "Analysis cache cleared"))

    @Slot()
    def refresh_engines(self) -> None:
        if self._core() is None:
            self.emit_core_missing()
            return
        self._load_engine_data()
        self.info_changed.emit()
        self.toast.emit(self._t(f"引擎目录已刷新：{len(self._engines)} 个",
                                f"Engine catalog refreshed: {len(self._engines)}"))

    @Slot(str, result=bool)
    def reveal(self, path: str) -> bool:
        target = Path(path)
        if not target.exists():
            self.toast.emit(self._t("路径不存在。", "Path does not exist."))
            return False
        try:
            if target.is_file() and sys.platform == "win32":
                QProcess.startDetached("explorer.exe", ["/select,", os.path.normpath(str(target))])
            else:
                folder = target if target.is_dir() else target.parent
                QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder)))
            return True
        except Exception as exc:
            self.app_error.emit(f"reveal: {exc}")
            return False

    @Slot(str)
    def open_output(self, out_dir: str) -> None:
        target = Path(out_dir or self._settings["outputRoot"])
        if not target.exists():
            self.toast.emit(self._t(f"目录尚不存在：{target}", f"Folder does not exist yet: {target}"))
            return
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(target if target.is_dir() else target.parent)))

    @Slot()
    def pick_target(self) -> None:
        self.pick_requested.emit()

    @Slot(str)
    def set_language(self, lang: str) -> None:
        value = "en" if str(lang).lower().startswith("en") else "zh"
        if value == self._language:
            return
        self._language = value
        self.language_changed.emit(value)

    @Slot()
    def shutdown(self) -> None:
        self._mem_shutdown()
        self._scan_token += 1
        self._scan_cancel.set()
        self._cancel.set()

    # -------------------------------------------------------------- properties
    def _get_language(self) -> str:
        return self._language

    def _get_core_ready(self) -> bool:
        return self._core_cache is not None

    language = Property(str, _get_language, notify=language_changed)
    coreReady = Property(bool, _get_core_ready, notify=info_changed)

    # ---------------------------------------------------------------- worker
    def _stub(self, path: str) -> dict[str, Any]:
        target = Path(path)
        try:
            is_dir = target.is_dir()
            size = target.stat().st_size if target.is_file() else 0
        except OSError:
            is_dir, size = False, 0
        return _analysis({
            "id": uuid.uuid4().hex[:12],
            "input": str(target),
            "name": target.name or str(target),
            "isDir": is_dir,
            "size": size,
            "detection": {"kind": "unknown", "label": "", "confidence": 0.0, "evidence": []},
            "detections": [],
            "enginePlan": [],
            "steps": [],
            "artifacts": [],
            "meta": {},
            "status": "detecting",
            "startedAt": int(time.time() * 1000),
            "outDir": "",
            "logCount": 0,
        })

    def _run_worker(self, gen: int, path: str, cancel: threading.Event, force: bool = False, prefer=None) -> None:
        try:
            mods = self._core()
            if mods is None:
                self._fail_ready.emit(gen, self._t(
                    "Python 核心（qtapp.core）尚未就绪，分析功能暂不可用。",
                    "Python core (qtapp.core) is not available yet; analysis is disabled.",
                ), self._core_error)
                return
            state = dict(self._analysis)

            def publish() -> None:
                if gen == self._gen:
                    self._update_ready.emit(gen, dict(state))

            def on_update(*args: Any) -> None:
                if cancel.is_set():
                    return
                payload = args[0] if args else getattr(holder.get("pipe"), "analysis", None)
                data = _plain(payload)
                if not isinstance(data, dict):
                    return
                if "steps" in data or "artifacts" in data or "detection" in data or "status" in data:
                    merged = dict(state)
                    merged.update(data)
                    state.clear()
                    state.update(_analysis(merged))
                elif "title" in data:
                    steps = list(state.get("steps") or [])
                    sid = data.get("id") or data.get("title")
                    for index, item in enumerate(steps):
                        if item.get("id") == sid:
                            steps[index] = _step({**item, **data})
                            break
                    else:
                        steps.append(_step(data))
                    state["steps"] = steps
                    state["status"] = "running"
                publish()

            def on_log(line: Any) -> None:
                if cancel.is_set():
                    return
                state["logCount"] = _as_int(state.get("logCount")) + 1
                self._log_ready.emit(gen, str(line))

            holder: dict[str, Any] = {}
            detected = _plain(mods["detect"].detect(path))
            if isinstance(detected, dict):
                primary = detected.get("primary") or {}
                every = detected.get("all") or []
                state["detection"] = _detection(primary)
                state["detections"] = [_detection(item) for item in every] if isinstance(every, (list, tuple)) else []
                meta = detected.get("meta") or {}
                if isinstance(meta, dict):
                    state["meta"] = {str(k): "" if v is None else str(v) for k, v in meta.items()}
            state["status"] = "running"
            publish()

            if cancel.is_set():
                state["status"] = "cancelled"
                state["finishedAt"] = int(time.time() * 1000)
                self._done_ready.emit(gen, _analysis(state))
                return

            pipe = mods["pipeline"].Pipeline(dict(self._settings), on_update, on_log, cancel, force=force, prefer=prefer)
            holder["pipe"] = pipe
            result = _plain(pipe.run(path))
            merged = dict(state)
            if isinstance(result, dict):
                merged.update(result)
            merged["status"] = "cancelled" if cancel.is_set() else (merged.get("status") or "done")
            if merged["status"] not in ("error", "cancelled"):
                merged["status"] = "done"
            if not merged.get("finishedAt"):
                merged["finishedAt"] = int(time.time() * 1000)
            merged = _analysis(merged)
            if not merged["enginePlan"]:
                seen: list[str] = []
                for item in merged["steps"]:
                    engine = item.get("engine")
                    if engine and engine not in seen:
                        seen.append(engine)
                merged["enginePlan"] = seen
            self._done_ready.emit(gen, merged)
        except Exception as exc:
            self._fail_ready.emit(gen, f"{type(exc).__name__}: {exc}", traceback.format_exc())

    def _run_dynamic_worker(self, gen: int, target: str, cancel: threading.Event, wait_ms: int, attach_pid: int | None = None) -> None:
        """Dump a live target through HFRCore, then decompile the dumped images."""
        try:
            mods = self._core()
            if mods is None or "hfrcore" not in mods:
                self._fail_ready.emit(gen, self._t(
                    "Python 核心（qtapp.core）尚未就绪，动态分析暂不可用。",
                    "Python core (qtapp.core) is not available; dynamic analysis is disabled.",
                ), self._core_error)
                return
            hf = mods["hfrcore"]
            state = dict(self._analysis)
            hf_step: dict[str, Any] | None = None
            origin_started = _as_int(state.get("startedAt")) or int(time.time() * 1000)

            def publish() -> None:
                if gen == self._gen:
                    self._update_ready.emit(gen, dict(state))

            def on_update(payload: Any = None, *args: Any) -> None:
                if cancel.is_set():
                    return
                data = _plain(payload) if payload is not None else None
                if isinstance(data, dict) and (
                        "steps" in data or "artifacts" in data or "detection" in data or "status" in data):
                    merged = dict(state)
                    merged.update(data)
                    state.clear()
                    state.update(_analysis(merged))
                    publish()

            def on_log(line: Any) -> None:
                if cancel.is_set():
                    return
                state["logCount"] = _as_int(state.get("logCount")) + 1
                self._log_ready.emit(gen, str(line))

            env = hf.environment(str(self._root))
            for line in hf.report_lines(env):
                on_log("[HFRCore] " + line)
            hits = env.get("anticheat") or []
            if hits:
                names = ", ".join(str(item.get("name")) for item in hits if isinstance(item, dict))
                raise RuntimeError(self._t(
                    "检测到反作弊组件（" + names + "），HFRCore 已中止。请关闭保护后再试。",
                    "Anti-cheat components detected (" + names + "); HFRCore aborted. Close them first.",
                ))
            if cancel.is_set():
                state["status"] = "cancelled"
                self._done_ready.emit(gen, _analysis(state))
                return

            state["status"] = "running"
            state["meta"] = {"HFRCore": self._t("正在转储运行中的进程…", "dumping the live process…")}
            publish()

            out_root = str(self._settings.get("outputRoot") or (self._root / "output"))
            dump_started = int(time.time() * 1000)
            result = hf.analyze_target(
                str(self._root), target, out_root,
                pid=attach_pid, wait_s=wait_ms / 1000.0, on_log=on_log, cancel=cancel,
            )
            if not result.get("ok"):
                raise RuntimeError(str(result.get("error") or "dynamic dump failed"))
            dump_dir = str(result.get("dumpDir") or "")
            images = result.get("dumped") or 0
            ring = "ring0" if result.get("driver") else "ring3"
            on_log(f"[HFRCore] {ring} dump ok · {images} images · {dump_dir}")
            stamp = int(time.time() * 1000)
            hf_step = {
                "id": "hfrcore",
                "title": "Dynamic dump (HFRCore)",
                "status": "done",
                "engine": "HFRCore",
                "detail": f"{ring} · {images} images · {dump_dir}",
                "startedAt": dump_started,
                "finishedAt": stamp,
            }
            state["steps"] = [dict(hf_step)]
            state["status"] = "running"
            publish()

            pipe = mods["pipeline"].Pipeline(dict(self._settings), on_update, on_log, cancel, force=True)
            merged = _plain(pipe.run(dump_dir))
            if not isinstance(merged, dict):
                merged = {}
            merged["input"] = target
            merged["name"] = Path(target).name
            # Wall clock covers the wait + dump + decompile, not just the pipeline.
            merged["startedAt"] = origin_started
            merged["isDir"] = False
            meta = dict(merged.get("meta") or {})
            meta["HFRCore"] = ring
            meta["dumpDir"] = dump_dir
            meta["images"] = str(images)
            merged["meta"] = meta
            merged["status"] = "cancelled" if cancel.is_set() else "done"
            if not merged.get("finishedAt"):
                merged["finishedAt"] = int(time.time() * 1000)
            # The dump step is ours: the pipeline only reports its own steps, so
            # re-attach it at the top of the rail.
            steps = [s for s in (merged.get("steps") or []) if s.get("id") != "hfrcore"]
            if hf_step:
                steps.insert(0, dict(hf_step))
            merged["steps"] = steps or list(state.get("steps") or [])
            merged = _analysis(merged)
            self._done_ready.emit(gen, merged)
        except Exception as exc:
            self._fail_ready.emit(gen, f"{type(exc).__name__}: {exc}", traceback.format_exc())

    # ------------------------------------------------------------ main thread
    def _on_update_main(self, gen: int, data: Any) -> None:
        if gen != self._gen or not isinstance(data, dict):
            return
        self._analysis = data
        self._log_count = max(self._log_count, _as_int(data.get("logCount")))
        self.target_changed.emit(data)

    def _on_log_main(self, gen: int, line: str) -> None:
        if gen != self._gen:
            return
        self._log_count += 1
        if self._analysis:
            self._analysis["logCount"] = self._log_count
        self.log_line.emit(line)

    def _on_done_main(self, gen: int, data: Any) -> None:
        if gen != self._gen or not isinstance(data, dict):
            return
        self._analysis = data
        self._log_count = max(self._log_count, _as_int(data.get("logCount")))
        self.target_changed.emit(data)
        status = data.get("status")
        if status == "done":
            self._record_recent(data)
            self.toast.emit(self._t(
                f"完成 · {len(data.get('artifacts') or [])} 个产物",
                f"Done · {len(data.get('artifacts') or [])} artifacts",
            ))
        elif status == "cancelled":
            self.toast.emit(self._t("分析已取消", "Analysis cancelled"))
        elif status == "error":
            message = data.get("error") or self._t("分析失败", "Analysis failed")
            self.app_error.emit(message)
            self.toast.emit(self._t("分析失败，请查看日志。", "Analysis failed — see the log."))

    def _on_fail_main(self, gen: int, message: str, detail: str) -> None:
        if gen != self._gen:
            return
        data = dict(self._analysis or self._stub(""))
        data["status"] = "error"
        data["error"] = message
        data["finishedAt"] = int(time.time() * 1000)
        steps = list(data.get("steps") or [])
        for item in steps:
            if item.get("status") == "running":
                item["status"] = "error"
                item["detail"] = message
                item["finishedAt"] = data["finishedAt"]
        data["steps"] = steps
        self._analysis = _analysis(data)
        self.target_changed.emit(self._analysis)
        self.app_error.emit(message)
        if detail:
            self._log_ready.emit(gen, f"[HFRCraft] {message}")
        self.toast.emit(self._t("分析失败，请查看日志。", "Analysis failed — see the log."))

    def _record_recent(self, data: dict[str, Any]) -> None:
        if data.get("status") != "done":
            return
        detection = data.get("detection") or {}
        item = {
            "path": str(data.get("input") or ""),
            "name": str(data.get("name") or ""),
            "kind": str(detection.get("kind") or "unknown"),
            "label": str(detection.get("label") or ""),
            "at": int(time.time() * 1000),
            "outDir": str(data.get("outDir") or ""),
        }
        if not item["path"]:
            return
        # Same target reached through different spellings (C:/x vs C:\x) must
        # collapse into one recent entry.
        item["path"] = os.path.normpath(item["path"])
        key = os.path.normcase(item["path"])
        items = [item] + [entry for entry in self._recent
                          if os.path.normcase(os.path.normpath(str(entry.get("path") or ""))) != key]
        self._recent = items[:40]
        self._persist_recent()
        self.recent_changed.emit(list(self._recent))
        self.info_changed.emit()

    # ---------------------------------------------------------------- helpers
    def _t(self, zh: str, en: str) -> str:
        return en if self._language == "en" else zh

    def _startup_check(self) -> None:
        if self._core() is None:
            self.emit_core_missing()
        elif not self._engines:
            self.toast.emit(self._t("未发现任何引擎，请检查 engines 目录。",
                                    "No engines found — check the engines folder."))

    def emit_core_missing(self) -> None:
        message = self._t(
            "Python 核心（qtapp.core）尚未就绪，分析功能暂不可用。",
            "Python core (qtapp.core) is not available yet; analysis is disabled.",
        )
        self.toast.emit(message)
        self.app_error.emit(message)
