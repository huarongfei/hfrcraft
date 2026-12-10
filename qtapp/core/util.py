"""Small filesystem / process helpers ported from src/main/util.ts, strings.ts and zip.ts.

Pure Python 3.12 only: no Qt imports.  Long-running child processes and the
built-in extractors accept a threading.Event so the whole analysis can be
cancelled from the UI thread.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import threading
import time
import zipfile
from dataclasses import dataclass, field
from typing import Any, Callable, Iterable, Optional

IS_WIN = os.name == "nt"
_CREATE_NO_WINDOW = 0x08000000 if IS_WIN else 0

LANG: dict[str, str] = {
    ".java": "java",
    ".kt": "kotlin",
    ".xml": "xml",
    ".json": "json",
    ".txt": "text",
    ".cs": "csharp",
    ".py": "python",
    ".c": "c",
    ".h": "c",
    ".cpp": "cpp",
    ".hpp": "cpp",
    ".js": "javascript",
    ".ts": "typescript",
    ".smali": "smali",
    ".gradle": "groovy",
    ".html": "html",
    ".css": "css",
    ".yml": "yaml",
    ".yaml": "yaml",
    ".md": "markdown",
    ".gml": "text",
    ".gd": "gdscript",
    ".rpy": "python",
    ".sh": "bash",
    ".bat": "bash",
    ".ini": "ini",
    ".cfg": "ini",
    ".properties": "properties",
    ".metadat": "json",
}

_UNITS = ("B", "KB", "MB", "GB", "TB")


def timestamp() -> int:
    return int(time.time() * 1000)


def ensure_dir(path: str) -> str:
    try:
        os.makedirs(path, exist_ok=True)
    except OSError:
        pass
    return path


def path_exists(path: str) -> bool:
    try:
        os.stat(path)
        return True
    except OSError:
        return False


def file_size(path: str) -> int:
    try:
        return os.path.getsize(path)
    except OSError:
        return 0


def human_bytes(n: Any) -> str:
    try:
        size = float(n)
    except (TypeError, ValueError):
        size = 0.0
    if size <= 0:
        return "0 B"
    idx = 0
    while size >= 1024 and idx < len(_UNITS) - 1:
        size /= 1024.0
        idx += 1
    if idx == 0:
        return f"{int(size)} B"
    return f"{size:.1f} {_UNITS[idx]}"


def lang_of(path: str) -> str:
    ext = os.path.splitext(path)[1].lower()
    return LANG.get(ext, "text")


def looks_text(path: str) -> bool:
    try:
        size = os.path.getsize(path)
    except OSError:
        return False
    ext = os.path.splitext(path)[1].lower()
    if size > 8 * 1024 * 1024:
        return False
    if ext in LANG:
        return True
    return size < 512 * 1024 and ext in ("", ".log")


def _sort_entries(entries: list[os.DirEntry]) -> list[os.DirEntry]:
    return sorted(entries, key=lambda e: (not e.is_dir(follow_symlinks=False), e.name.lower()))


def walk(root: str, max_files: int = 4000, max_depth: int = 12) -> list[str]:
    out: list[str] = []

    def rec(directory: str, depth: int) -> None:
        if depth > max_depth or len(out) >= max_files:
            return
        try:
            entries = list(os.scandir(directory))
        except OSError:
            return
        try:
            entries = _sort_entries(entries)
        except OSError:
            return
        for entry in entries:
            if len(out) >= max_files:
                return
            if entry.name in (".git", "node_modules"):
                continue
            try:
                is_dir = entry.is_dir(follow_symlinks=False)
            except OSError:
                is_dir = False
            if is_dir:
                rec(entry.path, depth + 1)
            else:
                out.append(entry.path)

    rec(root, 0)
    return out


def dir_tree(root: str, max_depth: int = 4, max_children: int = 300) -> list[dict[str, Any]]:
    def build(directory: str, depth: int) -> list[dict[str, Any]]:
        try:
            entries = _sort_entries(list(os.scandir(directory)))
        except OSError:
            return []
        nodes: list[dict[str, Any]] = []
        for entry in entries[:max_children]:
            try:
                is_dir = entry.is_dir(follow_symlinks=False)
            except OSError:
                is_dir = False
            if is_dir:
                node: dict[str, Any] = {"name": entry.name, "path": entry.path, "dir": True}
                if depth < max_depth:
                    children = build(entry.path, depth + 1)
                    if children:
                        node["children"] = children
                nodes.append(node)
            else:
                nodes.append(
                    {
                        "name": entry.name,
                        "path": entry.path,
                        "dir": False,
                        "size": file_size(entry.path),
                    }
                )
        return nodes

    return build(root, 0)


def which_sync(cmd: str) -> Optional[str]:
    return shutil.which(cmd)


def read_text(path: str, max_bytes: int = 1024 * 1024) -> str:
    try:
        with open(path, "rb") as fh:
            data = fh.read(max_bytes)
        return data.decode("utf-8", "replace")
    except OSError:
        return ""


def write_text(path: str, text: str) -> str:
    ensure_dir(os.path.dirname(path))
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)
    return path


def safe_slug(value: str) -> str:
    slug = re.sub(r"[^a-zA-Z0-9._-]+", "_", value or "")
    slug = slug[:60]
    return slug or "target"


def escape_reg(value: str) -> str:
    return re.escape(value)


def is_cancelled(cancel: Any) -> bool:
    if cancel is None:
        return False
    try:
        return bool(cancel.is_set())
    except Exception:
        return False


@dataclass
class RunResult:
    code: int = -1
    stdout: str = ""
    stderr: str = ""
    timedOut: bool = False
    killed: bool = False

    @property
    def timed_out(self) -> bool:
        return self.timedOut

    def to_dict(self) -> dict[str, Any]:
        return {
            "code": self.code,
            "stdout": self.stdout,
            "stderr": self.stderr,
            "timedOut": self.timedOut,
            "killed": self.killed,
        }


def _kill_tree(proc: subprocess.Popen) -> None:
    if proc.poll() is not None:
        return
    try:
        if IS_WIN:
            subprocess.run(
                ["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=_CREATE_NO_WINDOW,
                timeout=15,
            )
        else:
            proc.kill()
    except Exception:
        try:
            proc.kill()
        except Exception:
            pass


def spawn_run(
    cmd: str,
    args: Optional[Iterable[Any]] = None,
    cwd: Optional[str] = None,
    env: Optional[dict[str, str]] = None,
    timeout_ms: Optional[int] = None,
    cancel: Any = None,
    on_line: Optional[Callable[[str], None]] = None,
    max_buffer: int = 8 * 1024 * 1024,
) -> RunResult:
    """Run a child process, streaming lines, honouring a cancel Event."""
    result = RunResult()
    argv: list[str] = [str(a) for a in (args or [])]
    try:
        if IS_WIN and cmd.lower().endswith((".cmd", ".bat")):
            comspec = os.environ.get("ComSpec") or "cmd.exe"
            full = subprocess.list2cmdline([cmd, *argv])
            popen_args = [comspec, "/d", "/s", "/c", full]
        else:
            popen_args = [cmd, *argv]

        child_env = dict(os.environ)
        if env:
            child_env.update({str(k): str(v) for k, v in env.items() if v is not None})

        proc = subprocess.Popen(
            popen_args,
            cwd=cwd or None,
            env=child_env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
            creationflags=_CREATE_NO_WINDOW,
        )
    except Exception as exc:  # spawn failed (missing runtime, bad path, ...)
        result.code = -1
        result.stderr = str(exc)
        if on_line:
            try:
                on_line(str(exc))
            except Exception:
                pass
        return result

    out_parts: list[str] = []
    err_parts: list[str] = []
    counters = {"out": 0, "err": 0}
    lock = threading.Lock()

    def pump(pipe: Any, parts: list[str], key: str) -> None:
        try:
            for raw in iter(pipe.readline, ""):
                line = raw.rstrip("\r\n")
                with lock:
                    if counters[key] < max_buffer:
                        parts.append(raw)
                        counters[key] += len(raw.encode("utf-8", "replace"))
                if on_line:
                    try:
                        on_line(line)
                    except Exception:
                        pass
        except Exception:
            pass
        finally:
            try:
                pipe.close()
            except Exception:
                pass

    threads = [
        threading.Thread(target=pump, args=(proc.stdout, out_parts, "out"), daemon=True),
        threading.Thread(target=pump, args=(proc.stderr, err_parts, "err"), daemon=True),
    ]
    for thread in threads:
        thread.start()

    deadline = time.monotonic() + (timeout_ms / 1000.0) if timeout_ms else None
    while True:
        if proc.poll() is not None:
            break
        if is_cancelled(cancel):
            result.killed = True
            _kill_tree(proc)
            break
        if deadline is not None and time.monotonic() >= deadline:
            result.timedOut = True
            result.killed = True
            _kill_tree(proc)
            break
        time.sleep(0.05)

    try:
        proc.wait(timeout=20)
    except Exception:
        _kill_tree(proc)
    for thread in threads:
        thread.join(timeout=10)

    result.code = proc.returncode if proc.returncode is not None else -1
    result.stdout = "".join(out_parts)
    result.stderr = "".join(err_parts)
    return result


# ---------------------------------------------------------------------------
# strings.ts
# ---------------------------------------------------------------------------

def _printable(b: int) -> bool:
    return (0x20 <= b < 0x7F) or b == 0x09


def extract_strings(
    input_path: str,
    out_file: str,
    max_bytes: int = 96 * 1024 * 1024,
    min_len: int = 6,
    limit: int = 30000,
    cancel: Any = None,
) -> dict[str, Any]:
    total_size = file_size(input_path)
    total = min(total_size, max_bytes)
    seen: set[str] = set()
    lines: list[str] = []
    carry = b""
    with open(input_path, "rb") as fh:
        pos = 0
        while pos < total and len(lines) < limit:
            if is_cancelled(cancel):
                break
            chunk = fh.read(min(4 * 1024 * 1024, total - pos))
            if not chunk:
                break
            pos += len(chunk)
            buf = carry + chunk if carry else chunk
            n = len(buf)
            i = 0
            while i < n and len(lines) < limit:
                b = buf[i]
                if _printable(b):
                    j = i
                    while j < n and _printable(buf[j]):
                        j += 1
                    run = buf[i:j]
                    if len(run) >= min_len:
                        s = run.decode("latin-1")
                        if s not in seen:
                            seen.add(s)
                            lines.append(s)
                    i = j + 1
                elif 0x20 <= b < 0x7F and i + 1 < n and buf[i + 1] == 0:
                    j = i
                    while j + 1 < n and 0x20 <= buf[j] < 0x7F and buf[j + 1] == 0:
                        j += 2
                    run = buf[i:j]
                    if len(run) // 2 >= min_len:
                        s = run.decode("utf-16-le", "ignore")
                        if s not in seen:
                            seen.add(s)
                            lines.append(s)
                    i = j
                else:
                    i += 1
            carry = buf[max(0, len(buf) - 512):]

    ensure_dir(os.path.dirname(out_file) or ".")
    with open(out_file, "w", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(lines) + "\n")
    return {"count": len(lines), "truncated": total_size > max_bytes}


# ---------------------------------------------------------------------------
# zip.ts
# ---------------------------------------------------------------------------

@dataclass
class ZipEntry:
    name: str
    method: int
    compSize: int
    uncompSize: int
    localOff: int
    isDir: bool


def zip_info(path: str, max_entries: int = 5000) -> list[ZipEntry]:
    try:
        with zipfile.ZipFile(path) as zf:
            entries: list[ZipEntry] = []
            for info in zf.infolist()[:max_entries]:
                entries.append(
                    ZipEntry(
                        name=info.filename,
                        method=info.compress_type,
                        compSize=info.compress_size,
                        uncompSize=info.file_size,
                        localOff=info.header_offset,
                        isDir=info.is_dir(),
                    )
                )
            return entries
    except Exception:
        return []


def safe_join(root: str, name: str) -> Optional[str]:
    clean = (name or "").replace("\\", "/").lstrip("/")
    parts = [p for p in clean.split("/") if p and p not in (".", "..")]
    if not parts:
        return None
    root_abs = os.path.abspath(root)
    target = os.path.abspath(os.path.join(root_abs, *parts))
    if target == root_abs or target.startswith(root_abs + os.sep):
        return target
    return None


@dataclass
class ExtractResult:
    written: int = 0
    skipped: int = 0
    failures: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {"written": self.written, "skipped": self.skipped, "failures": list(self.failures)}


def extract_zip(
    file: str,
    out_dir: str,
    max_files: int = 4000,
    max_entry_bytes: int = 512 * 1024 * 1024,
    cancel: Any = None,
    on_file: Optional[Callable[[str], None]] = None,
) -> ExtractResult:
    result = ExtractResult()
    try:
        zf = zipfile.ZipFile(file)
    except Exception as exc:
        result.failures.append(f"{os.path.basename(file)}: {exc}")
        return result
    with zf:
        for info in zf.infolist():
            if is_cancelled(cancel):
                break
            if result.written >= max_files:
                break
            if info.is_dir():
                continue
            if info.compress_size > max_entry_bytes or info.file_size > max_entry_bytes:
                result.skipped += 1
                continue
            dest = safe_join(out_dir, info.filename)
            if not dest:
                result.skipped += 1
                continue
            try:
                data = zf.read(info)
                ensure_dir(os.path.dirname(dest))
                with open(dest, "wb") as fh:
                    fh.write(data)
                result.written += 1
                if on_file:
                    try:
                        on_file(info.filename)
                    except Exception:
                        pass
            except Exception as exc:
                result.failures.append(f"{info.filename}: {exc}")
                if len(result.failures) > 40:
                    break
    return result


# Legacy camelCase aliases (handy for the bridge and for ported call sites).
ensureDir = ensure_dir
pathExists = path_exists
fileSize = file_size
humanBytes = human_bytes
langOf = lang_of
looksText = looks_text
dirTree = dir_tree
whichSync = which_sync
readText = read_text
safeSlug = safe_slug
escapeReg = escape_reg
spawnRun = spawn_run
extractStrings = extract_strings
zipInfo = zip_info
safeJoin = safe_join
extractZip = extract_zip
