"""Plain data models shared by the HFRCraft analysis core and the Qt bridge.

Every model mirrors the legacy Electron types (src/main/types.ts) field for field
so the QML translation map keeps working.  Attributes intentionally use the
legacy camelCase names; to_dict() produces the exact JSON shape the bridge
exposes to QML.
"""

from __future__ import annotations

from dataclasses import dataclass, field, fields
from typing import Any, Optional


def _plain(value: Any) -> Any:
    """Recursively convert dataclasses into JSON-friendly containers."""
    if isinstance(value, list):
        return [_plain(v) for v in value]
    if isinstance(value, tuple):
        return [_plain(v) for v in value]
    if isinstance(value, dict):
        return {k: _plain(v) for k, v in value.items()}
    if hasattr(value, "__dataclass_fields__"):
        out: dict[str, Any] = {}
        for f in fields(value):
            v = getattr(value, f.name)
            if v is None:
                # TypeScript omitted undefined fields; keep the payload clean.
                continue
            out[f.name] = _plain(v)
        return out
    return value


class _Model:
    def to_dict(self) -> dict[str, Any]:
        return _plain(self)


@dataclass
class EngineSmoke:
    ok: bool = True
    detail: Optional[str] = None


@dataclass
class Engine(_Model):
    slug: str = ""
    name: str = ""
    category: str = "generic"
    version: str = "unknown"
    builtFromSource: bool = False
    runtime: str = "exe"
    capabilities: list[str] = field(default_factory=list)
    dir: str = ""
    available: bool = False
    source: Optional[str] = None
    ref: Optional[str] = None
    builtAt: Optional[str] = None
    entry: Optional[str] = None
    mainClass: Optional[str] = None
    module: Optional[str] = None
    entryCli: Optional[list[str]] = None
    smoke: Optional[dict[str, Any]] = None
    notes: Optional[str] = None
    entryAbs: Optional[str] = None
    cp: Optional[list[str]] = None


@dataclass
class Detection(_Model):
    kind: str = "unknown"
    label: str = "Unknown"
    confidence: float = 0.0
    evidence: list[str] = field(default_factory=list)


@dataclass
class Step(_Model):
    id: str = ""
    title: str = ""
    engine: Optional[str] = None
    status: str = "pending"
    detail: Optional[str] = None
    startedAt: Optional[int] = None
    finishedAt: Optional[int] = None


@dataclass
class Artifact(_Model):
    id: str = ""
    kind: str = "report"
    label: str = ""
    path: str = ""
    isFile: Optional[bool] = None
    language: Optional[str] = None
    fileCount: Optional[int] = None
    note: Optional[str] = None


@dataclass
class Analysis(_Model):
    id: str = ""
    input: str = ""
    name: str = ""
    isDir: bool = False
    size: int = 0
    detection: Detection = field(default_factory=Detection)
    detections: list[Detection] = field(default_factory=list)
    enginePlan: list[str] = field(default_factory=list)
    steps: list[Step] = field(default_factory=list)
    artifacts: list[Artifact] = field(default_factory=list)
    meta: dict[str, str] = field(default_factory=dict)
    status: str = "detecting"
    error: Optional[str] = None
    startedAt: int = 0
    finishedAt: Optional[int] = None
    outDir: str = ""
    logCount: int = 0
    # True when the analysis was restored from the on-disk cache instead of
    # re-running the engines (same input signature + same settings).
    cached: bool = False
    cachedAt: Optional[int] = None


@dataclass
class RecentItem(_Model):
    path: str = ""
    name: str = ""
    kind: str = "unknown"
    label: str = "Unknown"
    at: int = 0
    outDir: Optional[str] = None


@dataclass
class Settings(_Model):
    outputRoot: str = ""
    jvmHeapMb: int = 2048
    maxSourceBytes: int = 1024 * 1024
    keepIntermediate: bool = False

    @classmethod
    def from_dict(cls, data: Optional[dict[str, Any]]) -> "Settings":
        data = data or {}
        return cls(
            outputRoot=str(data.get("outputRoot") or ""),
            jvmHeapMb=int(data.get("jvmHeapMb") or 2048),
            maxSourceBytes=int(data.get("maxSourceBytes") or 1024 * 1024),
            keepIntermediate=bool(data.get("keepIntermediate", False)),
        )


@dataclass
class AppInfo(_Model):
    name: str = "HFRCraft"
    version: str = "0.1.0"
    root: str = ""
    packaged: bool = False
    engines: list[Engine] = field(default_factory=list)
    settings: dict[str, Any] = field(default_factory=dict)
    recent: list[RecentItem] = field(default_factory=list)
    runtime: dict[str, Any] = field(default_factory=dict)


@dataclass
class TreeNode(_Model):
    name: str = ""
    path: str = ""
    dir: bool = False
    size: Optional[int] = None
    children: Optional[list["TreeNode"]] = None
