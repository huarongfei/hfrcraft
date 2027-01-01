"""游戏包媒体解包模块（纯 Python 3.12，不 import Qt）。

职责
----
把游戏包（或任意目录）里的音频 / 文本 / 图片 / 视频 / 字体 / 数据文件
分类、抽取、归档，并生成中文 Markdown 报告与 JSON 清单。

主入口
------
scan(sources, outdir, cancel=None, log=None, max_files=20000,
     max_file_bytes=536870912, max_total_bytes=4294967296, budget_s=600) -> dict

辅助 API
--------
classify(path)        -> "audio" | "text" | "images" | "video" | "fonts" | "data" | None
find_riff_waves(path) -> 内嵌 RIFF/WAVE 段列表 [{"offset": int, "size": int}, ...]
wav_info(path)        -> {"sampleRate", "channels", "bits", "seconds"} | None

设计约束
--------
* 只依赖标准库；Pillow 为可选依赖（仅用于 DDS/TGA -> PNG）。
* RIFF 扫描按 8MB 分块滑动（块间重叠 3 字节），绝不一次性读入超大文件。
* 取消（threading.Event 风格对象）与预算（时间 / 总字节）在每处理一个文件前检查。
* 所有日志都通过 log 回调输出，模块内部不调用 print。
"""

from __future__ import annotations

import json
import os
import re
import shutil
import struct
import time
from typing import Any, Callable, Iterable, Optional

try:  # Pillow 可选：DDS/TGA -> PNG
    from PIL import Image as _PILImage  # type: ignore
except Exception:  # pragma: no cover - 取决于运行环境
    _PILImage = None

HAS_PILLOW = _PILImage is not None

__all__ = [
    "scan",
    "wav_info",
    "find_riff_waves",
    "classify",
    "HAS_PILLOW",
    "CATEGORIES",
    "CATEGORY_DIRS",
]

CATEGORIES = ("audio", "text", "images", "video", "fonts", "data")

CATEGORY_DIRS = {
    "audio": "audio",
    "text": "text",
    "images": "images",
    "video": "video",
    "fonts": "fonts",
    "data": "data",
}

CATEGORY_LABELS = {
    "audio": "音频",
    "text": "文本",
    "images": "图片",
    "video": "视频",
    "fonts": "字体",
    "data": "数据（仅统计）",
}

AUDIO_EXTS = frozenset(
    {
        ".wav", ".ogg", ".mp3", ".flac", ".opus", ".m4a", ".aac", ".wem",
        ".bnk", ".fsb", ".xwb", ".xma", ".at9", ".adx", ".hca", ".awb",
        ".acb", ".bgm", ".sab", ".wav.bytes",
    }
)

TEXT_EXTS = frozenset(
    {
        ".txt", ".csv", ".tsv", ".json", ".xml", ".ini", ".cfg", ".conf",
        ".po", ".pot", ".lang", ".locres", ".locmeta", ".strings", ".resx",
        ".srt", ".vtt", ".ass", ".lua", ".yaml", ".yml", ".md", ".html",
        ".htm", ".json5", ".ts",
    }
)

IMAGE_EXTS = frozenset(
    {
        ".png", ".jpg", ".jpeg", ".bmp", ".tga", ".dds", ".ktx", ".ktx2",
        ".webp", ".gif", ".psd", ".tif", ".tiff", ".exr",
    }
)

VIDEO_EXTS = frozenset(
    {".usm", ".bk2", ".mp4", ".webm", ".avi", ".bik", ".m4v", ".wmv", ".ivf", ".mov"}
)

FONT_EXTS = frozenset({".ttf", ".otf", ".woff", ".woff2", ".fnt"})

# DATA 只在报告 / 清单里计数，不复制；不含 .pak/.zip/.7z
DATA_EXTS = frozenset({".bin", ".dat", ".sav", ".profile", ".db", ".sqlite"})

# 需要额外扫描内嵌 RIFF/WAVE 的音频容器
CONTAINER_AUDIO_EXTS = frozenset({".bnk", ".fsb", ".wem", ".xwb", ".awb", ".acb"})

# 输出时额外追加 .txt 的文本扩展名
TEXT_APPEND_TXT_EXTS = frozenset({".locres", ".locmeta", ".resx", ".strings"})

# 需要额外抽取 UTF-16LE / ASCII 字符串的文本扩展名
LOCSTRINGS_EXTS = frozenset({".locres"})

# UE 本地化文件通常是无 BOM 的 UTF-16LE
UNREAL_TEXT_EXTS = frozenset({".locres", ".locmeta"})

NOISE_DIRS = frozenset({".git", ".svn", "node_modules", "__pycache__", ".hfr-cache"})

TEXT_READ_LIMIT = 4 * 1024 * 1024
TEXT_REPLACE_LIMIT = 0.05
MIN_WAVE_SEGMENT = 16
MAX_WAVE_SEGMENT = 64 * 1024 * 1024
SCAN_CHUNK = 8 * 1024 * 1024
CHECK_EVERY = 200
TOP_N = 20
RAW_FALLBACK_NOTE = "需要 fsbext / vgmstream"


