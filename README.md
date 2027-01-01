# HFRCraft 逆向工程工作台

HFRCraft 把一整套反编译与资源提取工具收进同一个窗口：拖入目标，自动识别类型，自动挑选引擎跑完流水线，源码、资源、报告全部落在一个输出目录里。界面为中文（可切换英文），完全离线运行。

当前状态：**54 个引擎清单，52 个可用**，2 个需要超大工具链或纯 GUI 的引擎标记为「未构建」并写明原因（见文末）。

## 主要特性

- **自动识别**：ZIP/JAR/APK/DEX、PE/ELF/Mach-O、.NET 程序集（CLR 目录）、Python 字节码（magic number）、Unity 资源包、Unreal PAK/UAsset、Godot PCK、Ren'Py RPA/RPYC、GameMaker data.win、Cocos 工程、Rust 二进制特征，识别结果带置信度与证据行。
- **统一流水线**：同一条目标会跑多个反编译器，产物并排放在同一目录，方便交叉比对：
  - Android / Java：JADX、CFR、Vineflower、Procyon、JD-Core（外加 Apktool、dex2jar、Recaf、Krakatau 等按需调用）
  - .NET：ILSpy、dnSpy
  - 原生：Rizin、angr、RetDec、Cutter（rz-ghidra 无头）、Ghidra、Boomerang
  - Rust：rizin 符号恢复 + angr/Oxidizer 伪代码，失败时回落 Ghidra
  - 游戏与资源：UnityPy、AssetExplorer、repak、UAssetAPI、UELib、UnrealReZen、GDRE Tools、rpa2src/rpycdec/unrpyc、LibGM、OpenGMK、cc-reverse、GameExtractor、universal-modder
  - 音频 / 文本 / 图片 / 视频 / 字体：内置媒体解包器（Wwise BNK、FMOD FSB、WEM、locres、PO/CSV/JSON 本地化等）
- **解析缓存**：目标文件（或文件夹内容摘要）没有变化时不再重新解析，直接读取上次结果；首页与工作区会显示「已缓存」。
- **工作优先的界面**：首页即工作台（拖放区 / 最近分析 / 支持格式），工作区三栏（流水线 / 产物树 / 代码预览），设置页管输出目录、预览上限、JVM 堆、运行时与缓存清理。
- **完全便携**：内置 JRE 21（jlink 裁剪）与 Python 3.12 运行时，引擎二进制随包分发，不依赖机器上装了什么。

## 快速开始

便携版：

```
release\HFRCraft\HFRCraft.exe
```

或双击同目录的 `HFRCraft.bat`。首次启动会读取 `engines/\*/engine.json` 建立引擎清单。

源码方式运行：

```
runtime/python/python.exe qtapp/main.py
```

`runtime/python` 是一套自带的独立 CPython 3.12（python-build-standalone，约 1.1 GB，含 `Lib/site-packages` 里的 angr、UnityPy、androguard、uncompyle6、py7zr 等依赖），不依赖系统已装的 Python，也不依赖 venv 的绝对路径，整个目录随产品一起拷贝即可用。构建引擎时用的就是这个解释器。

用法：把 APK / JAR / DLL / EXE / SO / PCK / PAK / RPA / data.win / .pyc / 整个游戏目录拖进首页，或点「选择文件」。分析结束后自动进入工作区，左侧是流水线步骤（每步的引擎、退出码、耗时），中间是产物树，右侧直接预览反编译出的源码。
## 安装包（Windows）

官方发布页：**https://huafeirong.com**。下载 `HFRCraft-Setup-2.0.1.exe` 后双击安装：

