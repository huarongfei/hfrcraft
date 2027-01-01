"""Project-kind detection (faithful port of src/main/detect.ts)."""

from __future__ import annotations

import os
import re
import struct
from typing import Any, Optional

from .models import Detection
from .util import file_size, path_exists, zip_info

MACHO_MAGIC = {"feedface", "feedfacf", "cefaedfe", "cffaedfe", "cafebabe"}

AUDIO_BANK_EXTS = {".bnk", ".fsb", ".wem", ".xwb", ".awb", ".acb", ".sab", ".bgm"}
AUDIO_FILE_EXTS = {".wav", ".ogg", ".mp3", ".flac", ".opus", ".m4a", ".aac", ".at9", ".adx", ".hca", ".wma", ".aiff", ".aif"}
TEXT_DATA_EXTS = {".po", ".pot", ".locres", ".locmeta", ".strings", ".resx", ".srt", ".vtt", ".ass", ".lang", ".xliff", ".xlf"}


def read_head(path: str, n: int = 4096) -> bytes:
    try:
        with open(path, "rb") as fh:
            return fh.read(n)
    except OSError:
        return b""


def list_zip(path: str, max_entries: int = 3000) -> list[str]:
    try:
        names = [entry.name for entry in zip_info(path, max_entries)]
        return names
    except Exception:
        return []


def _u16(buf: bytes, off: int) -> int:
    if off + 2 > len(buf):
        return 0
    return struct.unpack_from("<H", buf, off)[0]


def _u32(buf: bytes, off: int) -> int:
    if off + 4 > len(buf):
        return 0
    return struct.unpack_from("<I", buf, off)[0]


def parse_pe(head: bytes) -> dict[str, Any]:
    res: dict[str, Any] = {"isPe": False, "isDotnet": False, "machine": 0, "subsystem": 0, "bits": 0}
    if len(head) < 0x40 or head[0] != 0x4D or head[1] != 0x5A:
        return res
    pe_off = _u32(head, 0x3C)
    if pe_off + 24 > len(head) or _u32(head, pe_off) != 0x00004550:
        return res
    res["isPe"] = True
    coff = pe_off + 4
    res["machine"] = _u16(head, coff)
    opt = coff + 20
    magic = _u16(head, opt)
    res["bits"] = 64 if magic == 0x20B else 32
    res["subsystem"] = _u16(head, opt + 68)
    dirs_off = opt + (112 if magic == 0x20B else 96)
    nrva = _u32(head, opt + (108 if magic == 0x20B else 92))
    if nrva > 14 and dirs_off + 14 * 8 + 8 <= len(head):
        clr_size = _u32(head, dirs_off + 14 * 8 + 4)
        res["isDotnet"] = clr_size > 0
    return res


def top_ext(path: str) -> str:
    return os.path.splitext(path)[1].lower()


RUST_MARKERS = (
    b"rust_eh_personality",
    b"library/std/src/",
    b"/rustc/",
    b"core::panicking",
    b"rust_panic",
    b"RUST_BACKTRACE",
    b"rust_begin_unwind",
)

RUST_MANGLE = re.compile(rb"_ZN[0-9A-Za-z_$.]{3,}17h[0-9a-f]{16}E")


def scan_rust(path: str, head: bytes) -> list[str]:
    """Detect Rust provenance in a native binary by scanning strings/symbols."""
    evidence: list[str] = []
    blob = head
    try:
        with open(path, "rb") as fh:
            blob = head + fh.read(8 * 1024 * 1024)
    except OSError:
        blob = head
    for marker in RUST_MARKERS:
        if marker in blob:
            evidence.append("Rust marker " + marker.decode("latin-1"))
    if RUST_MANGLE.search(blob):
        evidence.append("Rust v0 mangled symbols (_ZN..17h<hash>E)")
    return evidence

