import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../../ui/EvolveUI/components"

// HFRCore memory console, reorganised into three columns:
//   left   - memory regions + brute-force scan (type/value come from the top bar)
//   centre - one large viewer with Hex / Disassembly / Pseudo-C views
//   right  - frozen addresses + assembly patch box
// Everything runs against the live process attached by app.mem_open(); writes hit
// immediately. Only reachable through the HFRCore dialog's risk confirmation.
Popup {
    id: root
    modal: true
    focus: true
    closePolicy: Popup.NoAutoClose
    width: Math.min(1360, (Overlay.overlay ? Overlay.overlay.width : 1480) - 32)
    height: Math.min(840, (Overlay.overlay ? Overlay.overlay.height : 940) - 32)
    anchors.centerIn: Overlay.overlay
    padding: 0

    property var sessionInfo: ({})
    property var regions: []
    property var freezeList: []
    property var readInfo: ({})
    property var scanResults: []
    property bool scanning: false
    property string scanNote: ""
    property string statusNote: ""
    property bool statusBad: false
    property string viewMode: "hex"
    property string disasmText: ""
    property string pdcText: ""
    readonly property var kindList: ["uint8", "int8", "uint16", "int16", "uint32", "int32", "uint64", "int64", "float32", "float64", "hex", "utf8", "utf16le"]

    function tx(zh, en) { return loc.lang === "en" ? en : zh }

    function setStatus(text, bad) {
        root.statusNote = text
        root.statusBad = !!bad
    }

    function openConsole(path, waitMs) {
        root.sessionInfo = ({})
        root.regions = []
        root.freezeList = []
        root.readInfo = ({})
        root.scanResults = []
        root.scanning = false
        root.scanNote = ""
        root.disasmText = ""
        root.pdcText = ""
        root.viewMode = "hex"
        root.statusBad = false
        root.statusNote = tx("正在启动目标并等待其初始化…", "Launching the target and waiting for it to initialise…")
        root.open()
        app.mem_open(path, waitMs)
    }

    function viewerText() {
        if (root.viewMode === "asm") {
            if (root.disasmText !== "") return root.disasmText
            return tx("在上方输入地址后点「反汇编」，这里显示从该地址开始的汇编指令（x86-64，最多 40 条）。",
                      "Enter an address above and press Disasm to list up to 40 x86-64 instructions starting there.")
        }
        if (root.viewMode === "pdc") {
            if (root.pdcText !== "") return root.pdcText
            return tx("在上方输入地址后点「伪代码」，这里显示 Rizin pdc 的快速伪 C 视图；完整反编译请用底部「转储并反编译」。",
                      "Enter an address above and press Pseudo-C for Rizin's quick pseudo-C view; use Dump & decompile below for the full pipeline.")
        }
        if (root.readInfo && root.readInfo.ok) return root.readInfo.dump
        return tx("点击左侧扫描结果即可自动定位并读取，或在中间地址栏手动输入地址后点「读取」。",
                  "Click a scan result on the left to locate and read it, or type an address in the centre bar and press Read.")
    }

    // ------------------------------------------------------------- reading
    function doRead() {
        var r = app.mem_read(addrField.text, parseInt(sizeField.text))
        root.readInfo = r || ({})
        root.viewMode = "hex"
        if (r && r.ok)
            root.setStatus(tx("读取成功：", "Read OK: ") + r.size + tx(" 字节 @ ", " bytes @ ") + r.addressHex, false)
        else
            root.setStatus(tx("读取失败：", "Read failed: ") + ((r && r.error) || ""), true)
    }

    function doDisasm() {
        var r = app.mem_disasm(addrField.text, 40)
        if (r && r.ok) {
            root.disasmText = r.text || ""
            root.viewMode = "asm"
            root.setStatus(tx("反汇编完成 @ ", "Disassembly ready @ ") + r.addressHex, false)
        } else {
            root.setStatus(tx("反汇编失败：", "Disassembly failed: ") + ((r && r.error) || ""), true)
        }
    }

    function doPdc() {
        var r = app.mem_pdc(addrField.text)
        if (r && r.ok) {
            root.pdcText = r.text || ""
            root.viewMode = "pdc"
            root.setStatus(tx("伪代码已生成 @ ", "Pseudo-C ready @ ") + r.addressHex, false)
        } else {
            root.setStatus(tx("伪代码生成失败：", "Pseudo-C failed: ") + ((r && r.error) || ""), true)
        }
    }

    // -------------------------------------------------------------- writing
    function doWrite() {
        var r = app.mem_write(addrField.text, kindBox.currentText, valueField.text)
        if (r && r.ok) {
            var note = tx("已写入 ", "Wrote ") + r.size + tx(" 字节 @ ", " bytes @ ") + r.addressHex + "  [" + r.hex + "]"
            root.doRead()
            root.setStatus(note, false)
        } else {
            root.setStatus(tx("写入失败：", "Write failed: ") + ((r && r.error) || ""), true)
        }
    }

    function doFreeze() {
        var ms = parseInt(intervalField.text)
        if (isNaN(ms) || ms < 10) ms = 100
        var r = app.mem_freeze(addrField.text, kindBox.currentText, valueField.text, ms)
        if (r && r.ok) {
            root.freezeList = r.freezes || []
            root.setStatus(tx("已冻结 @ ", "Frozen @ ") + r.addressHex + tx("，每 ", ", every ") + ms + " ms 重写一次", false)
        } else {
            root.setStatus(tx("冻结失败：", "Freeze failed: ") + ((r && r.error) || ""), true)
        }
    }

    function doUnfreeze(id) {
        var r = app.mem_unfreeze(id)
        root.freezeList = (r && r.freezes) ? r.freezes : []
        if (r && r.ok) root.setStatus(tx("已解冻 #", "Released #") + id, false)
        else root.setStatus(tx("解冻失败：", "Unfreeze failed: ") + ((r && r.error) || ""), true)
    }

    function doUnfreezeAll() {
        var r = app.mem_unfreeze_all()
        root.freezeList = (r && r.freezes) ? r.freezes : []
        if (r && r.ok) root.setStatus(tx("已解冻全部地址。", "All addresses unfrozen."), false)
        else root.setStatus(tx("解冻失败：", "Unfreeze failed: ") + ((r && r.error) || ""), true)
    }

    function doAssemble() {
        var r = app.mem_assemble_write(addrField.text, asmField.text)
        if (r && r.ok) {
            var note = tx("已汇编并写入 ", "Assembled and wrote ") + r.size + tx(" 字节 @ ", " bytes @ ") + r.addressHex + "  [" + r.hex + "]"
            root.doDisasm()
            root.setStatus(note, false)
        } else {
            root.setStatus(tx("汇编 / 写入失败：", "Assemble / write failed: ") + ((r && r.error) || ""), true)
        }
    }

    // --------------------------------------------------------------- scanning
    function doScan() {
        if (root.scanning) return
        root.scanResults = []
        root.scanning = true
        root.scanNote = tx("正在准备扫描…", "Preparing scan…")
        if (!app.mem_scan(kindBox.currentText, valueField.text, scanWritable.checked, 2000))
            root.scanning = false
    }

    function doStopScan() {
        if (root.scanning) {
            app.mem_scan_cancel()
            root.scanNote = tx("正在停止扫描…", "Stopping scan…")
        }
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
                root.setStatus(tx("已连接 ", "Attached: ") + (res.name || "") + "  PID " + res.pid
                        + (res.driver ? tx(" · ring0 内核通道", " · ring0 kernel channel") : tx(" · ring3 用户态通道", " · ring3 user-mode path")), false)
            } else if (res && res.ok) {
                root.regions = []
                root.freezeList = []
                root.setStatus(tx("内存会话已断开。", "Memory session closed."), false)
            } else {
                root.setStatus(tx("连接失败：", "Attach failed: ") + ((res && res.error) || ""), true)
            }
        }
        function onMemScanProgress(p) {
            if (p && root.scanning)
                root.scanNote = tx("扫描中：已扫 ", "Scanning: ") + p.mb + " MB · " + tx("命中 ", "hits ") + p.hits
        }
        function onMemScanDone(res) {
            root.scanning = false
            if (res && res.ok) {
                root.scanResults = res.hits || []
                root.scanNote = tx("完成：", "Done: ") + res.count + tx(" 个命中 · 已扫 ", " hits · scanned ") + res.mb + " MB"
                        + (res.truncated ? tx("（已达上限，结果截断）", " (hit cap reached)") : "")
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
            Layout.preferredHeight: 64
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
                anchors.rightMargin: 14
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
                    RowLayout {
                        spacing: 10
                        Text {
                            text: tx("HFRCore · 内存控制台", "HFRCore · memory console")
                            color: pal.text
                            font.pixelSize: 17
                            font.bold: true
                        }
                        Text {
                            text: tx("冻结 / 编辑 / 硬扫描 / 汇编 / 反编译", "Freeze / edit / scan / assembly / decompile")
                            color: pal.sub
                            font.pixelSize: 10
                        }
                    }
                    Text {
                        Layout.fillWidth: true
                        text: tx("危险：写入、冻结与汇编会立即改写目标进程内存，可能导致崩溃、存档损坏或反作弊判定；仅限虚拟机或自己的实验进程。",
                                 "Dangerous: writes, freezes and assembly patches change the live process immediately and may crash it, corrupt saves or trip anti-cheat. Use only on your own lab process or a VM.")
                        color: "#E39A9E"
                        font.pixelSize: 10
                        elide: Text.ElideRight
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

        // ---------------- top value bar ----------------
        Rectangle {
            Layout.fillWidth: true
            Layout.leftMargin: 16
            Layout.rightMargin: 16
            Layout.topMargin: 12
            Layout.preferredHeight: 48
            radius: 10
            color: pal.card
            border.width: 1
            border.color: pal.borderSoft
            RowLayout {
                anchors.fill: parent
                anchors.leftMargin: 12
                anchors.rightMargin: 12
                spacing: 8
                Text { text: tx("类型", "Type"); color: pal.sub; font.pixelSize: 10 }
                ComboBox {
                    id: kindBox
                    Layout.preferredWidth: 110
                    Layout.preferredHeight: 32
                    model: root.kindList
                    currentIndex: 4
                    font.pixelSize: 11
                    palette.text: "#E9F6F4"
                    palette.buttonText: "#E9F6F4"
                    background: Rectangle { color: "#0D1514"; radius: 8; border.color: pal.border; border.width: 1 }
                }
                Text { text: tx("值", "Value"); color: pal.sub; font.pixelSize: 10 }
                TextField {
                    id: valueField
                    Layout.fillWidth: true
                    Layout.minimumWidth: 180
                    Layout.preferredHeight: 32
                    placeholderText: tx("要扫描、写入或冻结的值：100、3.5、90 90 CC、48 8B ?? ??（hex 支持通配）或文本",
                                       "Value to scan, write or freeze: 100, 3.5, 90 90 CC, 48 8B ?? ?? (hex wildcards) or text")
                    font.pixelSize: 12
                    color: "#E9F6F4"
                    background: Rectangle { color: "#0D1514"; radius: 8; border.color: pal.border; border.width: 1 }
                }
                Text { text: tx("冻结间隔 ms", "Every"); color: pal.sub; font.pixelSize: 10 }
                TextField {
                    id: intervalField
                    Layout.preferredWidth: 58
                    Layout.preferredHeight: 32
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
        }

        // ---------------- three columns ----------------
        RowLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.leftMargin: 16
            Layout.rightMargin: 16
            Layout.topMargin: 10
            Layout.bottomMargin: 10
            spacing: 12

            // ====== left: regions + scan results ======
            Rectangle {
                Layout.preferredWidth: 336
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
                            text: tx("内存区域", "Memory regions")
                            color: pal.text
                            font.pixelSize: 12
                            font.bold: true
                        }
                        Item { Layout.fillWidth: true }
                        Rectangle {
                            width: 54
                            height: 22
                            radius: 6
                            color: pal.cardHover
                            Text { anchors.centerIn: parent; text: tx("刷新", "Reload"); color: pal.accent; font.pixelSize: 10 }
                            MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: root.regions = app.mem_regions() || [] }
                        }
                    }
                    Text {
                        Layout.fillWidth: true
                        text: tx("点击填入地址 · 绿 = 可写，橙 = 可执行，其余只读 · ", "Click to fill address · green = writable, orange = executable · ") + root.regions.length + tx(" 个区域", " regions")
                        color: pal.dim
                        font.pixelSize: 9
                        elide: Text.ElideRight
                    }
                    ListView {
                        id: regionsList
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        Layout.minimumHeight: 120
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
                        Text {
                            text: tx("扫描结果", "Scan results")
                            color: pal.text
                            font.pixelSize: 12
                            font.bold: true
                        }
                        Item { Layout.fillWidth: true }
                        Text {
                            text: root.scanResults.length + tx(" 条命中", " hits")
                            color: root.scanResults.length > 0 ? pal.accent : pal.dim
                            font.pixelSize: 10
                        }
                    }
                    RowLayout {
                        Layout.fillWidth: true
                        spacing: 8
                        CheckBox {
                            id: scanWritable
                            checked: true
                            text: tx("仅可写", "Writable only")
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
                            text: tx("停止", "Stop")
                            size: "s"
                            radius: 8
                            shadowEnabled: false
                            enabled: root.scanning
                            containerColor: pal.cardHover
                            hoverColor: "#24323F"
                            textColor: pal.sub
                            onClicked: root.doStopScan()
                        }
                    }
                    Text {
                        Layout.fillWidth: true
                        text: root.scanNote !== "" ? root.scanNote : tx("按顶部的类型与值全内存搜索，命中后点下方结果即可读取，无需手输地址。",
                                                                         "Searches all memory for the type and value on top; click a hit below to read it - no address typing needed.")
                        color: pal.sub
                        font.pixelSize: 9
                        elide: Text.ElideRight
                    }
                    Item {
                        Layout.fillWidth: true
                        Layout.preferredHeight: 196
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

            // ====== centre: address bar + one big viewer ======
            ColumnLayout {
                Layout.fillWidth: true
                Layout.fillHeight: true
                spacing: 8
                RowLayout {
                    Layout.fillWidth: true
                    spacing: 8
                    Text { text: tx("地址", "Address"); color: pal.text; font.pixelSize: 11 }
                    TextField {
                        id: addrField
                        Layout.preferredWidth: 176
                        height: 32
                        placeholderText: "0x7FF6..."
                        font.family: "Consolas"
                        font.pixelSize: 12
                        color: "#E9F6F4"
                        background: Rectangle { color: "#0D1514"; radius: 8; border.color: pal.border; border.width: 1 }
                    }
                    Text { text: tx("读取字节", "Bytes"); color: pal.sub; font.pixelSize: 10 }
                    TextField {
                        id: sizeField
                        Layout.preferredWidth: 64
                        height: 32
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
                    Text {
                        text: tx("读取上限 64 KB", "max 64 KB")
                        color: pal.dim
                        font.pixelSize: 9
                    }
                }
                Rectangle {
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    radius: 12
                    color: pal.card
                    border.width: 1
                    border.color: pal.borderSoft
                    ColumnLayout {
                        anchors.fill: parent
                        anchors.margins: 10
                        spacing: 8
                        RowLayout {
                            Layout.fillWidth: true
                            spacing: 6
                            EButton {
                                text: tx("十六进制", "Hex")
                                size: "s"
                                radius: 8
                                shadowEnabled: false
                                containerColor: root.viewMode === "hex" ? "#102A27" : pal.cardHover
                                hoverColor: root.viewMode === "hex" ? "#173B36" : "#24323F"
                                textColor: root.viewMode === "hex" ? pal.accentSoft : pal.sub
                                onClicked: { if (addrField.text.trim() !== "") root.doRead(); else root.viewMode = "hex" }
                            }
                            EButton {
                                text: tx("反汇编", "Disasm")
                                size: "s"
                                radius: 8
                                shadowEnabled: false
                                containerColor: root.viewMode === "asm" ? "#102A27" : pal.cardHover
                                hoverColor: root.viewMode === "asm" ? "#173B36" : "#24323F"
                                textColor: root.viewMode === "asm" ? pal.accentSoft : pal.sub
                                onClicked: { if (addrField.text.trim() !== "") root.doDisasm(); else root.viewMode = "asm" }
                            }
                            EButton {
                                text: tx("伪代码", "Pseudo-C")
                                size: "s"
                                radius: 8
                                shadowEnabled: false
                                containerColor: root.viewMode === "pdc" ? "#102A27" : pal.cardHover
                                hoverColor: root.viewMode === "pdc" ? "#173B36" : "#24323F"
                                textColor: root.viewMode === "pdc" ? pal.accentSoft : pal.sub
                                onClicked: { if (addrField.text.trim() !== "") root.doPdc(); else root.viewMode = "pdc" }
                            }
                            Item { Layout.fillWidth: true }
                            Text {
                                text: root.viewMode === "hex" ? tx("十六进制 + ASCII", "Hex + ASCII")
                                    : (root.viewMode === "asm" ? tx("x86-64 反汇编（最多 40 条）", "x86-64 disassembly (40 insns max)") : tx("Rizin pdc 快速伪 C", "Rizin pdc quick pseudo-C"))
                                color: pal.dim
                                font.pixelSize: 9
                            }
                        }
                        ScrollView {
                            id: viewerScroll
                            Layout.fillWidth: true
                            Layout.fillHeight: true
                            clip: true
                            ScrollBar.horizontal.policy: ScrollBar.AsNeeded
                            ScrollBar.vertical.policy: ScrollBar.AsNeeded
                            TextArea {
                                id: viewerArea
                                readOnly: true
                                selectByMouse: true
                                wrapMode: TextEdit.NoWrap
                                textFormat: TextEdit.PlainText
                                color: pal.mono
                                font.family: "Consolas"
                                font.pixelSize: 12
                                text: root.viewerText()
                                background: Rectangle { color: "#0A1015"; radius: 8; border.color: pal.borderSoft; border.width: 1 }
                            }
                        }
                    }
                }
            }

            // ====== right: freezes + assemble ======
            ColumnLayout {
                Layout.preferredWidth: 322
                Layout.fillHeight: true
                spacing: 8
                Rectangle {
                    Layout.fillWidth: true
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
                                text: tx("冻结列表", "Frozen values")
                                color: pal.text
                                font.pixelSize: 12
                                font.bold: true
                            }
                            Item { Layout.fillWidth: true }
                            Rectangle {
                                width: 66
                                height: 22
                                radius: 6
                                color: root.freezeList.length > 0 ? "#24323F" : pal.card
                                Text { anchors.centerIn: parent; text: tx("全部解冻", "Release all"); color: root.freezeList.length > 0 ? pal.text : pal.dim; font.pixelSize: 10 }
                                MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: root.doUnfreezeAll() }
                            }
                        }
                        Text {
                            Layout.fillWidth: true
                            text: tx("每行一个守护线程按间隔重写原值；断开会话自动停止全部。", "One daemon thread rewrites each row's bytes at its interval; closing the session stops them all.")
                            color: pal.dim
                            font.pixelSize: 9
                            wrapMode: Text.WordWrap
                        }
                        Item {
                            Layout.fillWidth: true
                            Layout.fillHeight: true
                            ListView {
                                id: freezeView
                                anchors.fill: parent
                                clip: true
                                spacing: 4
                                model: root.freezeList
                                boundsBehavior: Flickable.StopAtBounds
                                ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }
                                delegate: Rectangle {
                                    width: freezeView.width
                                    height: 46
                                    radius: 8
                                    color: "#0D1514"
                                    border.width: 1
                                    border.color: pal.borderSoft
                                    RowLayout {
                                        anchors.fill: parent
                                        anchors.leftMargin: 8
                                        anchors.rightMargin: 8
                                        spacing: 6
                                        ColumnLayout {
                                            Layout.fillWidth: true
                                            spacing: 1
                                            Text {
                                                Layout.fillWidth: true
                                                elide: Text.ElideRight
                                                text: "#" + modelData.id + "  " + modelData.addrHex + "  [" + modelData.hex + "]"
                                                color: pal.accentSoft
                                                font.family: "Consolas"
                                                font.pixelSize: 10
                                            }
                                            Text {
                                                Layout.fillWidth: true
                                                elide: Text.ElideRight
                                                text: tx("每 ", "every ") + modelData.intervalMs + " ms · " + tx("命中 ", "hits ") + modelData.hits
                                                        + (modelData.errors > 0 ? tx(" · 失败 ", " · errors ") + modelData.errors + " " + modelData.lastError : "")
                                                color: modelData.errors > 0 ? pal.warn : pal.dim
                                                font.pixelSize: 9
                                            }
                                        }
                                        Text {
                                            text: tx("解冻", "Release")
                                            color: pal.accent
                                            font.pixelSize: 10
                                            MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: root.doUnfreeze(modelData.id) }
                                        }
                                    }
                                }
                            }
                            Text {
                                anchors.centerIn: parent
                                visible: root.freezeList.length === 0
                                text: tx("暂无冻结值\n在上方填好类型、值与间隔后点「冻结此值」", "Nothing frozen yet\nFill type, value and interval above, then press Freeze value")
                                color: pal.dim
                                font.pixelSize: 10
                                horizontalAlignment: Text.AlignHCenter
                            }
                        }
                    }
                }
                Rectangle {
                    Layout.fillWidth: true
                    Layout.preferredHeight: 124
                    radius: 12
                    color: pal.card
                    border.width: 1
                    border.color: pal.borderSoft
                    ColumnLayout {
                        anchors.fill: parent
                        anchors.margins: 12
                        spacing: 6
                        Text {
                            text: tx("汇编并写入（x86-64）", "Assemble & write (x86-64)")
                            color: pal.text
                            font.pixelSize: 12
                            font.bold: true
                        }
                        Text {
                            Layout.fillWidth: true
                            text: tx("rz-asm 语法，可多条以分号分隔，如 mov eax, 1; ret", "rz-asm syntax, separate with ; e.g. mov eax, 1; ret")
                            color: pal.dim
                            font.pixelSize: 9
                            elide: Text.ElideRight
                        }
                        RowLayout {
                            Layout.fillWidth: true
                            spacing: 6
                            TextField {
                                id: asmField
                                Layout.fillWidth: true
                                height: 32
                                placeholderText: tx("nop 或 mov eax, 1; ret", "nop or mov eax, 1; ret")
                                font.family: "Consolas"
                                font.pixelSize: 11
                                color: "#E9F6F4"
                                background: Rectangle { color: "#0D1514"; radius: 8; border.color: pal.border; border.width: 1 }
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
                    }
                }
            }
        }

        // ---------------- footer: status + actions ----------------
        Rectangle {
            Layout.fillWidth: true
            Layout.preferredHeight: 50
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
                anchors.rightMargin: 16
                spacing: 8
                Rectangle {
                    width: 7
                    height: 7
                    radius: 3.5
                    color: root.statusBad ? pal.err : pal.accent
                }
                Text {
                    Layout.fillWidth: true
                    text: root.statusNote !== "" ? root.statusNote : tx("就绪 · 仅在虚拟机或自己的实验进程中使用", "Ready · use only in a VM or on your own lab process")
                    color: root.statusBad ? "#F0B7BA" : pal.sub
                    font.pixelSize: 10
                    elide: Text.ElideRight
                }
                EButton {
                    text: tx("转储并反编译", "Dump & decompile")
                    size: "s"
                    radius: 9
                    shadowEnabled: false
                    containerColor: "#2A171A"
                    hoverColor: "#3A1E22"
                    textColor: "#FFB1B6"
                    onClicked: root.doDecompile()
                }
                EButton {
                    text: tx("断开并结束进程", "Disconnect & stop")
                    size: "s"
                    radius: 9
                    shadowEnabled: false
                    containerColor: pal.cardHover
                    hoverColor: "#24323F"
                    textColor: pal.sub
                    onClicked: root.doDetach()
                }
                EButton {
                    text: tx("关闭面板", "Close")
                    size: "s"
                    radius: 9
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