- 按**当前用户**安装到 `%LOCALAPPDATA%\Programs\HFRCraft`，不需要管理员权限（应用要在安装目录里写输出与缓存）。
- 单个 exe 内含程序本体、内置 Python 运行时、`engines/` 全部引擎、脚本与 HFRCore 组件，安装后约占用 3.1 GB 磁盘，全部功能离线可用。
- 32 位 NSIS 无法映射约 3 GB 的单一 solid 数据块，因此安装包改用非 solid zlib 压缩（每个文件独立数据块），换来「一个 exe 装完」的体验，代价是安装包比 solid 压缩大约 2–3 倍。
- 安装向导第 2 页是《安全声明》（对应仓库 `docs/SECURITY.md`），必须勾选确认才能继续；声明同时安装为程序目录下的 `SECURITY.md`。
- 安装包**不导入证书、不开启测试签名、不安装内核驱动**；HFRCore 只能在应用内显式确认（勾选 + 输入 HFRCORE + UAC）后启用。
- 开始菜单生成 HFRCraft / 安全声明 / 卸载三项；卸载默认**保留**分析输出目录。
- 安装包未做代码签名，SmartScreen 可能提示"未知发布者"，杀毒软件也可能因内核驱动与逆向工具特征误报（详见安全声明第 3 节）。请用发布页或 `SHA256SUMS.txt` 给出的 SHA-256 校验。
- 2.0.1 同时提供便携版压缩包 `HFRCraft-2.0.1-portable.zip`（解压后运行 `HFRCraft/HFRCraft.exe` 或 `HFRCraft.bat`，无需安装），校验值与安装包一并列在 Release 的 `SHA256SUMS.txt` 中；版本变更见 `docs/RELEASE_NOTES_v2.0.1.md`。


## 反编译策略：首成功 + 手动追补

每个目标默认只自动跑通一条链路，避免一次分析把 5 个 Java 反编译器全刷一遍：

- **Java / Android**：优先 JADX，成功后 CFR、Vineflower、Procyon、JD-Core 不再自动执行，状态显示为「已由 JADX 反编译」。
- **.NET**：优先 ILSpy，dnSpy 作为可补跑的第二引擎（解析层都保留）。
- **原生二进制**：Rizin 元信息与反汇编始终执行，反编译按 angr → RetDec → Cutter → Ghidra 的顺序取首个成功；Boomerang 仅支持 32 位 PE。
- **Rust**：rizin-rust 提取符号与反汇编，angr + Oxidizer 出伪代码，失败才回退 Ghidra。
- **混合目录**：扫描后按 Java / .NET / 原生 / Python / 游戏引擎分桶，各桶单独走上面的策略，并支持一层解包下钻。

## 音频、文本与素材解包

游戏包里的音频库、本地化文本、图片、视频和字体统一由内置媒体解包器处理，产物在输出目录的 `media/` 下按类别分目录保存：

- **音频**：普通音频直接复制；Wwise `.bnk`、FMOD `.fsb`、`.wem`/`.xwb`/`.awb`/`.acb` 用 8 MB 分块扫描内嵌 RIFF/WAVE，逐段导出为 `*_segNNN.wav`，找不到波形时整文件保留为 `.raw` 并在报告中注明需要 fsbext / vgmstream。
- **文本**：按 BOM → UTF-16 启发 → UTF-8 解码（替换率高的按二进制跳过）；`.locres` / `.locmeta` / `.resx` / `.strings` 额外抽出可读字符串，输出 `*.strings.txt`。
- **图片 / 视频 / 字体**：直接复制，DDS/TGA 在 Pillow 可用时转 PNG；`.data` 类文件只计数不复制。
- **报告**：`media-report.md`、`audio-report.md`、`text-report.md`、`media-inventory.json`。

接入方式：单独拖入音频库或文本文件时直接走媒体解包；游戏包（Unity / Unreal / Godot / Ren'Py / GameMaker / 压缩包）解包完成后自动对产物再扫一遍；混合目录会把音频、文本、图片分别作为独立分组各跑一次。

工作区流水线里每个被跳过的步骤右侧都有「补跑」：点一下只用该引擎重跑当前目标，产物并入同一输出目录，且不覆盖缓存索引。

## 动态反编译 · HFRCore（危险功能）

有些目标用 `Assembly.Load(byte[])`、反射、加壳或自研插件加载器把真实代码留在内存里，静态反编译只能看到一层壳。HFRCore 是专门驱动这类目标的动态转储通道：在目标运行时从内核读取其私有内存中的 PE 镜像，重建为磁盘文件，再交给静态流水线继续反编译。

**两条通道**