def detect_by_zip(names: list[str], file: str) -> Optional[Detection]:
    lower = [n.lower() for n in names]

    def has(pred) -> bool:
        return any(pred(n) for n in lower)

    if has(lambda n: n == "androidmanifest.xml") or has(lambda n: n.endswith(".dex")):
        return Detection("apk", "Android Package", 0.98, ["ZIP archive with AndroidManifest.xml / *.dex"])
    if has(lambda n: n.endswith(".class")) or "meta-inf/manifest.mf" in lower:
        return Detection("jar", "Java Archive", 0.95, ["ZIP archive containing .class entries"])
    if has(lambda n: n.endswith("globalgamemanagers")) or has(lambda n: n.endswith(".assets")):
        return Detection("unity", "Unity Project", 0.9, ["ZIP contains Unity serialized data"])
    if has(lambda n: n.endswith(".uasset") or n.endswith(".umap")):
        return Detection("unreal", "Unreal Assets", 0.9, ["ZIP contains Unreal .uasset/.umap"])
    if "data.win" in lower or has(lambda n: n.endswith("data.win")):
        return Detection("gamemaker", "GameMaker Data", 0.9, ["ZIP contains data.win"])
    if has(lambda n: n.endswith(".rpyc")):
        return Detection("renpy", "Ren'Py Game", 0.85, ["ZIP contains Ren'Py .rpyc"])
    return Detection("archive", "Archive", 0.6, ["Generic ZIP archive"])


def _has_glob(directory: str, suffix: str) -> bool:
    try:
        return any(name.lower().endswith(suffix) for name in os.listdir(directory))
    except OSError:
        return False


def detect_directory(input_path: str) -> dict[str, Any]:
    all_detections: list[Detection] = []
    meta: dict[str, str] = {}
    join = lambda rel: os.path.join(input_path, rel)
    has_dir = lambda rel: os.path.isdir(join(rel))
    has_file = lambda rel: os.path.isfile(join(rel))

    if has_dir("game"):
        all_detections.append(Detection("renpy", "Ren'Py Game", 0.9, ["game/ directory present"]))
    if has_file("project.godot") or has_file("export_presets.cfg"):
        all_detections.append(Detection("godot", "Godot Project", 0.95, ["project.godot present"]))
    if has_dir("assets") and (
        has_file("settings/v2/packages/project.json")
        or has_file("project.json")
        or has_file("assets/main")
    ):
        all_detections.append(Detection("cocos", "Cocos Creator Project", 0.8, ["assets/ + settings layout"]))
    if has_file("data.win"):
        all_detections.append(Detection("gamemaker", "GameMaker Data", 0.92, ["data.win present"]))
    if has_dir("Content/Paks") or _has_glob(input_path, ".uproject"):
        all_detections.append(Detection("unreal", "Unreal Project", 0.85, ["Content/Paks present"]))
    if has_file("AndroidManifest.xml") and has_file("classes.dex"):
        all_detections.append(Detection("apk", "Unpacked APK", 0.95, ["AndroidManifest.xml + classes.dex"]))
    if has_file("globalgamemanagers") or has_file("Managed/Assembly-CSharp.dll"):
        all_detections.append(
            Detection("unity", "Unity Player Data", 0.92, ["globalgamemanagers / Managed assembly"])
        )
    if has_dir("obj/Debug") or _has_glob(input_path, ".csproj") or has_file("project.assets.json"):
        all_detections.append(Detection("dotnet", ".NET Project", 0.55, ["dotnet project files"]))
    all_detections.append(Detection("archive", "Directory Bundle", 0.3, ["scanned as a folder"]))
    all_detections.sort(key=lambda d: -d.confidence)
    meta["Type"] = "Directory"
    return {"primary": all_detections[0], "all": all_detections, "meta": meta}


