"""Unreal Engine 5 IoStore (.utoc/.ucas) inventory helpers.

IoStore containers are Oodle-compressed blobs: listing their payload needs the
Oodle runtime, which is not redistributable.  What we *can* do offline is read
the table of contents magic/version and recover the asset-path string table the
cooker wrote into the .utoc, which is enough to tell a user what a game ships.
"""

from __future__ import annotations

import os
import struct
from typing import Any

IOSTORE_MAGIC = b"-==--==--==--==-"
TOC_MAGIC = "Toc"
UCAS_MAGIC = "Ucas"

EXT_HINTS = (
    ".uasset",
    ".umap",
    ".ubulk",
    ".uexp",
    ".upk",
    ".uplugin",
    ".upluginmanifest",
    ".ini",
    ".locres",
    ".json",
    ".csv",
)


def is_iostore(path: str) -> bool:
    try:
        with open(path, "rb") as fh:
            return fh.read(16)[:16] == IOSTORE_MAGIC
    except OSError:
        return False


def read_header(path: str) -> dict[str, Any]:
    """Parse the fixed part of FIoStoreTocHeader without trusting layout guesses."""
    info: dict[str, Any] = {"path": os.path.abspath(path), "size": 0, "magic": "", "version": None, "headerSize": None, "entryCount": None}
    try:
        info["size"] = os.path.getsize(path)
        with open(path, "rb") as fh:
            head = fh.read(64)
    except OSError as exc:
        info["error"] = str(exc)
        return info
    if len(head) < 24:
        info["error"] = "file shorter than an IoStore header"
        return info
    info["magic"] = head[:16].decode("ascii", "replace")
    if head[:16] != IOSTORE_MAGIC:
        info["role"] = "payload"
        info["version"] = None
        return info
    version = head[16]
    info["version"] = version
    # UE5 writes: magic[16], version u8, reserved u8, pad u16, headerSize u32,
    # tocEntryCount u32, compressedBlockEntryCount u32 ...
    header_size = struct.unpack_from("<I", head, 20)[0]
    if 32 <= header_size <= 4096:
        info["headerSize"] = header_size
        entry_count = struct.unpack_from("<I", head, 24)[0]
        if entry_count < 10_000_000:
            info["entryCount"] = entry_count
        block_count = struct.unpack_from("<I", head, 28)[0]
        if block_count < 50_000_000:
            info["blockCount"] = block_count
    return info


def read_strings(path: str, limit: int = 8 * 1024 * 1024, max_strings: int = 200_000) -> list[str]:
    """Recover length-prefixed ASCII names (UE FString layout) from a container."""
    out: list[str] = []
    try:
        with open(path, "rb") as fh:
            data = fh.read(limit)
    except OSError:
        return out
    pos = 0
    size = len(data)
    while pos + 4 <= size and len(out) < max_strings:
        n = struct.unpack_from("<i", data, pos)[0]
        if 2 <= n <= 512 and pos + 4 + n <= size:
            raw = data[pos + 4 : pos + 4 + n - 1]
            if raw and all(32 <= b < 127 for b in raw):
                out.append(raw.decode("ascii"))
                pos += 4 + n
                continue
        pos += 1
    return out


def inventory(path: str) -> dict[str, Any]:
    """Summarise one .utoc/.ucas: header, asset names, extension histogram."""
    info = read_header(path)
    strings = read_strings(path)
    seen: dict[str, None] = {}
    for name in strings:
        seen.setdefault(name, None)
    names = sorted(seen)
    assets = [n for n in names if n.lower().endswith(EXT_HINTS)]
    dirs = [n for n in names if not n.lower().endswith(EXT_HINTS) and ("/" not in n and "\\" not in n)]
    histogram: dict[str, int] = {}
    for name in names:
        ext = os.path.splitext(name)[1].lower() or "(no ext)"
        histogram[ext] = histogram.get(ext, 0) + 1
    sibling = _sibling_utoc(path)
    if sibling:
        try:
            sib_names = sorted({n for n in read_strings(sibling) if n.lower().endswith(EXT_HINTS)})
            assets = sorted(set(assets) | set(sib_names))
        except OSError:
            pass
    info.update(
        {
            "strings": len(names),
            "assets": assets,
            "directories": dirs,
            "histogram": dict(sorted(histogram.items(), key=lambda kv: -kv[1])),
            "sibling": sibling,
        }
    )
    return info


def _sibling_utoc(path: str) -> str | None:
    base, ext = os.path.splitext(path)
    if ext.lower() == ".utoc":
        return None
    for candidate in (base + ".utoc",):
        if os.path.isfile(candidate):
            return candidate
    return None


def render_report(path: str, info: dict[str, Any]) -> str:
    lines = ["# IoStore 资源清单", ""]
    lines.append("- 文件: " + info.get("path", path))
    lines.append("- 大小: " + f"{info.get('size', 0):,} 字节")
    lines.append("- 容器魔数: " + str(info.get("magic", "")))
    if info.get("role") == "payload":
        lines.append("- 类型: IoStore 数据块（无 TOC 头，内容由同名 .utoc 索引）")
    else:
        lines.append("- TOC 版本: " + str(info.get("version")))
    if info.get("headerSize") is not None:
        lines.append("- 头部大小: " + f"{info['headerSize']:,} 字节")
    if info.get("entryCount") is not None:
        lines.append("- TOC 条目数: " + f"{info['entryCount']:,}")
    if info.get("blockCount") is not None:
        lines.append("- 压缩块数: " + f"{info['blockCount']:,}")
    if info.get("sibling"):
        lines.append("- 关联 TOC: " + info["sibling"])
    lines.append("- 可读名称: " + f"{info.get('strings', 0):,}")
    lines.append("")
    hist = info.get("histogram") or {}
    if hist:
        lines.append("## 扩展名分布")
        lines.append("")
        for ext, count in list(hist.items())[:20]:
            lines.append(f"- {ext}: {count:,}")
        lines.append("")
    assets = info.get("assets") or []
    if assets:
        lines.append("## 资源路径")
        lines.append("")
        lines.extend(assets[:5000])
        if len(assets) > 5000:
            lines.append(f"... 其余 {len(assets) - 5000:,} 条省略")
        lines.append("")
    dirs = info.get("directories") or []
    if dirs:
        lines.append("## 目录 / 名称")
        lines.append("")
        lines.extend(dirs[:2000])
    return "\n".join(lines) + "\n"