| 通道 | 条件 | 行为 |
| --- | --- | --- |
| ring0（内核态） | 安装 `HFRCore.sys` + 开启测试签名并重启 | 驱动用 `PsGetProcessSectionBaseAddress` / `MmCopyVirtualMemory` 直接读目标进程私有页，绕过用户态反注入与句柄保护 |
| ring3（用户态兜底） | 无需驱动，管理员权限更好 | `EnumProcessModulesEx + ReadProcessMemory`，能处理大部分动态加载场景，但会被用户态反调试/反转储绕过 |

**必须先知道的风险（对话框里强制阅读后才能继续）**

- 反作弊冲突：目标带 EasyAntiCheat / BattlEye / Vanguard / GameGuard / ACE / mhyprot 等保护时，内核读取会被判定为作弊，可能导致封号或强制退出。程序在启动前扫描系统里的反作弊进程与服务，命中即直接中止。
- 蓝屏：内核驱动任何缺陷（签名、内存布局不匹配、页错误）都可能 BSOD（如 `IRQL_NOT_LESS_OR_EQUAL`、`PAGE_FAULT_IN_NONPAGED_AREA`）。请先保存工作。
- 仅限本地实验：只在自己的机器、虚拟机或已获授权的样本上使用；不要用于线上游戏或他人软件。
- 首次启用会修改系统：确认启用时，程序通过一次 UAC 提权自动把自签名证书 `HFRCoreTest.cer` 导入「受信任的根证书颁发机构」与「受信任的发布者」，开启测试签名（`bcdedit /set testsigning on`），创建并启动 `HFRCore` 内核服务，然后**必须重启**一次。全过程写在对话框的环境检查里；想撤销用「停止 / 卸载驱动」或 `uninstall-driver.cmd`。
- 杀软误报：导入根证书 + 开启测试签名 + 加载未做 EV 签名的内核驱动，是杀软启发式规则里典型的高危组合，Windows Defender 可能直接隔离 `setup_elevated.py`、`HFRCore.sys` 或整个 `hfrcore` 目录。请先把 `D:\HFRCraft`（或便携包目录）加入排除项再启用；被隔离后从隔离区恢复即可，源码里的 `setup_elevated.py` 可以重新生成，不会丢功能。

**使用流程**：首页「动态分析 · HFRCore」→ 阅读并勾选风险确认 → 输入 `HFRCORE` → 选择目标 exe → 设置等待秒数（默认 8 秒，让插件加载完成）→ 开始动态分析。若内核驱动尚未运行，第一次点「开始动态分析」会先弹出一次 UAC：确认后程序自行导入证书、开启测试签名、创建并启动驱动，需要重启时对话框会提示「已开启测试签名，请重启后再次开始」，重启后再次点击即走 ring0；不想动系统就一直用 ring3（安装失败或取消提权时自动回落）。默认只转储「仅存在于内存中的镜像」（`Assembly.Load(byte[])`、手动映射、加壳解压后的模块），系统与框架 DLL 会跳过，避免把时间浪费在无需反编译的库上；转储出的隐藏镜像会按 PE 类型补上 `.dll` 或 `.bin` 后缀。程序会自己启动目标、等待、转储、结束自己启动的进程，然后把转储目录交给静态流水线，工作区里会多出一行 `hfrcore` 步骤与 `hfrcore-dump.json` 报告。

**内存冻结与编辑 · 汇编 / 反编译（内存控制台）**：在 HFRCore 对话框里完成风险勾选与 `HFRCORE` 输入后，点「内存冻结 / 编辑」进入内存控制台（`qtapp/qml/components/MemoryConsole.qml`，后端 `qtapp/core/memedit.py`）。控制台会由 HFRCraft 启动目标 exe 并保持其运行（关闭面板不会结束进程，「断开并结束进程」才结束自己启动的目标）。