# ---------------------------------------------------------------------------
# 分类
# ---------------------------------------------------------------------------


def _extension(path: str) -> str:
    """返回小写扩展名，特殊处理 .wav.bytes 这类复合扩展名。"""
    name = os.path.basename(path).lower()
    if name.endswith(".wav.bytes"):
        return ".wav.bytes"
    return os.path.splitext(name)[1]


def classify(path: str) -> Optional[str]:
    """按扩展名判断类别；未知返回 None。TEXT 优先于 DATA。"""
    name = os.path.basename(path).lower()
    if not name:
        return None
    if name.endswith(".wav.bytes"):
        return "audio"
    ext = os.path.splitext(name)[1]
    if ext in AUDIO_EXTS:
        return "audio"
    if ext in TEXT_EXTS:
        return "text"
    if ext in IMAGE_EXTS:
        return "images"
    if ext in VIDEO_EXTS:
        return "video"
    if ext in FONT_EXTS:
        return "fonts"
    if ext in DATA_EXTS:
        return "data"
    return None


# ---------------------------------------------------------------------------
# WAV 解析 / RIFF 扫描
# ---------------------------------------------------------------------------


def wav_info(path: str) -> Optional[dict]:
    """解析 RIFF/WAVE 头，返回 {sampleRate, channels, bits, seconds} 或 None。"""
    try:
        total = os.path.getsize(path)
    except OSError:
        return None
    if total < 44:
        return None
    try:
        with open(path, "rb") as fh:
            head = fh.read(12)
            if len(head) < 12 or head[:4] != b"RIFF" or head[8:12] != b"WAVE":
                return None
            pos = 12
            fmt: Optional[tuple[int, int, int]] = None
            data_size: Optional[int] = None
            guard = 0
            while pos + 8 <= total and guard < 512:
                guard += 1
                fh.seek(pos)
                header = fh.read(8)
                if len(header) < 8:
                    break
                chunk_id = header[:4]
                chunk_size = struct.unpack("<I", header[4:8])[0]
                body = pos + 8
                if chunk_id == b"fmt ":
                    raw = fh.read(min(chunk_size, 40)) if chunk_size else b""
                    if len(raw) >= 16:
                        _audio_format, channels, rate, _byte_rate, _block, bits = struct.unpack(
                            "<HHIIHH", raw[:16]
                        )
                        fmt = (int(channels), int(rate), int(bits))
                elif chunk_id == b"data":
                    if chunk_size == 0:
                        chunk_size = max(0, total - body)
                    data_size = min(int(chunk_size), max(0, total - body))
                    if fmt is not None:
                        break
                pos = body + int(chunk_size) + (int(chunk_size) & 1)
            if fmt is None or data_size is None:
                return None
            channels, rate, bits = fmt
            block_align = channels * (bits // 8)
            if block_align <= 0 or rate <= 0:
                return None
            seconds = data_size / float(block_align) / float(rate)
            return {
                "sampleRate": rate,
                "channels": channels,
                "bits": bits,
                "seconds": round(seconds, 4),
            }
    except (OSError, struct.error, ValueError):
        return None


def _riff_total_size(buf: bytes, offset: int) -> Optional[int]:
    """返回 offset 处 RIFF/WAVE 的总字节数；None 表示数据不足，-1 表示非法。"""
    if len(buf) - offset < 12:
        return None
    if buf[offset:offset + 4] != b"RIFF":
        return -1
    if buf[offset + 8:offset + 12] != b"WAVE":
        return -1
    return struct.unpack_from("<I", buf, offset + 4)[0] + 8


def find_riff_waves(
    path: str,
    min_size: int = MIN_WAVE_SEGMENT,
    max_size: int = MAX_WAVE_SEGMENT,
    chunk_size: int = SCAN_CHUNK,
) -> list[dict]:
    """扫描文件里的内嵌 RIFF/WAVE 块（8MB 分块 + 3 字节重叠）。

    返回 [{"offset": int, "size": int}, ...]；不把整段音频读入内存。
    大小限制默认 16 字节 ~ 64MB。
    """
    hits: list[dict] = []
    try:
        total = os.path.getsize(path)
    except OSError:
        return hits
    if total < max(12, min_size):
        return hits
    chunk_size = max(4096, int(chunk_size))
    try:
        fh = open(path, "rb")
    except OSError:
        return hits
    with fh:
        base = 0
        carry = b""
        while True:
            block = fh.read(chunk_size)
            eof = not block
            buf = carry + block
            if not buf:
                break
            index = 0
            pending = -1
            while True:
                hit = buf.find(b"RIFF", index)
                if hit < 0:
                    break
                size = _riff_total_size(buf, hit)
                if size is None:
                    pending = hit
                    break
                if min_size <= size <= max_size and base + hit + size <= total:
                    hits.append({"offset": base + hit, "size": size})
                    index = hit + size
                else:
                    index = hit + 4
            if pending >= 0 and not eof:
                new_carry = buf[pending:]
            else:
                new_carry = buf[-3:] if len(buf) >= 3 else buf
            base += len(buf) - len(new_carry)
            carry = new_carry
            if eof:
                break
    return hits


# ---------------------------------------------------------------------------
# 小工具
# ---------------------------------------------------------------------------


def _human(size: Any) -> str:
    try:
        value = float(size)
    except (TypeError, ValueError):
        value = 0.0
    if value <= 0:
        return "0 B"
    units = ("B", "KB", "MB", "GB", "TB")
    index = 0
    while value >= 1024.0 and index < len(units) - 1:
        value /= 1024.0
        index += 1
    if index == 0:
        return f"{int(value)} B"
    return f"{value:.1f} {units[index]}"


def _preview(text: str, limit: int = 80) -> str:
    flat = re.sub(r"[\x00-\x1f\x7f]+", " ", text or "")
    flat = re.sub(r"\s+", " ", flat).strip()
    return flat[:limit]


def _cell(value: Any) -> str:
    text = str(value).replace("\r", " ").replace("\n", " ")
    text = text.replace("|", "\\|")
    if len(text) > 200:
        text = text[:197] + "..."
    return text


def _flatten(rel: str) -> str:
    """把相对路径压成单层文件名（/ 与反斜杠换成 _）。"""
    flat = str(rel).replace("\\", "_").replace("/", "_")
    flat = re.sub(r'[:*?"<>|\x00-\x1f]', "_", flat)
    flat = flat.strip(" .")
    if not flat:
        flat = "file"
    stem, ext = os.path.splitext(flat)
    if len(stem) > 150:
        stem = stem[:150]
    if len(ext) > 32:
        ext = ext[:32]
    return stem + ext


def _safe_name(name: str) -> str:
    safe = _flatten(name)
    return safe or "file"


def _is_noise_dir(name: str) -> bool:
    return name.startswith(".") or name.lower() in NOISE_DIRS


def _is_inside(path: str, root: str) -> bool:
    try:
        path_abs = os.path.abspath(path)
        root_abs = os.path.abspath(root)
        return os.path.commonpath([path_abs, root_abs]) == root_abs
    except (ValueError, OSError):
        return False


def _iter_source_files(sources: Iterable[str]):
    """产出 (文件路径, 该文件的来源根目录)；跳过隐藏/噪音目录。"""
    for src in sources:
        try:
            is_file = os.path.isfile(src)
            is_dir = os.path.isdir(src)
        except OSError:
            continue
        if is_file:
            yield src, os.path.dirname(src)
        elif is_dir:
            for dirpath, dirnames, filenames in os.walk(
                src, followlinks=False, onerror=lambda _e: None
            ):
                dirnames[:] = sorted(d for d in dirnames if not _is_noise_dir(d))
                for name in sorted(filenames):
                    full = os.path.join(dirpath, name)
                    try:
                        if not os.path.isfile(full):
                            continue
                    except OSError:
                        continue
                    yield full, src


def _copy_file(src: str, dst: str) -> None:
    with open(src, "rb") as source, open(dst, "wb") as target:
        shutil.copyfileobj(source, target, 1024 * 1024)


def _copy_range(src: str, offset: int, size: int, dst: str) -> None:
    with open(src, "rb") as source:
        source.seek(max(0, int(offset)))
        remaining = max(0, int(size))
        with open(dst, "wb") as target:
            while remaining > 0:
                block = source.read(min(1024 * 1024, remaining))
                if not block:
                    break
                target.write(block)
                remaining -= len(block)


def _write_text_file(path: str, text: str) -> None:
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)


