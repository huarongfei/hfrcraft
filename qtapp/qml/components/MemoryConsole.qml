import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../../ui/EvolveUI/components"

// HFRCore live memory console: hex viewer, typed values, freeze, asm patch,
// disassembly and pseudo-C. Only reachable after the HFRCore dialog's risk
// acknowledgement + typed confirmation. Writes hit the live process immediately.
Popup {
    id: root
    modal: true
    focus: true
    closePolicy: Popup.NoAutoClose
    width: 1240
    height: 820
    anchors.centerIn: Overlay.overlay
    padding: 0

    property var sessionInfo: ({})
    property var regions: []
    property var freezeList: []
    property var readInfo: ({})
    property var scanResults: []
    property bool scanning: false
    property string scanNote: ""
    property string outputTitle: ""
    property string outputText: ""
    property string statusNote: ""
    readonly property var kindList: ["uint8", "int8", "uint16", "int16", "uint32", "int32", "uint64", "int64", "float32", "float64", "hex", "utf8", "utf16le"]

    function tx(zh, en) { return loc.lang === "en" ? en : zh }

    function openConsole(path, waitMs) {
        root.sessionInfo = ({})
        root.regions = []
        root.freezeList = []
        root.readInfo = ({})
        root.scanResults = []
        root.scanning = false
        root.scanNote = ""
        root.outputTitle = ""
        root.outputText = ""
        root.statusNote = tx("正在启动目标并等待其初始化…", "Launching the target and waiting for it to initialise…")
        root.open()
        app.mem_open(path, waitMs)
    }

    function doRead() {
        var r = app.mem_read(addrField.text, parseInt(sizeField.text))
        root.readInfo = r || ({})
        if (r && r.ok)
            root.statusNote = tx("读取成功：", "Read OK: ") + r.size + tx(" 字节 @ ", " bytes @ ") + r.addressHex
        else
            root.statusNote = tx("读取失败：", "Read failed: ") + ((r && r.error) || "")
    }

    function doWrite() {
        var r = app.mem_write(addrField.text, kindBox.currentText, valueField.text)
        if (r && r.ok) {
            var note = tx("已写入 ", "Wrote ") + r.size + tx(" 字节 @ ", " bytes @ ") + r.addressHex + "  [" + r.hex + "]"
            root.doRead()
            root.statusNote = note
        } else {
            root.statusNote = tx("写入失败：", "Write failed: ") + ((r && r.error) || "")
        }
    }

    function doFreeze() {
        var ms = parseInt(intervalField.text)
        if (isNaN(ms) || ms < 10) ms = 100
        var r = app.mem_freeze(addrField.text, kindBox.currentText, valueField.text, ms)
        if (r && r.ok) {
            root.freezeList = r.freezes || []
            root.statusNote = tx("已冻结 @ ", "Frozen @ ") + r.addressHex + tx("，每 ", ", every ") + ms + " ms 重写一次"
        } else {
            root.statusNote = tx("冻结失败：", "Freeze failed: ") + ((r && r.error) || "")
        }
    }

    function doUnfreeze(id) {
        var r = app.mem_unfreeze(id)
        root.freezeList = (r && r.freezes) ? r.freezes : []
        if (!(r && r.ok))
            root.statusNote = tx("解冻失败：", "Unfreeze failed: ") + ((r && r.error) || "")
    }

    function doUnfreezeAll() {
        var r = app.mem_unfreeze_all()
        root.freezeList = (r && r.freezes) ? r.freezes : []
        if (r && r.ok)
            root.statusNote = tx("已解冻全部地址。", "All addresses unfrozen.")
    }

    function doDisasm() {
        var cnt = parseInt(countField.text)
        if (isNaN(cnt) || cnt < 1) cnt = 40
        var r = app.mem_disasm(addrField.text, cnt)
        root.outputTitle = tx("反汇编 @ ", "Disassembly @ ") + addrField.text
        if (r && r.ok) {
            root.outputText = r.text || ""
            root.statusNote = tx("反汇编完成（", "Disassembly ready (") + cnt + tx(" 条指令上限）。", " instructions max).")
        } else {
            root.outputText = ""
            root.statusNote = tx("反汇编失败：", "Disassembly failed: ") + ((r && r.error) || "")
        }
    }

    function doPdc() {
        var r = app.mem_pdc(addrField.text)
        root.outputTitle = tx("伪代码 pdc @ ", "Pseudo-C (pdc) @ ") + addrField.text
        if (r && r.ok) {
            root.outputText = r.text || ""
            root.statusNote = tx("伪代码已生成（Rizin pdc 快速视图；完整反编译请点「转储并反编译」）。", "Pseudo-C ready (fast Rizin pdc view; use Dump & decompile for the full pipeline).")
        } else {
            root.outputText = ""
            root.statusNote = tx("伪代码生成失败：", "Pseudo-C failed: ") + ((r && r.error) || "")
        }
    }

    function doAssemble() {
        var r = app.mem_assemble_write(addrField.text, asmField.text)
        if (r && r.ok) {
            var note = tx("已汇编并写入 ", "Assembled and wrote ") + r.size + tx(" 字节 @ ", " bytes @ ") + r.addressHex + "  [" + r.hex + "]"
            root.doDisasm()
            root.statusNote = note
        } else {
            root.statusNote = tx("汇编 / 写入失败：", "Assemble / write failed: ") + ((r && r.error) || "")
        }
    }

    function doScan() {
        if (root.scanning) return
        root.scanResults = []
        root.scanNote = tx("正在准备扫描…", "Preparing scan…")
        root.scanning = true
        if (!app.mem_scan(kindBox.currentText, valueField.text, scanWritable.checked, 2000)) {
            root.scanning = false
        }
    }

    function doStopScan() {
        if (root.scanning) app.mem_scan_cancel()
    }

    function doDecompile() {
        if (app.mem_decompile()) root.close()
    }

    function doDetach() {
        app.mem_close()
        root.close()
    }

    Connections {
        target: app
        function onMemChanged(res) {
            root.sessionInfo = res || ({})
            if (res && res.ok && res.attached) {
                root.regions = app.mem_regions() || []
                root.freezeList = res.freezes || app.mem_freezes() || []
                root.statusNote = tx("已连接 ", "Attached: ") + (res.name || "") + "  PID " + res.pid
                        + (res.driver ? tx(" · ring0 内核通道", " · ring0 kernel channel") : tx(" · ring3 用户态通道", " · ring3 user-mode path"))
            } else if (res && res.ok) {
                root.regions = []
                root.freezeList = []
                root.statusNote = tx("内存会话已断开。", "Memory session closed.")
            } else {
                root.statusNote = tx("连接失败：", "Attach failed: ") + ((res && res.error) || "")
            }
        }
        function onMemScanProgress(p) {
            if (p) root.scanNote = tx("扫描中：已扫 ", "Scanning: ") + p.mb + " MB · " + tx("命中 ", "hits ") + p.hits
        }
        function onMemScanDone(res) {
            root.scanning = false
            if (res && res.ok) {
                root.scanResults = res.hits || []
                root.scanNote = tx("扫描完成：", "Scan done: ") + res.count + tx(" 个命中 / 已扫 ", " hits / scanned ") + res.mb + " MB" + (res.truncated ? tx("（已达上限，结果截断）", " (hit cap reached, truncated)") : "")
            } else {
                root.scanResults = []
                root.scanNote = tx("扫描失败：", "Scan failed: ") + ((res && res.error) || "")
            }
        }
    }

    background: Rectangle {
        color: pal.panel
        radius: 18
        border.width: 1
        border.color: "#5E2A2E"
    }

    contentItem: ColumnLayout {
        spacing: 0

        // ---------------- header ----------------
        Rectangle {
            Layout.fillWidth: true
            Layout.preferredHeight: 66
            color: "#1C1215"
            radius: 18
            Rectangle {
                anchors.left: parent.left
                anchors.right: parent.right
                anchors.bottom: parent.bottom
                height: 18
                color: "#1C1215"
            }
            RowLayout {
                anchors.fill: parent
                anchors.leftMargin: 22
                anchors.rightMargin: 16
                spacing: 12
                Rectangle {
                    width: 38
                    height: 38
                    radius: 11
                    color: "#2A171A"
                    border.width: 1
                    border.color: "#6E3034"
                    Text {
                        anchors.centerIn: parent
                        text: "\uf0e7"
                        font.family: iconFont.name
                        font.pixelSize: 16
                        color: pal.err
                    }
                }
                ColumnLayout {
                    Layout.fillWidth: true
                    spacing: 2
                    Text {
                        text: tx("HFRCore · 内存控制台（冻结 / 编辑 / 汇编 / 反编译）", "HFRCore · memory console (freeze / edit / asm / decompile)")
                        color: pal.text
                        font.pixelSize: 17
                        font.bold: true
                    }
                    Text {
                        text: tx("危险：写入与冻结会立即改变运行中的目标进程，可能导致崩溃、存档损坏或反作弊判定", "Dangerous: writes and freezes change the live process immediately and may crash it, corrupt saves or trip anti-cheat")
                        color: "#E39A9E"
                        font.pixelSize: 10
                    }
                }
                Text {
                    text: "\uf00d"
                    font.family: iconFont.name
                    font.pixelSize: 14
                    color: pal.sub
                    padding: 10
                    MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: root.close() }
                }
            }
        }

        // ---------------- body ----------------
        RowLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.margins: 16
            spacing: 14

            // -------- regions --------
            Rectangle {
                Layout.preferredWidth: 348
                Layout.fillHeight: true
                radius: 12
                color: pal.card
                border.width: 1
                border.color: pal.borderSoft
                ColumnLayout {
                    anchors.fill: parent
                    anchors.margins: 12
                    spacing: 6
                    RowLayout {
                        Layout.fillWidth: true
                        Text {
                            text: tx("内存区域（点击填入地址）", "Regions (click to fill address)")
                            color: pal.text
                            font.pixelSize: 12
                            font.bold: true
                        }
                        Item { Layout.fillWidth: true }
                        Rectangle {
                            width: 62
                            height: 22
                            radius: 6
                            color: pal.cardHover
                            Text { anchors.centerIn: parent; text: tx("刷新", "Reload"); color: pal.accent; font.pixelSize: 10 }
                            MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: root.regions = app.mem_regions() || [] }
                        }
                    }
                    Text {
                        Layout.fillWidth: true
                        text: tx("绿色 = 可写，橙色 = 可执行，其余为只读；共 ", "green = writable, orange = executable, others read-only; ") + root.regions.length + tx(" 个已提交区域", " committed regions")
                        color: pal.dim
                        font.pixelSize: 9
                    }
                    ListView {
                        id: regionsList
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        clip: true
                        spacing: 1
                        model: root.regions
                        boundsBehavior: Flickable.StopAtBounds
                        ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }
                        delegate: Rectangle {
                            width: regionsList.width
                            height: 24
                            radius: 4
                            color: regionMouse.containsMouse ? pal.cardHover : "transparent"
                            Text {
                                anchors.fill: parent
                                anchors.leftMargin: 4
                                anchors.rightMargin: 4
                                verticalAlignment: Text.AlignVCenter
                                elide: Text.ElideRight
                                text: modelData.baseHex + "  " + modelData.sizeHex + "  " + modelData.protectName + "  " + modelData.type
                                color: modelData.executable ? "#F5B84B" : (modelData.writable ? pal.ok : pal.sub)
                                font.family: "Consolas"
                                font.pixelSize: 10
                            }
                            MouseArea {
                                id: regionMouse
                                anchors.fill: parent
                                hoverEnabled: true
                                cursorShape: Qt.PointingHandCursor
                                onClicked: addrField.text = modelData.baseHex
                            }
                        }
                    }
                    Rectangle {
                        Layout.fillWidth: true
                        Layout.preferredHeight: 1
                        color: pal.borderSoft
                    }
                    RowLayout {
                        Layout.fillWidth: true
                        spacing: 6
                        Text {
                            text: tx("扫描结果（点击查看并填入地址）", "Scan results (click to load address)")
                            color: pal.text
                            font.pixelSize: 11
                            font.bold: true
                        }
                        Item { Layout.fillWidth: true }
                        Text {
                            text: root.scanResults.length + tx(" 条", " hits")
                            color: root.scanResults.length > 0 ? pal.accent : pal.dim
                            font.pixelSize: 10
                        }
                    }
                    Text {
                        Layout.fillWidth: true
                        text: root.scanNote !== "" ? root.scanNote : tx("先填类型和值，再点右侧「硬扫描内存」", "Fill type + value, then press Scan memory on the right")
                        color: pal.sub
                        font.pixelSize: 9
                        elide: Text.ElideRight
                    }
                    Item {
                        Layout.fillWidth: true
                        Layout.preferredHeight: 220
                        ListView {
                            id: scanList
                            anchors.fill: parent
                            clip: true
                            spacing: 1
                            model: root.scanResults
                            boundsBehavior: Flickable.StopAtBounds
                            ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }
                            delegate: Rectangle {
                                width: scanList.width
                                height: 24
                                radius: 4
                                color: scanMouse.containsMouse ? pal.cardHover : "transparent"
                                Text {
                                    anchors.fill: parent
                                    anchors.leftMargin: 4
                                    anchors.rightMargin: 4
                                    verticalAlignment: Text.AlignVCenter
                                    elide: Text.ElideRight
                                    text: modelData.addressHex + "   " + modelData.text + "   [" + modelData.bytesHex + "]"
                                    color: pal.accentSoft
                                    font.family: "Consolas"
                                    font.pixelSize: 10
                                }
                                MouseArea {
                                    id: scanMouse
                                    anchors.fill: parent
                                    hoverEnabled: true
                                    cursorShape: Qt.PointingHandCursor
                                    onClicked: {
                                        addrField.text = modelData.addressHex
                                        root.doRead()
                                    }
                                }
                            }
                        }
                        Text {
                            anchors.centerIn: parent
                            visible: root.scanResults.length === 0
                            text: root.scanning ? tx("扫描中…", "Scanning…") : tx("暂无命中", "No hits yet")
                            color: pal.dim
                            font.pixelSize: 10
                        }
                    }
                }
            }

            // -------- right panel --------
            ColumnLayout {
                Layout.fillWidth: true
                Layout.fillHeight: true
                spacing: 8

                Text {
                    Layout.fillWidth: true
                    text: root.statusNote
                    color: (root.statusNote.indexOf(tx("失败", "failed")) >= 0 || root.statusNote.indexOf(tx("无法", "Cannot")) >= 0) ? "#F0B7BA" : pal.sub
                    font.pixelSize: 11
                    wrapMode: Text.WordWrap
                }

                // address + read
                RowLayout {
                    Layout.fillWidth: true
                    spacing: 8
                    Text { text: tx("地址", "Address"); color: pal.text; font.pixelSize: 11 }
                    TextField {
                        id: addrField
                        Layout.preferredWidth: 190
                        height: 34
                        placeholderText: "0x7FF6..."
                        text: ""
                        font.family: "Consolas"
                        font.pixelSize: 12
                        color: "#E9F6F4"
                        background: Rectangle { color: "#0D1514"; radius: 8; border.color: pal.border; border.width: 1 }
                    }
                    Text { text: tx("读取字节数", "Bytes"); color: pal.sub; font.pixelSize: 10 }
                    TextField {
                        id: sizeField
                        Layout.preferredWidth: 72
                        height: 34
                        text: "256"
                        font.pixelSize: 12
                        color: "#E9F6F4"
                        background: Rectangle { color: "#0D1514"; radius: 8; border.color: pal.border; border.width: 1 }
                        validator: IntValidator { bottom: 1; top: 65536 }
                    }
                    EButton {
                        text: tx("读取", "Read")
                        size: "s"
                        radius: 8
                        shadowEnabled: false
                        containerColor: pal.accent
                        hoverColor: pal.accentSoft
                        textColor: "#04211E"
                        onClicked: root.doRead()
                    }
                    Item { Layout.fillWidth: true }
                    EButton {
                        text: tx("转储并反编译", "Dump & decompile")
                        size: "s"
                        radius: 8
                        shadowEnabled: false
                        containerColor: "#2A171A"
                        hoverColor: "#3A1E22"
                        textColor: "#FFB1B6"
                        onClicked: root.doDecompile()
                    }
                }

                // hex dump
                ScrollView {
                    id: hexScroll
                    Layout.fillWidth: true
                    Layout.preferredHeight: 150
                    clip: true
                    ScrollBar.horizontal.policy: ScrollBar.AsNeeded
                    ScrollBar.vertical.policy: ScrollBar.AsNeeded
                    TextArea {
                        readOnly: true
                        selectByMouse: true
                        wrapMode: TextEdit.NoWrap
                        textFormat: TextEdit.PlainText
                        color: pal.mono
                        font.family: "Consolas"
                        font.pixelSize: 12
                        text: (root.readInfo && root.readInfo.ok) ? root.readInfo.dump : tx("在上方输入地址并点「读取」查看十六进制与 ASCII。", "Enter an address and press Read to view hex + ASCII.")
                        background: Rectangle { color: "#0A1015"; radius: 8; border.color: pal.borderSoft; border.width: 1 }
                    }
                }

                // value edit / freeze
                RowLayout {
                    Layout.fillWidth: true
                    spacing: 8
                    ComboBox {
                        id: kindBox
                        Layout.preferredWidth: 112
                        height: 34
                        model: root.kindList
                        currentIndex: 4
                        font.pixelSize: 11
                        palette.text: "#E9F6F4"
                        palette.buttonText: "#E9F6F4"
                        background: Rectangle { color: "#0D1514"; radius: 8; border.color: pal.border; border.width: 1 }
                    }
                    TextField {
                        id: valueField
                        Layout.fillWidth: true
                        height: 34
                        placeholderText: tx("要写入的值（例如 100、3.5、90 90 CC 或文本）", "Value to write (e.g. 100, 3.5, 90 90 CC or text)")
                        font.pixelSize: 12
                        color: "#E9F6F4"
                        background: Rectangle { color: "#0D1514"; radius: 8; border.color: pal.border; border.width: 1 }
                    }
                    Text { text: tx("冻结间隔 ms", "Freeze every"); color: pal.sub; font.pixelSize: 10 }
                    TextField {
                        id: intervalField
                        Layout.preferredWidth: 62
                        height: 34
                        text: "100"
                        font.pixelSize: 12
                        color: "#E9F6F4"
                        background: Rectangle { color: "#0D1514"; radius: 8; border.color: pal.border; border.width: 1 }
                        validator: IntValidator { bottom: 10; top: 60000 }
                    }
                    EButton {
                        text: tx("写入", "Write")
                        size: "s"
                        radius: 8
                        shadowEnabled: false
                        containerColor: "#24323F"
                        hoverColor: "#31465A"
                        textColor: pal.text
                        onClicked: root.doWrite()
                    }
                    EButton {
                        text: tx("冻结此值", "Freeze value")
                        size: "s"
                        radius: 8
                        shadowEnabled: false
                        containerColor: "#102A27"
                        hoverColor: "#173B36"
                        textColor: pal.accentSoft
                        onClicked: root.doFreeze()
                    }
                }

                // brute-force scan: finds the typed value in memory, no manual address
                RowLayout {
                    Layout.fillWidth: true
                    spacing: 8
                    CheckBox {
                        id: scanWritable
                        checked: true
                        text: tx("仅扫描可写内存", "Writable memory only")
                        font.pixelSize: 10
                        palette.windowText: pal.text
                        indicator: Rectangle {
                            implicitWidth: 18
                            implicitHeight: 18
                            radius: 4
                            color: scanWritable.checked ? pal.accent : "transparent"
                            border.width: 1
                            border.color: scanWritable.checked ? pal.accent : "#5C7186"
                            Text {
                                anchors.centerIn: parent
                                text: "\uf00c"
                                visible: scanWritable.checked
                                font.family: iconFont.name
                                font.pixelSize: 9
                                color: "#04211E"
                            }
                        }
                    }
                    EButton {
                        text: tx("硬扫描内存", "Scan memory")
                        size: "s"
                        radius: 8
                        shadowEnabled: false
                        enabled: !root.scanning
                        containerColor: enabled ? pal.accent : "#1B232B"
                        hoverColor: pal.accentSoft
                        textColor: enabled ? "#04211E" : "#5C7186"
                        onClicked: root.doScan()
                    }
                    EButton {
                        text: tx("停止扫描", "Stop")
                        size: "s"
                        radius: 8
                        shadowEnabled: false
                        enabled: root.scanning
                        containerColor: pal.cardHover
                        hoverColor: "#24323F"
                        textColor: pal.sub
                        onClicked: root.doStopScan()
                    }
                    Text {
                        Layout.fillWidth: true
                        text: root.scanNote !== "" ? root.scanNote : tx("按上方的类型与值全内存搜索（hex 类型支持 ?? 通配）；命中后点左侧结果即可查看地址，无需手输。", "Searches all memory for the type/value above (hex accepts ?? wildcards); click a result on the left to use its address.")
                        color: root.scanNote !== "" ? pal.sub : pal.dim
                        font.pixelSize: 9
                        elide: Text.ElideRight
                    }
                }

                // freeze list
                Rectangle {
                    Layout.fillWidth: true
                    Layout.preferredHeight: 118
                    radius: 10
                    color: pal.card
                    border.width: 1
                    border.color: pal.borderSoft
                    ColumnLayout {
                        anchors.fill: parent
                        anchors.margins: 10
                        spacing: 4
                        RowLayout {
                            Layout.fillWidth: true
                            Text {
                                text: tx("冻结中的地址（每行一个线程持续重写原值）", "Frozen addresses (one thread per row keeps rewriting)")
                                color: pal.text
                                font.pixelSize: 11
                                font.bold: true
                            }
                            Item { Layout.fillWidth: true }
                            Rectangle {
                                width: 82
                                height: 22
                                radius: 6
                                color: root.freezeList.length > 0 ? "#24323F" : pal.card
                                Text { anchors.centerIn: parent; text: tx("全部解冻", "Unfreeze all"); color: pal.sub; font.pixelSize: 10 }
                                MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: root.doUnfreezeAll() }
                            }
                        }
                        Item {
                            Layout.fillWidth: true
                            Layout.fillHeight: true
                        ListView {
                            id: freezeView
                            anchors.fill: parent
                            clip: true
                            model: root.freezeList
                            spacing: 2
                            boundsBehavior: Flickable.StopAtBounds
                            ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }
                            delegate: RowLayout {
                                width: freezeView.width
                                spacing: 8
                                Text {
                                    text: "#" + modelData.id + "  " + modelData.addrHex + "  [" + modelData.hex + "]  每 " + modelData.intervalMs + " ms · 命中 " + modelData.hits + (modelData.errors > 0 ? tx(" · 失败 ", " · errors ") + modelData.errors + " " + modelData.lastError : "")
                                    color: modelData.errors > 0 ? pal.warn : pal.mono
                                    font.family: "Consolas"
                                    font.pixelSize: 10
                                    elide: Text.ElideRight
                                    Layout.fillWidth: true
                                }
                                Text {
                                    text: tx("解冻", "Release")
                                    color: pal.accent
                                    font.pixelSize: 10
                                    MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: root.doUnfreeze(modelData.id) }
                                }
                            }
                        }
                            Text {
                                anchors.centerIn: parent
                                visible: root.freezeList.length === 0
                                text: tx("暂无冻结值（先填地址、类型与值，再点「冻结此值」）", "No frozen values yet (fill address, type and value, then Freeze value)")
                                color: pal.dim
                                font.pixelSize: 10
                            }
                        }
                    }
                }

                // asm + disassembly
                RowLayout {
                    Layout.fillWidth: true
                    spacing: 8
                    Text { text: tx("汇编", "Asm"); color: pal.text; font.pixelSize: 11 }
                    TextField {
                        id: asmField
                        Layout.fillWidth: true
                        height: 32
                        placeholderText: tx("x86-64 指令，如 nop 或 mov eax, 1; ret（按 rz-asm 语法）", "x86-64 instructions, e.g. nop or mov eax, 1; ret (rz-asm syntax)")
                        font.family: "Consolas"
                        font.pixelSize: 11
                        color: "#E9F6F4"
                        background: Rectangle { color: "#0D1514"; radius: 8; border.color: pal.border; border.width: 1 }
                    }
                    Text { text: tx("指令数", "Count"); color: pal.sub; font.pixelSize: 10 }
                    TextField {
                        id: countField
                        Layout.preferredWidth: 52
                        height: 32
                        text: "30"
                        font.pixelSize: 11
                        color: "#E9F6F4"
                        background: Rectangle { color: "#0D1514"; radius: 8; border.color: pal.border; border.width: 1 }
                        validator: IntValidator { bottom: 1; top: 400 }
                    }
                    EButton {
                        text: tx("反汇编", "Disasm")
                        size: "s"
                        radius: 8
                        shadowEnabled: false
                        containerColor: pal.cardHover
                        hoverColor: "#24323F"
                        textColor: pal.text
                        onClicked: root.doDisasm()
                    }
                    EButton {
                        text: tx("伪代码", "Pseudo-C")
                        size: "s"
                        radius: 8
                        shadowEnabled: false
                        containerColor: pal.cardHover
                        hoverColor: "#24323F"
                        textColor: pal.text
                        onClicked: root.doPdc()
                    }
                    EButton {
                        text: tx("汇编并写入", "Assemble & write")
                        size: "s"
                        radius: 8
                        shadowEnabled: false
                        containerColor: "#2A171A"
                        hoverColor: "#3A1E22"
                        textColor: "#FFB1B6"
                        onClicked: root.doAssemble()
                    }
                }

                Text {
                    Layout.fillWidth: true
                    text: root.outputTitle !== "" ? root.outputTitle : tx("输出：反汇编 / 伪代码（在地址处读取真实进程字节）", "Output: disassembly / pseudo-C (reads the live process at the address)")
                    color: pal.sub
                    font.pixelSize: 10
                    elide: Text.ElideRight
                }
                ScrollView {
                    id: outScroll
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    Layout.minimumHeight: 120
                    clip: true
                    ScrollBar.horizontal.policy: ScrollBar.AsNeeded
                    ScrollBar.vertical.policy: ScrollBar.AsNeeded
                    TextArea {
                        readOnly: true
                        selectByMouse: true
                        wrapMode: TextEdit.NoWrap
                        textFormat: TextEdit.PlainText
                        color: pal.mono
                        font.family: "Consolas"
                        font.pixelSize: 12
                        text: root.outputText !== "" ? root.outputText : tx("在地址处点「反汇编」看汇编，点「伪代码」看 Rizin pdc；也可先「汇编并写入」修补指令，再重新反汇编核对。", "Press Disasm for assembly, Pseudo-C for Rizin pdc; Assemble & write patches instructions and refreshes the listing.")
                        background: Rectangle { color: "#0A1015"; radius: 8; border.color: pal.borderSoft; border.width: 1 }
                    }
                }
            }
        }

        // ---------------- footer ----------------
        Rectangle {
            Layout.fillWidth: true
            Layout.preferredHeight: 54
            color: "#0C1218"
            Rectangle {
                anchors.left: parent.left
                anchors.right: parent.right
                anchors.top: parent.top
                height: 1
                color: pal.borderSoft
            }
            RowLayout {
                anchors.fill: parent
                anchors.leftMargin: 20
                anchors.rightMargin: 20
                spacing: 10
                Text {
                    Layout.fillWidth: true
                    text: tx("仅在虚拟机或自己的实验进程中使用 · 关闭面板不会结束进程；要停止目标请点「断开并结束进程」", "Use only in a VM or on your own lab process · closing this panel keeps the process alive; use Disconnect & stop to end it")
                    color: pal.dim
                    font.pixelSize: 9
                    elide: Text.ElideRight
                }
                EButton {
                    text: tx("断开并结束进程", "Disconnect & stop")
                    size: "m"
                    radius: 10
                    shadowEnabled: false
                    containerColor: "#2A171A"
                    hoverColor: "#3A1E22"
                    textColor: "#FFB1B6"
                    onClicked: root.doDetach()
                }
                EButton {
                    text: tx("关闭面板", "Close panel")
                    size: "m"
                    radius: 10
                    shadowEnabled: false
                    containerColor: pal.cardHover
                    hoverColor: "#24323F"
                    textColor: pal.sub
                    onClicked: root.close()
                }
            }
        }
    }
}
