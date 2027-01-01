# HFRCraft 安全声明

**产品**：HFRCraft · 逆向工程套件　**版本**：2.0.1　**发布日期**：2027-01-01
**官方站点**：https://huafeirong.com　**发布者**：华飞荣（HuaFeiRong）

> 本文件同时随安装包分发（安装向导第二页即本声明），并安装到程序目录下的 `SECURITY.md`。
> 请在使用前完整阅读，尤其是第 4 节（HFRCore 内核组件）与第 5 节（合规使用）。

---

## 1. 来源与完整性

1. 本安装包仅应来自 **https://huafeirong.com** 或其正式发布页。任何第三方下载站、网盘、群文件转发的副本，均**不受信任**，可能被替换或捆绑。
2. 每个正式发布的安装包都会在发布页给出 **SHA-256** 校验值；安装前请自行比对：

   ```
   certutil -hashfile HFRCraft-Setup-2.0.1.exe SHA256
   ```

3. 校验值不一致 = 文件已被篡改，请立即删除，不要运行，并通过官方站点反馈。

---

## 2. 本程序做什么、不做什么

| 项目 | 说明 |
| --- | --- |
| 联网 | **不联网**。程序运行期间不发起任何网络请求，不上传文件、不上报使用数据、无遥测、无广告、无账号体系。 |
| 数据位置 | 全部留在本机：分析产物写入你设置的**输出目录**（默认安装目录下的 `output`），解析缓存在 `.hfr-cache`，最近记录保存在本机配置中。 |
| 文件修改 | 静态分析只**读取**被分析的目标，不改写、不注入、不驻留。第 4 节的 HFRCore 在你显式启用后由你指定目标：动态转储默认只读；只有你在内存控制台里主动点击「写入 / 冻结此值 / 汇编并写入 / 转储并反编译」时，才会改写该运行中进程的内存或让它被反编译。 |
| 权限 | 安装与日常使用**不需要管理员权限**（按当前用户安装）。仅在启用 HFRCore 内核组件时，才会请求一次管理员授权。 |
| 后台行为 | 无常驻服务、无开机自启、无计划任务。关闭窗口即退出。 |

安装包内含：主程序（PyInstaller 封装的 Qt 6 界面 + Python 3.12 核心）、内置 JRE、内置 CPython、54 个引擎清单（52 个可用）与插件包。全部离线可用。

---

## 3. 关于"未签名"与杀毒软件误报（请务必阅读）

本程序**没有购买商业代码签名证书**，因此：

- Windows SmartScreen 可能提示"Windows 已保护你的电脑 / 未知发布者"。这是**未签名**的常规提示，不代表文件有毒；请用第 1 节的 SHA-256 自行校验来源。
- 部分杀毒软件可能**误报**，常见原因如下（均为本程序的真实组成，而非恶意行为）：

| 组成 | 为何触发启发式 |
| --- | --- |
| NSIS 自解压安装包 | 打包器常被用于投放恶意软件，属于高误报类别。 |
| `hfrcore/HFRCore.sys` | 未签名的内核态驱动文件（仅在你启用 HFRCore 并自行签名后才会被加载）。 |
| `hfrcore/bin/hfrcorectl.exe` | 会调用 `OpenProcess`/`ReadProcessMemory` 读取指定进程内存，行为特征与注入器相似。 |
| `engines/upx`, `rizin`, `strings`, `binwalk`, `yara` | 逆向工程与脱壳工具本身就会被标记为"黑客工具"。 |
| `engines/ghidra` 内置样本、`yara-rules` 插件 | 规则与测试样本中包含真实恶意代码特征字符串。 |

**建议**：将安装目录加入杀毒软件排除项，或在隔离环境中使用。若你的杀软报毒，请把**文件名 + 报毒名称 + 哈希**反馈到官方站点，我们会核对并说明，但请不要在未确认来源的情况下直接放行。

> 说明：安装向导**不会**替你导入证书、开启测试签名、安装驱动或修改启动配置。这些操作全部需要你在应用内显式确认，并再次通过 UAC 授权。

---

## 4. HFRCore（危险功能）专项声明

HFRCore 用于分析"动态加载、加壳、只在内存中存在"的目标：它在**内核态**读取目标进程内存，转储其中的 PE 镜像，再交给常规流水线反编译。它的**内存控制台**进一步提供对整个目标进程已提交内存的**硬扫描**（按类型/值或带通配的字节模式自动搜索所有可写区域并列出命中地址，无需手输地址；扫描本身只读，不修改目标）、内存区域浏览、十六进制读取、按类型写入（整数 / 浮点 / 十六进制字节 / UTF-8 / UTF-16）、**内存冻结**（用户态线程按固定间隔持续重写原值）、按汇编指令写入（Rizin rz-asm）以及反汇编 / 伪代码视图；ring0 写路径使用驱动的 `WRITE` IOCTL（需重新编译并重签驱动），未重建或未加载新驱动时自动退回 ring3 的 `WriteProcessMemory`。

**这不是普通功能，请把它当作一次系统级实验：**