# ---------------------------------------------------------------------------
# 文本解码
# ---------------------------------------------------------------------------


def _utf16_hint(data: bytes) -> Optional[str]:
    sample = data[: 65536]
    if len(sample) < 8 or len(sample) % 2:
        return None
    even_nul = sample[0::2].count(0)
    odd_nul = sample[1::2].count(0)
    total = float(len(sample))
    if odd_nul > even_nul * 2 and odd_nul / total >= 0.20:
        return "utf-16-le"
    if even_nul > odd_nul * 2 and even_nul / total >= 0.20:
        return "utf-16-be"
    if (even_nul + odd_nul) / total >= 0.20:
        return "utf-16-le"
    return None


def _decode_score(text: str, codec: str) -> float:
    if not text:
        return 0.0
    bad = text.count("\ufffd")
    if codec == "utf-8":
        bad += text.count("\x00")
    return bad / float(len(text))


def _decode_text(data: bytes, ext: str) -> Optional[tuple[str, str]]:
    """按 BOM 优先、UTF-16 猜测、UTF-8 的顺序解码；替换率 >5% 视为二进制。"""
    candidates: list[tuple[str, str]] = []
    if data.startswith(b"\xef\xbb\xbf"):
        candidates.append(("utf-8-sig", "utf-8-sig"))
    elif data.startswith(b"\xff\xfe"):
        candidates.append(("utf-16-le", "utf-16-le"))
    elif data.startswith(b"\xfe\xff"):
        candidates.append(("utf-16-be", "utf-16-be"))
    if not candidates:
        hint = _utf16_hint(data)
        if hint:
            candidates.append((hint, hint))
        if ext in UNREAL_TEXT_EXTS and not any(codec == "utf-16-le" for codec, _ in candidates):
            candidates.append(("utf-16-le", "utf-16-le"))
        candidates.append(("utf-8", "utf-8"))
    for codec, label in candidates:
        try:
            text = data.decode(codec, "replace")
        except (UnicodeDecodeError, LookupError):
            continue
        if _decode_score(text, codec) <= TEXT_REPLACE_LIMIT:
            return text.replace("\x00", ""), label
    return None