- 左侧列出目标已提交的内存区域（地址、大小、保护属性、类型；绿色可写、橙色可执行、其余只读），点击即把起始地址填入地址栏。
- 读取：输入地址与字节数，「读取」显示十六进制 + ASCII。写入：选择类型（`uint8/int8/uint16/.../float64/hex/utf8/utf16le`），填值后「写入」立即生效。
- **硬扫描内存（无需手输地址）**：选好类型并在值栏填入要搜索的值（数值按小端对齐匹配；`hex` 类型支持 `??` 整字节、`?F` / `F?` 半字节通配，例如 `48 8B ?? ?? 89`；也支持 utf8 / utf16le 文本），点右侧「硬扫描内存」即可在后台线程扫描全部已提交内存；默认只扫可写区域（勾选框可改为包含只读区域），按 2 MB 分块 + 重叠读取，命中上限 2000 条，进度与命中数实时显示，可随时「停止扫描」。左侧「扫描结果」列出命中地址与当前字节，点任意一条即自动填入地址并在右侧显示对应十六进制，随后可直接写入或冻结该值，全程无需手输地址。
- 冻结：在「冻结间隔 ms」设定重写间隔后点「冻结此值」，后端为每个地址起一个守护线程持续重写原字节；冻结列表显示地址、字节、间隔、命中次数与错误，可单条「解冻」或「全部解冻」。断开会话时所有冻结线程自动停止。
- 汇编 / 反编译：输入地址后可「反汇编」（Rizin `pd`，按当前地址重标地址）、「伪代码」（Rizin `pdc` 快速 C 视图）；在汇编栏按 `rz-asm` 语法输入指令（如 `mov eax, 1; ret`）点「汇编并写入」把指令字节写进内存（随后自动刷新反汇编）；「转储并反编译」在目标保持运行的情况下调用 HFRCore 转储隐藏镜像并跑常规流水线（ILSpy / RetDec / Ghidra / angr 等完整反编译结果在工作区查看）。默认按 x86-64 反汇编 / 汇编。
- 通道：内核驱动已加载且为带 `WRITE` IOCTL（功能号 0x805，接口版本 0x00010001）的新版时走 ring0 读写（写只读页时驱动在目标上下文中临时改为 PAGE_EXECUTE_READWRITE 后恢复）；否则用 ring3 的 `ReadProcessMemory` / `WriteProcessMemory` / `VirtualProtectEx`。旧版只读驱动（版本 0x00010000）会被识别并提示重建，自动回落 ring3。
- 新增的 ring0 写接口与内存控制台代码已在 2027-01-01 编译通过：`HFRCore.sys`（WDK 26100，已用 HFRCoreTest 自签名并验证签名）与 `hfrcorectl.exe` 已重建到 `hfrcore/bin/`（构建产物不入 Git）。ring3 后端已用自带样本做过冒烟验证（区域枚举、UTF-16 硬扫描命中、写入、冻结/解冻、反汇编、汇编）；GUI 仅验证了可加载与截图，ring0 写路径与驱动仍等待用户在虚拟机中自行验证。已安装的旧驱动 / 旧 `hfrcorectl.exe` 不包含这些改动，使用前需重新签名安装驱动；打包脚本已把 `qtapp.core.memedit` 列入 hidden-import。

**构建（源码）**

```bat
:: 内核驱动：需要 WDK（NuGet 的 microsoft.windows.wdk.x64 亦可）
hfrcore\driver\build-driver.cmd F:\WinADK
hfrcore\driver\setup_elevated.py           :: 提权助手：证书 + 测试签名 + sc create/start（GUI 自动调用）
:: 客户端
cl /O2 /W4 hfrcore\user\hfrcorectl.c /Fe:hfrcore\bin\hfrcorectl.exe advapi32.lib psapi.lib
```

未安装驱动时客户端自动退回 ring3，`hfrcore-dump.json` 里的 `driver` 字段会记录实际使用的通道。

## 界面说明

| 区域 | 作用 |
| --- | --- |
| 首页 | 拖放目标、最近分析（可点开重新分析）、支持格式一览 |
| 工作区 | 流水线步骤 + 产物树 + 代码预览；标签页分为 概览 / 源码 / 资源 / 素材 / 报告 / 日志 |
| 设置 | 输出根目录、源码预览上限、JVM 堆、保留中间文件、运行时路径、清空解析缓存、语言切换 |

## 支持的格式与引擎

