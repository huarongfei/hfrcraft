"""Settings and recent-project persistence (settings.json / recent.json)."""

from __future__ import annotations

import hashlib
import json
import os
import sys
from typing import Any, Optional

from .util import ensure_dir, timestamp, walk

MAX_RECENT = 30

DEFAULT_SETTINGS: dict[str, Any] = {
    "jvmHeapMb": 2048,
    "maxSourceBytes": 1024 * 1024,
    "keepIntermediate": False,
}

KNOWN_KEYS = ("outputRoot", "jvmHeapMb", "maxSourceBytes", "keepIntermediate")


def is_packaged() -> bool:
    return bool(getattr(sys, "frozen", False))


def app_data_dir(root: Optional[str] = None) -> str:
    """Repo root while running from source, per-user app data when frozen."""
    if is_packaged():
        base = os.environ.get("APPDATA") or os.path.expanduser("~")
        return os.path.join(base, "HFRCraft")
    if root:
        return os.path.abspath(root)
    from .engines import repo_root

    return repo_root()


def _settings_path(root: Optional[str]) -> str:
    return os.path.join(app_data_dir(root), "settings.json")


def _recent_path(root: Optional[str]) -> str:
    return os.path.join(app_data_dir(root), "recent.json")


def default_settings(root: Optional[str] = None) -> dict[str, Any]:
    from .engines import repo_root

    base = os.path.abspath(root or repo_root())
    return {
        "outputRoot": os.path.join(base, "output"),
        "jvmHeapMb": DEFAULT_SETTINGS["jvmHeapMb"],
        "maxSourceBytes": DEFAULT_SETTINGS["maxSourceBytes"],
        "keepIntermediate": DEFAULT_SETTINGS["keepIntermediate"],
    }


def _read_json(path: str) -> Any:
    try:
        with open(path, "r", encoding="utf-8-sig") as fh:
            return json.load(fh)
    except Exception:
        return None


def _coerce(root: Optional[str], raw: dict[str, Any]) -> dict[str, Any]:
    settings = default_settings(root)
    for key in KNOWN_KEYS:
        if key not in raw:
            continue
        value = raw[key]
        if key == "outputRoot" and isinstance(value, str) and value.strip():
            settings[key] = os.path.abspath(value)
        elif key in ("jvmHeapMb", "maxSourceBytes"):
            try:
                settings[key] = int(value)
            except (TypeError, ValueError):
                pass
        elif key == "keepIntermediate":
            settings[key] = bool(value)
    return settings


def load_settings(root: Optional[str] = None) -> dict[str, Any]:
    raw = _read_json(_settings_path(root))
    if not isinstance(raw, dict):
        return default_settings(root)
    return _coerce(root, raw)


