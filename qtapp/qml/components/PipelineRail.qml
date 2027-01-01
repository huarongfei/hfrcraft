import QtQuick
import QtQuick.Layouts

Item {
    id: root
    property var steps: []
    property real nowMs: Date.now()
    readonly property var stepZh: ({
        "apktool": "解析清单与资源",
        "jadx": "反编译为 Java",
        "cfr": "CFR 反编译",
        "vineflower": "Vineflower 反编译",
        "procyon": "Procyon 反编译",
        "jdcli": "JD-Core 反编译",
        "ilspy": "ILSpy 反编译 .NET 程序集",
        "dnspy": "dnSpy 反编译",
        "rizinrust": "恢复 Rust 符号",
        "angrrust": "还原 Rust 伪代码",
        "ghidra": "Ghidra 反编译",
        "rizin": "反汇编与检查",
        "rzbin": "二进制元数据",
        "disasm": "反编译入口点",
        "angr": "符号执行与 CFG",
        "retdec": "RetDec 反编译",
        "iostore": "IoStore 资源清单",
        "hfrcore": "动态转储（HFRCore）",
        "media": "解包媒体资源",
        "cutter": "Cutter 反编译 main",
        "boomerang": "Boomerang 反编译",
        "pycdc": "反编译字节码",
        "uncompyle6": "Uncompyle6 反编译",
        "unzip": "解压归档",
        "unitypy": "导出 Unity 资源",
        "assetexplorer": "浏览 Unity 包",
        "repak": "列出 pak 内容",
        "repak-unpack": "解包 pak 内容",
        "uassetapi": "导出 UAsset 为 JSON",
        "uelib": "解析包头",
        "unrealrezen": "UnrealReZen 检查 pak",
        "unreal-fallback": "内置检查 Unreal 载荷",
        "pck": "解包 PCK 归档",
        "gdsdecomp": "反编译 GDScript 字节码",
        "rpa": "解包 RPA 归档",
        "rpyc": "反编译 rpyc 脚本",
        "gm": "反编译 data.win",
        "cocos": "检查 Cocos Creator 项目",
        "cc-reverse": "还原 Cocos 脚本",
        "fallback": "检查未知二进制",
        "multi-java": "反编译 Java 目标",
        "multi-dotnet": "反编译 .NET 目标",
        "multi-native": "反编译原生二进制",
        "multi-rust": "反编译 Rust 目标",
        "multi-python": "反编译 Python 字节码",
        "multi-unity": "处理 Unity 资源",
        "multi-unreal": "处理 Unreal 资源",
        "multi-godot": "处理 Godot 资源",
        "multi-renpy": "处理 Ren'Py 资源",
        "multi-gamemaker": "处理 GameMaker 资源",
        "multi-cocos": "处理 Cocos 资源",
        "multi-archive": "解压归档",
        "multi-audio": "解包音频资源",
        "multi-text": "抽取文本与本地化",
        "multi-source": "收集源码"
    })
    readonly property var stepEn: ({
        "apktool": "Decode manifest & resources",
        "jadx": "Decompile to Java",
        "cfr": "Decompile with CFR",
        "vineflower": "Decompile with Vineflower",
        "procyon": "Decompile with Procyon",
        "jdcli": "Decompile with JD-Core",
        "ilspy": "Decompile .NET assembly",
        "dnspy": "Decompile with dnSpy",
        "rizinrust": "Recover Rust symbols",
        "angrrust": "Decompile Rust pseudocode",
        "ghidra": "Decompile with Ghidra",
        "rizin": "Disassemble & inspect",
        "rzbin": "Binary metadata",
        "disasm": "Decompile entry point",
        "angr": "Symbolic execution & CFG",
        "retdec": "Decompile with RetDec",
        "iostore": "IoStore asset listing",
        "hfrcore": "Dynamic dump (HFRCore)",
        "media": "Extract media assets",
        "cutter": "Decompile main with Cutter",
        "boomerang": "Decompile with Boomerang",
        "pycdc": "Decompile bytecode",
        "uncompyle6": "Decompile bytecode",
        "unzip": "Extract archive",
        "unitypy": "Export Unity assets",
        "assetexplorer": "Browse Unity bundle",
        "repak": "List pak contents",
        "repak-unpack": "Extract pak contents",
        "uassetapi": "Dump UAsset to JSON",
        "uelib": "Dump package header",
        "unrealrezen": "Inspect pak with UnrealReZen",
        "unreal-fallback": "Inspect Unreal payload",
        "pck": "Extract PCK archive",
        "gdsdecomp": "Decompile GDScript bytecode",
        "rpa": "Extract RPA archive",
        "rpyc": "Decompile rpyc scripts",
        "gm": "Decompile data.win",
        "cocos": "Inspect Cocos Creator project",
        "cc-reverse": "Reverse Cocos scripts",
        "fallback": "Inspect unknown binary",
        "multi-java": "Decompile Java targets",
        "multi-dotnet": "Decompile .NET targets",
        "multi-native": "Decompile native binaries",
        "multi-rust": "Decompile Rust targets",
        "multi-python": "Decompile Python bytecode",
        "multi-unity": "Process Unity assets",
        "multi-unreal": "Process Unreal assets",
        "multi-godot": "Process Godot assets",
        "multi-renpy": "Process Ren'Py assets",
        "multi-gamemaker": "Process GameMaker assets",
        "multi-cocos": "Process Cocos assets",
        "multi-archive": "Extract archives",
        "multi-audio": "Extract audio assets",
        "multi-text": "Extract text & localization",
        "multi-source": "Collect sources"
    })
    function stepDetail(step) {
        if (!step) return ""
        var d = String(step.detail || "")
        if (d.indexOf("Already decompiled by ") === 0) {
            var who = d.substring(21)
            var cut = who.indexOf(" \u2014 ")
            if (cut > 0) who = who.substring(0, cut)
            return loc.lang === "en" ? d : ("\u5df2\u7531 " + who + " \u53cd\u7f16\u8bd1\uff0c\u53ef\u70b9\u51fb\u8865\u8dd1")
        }
        if (d.indexOf("Skipped \u2014 manual engine selection:") === 0) {
            return loc.lang === "en" ? d : ("\u8df3\u8fc7\uff1a\u624b\u52a8\u6307\u5b9a\u5f15\u64ce " + d.split(":").pop().trim())
        }
        if (d.indexOf("not reached") === 0) return loc.lang === "en" ? d : "\u672a\u6267\u884c\uff0c\u53ef\u5728\u5de5\u4f5c\u533a\u8865\u8dd1"
        return d
    }
    function stepTitle(step) {
        if (!step) return ""
        var table = loc.lang === "en" ? stepEn : stepZh
        var id = step.id ? String(step.id) : ""
        var cut = id.lastIndexOf("\u00b7")
        if (cut >= 0) id = id.substring(cut + 1)
        var nested = id.indexOf("-d1")
        if (nested > 0) id = id.substring(0, nested)
        var label = table[id]
        return label === undefined ? (step.title || "") : label
    }
    implicitHeight: column.implicitHeight

    function glyph(status) {
        if (status === "done") return "\uf00c"
        if (status === "error") return "\uf00d"
        if (status === "skip") return "\uf068"
        if (status === "running") return "\uf110"
        return "\uf111"
    }
    function tone(status) {
        if (status === "done") return pal.ok
        if (status === "error") return pal.err
        if (status === "skip") return pal.warn
        if (status === "running") return pal.accentSoft
        return pal.dim
    }
    function duration(step) {
        if (!step || !step.startedAt) return ""
        var end = step.finishedAt
        if (!end && step.status === "running") end = root.nowMs
        if (!end) return ""
        return util.fmtDuration(Math.max(0, end - step.startedAt))
    }

    Column {
        id: column
        width: parent.width
        spacing: 0

        Repeater {
            model: root.steps.length > 0 ? root.steps : [{ id: "empty", title: loc.t("ws.pending"), status: "pending" }]
            delegate: Item {
                id: row
                width: column.width
                height: 56
                property var step: modelData
                property string st: (step && step.status) || "pending"

                Rectangle {
                    x: 13
                    y: 32
                    width: 1
                    height: parent.height - 26
                    color: pal.borderSoft
                    visible: index < root.steps.length - 1
                }

                Rectangle {
                    x: 0
                    y: 4
                    width: 26
                    height: 26
                    radius: 13
                    color: Qt.rgba(root.tone(row.st).r, root.tone(row.st).g, root.tone(row.st).b, 0.12)
                    border.width: 1
                    border.color: Qt.rgba(root.tone(row.st).r, root.tone(row.st).g, root.tone(row.st).b, 0.35)

                    Text {
                        id: glyphText
                        anchors.centerIn: parent
                        text: root.glyph(row.st)
                        font.family: iconFont.name
                        font.pixelSize: 11
                        color: root.tone(row.st)
                    }
                    RotationAnimator on rotation {
                        target: glyphText
                        from: 0
                        to: 360
                        duration: 900
                        loops: Animation.Infinite
                        running: row.st === "running"
                    }
                }

                Column {
                    anchors.left: parent.left
                    anchors.leftMargin: 39
                    anchors.right: parent.right
                    anchors.rightMargin: 52
                    anchors.top: parent.top
                    anchors.topMargin: 4
                    spacing: 2

                    Text {
                        width: parent.width
                        text: root.stepTitle(row.step)
                        color: row.st === "pending" || row.st === "skip" ? pal.dim : pal.text
                        font.pixelSize: 12
                        font.bold: row.st === "running"
                        elide: Text.ElideRight
                    }
                    Text {
                        width: parent.width
                        text: {
                            if (!row.step) return ""
                            var bits = []
                            if (row.step.engine) bits.push(row.step.engine)
                            if (row.step.detail) bits.push(root.stepDetail(row.step))
                            return bits.join("  ·  ")
                        }
                        color: pal.dim
                        font.pixelSize: 9
                        elide: Text.ElideRight
                    }
                }

                Text {
                    anchors.right: parent.right
                    anchors.top: parent.top
                    anchors.topMargin: 6
                    text: root.duration(row.step)
                    color: row.st === "running" ? pal.accentSoft : pal.dim
                    font.pixelSize: 9
                    font.family: "Cascadia Mono"
                }

                Text {
                    anchors.right: parent.right
                    anchors.top: parent.top
                    anchors.topMargin: 28
                    visible: row.st === "skip" && row.step && row.step.engine !== undefined
                    text: loc.lang === "en" ? "RUN" : "补跑"
                    color: runArea.containsMouse ? pal.accentSoft : pal.dim
                    font.pixelSize: 9
                    MouseArea {
                        id: runArea
                        anchors.fill: parent
                        anchors.margins: -4
                        hoverEnabled: true
                        cursorShape: Qt.PointingHandCursor
                        onClicked: app.supplement(row.step.engine)
                    }
                }
            }
        }
    }
}