_VISIBLE_RUN = re.compile(r"[^\x00-\x1f\ufffd]{4,}")
_ASCII_RUN = re.compile(rb"[\x20-\x7e]{4,}")


def _locres_strings(data: bytes) -> list[str]:
    """从 .locres 原始字节里抽 UTF-16LE 与 ASCII 可见字符串（长度 >= 4）。"""
    found: list[str] = []
    seen: set[str] = set()
    try:
        decoded = data.decode("utf-16-le", "replace")
    except Exception:
        decoded = ""
    for match in _VISIBLE_RUN.finditer(decoded):
        value = match.group().strip()
        if len(value) >= 4 and value not in seen:
            seen.add(value)
            found.append(value)
    for match in _ASCII_RUN.finditer(data):
        value = match.group().decode("ascii", "ignore").strip()
        if len(value) >= 4 and value not in seen:
            seen.add(value)
            found.append(value)
    return found


# ---------------------------------------------------------------------------
# 文件名去重
# ---------------------------------------------------------------------------


class _NameAllocator:
    def __init__(self, directory: str) -> None:
        self.directory = directory
        self.used: set[str] = set()

    def allocate(self, filename: str) -> str:
        safe = _safe_name(filename)
        stem, ext = os.path.splitext(safe)
        candidate = safe
        counter = 2
        while candidate.lower() in self.used or os.path.exists(
            os.path.join(self.directory, candidate)
        ):
            candidate = f"{stem}_{counter}{ext}"
            counter += 1
            if counter > 9999:
                candidate = f"{stem}_{int(time.time() * 1000)}{ext}"
                break
        self.used.add(candidate.lower())
        return os.path.join(self.directory, candidate)


# ---------------------------------------------------------------------------
# 扫描器
# ---------------------------------------------------------------------------


