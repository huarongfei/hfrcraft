# HFRCraft Engine Integration Contract (v1)

Every reverse-engineering tool integrated into HFRCraft becomes an **engine** living in
`D:\HFRCraft\engines\<slug>\`. The desktop app discovers engines from manifests only; it never
hard-codes install paths. Builders MUST follow this contract exactly.

## Directory layout

```
engines/<slug>/
  engine.json          # manifest (required)
  bin/                 # executables or launch scripts (optional)
  lib/                 # jars / dlls / shared libs (optional)
  scripts/             # wrapper scripts (optional)
```

## engine.json

```json
{
  "slug": "cfr",
  "name": "CFR",
  "category": "java",             // java | dotnet | native | python | unity | unreal | godot | cocos | renpy | gamemaker | generic
  "version": "0.152",
  "source": "https://github.com/leibnitz27/cfr",
  "ref": "<git commit sha>",
  "builtFromSource": true,
  "builtAt": "2026-12-05T22:00:00Z",
  "runtime": "java",              // java | exe | python | node | dotnet | library
  "entry": "lib/cfr.jar",          // path relative to engines/<slug>/ (exe, jar, dll, script)
  "mainClass": "org.benf.cfr.reader.Main",  // only for runtime=java
  "module": "",                    // only for runtime=python (importable module) 
  "capabilities": ["jar", "class", "dex"],
  "smoke": { "ok": true, "detail": "decompiled a Hello.class to 14 lines" },
  "notes": "freeform"
}
```

Rules:
- `entry` is relative and MUST exist relative to `engines/<slug>/`.
- `runtime=java` engines are launched by the app as `<bundled jre> -cp <entry> <mainClass> ...`.
- `runtime=python` engines are imported inside the shared venv at `D:\HFRCraft\runtime\python`
  (Python 3.12). `module` is the import name; the app ships its own bridge scripts.
- `runtime=exe` engines are launched directly (`entry` is the .exe).
- `runtime=dotnet` engines: `entry` is the .dll, launched with `dotnet <entry>`.
- `builtFromSource` MUST be true only when the artifact was compiled in this workspace from the
  upstream sources. If a prebuilt artifact is unavoidable, set it false and explain in `notes`.
- `smoke.ok` must be true only after an actual test run was performed. Put a one-line evidence
  string in `smoke.detail`.
- Never write outside `D:\HFRCraft\engines\<slug>\`, `D:\HFRCraft\build\`, and
  `D:\HFRCraft\runtime\`. Never touch `D:\HFRCraft\src\`.

## Build report

Also append one JSON object per engine to `D:\HFRCraft\build\reports\<group>.json`
(array form), e.g.:

```json
[{ "slug":"cfr","ok":true,"builtFromSource":true,"seconds":123,"detail":"javac build, 1.2MB jar" }]
```

## Environment facts (do not re-probe blindly)

- Windows 10/11, MSYS bash. Workspace: `D:\HFRCraft`, 100 GB free on D:.
- JDK 21 at `F:\jdk-21.0.10.7-hotspot` (JAVA_HOME set). No gradle/mvn on PATH; gradle wrapper
  distributions 8.3/8.11.1/8.13 are cached in `C:\Users\asdf1\.gradle\wrapper\dists`.
- Node 24 + pnpm; Python 3.14 on PATH (do not use for engines) and uv 0.12 at
  `C:\Users\asdf1\.local\bin\uv.exe`; Python 3.12 via uv.
- dotnet 10 SDK; Visual Studio 18 Community (vcvars64 at
  `C:\Program Files\Microsoft Visual Studio\18\Community\VC\Auxiliary\Build\vcvars64.bat`);
  MinGW gcc 16 at `F:\mingw64\bin`; CMake 4.3; Ninja; Qt 6.6.3/6.8.3 under `D:\Qt`.
- Network: npm and Aliyun pypi are FAST. GitHub/Maven are SLOW (~150 KB/s). Prefer
  `https://ghfast.top/https://github.com/...` for archives, `https://mirrors.aliyun.com/maven/`
  or `https://maven.aliyun.com/repository/public` for Maven, and
  `UV_INDEX_URL=https://mirrors.aliyun.com/pypi/simple/` for pip/uv.
- Java tools accept JDK 21 but many target Java 8/11; use `--release 8/11` when javac fails.
- Use background jobs for long builds and check them; do not block for more than ~10 min at once.

## Time budget

Prioritize depth over breadth: a working engine with a real smoke test beats five half-clones.
If a build cannot finish, write the manifest with `smoke.ok=false` and a clear `notes` reason, and
keep the source checkout under `build/src/` so the app's engine builder can resume it.