def save_settings(root: Optional[str], settings: dict[str, Any]) -> dict[str, Any]:
    merged = _coerce(root, dict(settings or {}))
    path = _settings_path(root)
    ensure_dir(os.path.dirname(path))
    try:
        with open(path, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(merged, fh, indent=2, ensure_ascii=False)
            fh.write("\n")
    except OSError:
        pass
    return merged


def _recent_key(path: str) -> str:
    return os.path.normcase(os.path.abspath(path))


def _clean_recent(item: Any) -> Optional[dict[str, Any]]:
    if not isinstance(item, dict):
        return None
    path = item.get("path")
    if not isinstance(path, str) or not path.strip():
        return None
    path = os.path.abspath(path)
    name = item.get("name") or os.path.basename(path)
    return {
        "path": path,
        "name": str(name),
        "kind": str(item.get("kind") or "unknown"),
        "label": str(item.get("label") or "Unknown"),
        "at": int(item.get("at") or 0),
        "outDir": item.get("outDir") or None,
    }


def _dedupe(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    seen: set[str] = set()
    out: list[dict[str, Any]] = []
    for item in items:
        key = _recent_key(item["path"])
        if key in seen:
            continue
        seen.add(key)
        out.append(item)
        if len(out) >= MAX_RECENT:
            break
    return out


def load_recent(root: Optional[str] = None) -> list[dict[str, Any]]:
    raw = _read_json(_recent_path(root))
    if isinstance(raw, dict):
        raw = raw.get("items")
    if not isinstance(raw, list):
        return []
    cleaned = [c for c in (_clean_recent(item) for item in raw) if c]
    return _dedupe(cleaned)


def save_recent(root: Optional[str], items: list[Any]) -> list[dict[str, Any]]:
    cleaned = [c for c in (_clean_recent(item) for item in (items or [])) if c]
    result = _dedupe(sorted(cleaned, key=lambda i: -int(i.get("at") or 0)))
    path = _recent_path(root)
    ensure_dir(os.path.dirname(path))
    try:
        with open(path, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(result, fh, indent=2, ensure_ascii=False)
            fh.write("\n")
    except OSError:
        pass
    return result


def add_recent(
    root: Optional[str],
    path: str,
    name: Optional[str] = None,
    kind: str = "unknown",
    label: str = "Unknown",
    out_dir: Optional[str] = None,
) -> list[dict[str, Any]]:
    item = {
        "path": os.path.abspath(path),
        "name": name or os.path.basename(path),
        "kind": kind,
        "label": label,
        "at": timestamp(),
        "outDir": out_dir,
    }
    return save_recent(root, [item, *load_recent(root)])


def clear_recent(root: Optional[str] = None) -> list[dict[str, Any]]:
    return save_recent(root, [])


# ---------------------------------------------------------------------------
# analysis cache — input signature, manifest and lookup index
#
# The cache lets an unchanged target reuse the previous analysis directory
# instead of re-running the engines.  A signature captures the identity of the
# input (path, size, mtime, a cheap head+tail SHA-1 and, for folders, a digest
# over file count / total size / largest mtime).  The manifest stores that
# signature next to the settings that influenced the run, so a cache hit is
# only accepted when both still match.
# ---------------------------------------------------------------------------

CACHE_VERSION = 3
MANIFEST_NAME = "analysis.json"
CACHE_DIR_NAME = ".hfr-cache"
CACHE_INDEX_NAME = "index.json"
SIG_CHUNK = 64 * 1024
SIG_MAX_FILES = 50000
SIG_MAX_DEPTH = 24
MAX_CACHE_ENTRIES = 200
MAX_CACHE_SCAN = 300

SIG_FIELDS = (
    "version",
    "path",
    "isDir",
    "size",
    "mtimeNs",
    "sha1",
    "count",
    "totalSize",
    "mtimeMaxNs",
)


def _cache_key(path: str) -> str:
    return os.path.normcase(os.path.abspath(path))


def hash_file_sample(path: str, chunk: int = SIG_CHUNK) -> str:
    """SHA-1 over the head and tail chunks (whole file when it is small)."""
    try:
        size = os.path.getsize(path)
        digest = hashlib.sha1()
        with open(path, "rb") as fh:
            if size <= chunk * 2:
                digest.update(fh.read())
            else:
                digest.update(fh.read(chunk))
                fh.seek(size - chunk)
                digest.update(fh.read(chunk))
        return digest.hexdigest()
    except OSError:
        return ""


def file_signature(path: str) -> dict[str, Any]:
    try:
        info = os.stat(path)
    except OSError:
        return {}
    return {
        "version": CACHE_VERSION,
        "path": _cache_key(path),
        "isDir": False,
        "size": int(info.st_size),
        "mtimeNs": int(info.st_mtime_ns),
        "sha1": hash_file_sample(path),
        "count": 1,
        "totalSize": int(info.st_size),
        "mtimeMaxNs": int(info.st_mtime_ns),
    }


def dir_signature(path: str) -> dict[str, Any]:
    root = os.path.abspath(path)
    rows: list[tuple[str, int, int]] = []
    for file_path in walk(root, SIG_MAX_FILES, SIG_MAX_DEPTH):
        try:
            info = os.stat(file_path)
        except OSError:
            continue
        rel = os.path.relpath(file_path, root).replace("\\", "/")
        rows.append((rel, int(info.st_size), int(info.st_mtime_ns)))
    rows.sort()
    digest = hashlib.sha1()
    total = 0
    latest = 0
    for rel, size, mtime_ns in rows:
        digest.update((rel + "\0" + str(size) + "\0" + str(mtime_ns) + "\n").encode("utf-8", "replace"))
        total += size
        latest = max(latest, mtime_ns)
    return {
        "version": CACHE_VERSION,
        "path": _cache_key(root),
        "isDir": True,
        "size": total,
        "mtimeNs": latest,
        "sha1": digest.hexdigest(),
        "count": len(rows),
        "totalSize": total,
        "mtimeMaxNs": latest,
    }


def target_signature(path: str) -> dict[str, Any]:
    """Signature for a file target or a folder target (directory digest)."""
    full = os.path.abspath(path)
    if os.path.isdir(full):
        return dir_signature(full)
    return file_signature(full)


def signature_matches(left: Any, right: Any) -> bool:
    if not isinstance(left, dict) or not isinstance(right, dict):
        return False
    for name in SIG_FIELDS:
        if left.get(name) != right.get(name):
            return False
    return True


def engine_fingerprint(engines: Optional[list[Any]] = None) -> str:
    """Stable digest of which engines exist, their versions and availability."""
    rows: list[str] = []
    for engine in engines or []:
        rows.append(
            "|".join(
                (
                    str(getattr(engine, "slug", "") or ""),
                    str(getattr(engine, "version", "") or ""),
                    "1" if getattr(engine, "available", False) else "0",
                    str(getattr(engine, "builtAt", "") or ""),
                )
            )
        )
    rows.sort()
    return hashlib.sha1("\n".join(rows).encode("utf-8", "replace")).hexdigest()[:32]


def settings_signature(
    settings: Optional[dict[str, Any]],
    engines: Optional[list[Any]] = None,
    output_root: Optional[str] = None,
) -> dict[str, Any]:
    raw = dict(settings or {})
    root = output_root or raw.get("outputRoot") or ""
    try:
        heap = int(raw.get("jvmHeapMb") or 2048)
    except (TypeError, ValueError):
        heap = 2048
    try:
        max_source = int(raw.get("maxSourceBytes") or 1024 * 1024)
    except (TypeError, ValueError):
        max_source = 1024 * 1024
    return {
        "version": CACHE_VERSION,
        "jvmHeapMb": heap,
        "maxSourceBytes": max_source,
        "keepIntermediate": bool(raw.get("keepIntermediate", False)),
        "outputRoot": _cache_key(root) if root else "",
        "engines": engine_fingerprint(engines),
    }


def cache_dir(output_root: str) -> str:
    return os.path.join(os.path.abspath(output_root), CACHE_DIR_NAME)


def cache_index_path(output_root: str) -> str:
    return os.path.join(cache_dir(output_root), CACHE_INDEX_NAME)


def load_cache_index(output_root: str) -> dict[str, Any]:
    raw = _read_json(cache_index_path(output_root))
    if not isinstance(raw, dict):
        return {}
    entries = raw.get("entries")
    if not isinstance(entries, dict):
        return {}
    return {str(key): value for key, value in entries.items() if isinstance(value, dict)}


def save_cache_index(output_root: str, entries: dict[str, Any]) -> str:
    path = cache_index_path(output_root)
    ensure_dir(os.path.dirname(path))
    tmp = path + ".tmp"
    try:
        with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(
                {"version": CACHE_VERSION, "entries": entries},
                fh,
                indent=2,
                ensure_ascii=False,
            )
            fh.write("\n")
        os.replace(tmp, path)
    except OSError:
        pass
    return path


def manifest_path(out_dir: str) -> str:
    return os.path.join(out_dir, MANIFEST_NAME)


def write_analysis_manifest(
    out_dir: str,
    signature: dict[str, Any],
    settings_sig: dict[str, Any],
    analysis: dict[str, Any],
) -> str:
    payload = {
        "version": CACHE_VERSION,
        "outDir": os.path.abspath(out_dir),
        "signature": signature,
        "settings": settings_sig,
        "analysis": analysis,
        "writtenAt": timestamp(),
    }
    path = manifest_path(out_dir)
    ensure_dir(out_dir)
    tmp = path + ".tmp"
    try:
        with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(payload, fh, indent=2, ensure_ascii=False)
            fh.write("\n")
        os.replace(tmp, path)
    except OSError:
        pass
    return path


def read_analysis_manifest(out_dir: str) -> Optional[dict[str, Any]]:
    raw = _read_json(manifest_path(out_dir))
    if not isinstance(raw, dict):
        return None
    if raw.get("version") != CACHE_VERSION:
        return None
    if not isinstance(raw.get("analysis"), dict):
        return None
    return raw


def _valid_manifest(
    out_dir: str,
    signature: dict[str, Any],
    settings_sig: dict[str, Any],
) -> Optional[dict[str, Any]]:
    if not os.path.isdir(out_dir):
        return None
    manifest = read_analysis_manifest(out_dir)
    if not manifest:
        return None
    if not signature_matches(manifest.get("signature"), signature):
        return None
    if manifest.get("settings") != settings_sig:
        return None
    analysis = manifest.get("analysis") or {}
    if analysis.get("status") != "done":
        return None
    manifest.setdefault("outDir", os.path.abspath(out_dir))
    return manifest


def lookup_cached_analysis(
    output_root: str,
    signature: dict[str, Any],
    settings_sig: dict[str, Any],
) -> Optional[dict[str, Any]]:
    """Return the stored manifest when an equivalent previous run exists."""
    if not signature or not signature.get("path"):
        return None
    key = str(signature["path"])
    entry = load_cache_index(output_root).get(key)
    if entry:
        out_dir = str(entry.get("outDir") or "")
        if out_dir:
            manifest = _valid_manifest(out_dir, signature, settings_sig)
            if manifest:
                return manifest
    # Index miss or stale entry: fall back to scanning the analysis folders so
    # a deleted index does not force a full re-analysis.
    try:
        names = os.listdir(output_root)
    except OSError:
        return None
    candidates: list[tuple[float, str]] = []
    for name in names:
        if name.startswith("."):
            continue
        candidate = os.path.join(output_root, name)
        if not os.path.isdir(candidate):
            continue
        try:
            candidates.append((os.path.getmtime(candidate), candidate))
        except OSError:
            continue
    candidates.sort(reverse=True)
    for _, candidate in candidates[:MAX_CACHE_SCAN]:
        manifest = _valid_manifest(candidate, signature, settings_sig)
        if manifest:
            return manifest
    return None


def remember_cached_analysis(
    output_root: str,
    signature: dict[str, Any],
    settings_sig: dict[str, Any],
    out_dir: str,
) -> dict[str, Any]:
    entries = load_cache_index(output_root)
    key = str((signature or {}).get("path") or "")
    if not key:
        return entries
    entries[key] = {
        "outDir": os.path.abspath(out_dir),
        "at": timestamp(),
        "sha1": str((signature or {}).get("sha1") or ""),
        "settings": str(settings_sig.get("engines") or ""),
    }
    if len(entries) > MAX_CACHE_ENTRIES:
        ordered = sorted(entries.items(), key=lambda item: -int((item[1] or {}).get("at") or 0))
        entries = dict(ordered[:MAX_CACHE_ENTRIES])
    save_cache_index(output_root, entries)
    return entries


def forget_cached_analysis(output_root: str, out_dir: str) -> dict[str, Any]:
    """Drop every index entry pointing at out_dir (used by cache pruning)."""
    entries = load_cache_index(output_root)
    target = _cache_key(out_dir)
    for key in [k for k, v in entries.items() if _cache_key(str(v.get("outDir") or "")) == target]:
        del entries[key]
    save_cache_index(output_root, entries)
    return entries
