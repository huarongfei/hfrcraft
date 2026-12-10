# HFRCraft 1.0.0

单文件安装包（1.09 GB，Windows x64，按用户安装，无需管理员）。内含程序本体、内置 CPython 3.12 与 JRE、54 个逆向引擎、HFRCore 组件，全程离线可用。

## 校验（SHA-256）

```
05535f18a103bc39077f7842db148ce4d96ca6ba7a84688acd53f68f30d6ae5f  HFRCraft-Setup-1.0.0.exe
```

官网：https://huafeirong.com

安装向导第二页为安全声明（`docs/SECURITY.md`），必须勾选后才能继续。安装包未做代码签名，SmartScreen 可能提示未知发布者，杀软也可能因 NSIS 打包器、内核驱动文件与逆向工具特征误报，请先比对 SHA-256。

## 主要功能

- 拖放即分析：自动识别 APK / JAR / DLL / EXE / SO / 游戏包 / 混合目录
- 54 个引擎：JADX、CFR、Vineflower、Procyon、JD-Core、ILSpy、dnSpy、Ghidra、Rizin、angr、RetDec、Cutter、UnrealReZen、repak、UnityPy、AssetRipper、unrpyc 等
- 首成功策略 + 「补跑」按钮：同类引擎只自动跑首个成功的，其余保留手动入口
- 混合目录分桶、一层解包下钻、缓存复用、媒体与文本批量提取
- HFRCore（危险功能）：动态转储内存中才存在的 .NET 镜像，可选 ring0 驱动，默认不启用