| 分类 | 引擎 | 版本 | 状态 |
| --- | --- | --- | --- |
| Android / Java | Apktool | 3.1.0-dirty | 可用 |
| Android / Java | Bytecode Viewer | 2.13.2 | 可用 |
| Android / Java | CFR | 0.153-SNAPSHOT | 可用 |
| Android / Java | dex2jar | 2.x | 可用 |
| Android / Java | Game Extractor | 3.0-basic | 可用 |
| Android / Java | JADX | dev (master 2.x, installDist) | 可用 |
| Android / Java | JD-CLI (JD-Core) | 1.3.0-SNAPSHOT | 可用 |
| Android / Java | JD-GUI (JD-Core CLI) | 1.6.6 (jd-core 1.1.4) | 可用 |
| Android / Java | Krakatau (krak2, Rust rewrite) | 0.1.0 (krakatau2) | 可用 |
| Android / Java | Luyten | 0.7.0 (master) | 可用 |
| Android / Java | Procyon | 0.6.0 | 可用 |
| Android / Java | Recaf | 2.21.14 | 可用 |
| Android / Java | Vineflower | 1.12.0 | 可用 |
| .NET | dnSpyEx (dnSpy.Console) | 6.6.0 | 可用 |
| .NET | ILSpy / ilspycmd | 9.1.0 | 可用 |
| .NET | Reko decompiler | 0.12.6 | 可用 |
| .NET | UAssetAPI + UAssetDump | 2.0.0 | 可用 |
| 原生二进制 | angr | 10.0.8 | 可用 |
| 原生二进制 | angr + Oxidizer | 10.0.8 | 可用 |
| 原生二进制 | Boomerang | 9b205dc | 可用 |
| 原生二进制 | Cutter | 2.5.0 | 可用 |
| 原生二进制 | Decompyle++ (pycdc) | master | 可用 |
| 原生二进制 | Ghidra | 12.2 | 可用 |
| 原生二进制 | HFRCraft Strings | 1.0.0 | 可用 |
| 原生二进制 | repak | 0.2.3 | 可用 |
| 原生二进制 | RetDec | v5.0 | 可用 |
| 原生二进制 | Rizin | 0.10.0 | 可用 |
| 原生二进制 | rizin Rust | 0.10.0 | 可用 |
| 原生二进制 | UPX | 4.2.4 | 可用 |
| Python 与其他 | Androguard | 4.1.4 | 可用 |
| Python 与其他 | Binwalk | 3.2.0 | 可用 |
| Python 与其他 | Capstone | 5.0.7 | 可用 |
| Python 与其他 | enjarify | master (1.0.3-era) | 可用 |
| Python 与其他 | uncompyle6 | 3.9.3 | 可用 |
| Python 与其他 | YARA | 4.5.4 | 可用 |
| Unity | AssetExplorer | 0.1.1 | 可用 |
| Unity | UnityPy | 1.25.4 | 可用 |
| Unreal | UELib (Eliot.UELib) | 1.13 (master) | 可用 |
| Unreal | UnrealReZen | 1.0.0 | 可用 |
| Godot | GDRE Tools (Godot RE Tools) | 2.7.4 | 可用 |
| Cocos Creator | cc-reverse | 2.1.1 | 可用 |
| Ren'Py | rpa2src | 1.0.0rc1 | 可用 |
| Ren'Py | rpycdec | 0.2.0 | 可用 |
| Ren'Py | unrpyc | 2.0.3 | 可用 |
| GameMaker | LibGM (GameMaker data.win) | 0.8.2 | 可用 |
| GameMaker | OpenGMK GM8 Decompiler | 2.2.0 | 可用 |
| 通用资源工具 | Universal Modder | 0.2.0 | 可用 |
| 插件包 | dnSpyEx Plugins (MCP server + HoLLy deobfuscator) | 0.2.0+0.5.2 | 可用 |
| 插件包 | Ghidra Script Collections (0xdea + 0x6d696368) | 2026.11 | 可用 |
| 插件包 | jadx Scripts (Kotlin scripting plugin + examples) | 1.1.2 | 可用 |
| 插件包 | Recaf Plugins (MCP server + WakaTime) | 0.2.0+1.0.0 | 可用 |
| 插件包 | YARA Rules (Yara-Rules/rules) | 2024.04 | 可用 |