1. **蓝屏风险**：内核驱动 `HFRCore.sys` 的任何缺陷（签名不匹配、版本不符、内存布局差异、与其它安全软件冲突）都可能导致 `BSOD`（如 `IRQL_NOT_LESS_OR_EQUAL`、`PAGE_FAULT_IN_NONPAGED_AREA`）。请先保存工作。
2. **内存改写风险（新增）**：内存控制台里的「写入」「冻结此值」「汇编并写入」会立即改写目标进程的内存或指令字节（「硬扫描内存」及读取操作只读）；冻结会按间隔持续覆写原值。改错一个数值或指令、冻结了堆指针或关键变量，都可能导致目标崩溃、存档 / 数据损坏、反作弊判定篡改或封号；写入驱动无法改写的页时还要临时修改页保护并恢复，这同样可能触发系统不稳定。程序在打开控制台前仍要求勾选风险并输入 `HFRCORE`。
3. **必须开启测试签名**：加载未签名驱动需 `bcdedit /set testsigning on` 并**重启**。测试签名模式会降低系统整体驱动校验强度，用完后建议关闭（`bcdedit /set testsigning off`）。开启测试签名在部分机器上会与反作弊、磁盘加密、安全启动策略冲突。
4. **反作弊与封号**：目标若带 EasyAntiCheat / BattlEye / Vanguard / GameGuard / ACE / nProtect 等保护，内核读取会被判定为作弊，轻则强制退出，重则**永久封号**。程序会检测常见反作弊进程并在检测到时中止，但**检测不可能覆盖全部情形**，后果由使用者承担。
5. **仅限合法场景**：只在你**自己的机器**、**虚拟机**或**已获书面授权**的样本上使用。不得用于绕过在线游戏反作弊、破解商业授权、或分析他人系统。
6. **默认不启用**：安装包只包含驱动文件与客户端源码，**不安装服务、不加载驱动、不开启测试签名**。启用流程必须经过：阅读风险 → 勾选确认 → 手动输入 `HFRCORE` → UAC 授权。
7. **可撤销**：应用内提供"停止 / 卸载驱动"，或手动执行 `sc stop HFRCore` 与 `sc delete HFRCore`；证书可用 `certmgr.msc` 从"受信任的根证书颁发机构"中删除 `HFRCoreTest`。

**若你不清楚上述任何一条的含义，请不要启用 HFRCore。**

---

## 5. 合规使用

- 你只能分析**你拥有**、**已获授权**或**法律允许**分析的软件。反编译受许可协议与著作权法约束。
- 反编译产物（源码、资源、清单）不得公开传播、不得用于商业再分发，除非你拥有相应权利。
- 不得将本工具用于制作外挂、绕过授权校验、侵犯他人隐私或破坏计算机信息系统。
- 使用本工具产生的一切后果（含数据丢失、系统损坏、账号封禁、法律纠纷）由使用者自行承担；作者不对使用后果作任何担保。

---

## 6. 第三方组件与许可

本程序集成了大量开源项目（JADX、CFR、Vineflower、Procyon、Apktool、ILSpy、dnSpyEx、Ghidra、Rizin、Cutter/rz-ghidra、RetDec、Boomerang、angr、pycdc、UnityPy、repak、UAssetAPI、gdsdecomp、unrpyc 等），以及 Qt 6、PyInstaller、EvolveUI、FontAwesome。

- 各引擎保留其原始许可证，随引擎目录分发（见 `engines/<引擎>/LICENSE*` 与 `engines/*/README.md`）。
- 插件包（Ghidra 脚本、YARA 规则、JADX 脚本、dnSpy 插件、Recaf 插件）遵循各自上游许可。
- 本程序对上述组件的使用不改变其许可条款；如与你的使用场景冲突，请遵守更严格的一方。

---

## 7. 数据与卸载

- 卸载程序只删除**程序目录**与快捷方式；**不会**删除你的输出目录与缓存（可能在程序目录之外）。
- 如需彻底清理：手动删除输出目录、`.hfr-cache`、以及 `%LOCALAPPDATA%\hfrcraft` 下的配置。
- 程序不收集任何个人信息；最近的打开记录仅保存在本机。

---

## 8. 问题反馈与安全报告

发现疑似漏洞、误报、或被篡改的安装包，请通过官方站点 **https://huafeirong.com** 联系，并附上：版本号、安装包 SHA-256、复现步骤、系统版本。请勿在公开渠道发布未修复的漏洞细节。

---

## English Summary

HFRCraft 2.0.1 (publisher: HuaFeiRong, official site **https://huafeirong.com**) runs fully offline: no telemetry, no uploads, no background services. The installer is **not code-signed**, so SmartScreen/AV may warn; verify the published SHA-256 before running. The HFRCore component ships an **unsigned kernel driver** that is **never installed or loaded by the installer**; enabling it requires test-signing, a reboot, administrator approval, and explicit in-app consent, and carries real risks of **BSOD and anti-cheat bans**. Use it only on your own machines, VMs, or authorized samples. Analyze only software you own or are licensed to analyze; do not redistribute decompiled output. Third-party engines retain their upstream licenses. Report issues via the official site.