def detect(input_path: str) -> dict[str, Any]:
    target = os.path.abspath(input_path)
    if os.path.isdir(target):
        return detect_directory(target)

    meta: dict[str, str] = {"Type": "File", "Size": str(file_size(target))}
    head = read_head(target, 4096)
    ext = top_ext(target)
    all_detections: list[Detection] = []

    def add(kind: str, label: str, confidence: float, evidence: list[str], extra: Optional[dict[str, str]] = None) -> None:
        all_detections.append(Detection(kind, label, confidence, evidence))
        if extra:
            meta.update(extra)

    if len(head) >= 4 and head[0] == 0x50 and head[1] == 0x4B and head[2] in (3, 5, 7):
        names = list_zip(target)
        meta["ZIP entries"] = str(len(names))
        found = detect_by_zip(names, target)
        if found:
            add(found.kind, found.label, found.confidence, found.evidence)

    if head[:4] == b"dex\n":
        ver = head[4:7].decode("latin-1", "replace")
        add("dex", "Dalvik Executable", 0.99, ["dex magic, version " + ver], {"DEX version": ver})
    elif head[:4] == b"\xca\xfe\xba\xbe":
        add("class", "Java Class", 0.99, ["CAFEBABE magic"], {"Class format": "JVM"})
    elif len(head) >= 2 and head[0] == 0x4D and head[1] == 0x5A:
        pe = parse_pe(head)
        if pe["isPe"]:
            machine = pe["machine"]
            mach = (
                "x86-64"
                if machine == 0x8664
                else "x86"
                if machine == 0x14C
                else "ARM64"
                if machine == 0xAA64
                else "0x" + format(machine, "x")
            )
            meta["PE machine"] = mach
            meta["PE bits"] = str(pe["bits"])
            if pe["isDotnet"]:
                add("dotnet", ".NET Assembly", 0.97, ["PE with CLR data directory"], {"CLR": "present"})
            else:
                add("native", "Native Binary (PE)", 0.95, ["PE executable, no CLR header"], {"Format": "PE"})
        else:
            add("native", "Native Binary", 0.8, ["MZ header"], {"Format": "DOS/MZ"})
    elif head[:4] == b"\x7fELF":
        bits = 64 if len(head) > 4 and head[4] == 2 else 32
        machine = _u16(head, 18)
        add(
            "native",
            "Native Binary (ELF)",
            0.97,
            ["ELF magic"],
            {"ELF": f"{bits}-bit", "Machine": "0x" + format(machine, "x")},
        )
    elif head[:4].hex() in MACHO_MAGIC:
        add("native", "Native Binary (Mach-O)", 0.9, ["Mach-O magic"])

    if any(d.kind == "native" for d in all_detections):
        rust_evidence = scan_rust(target, head)
        if rust_evidence:
            add("rust", "Rust Binary", 0.96, rust_evidence)

    magic_str = head[:16].decode("latin-1", "replace")
    if magic_str.startswith(("UnityFS", "UnityWeb", "UnityRaw", "UnityArchive")):
        add("unity", "Unity Asset Bundle", 0.99, ["Unity bundle signature " + magic_str[:9]], {"Bundle": magic_str[:9]})
    if magic_str.startswith("GDPC"):
        add("godot", "Godot PCK", 0.99, ["GDPC magic"], {"PCK": "v1/v2"})
    if magic_str.startswith(("RPA-3.0", "RPA-2.0", "RPA-3.2")):
        add("renpy", "Ren'Py RPA Archive", 0.98, ["RPA header " + magic_str[:7]])
    if magic_str.startswith("RENPY RPC2"):
        add("renpy", "Ren'Py Compiled Script", 0.98, ["RENPY RPC2 magic"])
    if head[:4] == b"RIFF" and head[8:12] == b"WAVE":
        add("audio", "RIFF Wave Audio", 0.95, ["RIFF....WAVE header"], {"Audio container": "WAV"})
    if head[:4] == b"OggS":
        add("audio", "Ogg Audio", 0.95, ["OggS magic"], {"Audio container": "OGG"})
    if head[:3] == b"ID3" or (head[:2] == b"\xff\xfb"):
        add("audio", "MPEG Audio", 0.9, ["MPEG audio frame/ID3"], {"Audio container": "MP3"})
    if head[:4] == b"fLaC":
        add("audio", "FLAC Audio", 0.95, ["fLaC magic"], {"Audio container": "FLAC"})
    if magic_str.startswith("FORM") and head[8:12] == b"GEN8":
        add("gamemaker", "GameMaker data.win", 0.97, ["FORM....GEN8 chunk"])
    if len(head) >= 4 and head[2] == 0x0D and head[3] == 0x0A and (ext == ".pyc" or head[0] >= 0x10):
        add(
            "python",
            "Python Bytecode",
            0.95 if ext == ".pyc" else 0.75,
            ["Python .pyc magic 0x" + head[:4].hex()],
        )
    if ext in (".pak", ".utoc", ".ucas"):
        add("unreal", "Unreal Archive", 0.85, ["extension " + ext])
    if ext in (".uasset", ".uexp", ".umap"):
        add("unreal", "Unreal Asset", 0.95, ["extension " + ext])
    if ext == ".pck":
        add("godot", "Godot PCK", 0.9, ["extension .pck"])
    if ext in (".apk", ".xapk", ".apks"):
        add("apk", "Android Package", 0.9, ["extension " + ext])
    if ext in (".jar", ".war", ".aar"):
        add("jar", "Java Archive", 0.9, ["extension " + ext])
    if ext == ".dex":
        add("dex", "Dalvik Executable", 0.95, ["extension .dex"])
    if ext == ".class":
        add("class", "Java Class", 0.95, ["extension .class"])
    if ext == ".dll" and not any(d.kind in ("dotnet", "native") for d in all_detections):
        add("dotnet", ".NET Assembly", 0.7, ["extension .dll"])
    if ext == ".exe" and not any(d.kind in ("dotnet", "native") for d in all_detections):
        add("native", "Windows Executable", 0.6, ["extension .exe"])
    if ext == ".pyc":
        add("python", "Python Bytecode", 0.9, ["extension .pyc"])
    if ext == ".rpyc":
        add("renpy", "Ren'Py Compiled Script", 0.95, ["extension .rpyc"])
    if ext == ".rpa":
        add("renpy", "Ren'Py RPA Archive", 0.95, ["extension .rpa"])
    if ext in (".win", ".unx"):
        add("gamemaker", "GameMaker Data", 0.8, ["extension " + ext])
    if ext in AUDIO_BANK_EXTS:
        add("audio", "Game Audio Bank", 0.92, ["extension " + ext], {"Audio container": ext.lstrip(".").upper()})
    elif ext in AUDIO_FILE_EXTS:
        add("audio", "Audio File", 0.85, ["extension " + ext]
        )
    if ext in TEXT_DATA_EXTS:
        add("text", "Localization / Text Data", 0.88, ["extension " + ext])

    # Unreal pak magic lives at the tail (0x5A6F12E1)
    if ext == ".pak":
        try:
            size = file_size(target)
            with open(target, "rb") as fh:
                fh.seek(max(0, size - 64))
                tail = fh.read(64)
            for i in range(0, max(0, len(tail) - 3)):
                if struct.unpack_from("<I", tail, i)[0] == 0x5A6F12E1:
                    add("unreal", "Unreal Pak", 0.97, ["Unreal pak footer magic"])
                    break
        except OSError:
            pass

    if not all_detections:
        is_text = all(b in b"\t\n\r" or 0x20 <= b <= 0x7E for b in head[:512])
        add(
            "unknown",
            "Text / Unknown" if is_text else "Unknown Binary",
            0.2,
            ["plain text content" if is_text else "no known signature"],
        )

    seen: set[str] = set()
    unique: list[Detection] = []
    for d in all_detections:
        key = d.kind + "|" + d.label
        if key in seen:
            continue
        seen.add(key)
        unique.append(d)
    unique.sort(key=lambda d: -d.confidence)
    meta["Detections"] = str(len(unique))
    return {"primary": unique[0], "all": unique[:8], "meta": meta}
