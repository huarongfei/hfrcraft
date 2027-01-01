"""Static tool catalog shown on the Engines page (port of src/main/catalog.ts)."""

from __future__ import annotations

from typing import Any

CATEGORIES = (
    "java",
    "dotnet",
    "native",
    "python",
    "unity",
    "unreal",
    "godot",
    "cocos",
    "renpy",
    "gamemaker",
    "generic",
)

TOOL_CATALOG: list[dict[str, Any]] = [
    {"slug": "jadx", "name": "JADX", "category": "java", "repo": "skylot/jadx", "blurb": "Dex to Java decompiler with a full CLI and GUI"},
    {"slug": "bytecode-viewer", "name": "Bytecode Viewer", "category": "java", "repo": "Konloch/bytecode-viewer", "blurb": "Multi-engine Java reverse engineering suite"},
    {"slug": "recaf", "name": "Recaf", "category": "java", "repo": "Col-E/Recaf", "blurb": "Modern Java bytecode editor"},
    {"slug": "apktool", "name": "Apktool", "category": "java", "repo": "iBotPeaches/Apktool", "blurb": "APK resource decoder and rebuilder"},
    {"slug": "androguard", "name": "Androguard", "category": "java", "repo": "androguard/androguard", "blurb": "Android APK/DEX analysis framework"},
    {"slug": "cfr", "name": "CFR", "category": "java", "repo": "leibnitz27/cfr", "blurb": "Java decompiler with modern language support"},
    {"slug": "vineflower", "name": "Vineflower", "category": "java", "repo": "Vineflower/vineflower", "blurb": "Fernflower lineage Java decompiler"},
    {"slug": "procyon", "name": "Procyon", "category": "java", "repo": "mstrobel/procyon", "blurb": "Java decompiler and bytecode toolkit"},
    {"slug": "luyten", "name": "Luyten", "category": "java", "repo": "deathmarine/Luyten", "blurb": "Procyon-based Java decompiler GUI"},
    {"slug": "krakatau", "name": "Krakatau", "category": "java", "repo": "Storyyeller/Krakatau", "blurb": "Java bytecode assembler/disassembler"},
    {"slug": "jd-gui", "name": "JD-GUI / jd-core", "category": "java", "repo": "java-decompiler/jd-gui", "blurb": "JD Java decompiler"},
    {"slug": "dex2jar", "name": "dex2jar", "category": "java", "repo": "pxb1988/dex2jar", "blurb": "DEX to JAR converter"},
    {"slug": "enjarify", "name": "enjarify", "category": "java", "repo": "Storyyeller/enjarify", "blurb": "DEX to JAR translator"},
    {"slug": "ilspy", "name": "ILSpy", "category": "dotnet", "repo": "icsharpcode/ILSpy", "blurb": "Open .NET assembly browser and decompiler"},
    {"slug": "dnspy", "name": "dnSpyEx", "category": "dotnet", "repo": "dnSpyEx/dnSpy", "blurb": ".NET debugger and assembly editor"},
    {"slug": "ghidra", "name": "Ghidra", "category": "native", "repo": "NationalSecurityAgency/ghidra", "blurb": "NSA software reverse engineering suite"},
    {"slug": "rizin", "name": "Rizin", "category": "native", "repo": "rizinorg/rizin", "blurb": "Binary analysis framework and toolchain"},
    {"slug": "cutter", "name": "Cutter", "category": "native", "repo": "rizinorg/cutter", "blurb": "Qt GUI for Rizin"},
    {"slug": "retdec", "name": "RetDec", "category": "native", "repo": "avast/retdec", "blurb": "Retargetable machine-code decompiler"},
    {"slug": "revng", "name": "rev.ng", "category": "native", "repo": "revng/revng", "blurb": "Binary analysis and decompilation pipeline"},
    {"slug": "boomerang", "name": "Boomerang", "category": "native", "repo": "BoomerangDecompiler/boomerang", "blurb": "Classic decompiler for native binaries"},
    {"slug": "reko", "name": "Reko", "category": "native", "repo": "uxmal/reko", "blurb": "Decompiler with a .NET front end"},
    {"slug": "angr", "name": "angr", "category": "native", "repo": "angr/angr", "blurb": "Symbolic execution and binary analysis"},
    {"slug": "rizin-rust", "name": "rizin Rust", "category": "native", "repo": "rizinorg/rizin", "blurb": "Rust symbol demangling and disassembly through rizin"},
    {"slug": "angr-rust", "name": "angr + Oxidizer", "category": "native", "repo": "angr/angr", "blurb": "Rust-flavoured pseudocode, type recovery and rustc version identification"}
    {"slug": "pycdc", "name": "pycdc / Decompyle++", "category": "python", "repo": "zrax/pycdc", "blurb": "Python bytecode decompiler in C++"},
    {"slug": "uncompyle6", "name": "Uncompyle6", "category": "python", "repo": "rocky/python-uncompyle6", "blurb": "Cross-version Python decompiler"},
    {"slug": "unitypy", "name": "UnityPy", "category": "unity", "repo": "K0lb3/UnityPy", "blurb": "Unity asset bundle parser"},
    {"slug": "assetexplorer", "name": "AssetExplorer", "category": "unity", "repo": "kmanb44/assetexplorer", "blurb": "Unity asset exploration UI"},
    {"slug": "uelib", "name": "UELib", "category": "unreal", "repo": "EliotVU/Unreal-Library", "blurb": "Unreal Engine package library"},
    {"slug": "repak", "name": "repak", "category": "unreal", "repo": "trumank/repak", "blurb": "Unreal Engine .pak archive tool"},
    {"slug": "uassetapi", "name": "UAssetAPI", "category": "unreal", "repo": "atenfyr/UAssetAPI", "blurb": "UAsset read/write library"},
    {"slug": "uassetgui", "name": "UAssetGUI", "category": "unreal", "repo": "atenfyr/UAssetGUI", "blurb": "UAsset editing GUI"},
    {"slug": "unrealrezen", "name": "UnrealReZen", "category": "unreal", "repo": "rm-NoobInCoding/UnrealReZen", "blurb": "Unreal asset unpacking toolkit"},
    {"slug": "gdsdecomp", "name": "gdsdecomp (GDRE)", "category": "godot", "repo": "GDRETools/gdsdecomp", "blurb": "Godot RE tools and script decompiler"},
    {"slug": "cc-reverse", "name": "cc-reverse", "category": "cocos", "repo": "ixuesen/cc-reverse", "blurb": "Cocos Creator project reverse tool"},
    {"slug": "unrpyc", "name": "unrpyc", "category": "renpy", "repo": "CensoredUsername/unrpyc", "blurb": "Ren'Py rpyc decompiler"},
    {"slug": "rpycdec", "name": "rpycdec", "category": "renpy", "repo": "cnfatal/rpycdec", "blurb": "Fast Ren'Py rpyc decompiler"},
    {"slug": "rpa2src", "name": "rpa2src", "category": "renpy", "repo": "PyPI rpa2src", "blurb": "Ren'Py RPA archive extractor"},
    {"slug": "libgm", "name": "LibGM", "category": "gamemaker", "repo": "BioTomateDE/LibGM", "blurb": "GameMaker data.win library"},
    {"slug": "opengmk", "name": "OpenGMK", "category": "gamemaker", "repo": "OpenGMK/OpenGMK", "blurb": "GameMaker bytecode decompiler"},
    {"slug": "gameextractor", "name": "GameExtractor", "category": "generic", "repo": "wattostudios/GameExtractor", "blurb": "Game archive browser"},
    {"slug": "universal-modder", "name": "universal-modder", "category": "generic", "repo": "rehan-remade/universal-modder", "blurb": "Generic game asset modding toolkit"},
]


def catalog_by_category() -> dict[str, list[dict[str, Any]]]:
    grouped: dict[str, list[dict[str, Any]]] = {c: [] for c in CATEGORIES}
    for tool in TOOL_CATALOG:
        grouped.setdefault(tool["category"], []).append(tool)
    return grouped


def catalog_entry(slug: str) -> dict[str, Any] | None:
    for tool in TOOL_CATALOG:
        if tool["slug"] == slug:
            return tool
    return None
