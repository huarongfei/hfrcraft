import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "components"
import "../ui/EvolveUI/components"

Item {
    id: root

    property string outputText: ""
    property int jvmValue: 2048
    property int maxMb: 1
    property bool keepValue: true
    property bool confirmClear: false
    property string savedField: ""

    readonly property var runtime: (hub.info && hub.info.runtime) ? hub.info.runtime : ({})
    readonly property var appInfo: hub.info ? hub.info : ({})

    function flash(label) {
        root.savedField = label
        savedTimer.restart()
    }

    function syncFromApp() {
        var s = app.settings() || {}
        root.outputText = s.outputRoot || ""
        root.jvmValue = s.jvmHeapMb || 2048
        root.maxMb = Math.max(1, Math.round((s.maxSourceBytes || 1048576) / 1048576))
        root.keepValue = s.keepIntermediate !== false
        if (!outputField.activeFocus)
            outputField.text = root.outputText
        if (!jvmField.activeFocus)
            jvmField.text = String(root.jvmValue)
        if (!maxField.activeFocus)
            maxField.text = String(root.maxMb)
    }

    function commitOutput() {
        var v = outputField.text.trim()
        if (v === "")
            return
        app.set_setting("outputRoot", v)
        root.flash(loc.t("settings.outputRoot"))
        root.syncFromApp()
    }

    function commitJvm() {
        var v = parseInt(jvmField.text)
        if (isNaN(v)) { jvmField.text = String(root.jvmValue); return }
        v = Math.max(256, Math.min(32768, v))
        app.set_setting("jvmHeapMb", v)
        root.flash(loc.t("settings.jvm"))
        root.syncFromApp()
    }

    function commitMax() {
        var v = parseInt(maxField.text)
        if (isNaN(v)) { maxField.text = String(root.maxMb); return }
        v = Math.max(1, Math.min(512, v))
        app.set_setting("maxSourceBytes", v * 1024 * 1024)
        root.flash(loc.t("settings.maxBytes"))
        root.syncFromApp()
    }

    Component.onCompleted: syncFromApp()

    Connections {
        target: app
        function onInfo_changed() { if (!outputField.activeFocus && !jvmField.activeFocus && !maxField.activeFocus) root.syncFromApp() }
    }

    Timer { id: savedTimer; interval: 1900 }

    Flickable {
        id: flick
        anchors.fill: parent
        clip: true
        contentWidth: width
        contentHeight: content.implicitHeight + 48
        boundsBehavior: Flickable.StopAtBounds
        ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }

        ColumnLayout {
            id: content
            x: 32
            y: 24
            width: flick.width - 64
            spacing: 12

            RowLayout {
                Layout.fillWidth: true
                spacing: 10
                ColumnLayout {
                    spacing: 2
                    Text { text: loc.t("settings.title"); color: pal.text; font.pixelSize: 22; font.bold: true }
                    Text { text: loc.t("settings.subtitle"); color: pal.dim; font.pixelSize: 11 }
                }
                Item { Layout.fillWidth: true }
                Text {
                    visible: savedTimer.running
                    text: loc.t("settings.saved") + " · " + root.savedField
                    color: pal.ok
                    font.pixelSize: 10
                }
            }

            Rectangle {
                Layout.fillWidth: true
                Layout.preferredHeight: 34
                radius: 9
                color: app.coreReady ? "#0E1E1B" : "#251A10"
                border.width: 1
                border.color: app.coreReady ? "#1C3B33" : "#4A3520"
                RowLayout {
                    anchors.fill: parent
                    anchors.leftMargin: 12
                    anchors.rightMargin: 12
                    spacing: 8
                    Rectangle { width: 6; height: 6; radius: 3; color: app.coreReady ? pal.ok : pal.warn }
                    Text {
                        Layout.fillWidth: true
                        text: app.coreReady ? loc.t("settings.coreReady") : loc.t("settings.coreWarn")
                        color: app.coreReady ? pal.sub : "#E7C08A"
                        font.pixelSize: 10
                        elide: Text.ElideRight
                    }
                }
            }

            // 输出根目录
            Rectangle {
                Layout.fillWidth: true
                Layout.preferredHeight: outCol.implicitHeight + 28
                radius: 12
                color: pal.card
                border.width: 1
                border.color: pal.borderSoft
                ColumnLayout {
                    id: outCol
                    anchors.left: parent.left
                    anchors.right: parent.right
                    anchors.top: parent.top
                    anchors.margins: 14
                    spacing: 8
                    Text { text: loc.t("settings.outputRoot"); color: pal.text; font.pixelSize: 13; font.bold: true }
                    Text { text: loc.t("settings.outputHint"); color: pal.dim; font.pixelSize: 10; wrapMode: Text.WordWrap; Layout.fillWidth: true }
                    RowLayout {
                        Layout.fillWidth: true
                        spacing: 8
                        EInput {
                            id: outputField
                            Layout.fillWidth: true
                            Layout.preferredHeight: 38
                            fontSize: 13
                            radius: 8
                            inputColor: "#E9F6F4"
                            fieldColor: "#0D1514"
                            placeholderText: "D:/HFRCraft/output"
                            onAccepted: root.commitOutput()
                        }
                        EButton {
                            text: loc.t("settings.apply")
                            size: "xs"
                            radius: 8
                            shadowEnabled: false
                            backgroundVisible: true
                            containerColor: "#123331"
                            hoverColor: "#17413D"
                            textColor: pal.accentSoft
                            onClicked: root.commitOutput()
                        }
                        EButton {
                            text: loc.t("settings.open")
                            iconCharacter: "\uf07c"
                            size: "xs"
                            radius: 8
                            shadowEnabled: false
                            backgroundVisible: true
                            containerColor: pal.panel2
                            hoverColor: pal.cardHover
                            textColor: pal.sub
                            iconColor: pal.accent
                            onClicked: app.reveal(root.outputText)
                        }
                    }
                }
            }

            // 预览上限
            Rectangle {
                Layout.fillWidth: true
                Layout.preferredHeight: maxCol.implicitHeight + 28
                radius: 12
                color: pal.card
                border.width: 1
                border.color: pal.borderSoft
                ColumnLayout {
                    id: maxCol
                    anchors.left: parent.left
                    anchors.right: parent.right
                    anchors.top: parent.top
                    anchors.margins: 14
                    spacing: 8
                    Text { text: loc.t("settings.maxBytes"); color: pal.text; font.pixelSize: 13; font.bold: true }
                    Text { text: loc.t("settings.maxBytesHint"); color: pal.dim; font.pixelSize: 10; wrapMode: Text.WordWrap; Layout.fillWidth: true }
                    RowLayout {
                        Layout.fillWidth: true
                        spacing: 8
                        Repeater {
                            model: [1, 2, 4, 8]
                            delegate: Rectangle {
                                width: 60
                                height: 28
                                radius: 14
                                color: root.maxMb === modelData ? "#123331" : "transparent"
                                border.width: 1
                                border.color: root.maxMb === modelData ? "#1F5C55" : pal.borderSoft
                                Text {
                                    anchors.centerIn: parent
                                    text: modelData + " " + loc.t("settings.mb")
                                    color: root.maxMb === modelData ? pal.accentSoft : pal.sub
                                    font.pixelSize: 10
                                }
                                MouseArea {
                                    anchors.fill: parent
                                    cursorShape: Qt.PointingHandCursor
                                    onClicked: {
                                        app.set_setting("maxSourceBytes", modelData * 1024 * 1024)
                                        root.flash(loc.t("settings.maxBytes"))
                                    }
                                }
                            }
                        }
                        Item { Layout.fillWidth: true }
                        EInput {
                            id: maxField
                            Layout.preferredWidth: 84
                            Layout.preferredHeight: 34
                            fontSize: 13
                            inputColor: "#E9F6F4"
                            fieldColor: "#0D1514"
                            radius: 8
                            onAccepted: root.commitMax()
                        }
                        Text { text: loc.t("settings.mb"); color: pal.dim; font.pixelSize: 10 }
                        EButton {
                            text: loc.t("settings.apply")
                            size: "xs"
                            radius: 8
                            shadowEnabled: false
                            backgroundVisible: true
                            containerColor: pal.panel2
                            hoverColor: pal.cardHover
                            textColor: pal.sub
                            onClicked: root.commitMax()
                        }
                    }
                }
            }

            // JVM 堆
            Rectangle {
                Layout.fillWidth: true
                Layout.preferredHeight: jvmCol.implicitHeight + 28
                radius: 12
                color: pal.card
                border.width: 1
                border.color: pal.borderSoft
                ColumnLayout {
                    id: jvmCol
                    anchors.left: parent.left
                    anchors.right: parent.right
                    anchors.top: parent.top
                    anchors.margins: 14
                    spacing: 8
                    Text { text: loc.t("settings.jvm"); color: pal.text; font.pixelSize: 13; font.bold: true }
                    Text { text: loc.t("settings.jvmHint"); color: pal.dim; font.pixelSize: 10; wrapMode: Text.WordWrap; Layout.fillWidth: true }
                    RowLayout {
                        Layout.fillWidth: true
                        spacing: 8
                        Repeater {
                            model: [1024, 2048, 4096, 8192]
                            delegate: Rectangle {
                                width: 68
                                height: 28
                                radius: 14
                                color: root.jvmValue === modelData ? "#123331" : "transparent"
                                border.width: 1
                                border.color: root.jvmValue === modelData ? "#1F5C55" : pal.borderSoft
                                Text {
                                    anchors.centerIn: parent
                                    text: modelData + " " + loc.t("settings.mb")
                                    color: root.jvmValue === modelData ? pal.accentSoft : pal.sub
                                    font.pixelSize: 10
                                }
                                MouseArea {
                                    anchors.fill: parent
                                    cursorShape: Qt.PointingHandCursor
                                    onClicked: {
                                        app.set_setting("jvmHeapMb", modelData)
                                        root.flash(loc.t("settings.jvm"))
                                    }
                                }
                            }
                        }
                        Item { Layout.fillWidth: true }
                        EInput {
                            id: jvmField
                            Layout.preferredWidth: 84
                            Layout.preferredHeight: 34
                            fontSize: 13
                            inputColor: "#E9F6F4"
                            fieldColor: "#0D1514"
                            radius: 8
                            onAccepted: root.commitJvm()
                        }
                        Text { text: loc.t("settings.mb"); color: pal.dim; font.pixelSize: 10 }
                        EButton {
                            text: loc.t("settings.apply")
                            size: "xs"
                            radius: 8
                            shadowEnabled: false
                            backgroundVisible: true
                            containerColor: pal.panel2
                            hoverColor: pal.cardHover
                            textColor: pal.sub
                            onClicked: root.commitJvm()
                        }
                    }
                }
            }

            // 保留中间文件
            Rectangle {
                Layout.fillWidth: true
                Layout.preferredHeight: keepCol.implicitHeight + 28
                radius: 12
                color: pal.card
                border.width: 1
                border.color: pal.borderSoft
                ColumnLayout {
                    id: keepCol
                    anchors.left: parent.left
                    anchors.right: parent.right
                    anchors.top: parent.top
                    anchors.margins: 14
                    spacing: 8
                    Text { text: loc.t("settings.keep"); color: pal.text; font.pixelSize: 13; font.bold: true }
                    RowLayout {
                        Layout.fillWidth: true
                        spacing: 10
                        ESwitchButton {
                            text: root.keepValue ? loc.t("settings.yes") : loc.t("settings.no")
                            checked: root.keepValue
                            size: "xs"
                            onToggled: (checked) => {
                                root.keepValue = checked
                                app.set_setting("keepIntermediate", checked)
                                root.flash(loc.t("settings.keep"))
                            }
                        }
                        Text {
                            Layout.fillWidth: true
                            text: loc.t("settings.keepHint")
                            color: pal.dim
                            font.pixelSize: 10
                            wrapMode: Text.WordWrap
                        }
                    }
                }
            }

            // 运行时
            Rectangle {
                Layout.fillWidth: true
                Layout.preferredHeight: rtCol.implicitHeight + 28
                radius: 12
                color: pal.card
                border.width: 1
                border.color: pal.borderSoft
                ColumnLayout {
                    id: rtCol
                    anchors.left: parent.left
                    anchors.right: parent.right
                    anchors.top: parent.top
                    anchors.margins: 14
                    spacing: 8
                    Text { text: loc.t("settings.runtime"); color: pal.text; font.pixelSize: 13; font.bold: true }
                    Text { text: loc.t("settings.runtimeHint"); color: pal.dim; font.pixelSize: 10; wrapMode: Text.WordWrap; Layout.fillWidth: true }
                    Repeater {
                        model: [
                            { label: "Java", path: root.runtime.java || "", bundled: !!root.runtime.jreBundled },
                            { label: "Python", path: root.runtime.python || "", bundled: !!root.runtime.pythonBundled },
                            { label: ".NET", path: root.runtime.dotnet || "", bundled: false }
                        ]
                        delegate: RowLayout {
                            Layout.fillWidth: true
                            spacing: 10
                            Text { Layout.preferredWidth: 64; text: modelData.label; color: pal.sub; font.pixelSize: 11 }
                            Text {
                                Layout.fillWidth: true
                                text: modelData.path !== "" ? modelData.path : "—"
                                color: modelData.path !== "" ? pal.text : pal.dim
                                font.family: pal.mono
                                font.pixelSize: 10
                                elide: Text.ElideMiddle
                            }
                            Rectangle {
                                width: pill.implicitWidth + 14
                                height: 18
                                radius: 9
                                color: modelData.bundled ? "#12292A" : pal.panel2
                                border.width: 1
                                border.color: modelData.bundled ? "#1F5C55" : pal.borderSoft
                                Text {
                                    id: pill
                                    anchors.centerIn: parent
                                    text: modelData.bundled ? loc.t("settings.bundled") : loc.t("settings.system")
                                    color: modelData.bundled ? pal.accentSoft : pal.dim
                                    font.pixelSize: 9
                                }
                            }
                            EButton {
                                text: loc.t("ws.reveal")
                                size: "xs"
                                radius: 8
                                shadowEnabled: false
                                backgroundVisible: false
                                textColor: pal.dim
                                visible: modelData.path !== ""
                                onClicked: app.reveal(modelData.path)
                            }
                        }
                    }
                }
            }

            // 应用信息
            Rectangle {
                Layout.fillWidth: true
                Layout.preferredHeight: infoCol.implicitHeight + 28
                radius: 12
                color: pal.card
                border.width: 1
                border.color: pal.borderSoft
                ColumnLayout {
                    id: infoCol
                    anchors.left: parent.left
                    anchors.right: parent.right
                    anchors.top: parent.top
                    anchors.margins: 14
                    spacing: 8
                    Text { text: loc.t("settings.appInfo"); color: pal.text; font.pixelSize: 13; font.bold: true }
                    Repeater {
                        model: [
                            { label: loc.t("settings.version"), value: String(root.appInfo.version || "—") },
                            { label: loc.t("settings.root"), value: String(root.appInfo.root || "—") },
                            { label: loc.t("settings.packaged"), value: root.appInfo.packaged ? loc.t("settings.yes") : loc.t("settings.no") }
                        ]
                        delegate: RowLayout {
                            Layout.fillWidth: true
                            spacing: 14
                            Text { Layout.preferredWidth: 76; text: modelData.label; color: pal.dim; font.pixelSize: 10 }
                            Text {
                                Layout.fillWidth: true
                                text: modelData.value
                                color: pal.sub
                                font.family: pal.mono
                                font.pixelSize: 10
                                elide: Text.ElideMiddle
                            }
                        }
                    }
                }
            }

            // 危险操作
            Rectangle {
                Layout.fillWidth: true
                Layout.preferredHeight: dangerCol.implicitHeight + 28
                radius: 12
                color: pal.card
                border.width: 1
                border.color: "#3A2028"
                ColumnLayout {
                    id: dangerCol
                    anchors.left: parent.left
                    anchors.right: parent.right
                    anchors.top: parent.top
                    anchors.margins: 14
                    spacing: 8
                    Text { text: loc.t("settings.danger"); color: "#F08A9E"; font.pixelSize: 13; font.bold: true }
                    Text { text: loc.t("settings.clearHint"); color: pal.dim; font.pixelSize: 10; wrapMode: Text.WordWrap; Layout.fillWidth: true }
                    RowLayout {
                        Layout.fillWidth: true
                        spacing: 10
                        Text {
                            Layout.fillWidth: true
                            text: loc.lang === "en" ? "Analysis cache (.hfr-cache)" : "解析缓存 (.hfr-cache)"
                            color: pal.sub
                            font.pixelSize: 11
                        }
                        EButton {
                            text: loc.lang === "en" ? "Clear cache" : "清空缓存"
                            size: "xs"
                            radius: 8
                            shadowEnabled: false
                            backgroundVisible: true
                            containerColor: pal.panel2
                            hoverColor: "#4A2530"
                            textColor: pal.sub
                            onClicked: app.clear_cache()
                        }
                    }
                    RowLayout {
                        Layout.fillWidth: true
                        spacing: 10
                        Text {
                            Layout.fillWidth: true
                            text: loc.t("settings.clearRecent") + " · " + hub.recent.length
                            color: pal.sub
                            font.pixelSize: 11
                        }
                        EButton {
                            text: root.confirmClear ? loc.t("settings.clearConfirm") : loc.t("settings.clearRecent")
                            size: "xs"
                            radius: 8
                            shadowEnabled: false
                            backgroundVisible: true
                            containerColor: root.confirmClear ? "#3A1D25" : pal.panel2
                            hoverColor: "#4A2530"
                            textColor: root.confirmClear ? "#FF9DAD" : pal.sub
                            onClicked: {
                                if (root.confirmClear) {
                                    app.clear_recent()
                                    root.confirmClear = false
                                } else {
                                    root.confirmClear = true
                                    resetTimer.restart()
                                }
                            }
                        }
                    }
                }
            }

            Item { Layout.preferredHeight: 8 }
        }
    }

    Timer { id: resetTimer; interval: 4000; onTriggered: root.confirmClear = false }
}