class _Scanner:
    def __init__(
        self,
        sources: list[str],
        outdir: str,
        cancel: Any,
        log: Optional[Callable[[str], None]],
        max_files: int,
        max_file_bytes: int,
        max_total_bytes: int,
        budget_s: Optional[float],
    ) -> None:
        self.sources = sources
        self.outdir = outdir
        self.cancel = cancel
        self._log_fn = log
        self.max_files = max(1, int(max_files))
        self.max_file_bytes = max(0, int(max_file_bytes))
        self.max_total_bytes = max(0, int(max_total_bytes))
        self.budget_s = None if budget_s is None else max(0.0, float(budget_s))
        self.started = time.monotonic()

        self.counts = {cat: 0 for cat in CATEGORIES}
        self.bytes = {cat: 0 for cat in CATEGORIES}
        self.top: dict[str, list[dict]] = {cat: [] for cat in CATEGORIES}
        self.audio: list[dict] = []
        self.text: list[dict] = []
        self.notes: list[str] = []
        self.skipped = 0
        self.truncated = False
        self.out_bytes = 0

        self.dirs: dict[str, str] = {}
        self._allocators: dict[str, _NameAllocator] = {}
        self._started_categories: set[str] = set()

    # -- 基础 ----------------------------------------------------------

    def _log(self, message: str) -> None:
        if not self._log_fn:
            return
        try:
            self._log_fn(message)
        except Exception:
            pass

    def _note(self, message: str) -> None:
        if message in self.notes:
            return
        if len(self.notes) < 500:
            self.notes.append(message)

    def _cancelled(self) -> bool:
        if self.cancel is None:
            return False
        try:
            return bool(self.cancel.is_set())
        except Exception:
            return False

    def _halt(self) -> bool:
        if self._cancelled():
            self.truncated = True
            self._note("用户取消：扫描提前停止")
            self._log("[gamescan] 收到取消请求，提前停止")
            return True
        if self.budget_s is not None and (time.monotonic() - self.started) > self.budget_s:
            self.truncated = True
            self._note(f"超过时间预算 {self.budget_s:g}s：扫描提前停止")
            self._log(f"[gamescan] 超过时间预算 {self.budget_s:g}s，提前停止")
            return True
        return False

    def files(self) -> int:
        return sum(self.counts.values())

    def _prepare_dirs(self) -> None:
        for cat in CATEGORIES:
            directory = os.path.join(self.outdir, CATEGORY_DIRS[cat])
            os.makedirs(directory, exist_ok=True)
            self.dirs[cat] = directory
        self.dirs["images_raw"] = os.path.join(self.dirs["images"], "raw")
        os.makedirs(self.dirs["images_raw"], exist_ok=True)

    def _allocator(self, key: str) -> _NameAllocator:
        allocator = self._allocators.get(key)
        if allocator is None:
            allocator = _NameAllocator(self.dirs[key])
            self._allocators[key] = allocator
        return allocator

    def _out_rel(self, dst: str) -> str:
        try:
            return os.path.relpath(dst, self.outdir).replace(os.sep, "/")
        except ValueError:
            return os.path.basename(dst)

    def _rel(self, path: str, root: str) -> str:
        try:
            rel = os.path.relpath(path, root)
        except ValueError:
            rel = os.path.basename(path)
        if rel.startswith(".."):
            rel = os.path.basename(path)
        return rel

    def _record(self, cat: str, name: str, source: str, size: int) -> None:
        self.top[cat].append({"name": name, "source": source, "bytes": int(size)})

    # -- 主流程 --------------------------------------------------------

    def run(self) -> dict:
        self._prepare_dirs()
        self._log(f"[gamescan] 开始扫描：{len(self.sources)} 个来源 -> {self.outdir}")
        for src in self.sources:
            try:
                if not os.path.exists(src):
                    self._note(f"来源不存在：{src}")
                    self._log(f"[gamescan] 来源不存在：{src}")
            except OSError:
                pass

        seen = 0
        # 取消 / 时间预算在每个文件上检查（严于每 200 个文件一次的要求）；
        # 进度日志每 CHECK_EVERY 个文件输出一次。
        for path, root in _iter_source_files(self.sources):
            if self._halt():
                break
            if _is_inside(path, self.outdir):
                continue
            cat = classify(path)
            if cat is None:
                continue
            if seen >= self.max_files:
                self.truncated = True
                self.skipped += 1
                if self.skipped > self.max_files * 3:
                    self._note(f"达到 max_files 上限（{self.max_files}），剩余文件未继续统计")
                    break
                continue
            seen += 1
            if seen % CHECK_EVERY == 0:
                self._log(f"[gamescan] 进度：已处理 {seen} 个候选文件")
            if cat not in self._started_categories:
                self._started_categories.add(cat)
                self._log(f"[{cat}] 开始处理")

            try:
                size = os.path.getsize(path)
            except OSError as exc:
                self.skipped += 1
                self._log(f"[{cat}] 无法读取大小 {path}: {exc}")
                continue

            if cat == "data":
                self.counts["data"] += 1
                self.bytes["data"] += size
                self._record("data", self._rel(path, root), path, size)
                continue

            if size > self.max_file_bytes:
                self.skipped += 1
                self._log(f"[{cat}] 跳过超大文件 {path}（{size} > {self.max_file_bytes} 字节）")
                self._note(f"跳过超大文件：{self._rel(path, root)}（{_human(size)}）")
                continue

            if self.out_bytes + size > self.max_total_bytes:
                self.truncated = True
                self._note(f"达到总字节上限 {self.max_total_bytes}：扫描提前停止")
                self._log(f"[gamescan] 达到总字节上限 {self.max_total_bytes}，提前停止")
                break

            ok = False
            try:
                ok = self._handle(path, root, cat, size)
            except Exception as exc:  # 单文件失败不应中断整次扫描
                self.skipped += 1
                self._log(f"[{cat}] 处理异常 {path}: {exc}")
                self._note(f"处理失败：{self._rel(path, root)}（{exc}）")
            if ok:
                self.counts[cat] += 1
                self.bytes[cat] += size
                self.out_bytes += size
            else:
                self.skipped += 1

        for cat in CATEGORIES:
            if cat in self._started_categories:
                self._log(f"[{cat}] 结束：{self.counts[cat]} 个文件，{self.bytes[cat]} 字节")

        self._log(
            f"[gamescan] 完成：{self.files()} 个文件，跳过 {self.skipped}，"
            f"截断 {'是' if self.truncated else '否'}"
        )
        reports = self._write_reports()
        return {
            "outdir": self.outdir,
            "counts": dict(self.counts),
            "bytes": dict(self.bytes),
            "files": self.files(),
            "skipped": self.skipped,
            "truncated": self.truncated,
            "reports": reports,
            "audio": self.audio,
            "text": self.text,
        }

    def _handle(self, path: str, root: str, cat: str, size: int) -> bool:
        if cat == "audio":
            return self._handle_audio(path, root, size)
        if cat == "text":
            return self._handle_text(path, root, size)
        if cat == "images":
            return self._handle_image(path, root, size)
        if cat in ("video", "fonts"):
            return self._handle_plain_copy(path, root, size, cat)
        return False

    # -- 音频 ----------------------------------------------------------

    def _handle_audio(self, path: str, root: str, size: int) -> bool:
        rel = self._rel(path, root)
        flat = _flatten(rel)
        ext = _extension(path)

        if ext in CONTAINER_AUDIO_EXTS:
            hits = find_riff_waves(path)
            if hits:
                dst = self._allocator("audio").allocate(flat)
                _copy_file(path, dst)
                self._record("audio", self._out_rel(dst), path, size)
                self.audio.append(
                    {
                        "name": self._out_rel(dst),
                        "source": path,
                        "bytes": int(size),
                        "seconds": None,
                        "segments": len(hits),
                    }
                )
                # 段名带上容器扩展名，避免与同名普通音频混淆（assets.bnk_seg001.wav）
                stem = flat
                for index, hit in enumerate(hits, 1):
                    seg_dst = self._allocator("audio").allocate(f"{stem}_seg{index:03d}.wav")
                    _copy_range(path, int(hit["offset"]), int(hit["size"]), seg_dst)
                    info = wav_info(seg_dst)
                    seg_size = int(hit["size"])
                    self.audio.append(
                        {
                            "name": self._out_rel(seg_dst),
                            "source": path,
                            "bytes": seg_size,
                            "seconds": info["seconds"] if info else None,
                            "segments": 1 if info else 0,
                        }
                    )
                    self._record("audio", self._out_rel(seg_dst), path, seg_size)
                self._log(f"[audio] {path}: 抽出 {len(hits)} 个内嵌 WAV 段")
                return True

            raw_dst = self._allocator("audio").allocate(flat + ".raw")
            _copy_file(path, raw_dst)
            self.audio.append(
                {
                    "name": self._out_rel(raw_dst),
                    "source": path,
                    "bytes": int(size),
                    "seconds": None,
                    "segments": 0,
                }
            )
            self._record("audio", self._out_rel(raw_dst), path, size)
            self._note(
                f"{rel}：未找到可解码的内嵌 RIFF/WAVE 段，已整文件回退为 .raw（{RAW_FALLBACK_NOTE}）"
            )
            self._log(f"[audio] {path}: 未找到内嵌 RIFF/WAVE，已回退为 .raw")
            return True

        dst = self._allocator("audio").allocate(flat)
        _copy_file(path, dst)
        info = wav_info(dst) if ext in (".wav", ".wav.bytes") else None
        self.audio.append(
            {
                "name": self._out_rel(dst),
                "source": path,
                "bytes": int(size),
                "seconds": info["seconds"] if info else None,
                "segments": 1 if info else 0,
            }
        )
        self._record("audio", self._out_rel(dst), path, size)
        return True

    # -- 文本 ----------------------------------------------------------

    def _handle_text(self, path: str, root: str, size: int) -> bool:
        rel = self._rel(path, root)
        flat = _flatten(rel)
        ext = _extension(path)
        try:
            with open(path, "rb") as fh:
                data = fh.read(min(size, TEXT_READ_LIMIT))
        except OSError as exc:
            self._log(f"[text] 读取失败 {path}: {exc}")
            return False

        decoded = _decode_text(data, ext)
        if decoded is None:
            self._log(f"[text] 疑似二进制（替换率 >5%），跳过：{path}")
            self._note(f"文本解码失败（替换率 >5%）：{rel}")
            return False
        text, encoding = decoded

        if ext == ".ts" and "<TS" not in text:
            self._log(f"[text] 非 Qt 翻译文件（缺少 <TS），跳过：{path}")
            return False

        out_name = flat + ".txt" if ext in TEXT_APPEND_TXT_EXTS else flat
        dst = self._allocator("text").allocate(out_name)
        _write_text_file(dst, text)

        lines = len(text.splitlines())
        chars = len(text)
        self.text.append(
            {
                "name": self._out_rel(dst),
                "source": path,
                "encoding": encoding,
                "lines": lines,
                "chars": chars,
                "preview": _preview(text, 80),
            }
        )
        self._record("text", self._out_rel(dst), path, size)

        if ext in LOCSTRINGS_EXTS:
            strings = _locres_strings(data)
            strings_dst = self._allocator("text").allocate(flat + ".strings.txt")
            payload = "\n".join(strings)
            if payload:
                payload += "\n"
            _write_text_file(strings_dst, payload)
            self._log(f"[text] {path}: 抽取 {len(strings)} 条 locres 字符串")
        return True

    # -- 图片 ----------------------------------------------------------

    def _handle_image(self, path: str, root: str, size: int) -> bool:
        rel = self._rel(path, root)
        flat = _flatten(rel)
        ext = _extension(path)

        if ext in (".dds", ".tga"):
            raw_dst = self._allocator("images_raw").allocate(flat)
            _copy_file(path, raw_dst)
            raw_size = os.path.getsize(raw_dst)
            self._record("images", self._out_rel(raw_dst), path, raw_size)

            if HAS_PILLOW:
                try:
                    png_name = os.path.splitext(flat)[0] + ".png"
                    dst = self._allocator("images").allocate(png_name)
                    with _PILImage.open(path) as image:  # type: ignore[union-attr]
                        image.load()
                        frame = (
                            image.convert("RGBA")
                            if image.mode not in ("RGB", "RGBA")
                            else image.copy()
                        )
                    try:
                        frame.save(dst, format="PNG")
                    finally:
                        frame.close()
                    self._record("images", self._out_rel(dst), path, os.path.getsize(dst))
                    return True
                except Exception as exc:
                    self._log(f"[images] Pillow 转换失败 {path}: {exc}")
            else:
                self._log("[images] Pillow 不可用，DDS/TGA 直接复制原文件")

            dst = self._allocator("images").allocate(flat)
            _copy_file(path, dst)
            self._record("images", self._out_rel(dst), path, size)
            return True

        dst = self._allocator("images").allocate(flat)
        _copy_file(path, dst)
        self._record("images", self._out_rel(dst), path, size)
        return True

    # -- 视频 / 字体 ---------------------------------------------------

    def _handle_plain_copy(self, path: str, root: str, size: int, cat: str) -> bool:
        dst = self._allocator(cat).allocate(_flatten(self._rel(path, root)))
        _copy_file(path, dst)
        self._record(cat, self._out_rel(dst), path, size)
        return True

    # -- 报告 ----------------------------------------------------------

    def _write_reports(self) -> dict:
        paths = {
            "media": os.path.join(self.outdir, "media-report.md"),
            "audio": os.path.join(self.outdir, "audio-report.md"),
            "text": os.path.join(self.outdir, "text-report.md"),
            "inventory": os.path.join(self.outdir, "media-inventory.json"),
        }
        _write_text_file(paths["media"], self._media_report())
        _write_text_file(paths["audio"], self._audio_report())
        _write_text_file(paths["text"], self._text_report())
        inventory = {
            "version": 1,
            "sources": list(self.sources),
            "counts": dict(self.counts),
            "bytes": dict(self.bytes),
            "files": self.files(),
            "skipped": self.skipped,
            "truncated": self.truncated,
            "audio": list(self.audio),
            "text": list(self.text),
        }
        _write_text_file(
            paths["inventory"], json.dumps(inventory, ensure_ascii=False, indent=2) + "\n"
        )
        self._log(f"[gamescan] 报告已写入 {self.outdir}")
        return paths

    def _media_report(self) -> str:
        total_bytes = sum(self.bytes.values())
        lines = [
            "# 媒体资产报告",
            "",
            f"- 生成时间：{time.strftime('%Y-%m-%d %H:%M:%S')}",
            f"- 输出目录：{self.outdir}",
            f"- 来源数量：{len(self.sources)}",
            f"- 处理文件：{self.files()} 个（含仅统计、不复制数据的文件）",
            f"- 产出字节：{_human(self.out_bytes)}（{self.out_bytes} 字节）",
            f"- 跳过：{self.skipped} 个",
            f"- 截断：{'是' if self.truncated else '否'}",
            "",
            "## 总体统计",
            "",
            "| 类别 | 文件数 | 字节 | 可读大小 |",
            "| --- | ---: | ---: | ---: |",
        ]
        for cat in CATEGORIES:
            lines.append(
                f"| {CATEGORY_LABELS[cat]}（{cat}） | {self.counts[cat]} | "
                f"{self.bytes[cat]} | {_human(self.bytes[cat])} |"
            )
        lines.append(
            f"| **合计** | **{self.files()}** | **{total_bytes}** | **{_human(total_bytes)}** |"
        )
        lines += ["", "## 来源", ""]
        if self.sources:
            for src in self.sources:
                lines.append(f"- {src}")
        else:
            lines.append("（未提供来源）")

        lines += ["", "## 跳过与截断说明", ""]
        if not self.truncated and self.skipped == 0 and not self.notes:
            lines.append("本次扫描没有跳过或截断的文件。")
        else:
            lines.append(f"- 截断：{'是' if self.truncated else '否'}")
            lines.append(f"- 跳过文件数：{self.skipped}")
            if not self.notes:
                lines.append("- 没有逐文件说明。")
            for note in self.notes[:200]:
                lines.append(f"- {note}")

        lines += ["", f"## 各类最大文件 Top {TOP_N}", ""]
        for cat in CATEGORIES:
            lines += [f"### {CATEGORY_LABELS[cat]}（{cat}）", ""]
            items = sorted(
                self.top.get(cat, []), key=lambda item: item["bytes"], reverse=True
            )[:TOP_N]
            if not items:
                lines += ["（无）", ""]
                continue
            lines += ["| 相对路径 | 来源 | 字节 |", "| --- | --- | ---: |"]
            for item in items:
                lines.append(
                    f"| {_cell(item['name'])} | {_cell(item['source'])} | {item['bytes']} |"
                )
            lines.append("")
        return "\n".join(lines) + "\n"

    def _audio_report(self) -> str:
        lines = [
            "# 音频清单",
            "",
            f"> 共 {len(self.audio)} 条记录（含从 bank 中拆出的内嵌 WAV 段）。",
            "> 时长 - 表示内置解析器无法读取（非 WAV 或已压缩，需要 vgmstream / ffmpeg 等外部工具）。",
            "",
        ]
        if not self.audio:
            lines += ["（未发现音频文件）", ""]
        else:
            lines += [
                "| # | 相对路径 | 来源 | 格式 | 字节 | 时长(s) | WAV 段 | 备注 |",
                "| ---: | --- | --- | --- | ---: | ---: | ---: | --- |",
            ]
            for index, item in enumerate(self.audio, 1):
                source = item.get("source", "")
                name = item.get("name", "")
                out_ext = _extension(name)
                src_ext = _extension(source)
                if out_ext == ".raw":
                    fmt = (src_ext.lstrip(".").upper() or "-") + "(RAW)"
                elif out_ext == ".wav" and src_ext in CONTAINER_AUDIO_EXTS:
                    fmt = "WAV(内嵌段)"
                else:
                    fmt = (out_ext or src_ext).lstrip(".").upper() or "-"
                seconds = f"{item['seconds']:.3f}" if item.get("seconds") is not None else "-"
                note = ""
                if not item.get("segments") and _extension(source) in CONTAINER_AUDIO_EXTS:
                    note = f"未找到内嵌 RIFF/WAVE，已回退 .raw（{RAW_FALLBACK_NOTE}）"
                lines.append(
                    f"| {index} | {_cell(item.get('name', ''))} | {_cell(source)} | {fmt} | "
                    f"{item.get('bytes', 0)} | {seconds} | {item.get('segments', 0)} | {note} |"
                )
            lines.append("")

        undecodable = [
            item
            for item in self.audio
            if not item.get("segments")
            and _extension(item.get("source", "")) in CONTAINER_AUDIO_EXTS
        ]
        lines += ["## 无法解码的 bank 说明", ""]
        if undecodable:
            lines.append(
                "以下容器没有找到合法的内嵌 RIFF/WAVE 段，整文件已按 .raw 归档；"
                "请用 fsbext / vgmstream（.fsb/.wem/.bnk）或对应引擎工具解码："
            )
            lines.append("")
            for item in undecodable:
                lines.append(
                    f"- {_cell(item.get('name', ''))}（来源：{_cell(item.get('source', ''))}）"
                )
        else:
            lines.append("没有无法解码的 bank。")
        lines.append("")
        return "\n".join(lines)

    def _text_report(self) -> str:
        lines = [
            "# 文本清单",
            "",
            f"> 共 {len(self.text)} 个文本文件；全部以 UTF-8 重新写出，预览取前 80 字符。",
            "",
        ]
        if not self.text:
            lines += ["（未发现文本文件）", ""]
            return "\n".join(lines)
        lines += [
            "| # | 相对路径 | 来源 | 编码 | 行数 | 字符数 | 预览 |",
            "| ---: | --- | --- | --- | ---: | ---: | --- |",
        ]
        for index, item in enumerate(self.text, 1):
            lines.append(
                f"| {index} | {_cell(item.get('name', ''))} | {_cell(item.get('source', ''))} | "
                f"{item.get('encoding', '-')} | {item.get('lines', 0)} | {item.get('chars', 0)} | "
                f"{_cell(item.get('preview', ''))} |"
            )
        lines.append("")
        return "\n".join(lines)