## 未构建的引擎

| 引擎 | 原因 |
| --- | --- |
| rev.ng | 需要 LLVM/MLIR ≥ 19.1 SDK，Windows 上不存在；上游文档明确「rev.ng can only run on Linux x86-64」，本次已在 `engines/revng/BUILD_NOTES.md` 留下完整失败记录 |
| UAssetGUI | 桌面编辑器 GUI，无命令行入口；解析能力由 UAssetAPI（UAssetDump）覆盖 |

这两个引擎不会出现在流水线里，清单中保留 engine.json 与原因说明，便于后续补齐。

## 目录结构

```
HFRCraft/
  qtapp/            应用本体（Python 核心 + QML 界面）
    core/           识别、流水线、引擎加载、缓存（无 Qt 依赖）
    qml/            EvolveUI 风格的界面
    bridge.py       核心与界面的桥接层
  engines/          每个引擎一个目录，engine.json 描述入口、能力、冒烟结果
  runtime/          内置 JRE 21 与 Python 3.12 运行时
  scripts/          辅助脚本（引擎冒烟、打包等）
  build/            构建脚本与日志
  output/           默认输出根目录（每次分析一个子目录）
  release/          打包产物
```

## 从源码构建

1. 引擎：按 `ENGINE_CONTRACT.md` 的约定，每个引擎在 `engines/<slug>/` 下提供 `engine.json`（slug、runtime、entry、capabilities、smoke）。JADX、CFR、Vineflower、Procyon、dnSpy、Recaf、Rizin、Boomerang、Cutter（含 rz-ghidra）、GDRE Tools 等均由上游源码构建；Ghidra 为官方 release 安装后由其脚本接口驱动；RetDec 使用官方 Windows release（上游源码构建需 LLVM 分支，已如实标注 builtFromSource=false）。
2. 核心自检：

```
runtime/python/python.exe qtapp/core/selftest.py
```

3. 打包便携版：

```
runtime/python/python.exe build/package_qt.py
```

产物在 `release/HFRCraft/`，包含 `HFRCraft.exe`、`engines/`、`runtime/`。

## 缓存与设置

- 缓存索引位于输出根目录下的 `.hfr-cache/`，每个分析目录写入 `analysis.json`。
- 缓存键包含：目标路径、大小、修改时间、内容摘要（文件取首尾分块 SHA1，目录取文件清单摘要）、引擎集合指纹、设置指纹（JVM 堆、预览上限、保留中间文件、输出根）。
- 任一条件变化或手动「重新运行」都会强制重新分析；设置页可一键清空解析缓存。

## 已知限制

- Ghidra 反编译单次调用较慢（小样本约 0.5–5 分钟），原生目标已先跑 RetDec / Cutter，Ghidra 作为更完整的反编译与清单补足；Rust 目标在 angr 出伪代码后不再调用 Ghidra。
- Boomerang 的 Win32 PE 载入器只支持 32 位目标，64 位样本会自动跳过该步。
- angr + Oxidizer 输出的是「Rust 形态伪代码」：函数边界与符号正确，控制流仍带 IR 痕迹，不是可直接编译的源码。
- Krakatau 使用其 Rust 重写版 krak2；Krakatau 的 Java 版类文件解析能力已由 JADX/CFR 等覆盖。
- 游戏资源还原依赖各引擎自身输出，复杂自定义打包格式可能只提取到部分内容。
- UE5 IoStore（.utoc / .ucas）：离线可以解析 TOC 头、条目数与资源名（测试样本 6432 条、4302 个资源名），但 payload 为 Oodle 压缩，缺少 Oodle 运行时无法解包；Oodle 压缩的 .pak 条目同理，会标记为跳过而不是报错。
- 混合目录按类别限流（原生 48、Python 48、Java/.NET 16、Unreal 8、Unity 12…），清单报告会注明因超限被跳过的文件。

## 许可

本程序仅打包各上游工具的开源发行物，使用时请遵守各自许可证；请仅对自己拥有授权的目标进行逆向分析。
