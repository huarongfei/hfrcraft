import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtQuick.Dialogs
import "../../ui/EvolveUI/components"

// HFRCore: ring0 dynamic analysis. Every entry point is deliberately loud about
// anti-cheat conflicts and the blue-screen risk; the user must type the name and
// tick the acknowledgement before the button enables.
Popup {
    id: root
    modal: true
    focus: true
    closePolicy: Popup.NoAutoClose
    width: 820
    height: 720
    anchors.centerIn: Overlay.overlay
    padding: 0

    property var statusData: ({})
    property string chosen: ""
    property bool busy: false
    property bool elevatedNote: false
    property string notice: ""
    property bool pendingStart: false
    property int startSeconds: 8
    signal memoryRequested(string path, int waitMs)

    function tx(zh, en) { return loc.lang === "en" ? en : zh }

    function refresh() {
        statusData = app.hfrcore_status()
    }

    function beginAnalysis() {
        var started = app.dynamic_analyze(root.chosen, root.startSeconds * 1000)
        root.busy = false
        if (started) root.close()
    }

    function enableDriver() {
        notice = tx("正在安装自签名证书并启用内核驱动，请在弹出的 UAC 中确认…",
                    "Installing the self-signed certificate and kernel driver — confirm the UAC prompt…")
        app.hfrcore_enable()
    }

    Connections {
        target: app
        function onHfrcoreEnabled(res) {
            root.statusData = app.hfrcore_status()
            root.busy = false
            if (res && res.ok) {
                root.notice = tx("自签名证书已加入受信任存储，内核驱动已启动（ring0）。",
                                 "Certificate trusted and kernel driver running (ring0).")
            } else if (res && res.reboot) {
                root.notice = tx("已导入自签名证书并开启测试签名：请重启 Windows，重启后驱动才会加载；本次自动回退用户态读取。",
                                 "Certificate imported, test signing enabled: reboot Windows before the driver can load; this run uses the user-mode path.")
            } else if (res && res.error) {
                root.notice = tx("安装失败：", "Setup failed: ") + res.error
            } else {
                root.notice = tx("内核通道未启用，本次使用用户态读取。",
                                 "Kernel channel unavailable; running the user-mode path.")
            }
            if (root.pendingStart) {
                root.pendingStart = false
                root.beginAnalysis()
            }
        }
    }

    function openDialog() {
        busy = false
        notice = ""
        pendingStart = false
        chosen = ""
        confirmField.text = ""
        ack.checked = false
        refresh()
        root.open()
    }

    onOpened: refresh()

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
            Layout.preferredHeight: 72
            color: "#1C1215"
            radius: 18
            Rectangle {
                anchors.left: parent.left
                anchors.right: parent.right
                anchors.bottom: parent.bottom
                height: 20
                color: "#1C1215"
            }
            RowLayout {
                anchors.fill: parent
                anchors.leftMargin: 22
                anchors.rightMargin: 16
                spacing: 12
                Rectangle {
                    width: 40
                    height: 40
                    radius: 12
                    color: "#2A171A"
                    border.width: 1
                    border.color: "#6E3034"
                    Text {
                        anchors.centerIn: parent
                        text: "\uf0e7"
                        font.family: iconFont.name
                        font.pixelSize: 17
                        color: pal.err
                    }
                }
                ColumnLayout {
                    Layout.fillWidth: true
                    spacing: 2
                    Text {
                        text: tx("HFRCore · 动态反编译", "HFRCore · dynamic decompilation")
                        color: pal.text
                        font.pixelSize: 17
                        font.bold: true
                    }
                    Text {
                        text: tx("危险功能：内核态读取运行中的进程内存", "Dangerous: reads live process memory from the kernel")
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

        Flickable {
            Layout.fillWidth: true
            Layout.fillHeight: true
            clip: true
            contentWidth: width
            contentHeight: bodyColumn.implicitHeight + 28
            ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }

            ColumnLayout {
                id: bodyColumn
                x: 22
                y: 14
                width: parent.width - 44
                spacing: 12

                // -------- the warning --------
                Rectangle {
                    Layout.fillWidth: true
                    Layout.preferredHeight: warnColumn.implicitHeight + 24
                    radius: 12
                    color: "#231316"
                    border.width: 1
                    border.color: "#7A3238"

                    ColumnLayout {
                        id: warnColumn
                        x: 16
                        y: 12
                        width: parent.width - 32
                        spacing: 6
                        Text {
                            text: tx("启用前必须了解", "Read before enabling")
                            color: "#FFB1B6"
                            font.pixelSize: 12
                            font.bold: true
                        }
                        Text {
                            Layout.fillWidth: true
                            wrapMode: Text.WordWrap
                            text: tx(
                                "• 反作弊冲突：目标若带 EasyAntiCheat / BattlEye / Vanguard / GameGuard / ACE 等保护，内核读取会被判定为作弊；轻则强制退出，重则封号。HFRCraft 检测到相关进程会直接中止。\n" +
                                "• 蓝屏与死机：内核驱动的任何缺陷（签名、版本、内存布局不匹配）都可能导致 BSOD（如 IRQL_NOT_LESS_OR_EQUAL、PAGE_FAULT_IN_NONPAGED_AREA）。请先保存工作。\n" +
                                "• 仅限本地实验：请只在自己的机器、虚拟机或已获授权的样本上使用；不要用于线上游戏或他人的软件。\n" +
                                "• 首次启用会自动导入自签名证书并开启测试签名（bcdedit /set testsigning on），但必须重启 Windows 后驱动才会加载。\n" +
                                "• 内存冻结与编辑：会周期性重写目标内存，改错数值或代码字节可能导致目标崩溃、存档损坏或被反作弊判定为篡改。请只在虚拟机或自己的实验进程中使用。",
                                "• Anti-cheat conflict: EasyAntiCheat / BattlEye / Vanguard / GameGuard / ACE treat kernel reads as cheating; expect kicks or bans. HFRCraft aborts when it detects them.\n" +
                                "• Blue screens: any driver defect (signing, version, memory layout) can trigger a BSOD such as IRQL_NOT_LESS_OR_EQUAL or PAGE_FAULT_IN_NONPAGED_AREA. Save your work first.\n" +
                                "• Local experiments only: use your own machine, a VM, or samples you are allowed to analyse; never online games or third-party software.\n" +
                                "• Enabling imports the self-signed certificate and turns test signing on — Windows must be rebooted before the driver can load.\n" +
                                "• Memory freeze & edit rewrite target memory periodically; a wrong value or code byte can crash the target, corrupt saves or be flagged as tampering. Use only in a VM or on your own lab process.")
                            color: "#D9B7BA"
                            font.pixelSize: 10
                            lineHeight: 1.25
                        }
                    }
                }

                // -------- runtime state --------
                Rectangle {
                    Layout.fillWidth: true
                    Layout.preferredHeight: statusColumn.implicitHeight + 24
                    radius: 12
                    color: pal.card
                    border.width: 1
                    border.color: pal.borderSoft

                    ColumnLayout {
                        id: statusColumn
                        x: 16
                        y: 12
                        width: parent.width - 32
                        spacing: 5
                        RowLayout {
                            Layout.fillWidth: true
                            Text {
                                text: tx("环境检查", "Environment")
                                color: pal.text
                                font.pixelSize: 12
                                font.bold: true
                            }
                            Item { Layout.fillWidth: true }
                            Text {
                                text: tx("刷新", "Refresh")
                                color: pal.accent
                                font.pixelSize: 10
                                MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: root.refresh() }
                            }
                        }
                        Repeater {
                            model: (root.statusData.lines || [])
                            delegate: Text {
                                Layout.fillWidth: true
                                text: "• " + modelData
                                color: pal.sub
                                font.pixelSize: 10
                                font.family: "Consolas"
                                elide: Text.ElideRight
                            }
                        }
                        Text {
                            Layout.fillWidth: true
                            visible: (root.statusData.anticheat || []).length > 0
                            wrapMode: Text.WordWrap
                            text: tx("已检测到反作弊组件，HFRCore 将拒绝运行。", "Anti-cheat detected: HFRCore will refuse to run.")
                            color: pal.err
                            font.pixelSize: 10
                            font.bold: true
                        }
                        RowLayout {
                            Layout.fillWidth: true
                            spacing: 8
                            EButton {
                                text: tx("安装证书并启用内核驱动", "Trust certificate & enable kernel driver")
                                size: "s"
                                radius: 8
                                shadowEnabled: false
                                containerColor: "#2A171A"
                                hoverColor: "#3A1E22"
                                textColor: "#FFB1B6"
                                onClicked: {
                                    root.elevatedNote = app.hfrcore_enable()
                                }
                            }
                            EButton {
                                text: tx("停止 / 卸载驱动", "Stop / remove driver")
                                size: "s"
                                radius: 8
                                shadowEnabled: false
                                containerColor: pal.cardHover
                                hoverColor: "#24323F"
                                textColor: pal.sub
                                onClicked: {
                                    root.elevatedNote = app.hfrcore_uninstall()
                                }
                            }
                            Item { Layout.fillWidth: true }
                            Text {
                                text: root.statusData.ready === false
                                      ? tx("核心模块未就绪", "core not ready")
                                      : tx("驱动状态以上表为准", "see state above")
                                color: pal.dim
                                font.pixelSize: 9
                            }
                        }
                    }
                }

                Text {
                    Layout.fillWidth: true
                    visible: root.notice !== ""
                    wrapMode: Text.WordWrap
                    text: root.notice
                    color: "#F0B7BA"
                    font.pixelSize: 10
                }
                // -------- target ----------------
                RowLayout {
                    Layout.fillWidth: true
                    spacing: 10
                    Text {
                        text: tx("目标程序", "Target")
                        color: pal.text
                        font.pixelSize: 11
                    }
                    Rectangle {
                        Layout.fillWidth: true
                        height: 38
                        radius: 9
                        color: "#0D1514"
                        border.width: 1
                        border.color: chosen ? pal.border : "#443236"
                        Text {
                            anchors.fill: parent
                            anchors.leftMargin: 12
                            anchors.rightMargin: 12
                            verticalAlignment: Text.AlignVCenter
                            text: root.chosen || tx("选择一个 .exe（将由 HFRCraft 启动并转储）", "Pick an .exe (HFRCraft launches and dumps it)")
                            color: root.chosen ? "#E9F6F4" : pal.dim
                            font.pixelSize: 11
                            elide: Text.ElideMiddle
                        }
                        MouseArea {
                            anchors.fill: parent
                            cursorShape: Qt.PointingHandCursor
                            onClicked: exePicker.open()
                        }
                    }
                    EButton {
                        text: tx("浏览", "Browse")
                        size: "s"
                        radius: 9
                        shadowEnabled: false
                        containerColor: pal.cardHover
                        hoverColor: "#24323F"
                        textColor: pal.text
                        onClicked: exePicker.open()
                    }
                }

                RowLayout {
                    Layout.fillWidth: true
                    spacing: 10
                    Text { text: tx("等待目标启动（秒）", "Wait before dump (s)"); color: pal.sub; font.pixelSize: 10 }
                    TextField {
                        id: waitField
                        text: "8"
                        Layout.preferredWidth: 70
                        height: 34
                        font.pixelSize: 12
                        color: "#E9F6F4"
                        background: Rectangle { color: "#0D1514"; radius: 8; border.color: pal.border; border.width: 1 }
                        validator: IntValidator { bottom: 0; top: 600 }
                    }
                    Item { Layout.fillWidth: true }
                    Text {
                        text: tx("转储上限 256 MB / 进程", "dump cap 256 MB per process")
                        color: pal.dim
                        font.pixelSize: 9
                    }
                }

                // -------- confirmation ----------------
                RowLayout {
                    Layout.fillWidth: true
                    spacing: 8
                    CheckBox {
                        id: ack
                        text: tx("我已阅读上述风险，并自行承担反作弊封禁与蓝屏后果", "I understand the risks and accept anti-cheat bans and BSODs")
                        font.pixelSize: 10
                        palette.windowText: pal.text
                        indicator: Rectangle {
                            implicitWidth: 18
                            implicitHeight: 18
                            radius: 4
                            color: ack.checked ? pal.accent : "transparent"
                            border.width: 1
                            border.color: ack.checked ? pal.accent : "#5C7186"
                            Text {
                                anchors.centerIn: parent
                                text: "\uf00c"
                                visible: ack.checked
                                font.family: iconFont.name
                                font.pixelSize: 9
                                color: "#04211E"
                            }
                        }
                    }
                }
                RowLayout {
                    Layout.fillWidth: true
                    spacing: 10
                    Text {
                        text: tx("输入 HFRCORE", "Type HFRCORE")
                        color: pal.sub
                        font.pixelSize: 10
                    }
                    TextField {
                        id: confirmField
                        Layout.fillWidth: true
                        height: 34
                        placeholderText: "HFRCORE"
                        font.pixelSize: 12
                        color: "#E9F6F4"
                        background: Rectangle { color: "#0D1514"; radius: 8; border.color: pal.border; border.width: 1 }
                    }
                }
            }
        }

        // ---------------- footer ----------------
        Rectangle {
            Layout.fillWidth: true
            Layout.preferredHeight: 68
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
                anchors.leftMargin: 22
                anchors.rightMargin: 22
                spacing: 10
                Text {
                    Layout.fillWidth: true
                    text: tx("HFRCore 可读取、冻结并改写目标内存；写入立即生效，请先保存工作。", "HFRCore can read, freeze and rewrite target memory; writes apply immediately.")
                    color: pal.dim
                    font.pixelSize: 9
                    elide: Text.ElideRight
                }
                EButton {
                    text: tx("内存冻结 / 编辑", "Memory freeze / edit")
                    size: "m"
                    radius: 10
                    shadowEnabled: false
                    enabled: !root.busy && root.chosen !== "" && ack.checked
                             && confirmField.text.trim().toUpperCase() === "HFRCORE"
                    containerColor: enabled ? "#24323F" : "#1B232B"
                    hoverColor: "#31465A"
                    textColor: enabled ? "#E9F6F4" : "#5C7186"
                    onClicked: {
                        var secs = parseInt(waitField.text)
                        if (isNaN(secs) || secs < 0) secs = 8
                        root.memoryRequested(root.chosen, secs * 1000)
                    }
                }
                EButton {
                    text: tx("取消", "Cancel")
                    size: "m"
                    radius: 10
                    shadowEnabled: false
                    containerColor: pal.cardHover
                    hoverColor: "#24323F"
                    textColor: pal.sub
                    onClicked: root.close()
                }
                EButton {
                    text: root.busy ? tx("正在启动…", "Starting…") : tx("开始动态分析", "Start dynamic analysis")
                    size: "m"
                    radius: 10
                    enabled: !root.busy && root.chosen !== "" && ack.checked
                             && confirmField.text.trim().toUpperCase() === "HFRCORE"
                    containerColor: enabled ? "#B3383F" : "#2A1A1D"
                    hoverColor: "#C9424A"
                    textColor: enabled ? "#FFF3F3" : "#7E6468"
                    onClicked: {
                        var secs = parseInt(waitField.text)
                        if (isNaN(secs) || secs < 0) secs = 8
                        root.startSeconds = secs
                        root.busy = true
                        var running = !!(root.statusData.driver && root.statusData.driver.running)
                        if (running) root.beginAnalysis()
                        else { root.pendingStart = true; root.enableDriver() }
                    }
                }
            }
        }
    }

    FileDialog {
        id: exePicker
        title: tx("选择要动态分析的可执行文件", "Choose an executable")
        fileMode: FileDialog.OpenFile
        nameFilters: [tx("可执行文件", "Executables") + " (*.exe)", tx("所有文件", "All files") + " (*)"]
        onAccepted: {
            var s = String(selectedFile)
            if (s.indexOf("file:///") === 0) s = decodeURIComponent(s.substring(8))
            root.chosen = s
        }
    }
}
