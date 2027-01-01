# HFRCraft 2.0.1

发布日期：2027-01-01。Windows x64，单文件 NSIS 安装包与便携版压缩包，全程离线。

## 本版修复：界面整理

- **内存控制台重排为三栏**，缓解 2.0.0 中控件密集、层级混乱的问题（`qtapp/qml/components/MemoryConsole.qml`）：
  - 顶部统一「类型 / 值 / 冻结间隔 ms」操作栏，右侧直接「写入」「冻结此值」，不再分散在多个行里。
  - 左栏：内存区域列表 + 扫描结果列表，硬扫描（仅可写 / 硬扫描内存 / 停止）与进度说明集中在此。
  - 中栏：地址栏（地址、读取字节、读取）+ 一个大型查看区，用「十六进制 / 反汇编 / 伪代码」三个页签切换，不再同时堆叠两个输出框。
  - 右栏：冻结列表（卡片式条目、解冻 / 全部解冻）+ 独立的「汇编并写入（x86-64）」卡片。
  - 底部状态栏显示最近一次操作结果（成功 / 失败颜色区分），并排放置「转储并反编译」「断开并结束进程」「关闭面板」。
- **HFRCore 对话框**：页脚文案精简为「可读写目标内存 · 写入立即生效」，入口按钮更名为「内存控制台」，避免 820 px 弹窗页脚拥挤。
- 新增 QA 启动钩子 `HFRCRAFT_VIEW=memconsole` + `HFRCRAFT_MEM=<exe>`，用于直接打开内存控制台截图核对。

## 验证状态

- ring3 后端冒烟测试通过（自带 `testdata/hfrcore/bin/Release/net10.0/Host.exe` 样本，py 直接驱动 `qtapp.core.memedit`）：连接成功；枚举 486 个内存区域（161 个可写）；对 UTF-16 文本 `Hello, HFRCraft!` 硬扫描命中 5 处（扫描 6.1 MB，0.03 s）；读取 / 同字节写入成功；冻结 50 ms 间隔在 0.35 s 内命中 7 次、无错误；全部解冻成功；Rizin 反汇编 `90 90 C3` 得到 `nop; nop; ret`；`rz-asm` 将 `nop; ret` 汇编为 `90c3`。
- 源码态 GUI 已分别以 `HFRCRAFT_VIEW=memconsole`（连接样本）和 `HFRCRAFT_VIEW=hfrcore` 启动并截图，QML 日志无错误 / 警告（`output/qa-mem-ui2.png`、`output/qa-hfrcore-dialog-v2.png`）。
- **未验证**：ring0 驱动写路径、旧版只读驱动的回落提示、计划任务 / 安装向导安装与卸载流程、真实目标上的反编译全流程；GUI 交互仅经启动加载与截图，未做完整点击回归。驱动仍需用户在虚拟机中自行开启测试签名并验证。
- 安装包与便携版未做代码签名；杀软可能因 NSIS 打包器、未签名内核驱动与逆向工具特征误报。安装包不导入证书、不开启测试签名、不安装驱动。

## 资源校验（SHA-256）

```
e85f5300ca15359074c42e4dc807e5d12b25688313f2a5d79320a74b4a1bc0b2  HFRCraft-Setup-2.0.1.exe
ddd231b143837f54dad4c71ba1bbf0d0c36bc6f9408c7fd0b047d2ed34020d1f  HFRCraft-2.0.1-portable.zip
f7d547575b62200c58fba77176b4a5589203548a9896bfea43384af9d1e20eef  HFRCraft/HFRCraft.exe
```

官网：https://huafeirong.com　仓库：https://github.com/huarongfei/hfrcraft

安装向导第 2 页为安全声明（同 `docs/SECURITY.md`），必须勾选确认。旧版 2.0.0 保持原样，本版为界面整理后的 patch 发布。