# ---------------------------------------------------------------------------
# 公共入口
# ---------------------------------------------------------------------------


def _normalize_sources(sources: Any) -> list[str]:
    if sources is None:
        items: list[Any] = []
    elif isinstance(sources, (str, bytes, os.PathLike)):
        items = [sources]
    else:
        items = list(sources)
    result: list[str] = []
    for item in items:
        try:
            value = os.fspath(item)
        except TypeError:
            continue
        if isinstance(value, bytes):
            value = os.fsdecode(value)
        try:
            value = os.path.abspath(os.path.expanduser(value))
        except (OSError, ValueError):
            continue
        if value not in result:
            result.append(value)
    return result


def scan(
    sources,
    outdir,
    cancel=None,
    log=None,
    max_files: int = 20000,
    max_file_bytes: int = 536870912,
    max_total_bytes: int = 4294967296,
    budget_s: float = 600,
    **_: Any,
) -> dict:
    """扫描来源目录 / 文件，抽取媒体资产并生成报告。

    参数
    ----
    sources : str | list[str]
        文件或目录（目录会递归；跳过隐藏目录与 .git/.svn/node_modules/__pycache__/.hfr-cache）。
    outdir : str
        输出根目录，自动创建 audio/text/images/video/fonts/data 子目录。
    cancel : threading.Event 风格对象（可选）
        每个文件处理前检查 cancel.is_set()。
    log : callable(str)（可选）
        日志回调；每类开始/结束、跳过与异常都会调用。
    max_files / max_file_bytes / max_total_bytes / budget_s :
        文件数、单文件字节、总字节与时间预算上限；超限时 truncated=True。

    返回
    ----
    dict：{outdir, counts, bytes, files, skipped, truncated, reports, audio, text}
    files 为处理的候选文件总数（= counts 之和，含只统计的 data）。
    """
    source_list = _normalize_sources(sources)
    outdir_value = os.fspath(outdir)
    if isinstance(outdir_value, bytes):
        outdir_value = os.fsdecode(outdir_value)
    outdir_abs = os.path.abspath(os.path.expanduser(outdir_value))
    scanner = _Scanner(
        source_list,
        outdir_abs,
        cancel,
        log,
        max_files,
        max_file_bytes,
        max_total_bytes,
        budget_s,
    )
    return scanner.run()
