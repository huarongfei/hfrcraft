# HFRCraft 2.0.0

发布日期：2027-01-01。Windows x64，单文件 NSIS 安装包 + 便携版目录。程序本体、内置 CPython 3.12 与 JRE、54 个逆向引擎、HFRCore 组件全部离线可用。

## 2.0.0 新增：HFRCore 内存控制台

在 HFRCore 对话框中完成风险勾选与 `HFRCORE` 输入后，点「内存冻结 / 编辑」进入内存控制台。控制台由 HFRCraft 启动目标 exe 并保持运行，可随时断开并结束自己启动的进程。

- **硬扫描内存，无需手输地址**：选择类型并填值后点「硬扫描内存」，后台线程扫描全部已提交可读内存（默认仅可写区域，可勾选包含只读）。数值按小端对齐匹配；`hex` 类型支持 `??` 整字节、`?F` / `F?` 半字节通配（如 `48 8B ?? ?? 89`）；支持 utf8 / utf16le 文本。2 MB 分块 + 重叠读取避免跨块漏检，实时显示进度与命中数，可随时停止，最多返回 2000 条。左侧「扫描结果」列出命中地址与当前值，点击自动填入地址并显示十六进制，无需手输地址。
- **内存读取与编辑**：左侧列出已提交内存区域（地址 / 大小 / 保护属性 / 类型）；十六进制 + ASCII 读取（1 B–64 KB）；按 `uint8/int8/uint16/int16/uint32/int32/uint64/int64/float32/float64/hex/utf8/utf16le` 读取与写入，写入立即生效。
- **内存冻结**：为冻结地址启动守护线程，按设定间隔（默认 100 ms，10–60000 ms）持续重写原值；冻结列表显示字节、间隔、命中次数与错误，可单条解冻或全部解冻；断开会话时全部冻结线程自动停止。
- **汇编与反编译**：在地址处「反汇编」（Rizin `pd`，按当前地址重标）、「伪代码」（Rizin `pdc` 快速 C 视图）、按 `rz-asm` 语法输入指令后「汇编并写入」（写入后自动刷新反汇编）；「转储并反编译」在目标保持运行的前提下转储隐藏镜像并走既有完整反编译流水线（ILSpy / dnSpy / RetDec / Ghidra / angr 等）。
- **ring0 写通道**：`HFRCore.sys` 新增 `WRITE` IOCTL（功能号 `0x805`，接口版本 `0x00010001`），ring0 读 / 写；写只读页时在目标上下文中临时修改页保护并在写入后恢复。客户端 `hfrcorectl.exe` 新增 `write` 命令。驱动接口过旧（0x00010000）时自动识别并回落 ring3 的 `ReadProcessMemory / WriteProcessMemory / VirtualProtectEx`。
- **风险提示强化**：HFRCore 对话框新增内存改写 / 冻结风险条款；内存控制台仅可通过风险确认后的入口打开。硬扫描与读取为只读操作；写入、冻结、汇编写入会立即改写目标内存，可能导致目标崩溃、存档损坏或反作弊判定篡改。

## 构建与验证状态

- 驱动 `HFRCore.sys`（WDK 26100，接口 1.1）与 `hfrcorectl.exe` 已重新编译；驱动已用 HFRCoreTest 自签证书签名并通过 `signtool verify /pa`。
- Python 内存后端（`qtapp/core/memedit.py`）与桥接层通过 AST 语法检查；QML 界面未做运行测试。**本版内存控制台的扫描、写入、冻结、汇编与反编译功能均未做运行测试**，请在虚拟机或自己的实验进程中验证；ring0 仍要求测试签名并在重启后加载驱动。
- 安装包与便携版均未做代码签名，SmartScreen 或杀毒软件可能因 NSIS 打包器、未签名内核驱动与逆向工具特征误报；安装包不导入证书、不开启测试签名、不安装任何驱动。

## 资源校验（SHA-256）

```
6ec42c877f51244847ea78617d288a54d4125d3655e7440fbb1e73f1f44cfecc  HFRCraft-Setup-2.0.0.exe
df6e900fca53a411ac041e64c127f609f1bf665bf041d1f066402c67df11b190  HFRCraft-2.0.0-portable.zip
9300433638b12541f1658850b85145180e85ec563b34e0e154a11db08bf5faf7  HFRCraft/HFRCraft.exe
```

官网：https://huafeirong.com　仓库：https://github.com/huarongfei/hfrcraft

安全声明见 `docs/SECURITY.md`（安装向导第 2 页为同一份声明，需勾选确认）。