import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../ui/EvolveUI/components"
import "components"

Item {
    id: root
    signal openTarget(string path)
    function fmtLabel(key) {
        if (key === "rust") return loc.lang === "en" ? "Rust binary" : "Rust 二进制"
        if (key === "python") return loc.lang === "en" ? "Python bytecode" : "Python 字节码"
        if (key === "media") return loc.lang === "en" ? "Audio & text" : "音频 / 文本"
        return loc.t("home.fmt." + key)
    }

    // Plain format names, no engine counts.
    readonly property var formatNames: [
        { key: "android",   glyph: "\uf3cf", accent: "#7CD98A" },
        { key: "dotnet",    glyph: "\uf121", accent: "#A99CFF" },
        { key: "native",    glyph: "\uf2db", accent: "#F5B84B" },
        { key: "unity",     glyph: "\uf1b2", accent: "#8AA9FF" },
        { key: "unreal",    glyph: "\uf441", accent: "#FF8FA3" },
        { key: "godot",     glyph: "\uf6e2", accent: "#6FE3C4" },
        { key: "renpy",     glyph: "\uf004", accent: "#FFB3C7" },
        { key: "gamemaker", glyph: "\uf11b", accent: "#D7B07A" },
        { key: "rust",     glyph: "\uf013", accent: "#F08A5D" },
        { key: "python",   glyph: "\uf1b2", accent: "#6FA8FF" },
        { key: "media",    glyph: "\uf001", accent: "#66D9C4" }
    ]

    // hub.recent is a QVariantList: copy with a JS loop, never slice/map it.
    readonly property var recentItems: {
        var out = []
        var list = hub.recent || []
        for (var i = 0; i < list.length && i < 8; i++)
            out.push(list[i])
        return out
    }

    function urlToPath(u) {
        var s = String(u || "")
        if (s.indexOf("file:///") === 0)
            return decodeURIComponent(s.substring(8))
        if (s.indexOf("file://") === 0)
            return decodeURIComponent(s.substring(7))
        return s
    }

    HFRCoreDialog {
        id: hfrcoreDialog
        onMemoryRequested: (path, waitMs) => {
            hfrcoreDialog.close()
            memoryConsole.openConsole(path, waitMs)
        }
    }
    MemoryConsole { id: memoryConsole }

    // QA hooks: HFRCRAFT_VIEW=hfrcore opens the danger dialog; HFRCRAFT_VIEW=memconsole
    // with HFRCRAFT_MEM=<exe> opens the memory console on a launched target.
    Component.onCompleted: {
        if (initialView === "hfrcore")
            hfrcoreDialog.openDialog()
        else if (initialView === "memconsole" && String(initialMem || "") !== "")
            memoryConsole.openConsole(initialMem, 0)
    }

    Flickable {
        id: flick
        anchors.fill: parent
        clip: true
        contentWidth: width
        contentHeight: content.implicitHeight + 64
        boundsBehavior: Flickable.StopAtBounds
        ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }

        ColumnLayout {
            id: content
            x: 36
            y: 28
            width: flick.width - 72
            spacing: 18

            // ---------------- HEADER ----------------
            RowLayout {
                Layout.fillWidth: true
                spacing: 14
                ColumnLayout {
                    Layout.fillWidth: true
                    spacing: 3
                    Text {
                        text: loc.t("home.workTitle")
                        color: pal.text
                        font.pixelSize: 24
                        font.bold: true
                    }
                    Text {
                        Layout.fillWidth: true
                        text: loc.t("home.workSub")
                        color: pal.sub
                        font.pixelSize: 11
                    }
                }
                Rectangle {
                    height: 30
                    radius: 15
                    width: coreRow.width + 22
                    color: hub.engines.length > 0 ? "#102A27" : "#2A2010"
                    border.width: 1
                    border.color: hub.engines.length > 0 ? "#1C4A44" : "#4A3A18"
                    RowLayout {
                        id: coreRow
                        anchors.centerIn: parent
                        spacing: 7
                        Rectangle {
                            width: 7
                            height: 7
                            radius: 3.5
                            color: hub.engines.length > 0 ? pal.ok : pal.warn
                        }
                        Text {
                            text: hub.engines.length > 0 ? loc.t("sidebar.localReady") : loc.t("sidebar.noEngine")
                            color: hub.engines.length > 0 ? pal.accentSoft : pal.warn
                            font.pixelSize: 10
                        }
                    }
                }
            }

            // ---------------- DROP ZONE ----------------
            Item {
                Layout.fillWidth: true
                Layout.preferredHeight: 246

                Rectangle {
                    id: glow
                    anchors.fill: parent
                    radius: 22
                    gradient: Gradient {
                        GradientStop { position: 0.0; color: "#123B3A" }
                        GradientStop { position: 0.5; color: "#0D2029" }
                        GradientStop { position: 1.0; color: "#0A131B" }
                    }
                }

                EBlurCard {
                    anchors.fill: parent
                    blurSource: glow
                    blurAmount: 1.2
                    blurMax: 48
                    borderRadius: 22
                    borderWidth: 1
                    borderColor: drop.containsDrag ? pal.accent : "#1C3A3B"

                    Text {
                        anchors.right: parent.right
                        anchors.bottom: parent.bottom
                        anchors.rightMargin: 26
                        anchors.bottomMargin: -26
                        text: "\uf1b3"
                        font.family: iconFont.name
                        font.pixelSize: 176
                        color: "#0EFFFFFF"
                        opacity: 0.45
                    }

                    ColumnLayout {
                        Layout.fillWidth: true
                        spacing: 10
                        Layout.alignment: Qt.AlignHCenter

                        Rectangle {
                            Layout.alignment: Qt.AlignHCenter
                            Layout.topMargin: 18
                            width: 54
                            height: 54
                            radius: 16
                            color: drop.containsDrag ? "#123B37" : "#0E1B24"
                            border.width: 1
                            border.color: drop.containsDrag ? pal.accent : "#1B3340"
                            Text {
                                anchors.centerIn: parent
                                text: drop.containsDrag ? "\uf0ab" : "\uf0c5"
                                font.family: iconFont.name
                                font.pixelSize: 21
                                color: drop.containsDrag ? pal.accent : pal.sub
                            }
                        }

                        Text {
                            Layout.alignment: Qt.AlignHCenter
                            text: drop.containsDrag ? loc.t("home.dragHint") : loc.t("home.dropTitle")
                            color: drop.containsDrag ? pal.accentSoft : pal.text
                            font.pixelSize: 21
                            font.bold: true
                        }

                        Text {
                            Layout.alignment: Qt.AlignHCenter
                            Layout.maximumWidth: 640
                            text: loc.t("home.dropHint")
                            color: pal.dim
                            font.pixelSize: 11
                            elide: Text.ElideRight
                        }

                        RowLayout {
                            Layout.alignment: Qt.AlignHCenter
                            Layout.topMargin: 6
                            spacing: 10
                            EButton {
                                text: loc.t("home.browse")
                                iconCharacter: "\uf07c"
                                size: "s"
                                radius: 10
                                shadowEnabled: false
                                containerColor: pal.accent
                                hoverColor: pal.accentSoft
                                textColor: "#04211E"
                                iconColor: "#04211E"
                                onClicked: app.pick_target()
                            }
                        }
                    }

                    DropArea {
                        id: drop
                        anchors.fill: parent
                        onDropped: (drag) => {
                            if (drag.hasUrls && drag.urls.length > 0)
                                root.openTarget(root.urlToPath(drag.urls[0]))
                            else if (drag.hasText)
                                root.openTarget(root.urlToPath(drag.text))
                        }
                    }
                }

                Rectangle {
                    anchors.fill: parent
                    radius: 22
                    color: "transparent"
                    border.width: 1
                    border.color: drop.containsDrag ? pal.accent : "#16252E"
                    z: 4
                }
            }

            // ---------------- HFRCORE ----------------
            Rectangle {
                Layout.fillWidth: true
                Layout.preferredHeight: 62
                radius: 14
                color: "#1A1214"
                border.width: 1
                border.color: "#573034"

                RowLayout {
                    anchors.fill: parent
                    anchors.leftMargin: 16
                    anchors.rightMargin: 12
                    spacing: 12
                    Rectangle {
                        width: 34
                        height: 34
                        radius: 10
                        color: "#2A171A"
                        border.width: 1
                        border.color: "#6E3034"
                        Text {
                            anchors.centerIn: parent
                            text: "\uf0e7"
                            font.family: iconFont.name
                            font.pixelSize: 14
                            color: pal.err
                        }
                    }
                    ColumnLayout {
                        Layout.fillWidth: true
                        spacing: 2
                        Text {
                            text: loc.lang === "en" ? "Dynamic analysis · HFRCore" : "动态分析 · HFRCore"
                            color: "#FFC2C6"
                            font.pixelSize: 12
                            font.bold: true
                        }
                        Text {
                            Layout.fillWidth: true
                            text: loc.lang === "en"
                                  ? "For dynamic loading / packed targets: ring0 dump of the live process, then decompile the hidden images"
                                  : "针对动态加载 / 加壳目标：以 ring0 转储运行中的进程，再反编译其中的隐藏镜像"
                            color: "#B98D91"
                            font.pixelSize: 9
                            elide: Text.ElideRight
                        }
                    }
                    EButton {
                        text: loc.lang === "en" ? "Open" : "打开"
                        size: "s"
                        radius: 9
                        shadowEnabled: false
                        containerColor: "#3A2024"
                        hoverColor: "#4A262B"
                        textColor: "#FFB1B6"
                        onClicked: hfrcoreDialog.openDialog()
                    }
                }
            }

            // ---------------- RECENT + FORMATS ----------------
            RowLayout {
                Layout.fillWidth: true
                Layout.bottomMargin: 8
                spacing: 16

                ColumnLayout {
                    Layout.fillWidth: true
                    spacing: 8

                    RowLayout {
                        Layout.fillWidth: true
                        spacing: 10
                        ColumnLayout {
                            spacing: 2
                            Text {
                                text: loc.t("home.recent")
                                color: pal.text
                                font.pixelSize: 16
                                font.bold: true
                            }
                            Text {
                                text: loc.t("home.recentHint")
                                color: pal.dim
                                font.pixelSize: 10
                            }
                        }
                        Item { Layout.fillWidth: true }
                        Text {
                            visible: root.recentItems.length > 0
                            text: String(root.recentItems.length)
                            color: pal.dim
                            font.pixelSize: 10
                        }
                    }

                    Repeater {
                        model: root.recentItems
                        delegate: Rectangle {
                            Layout.fillWidth: true
                            height: 62
                            radius: 12
                            color: hover.hovered ? pal.cardHover : pal.card
                            border.width: 1
                            border.color: hover.hovered ? "#24404E" : pal.borderSoft

                            HoverHandler { id: hover; cursorShape: Qt.PointingHandCursor }

                            RowLayout {
                                anchors.fill: parent
                                anchors.leftMargin: 14
                                anchors.rightMargin: 14
                                spacing: 12

                                Rectangle {
                                    width: 36
                                    height: 36
                                    radius: 10
                                    color: "#0D1922"
                                    Text {
                                        anchors.centerIn: parent
                                        text: util.kindGlyph(modelData.kind)
                                        font.family: iconFont.name
                                        font.pixelSize: 14
                                        color: pal.accent
                                    }
                                }

                                ColumnLayout {
                                    Layout.fillWidth: true
                                    spacing: 2
                                    RowLayout {
                                        Layout.fillWidth: true
                                        spacing: 6
                                        Text {
                                            Layout.fillWidth: true
                                            text: modelData.name || util.baseName(modelData.path)
                                            color: pal.text
                                            font.pixelSize: 13
                                            font.bold: true
                                            elide: Text.ElideMiddle
                                        }
                                        Rectangle {
                                            visible: !!(modelData.outDir)
                                            height: 18
                                            radius: 9
                                            width: cachedText.implicitWidth + 14
                                            color: "#102A27"
                                            border.width: 1
                                            border.color: "#1C4A44"
                                            Text {
                                                id: cachedText
                                                anchors.centerIn: parent
                                                text: loc.t("home.cached")
                                                color: pal.accentSoft
                                                font.pixelSize: 8
                                            }
                                        }
                                    }
                                    Text {
                                        Layout.fillWidth: true
                                        text: util.kindLabel(modelData.kind) + "  ·  " + modelData.path
                                        color: pal.dim
                                        font.pixelSize: 9
                                        elide: Text.ElideMiddle
                                    }
                                }

                                Text {
                                    text: util.fmtClock(modelData.at)
                                    color: pal.dim
                                    font.pixelSize: 9
                                }
                                Text {
                                    text: "\uf054"
                                    font.family: iconFont.name
                                    font.pixelSize: 9
                                    color: hover.hovered ? pal.accent : pal.dim
                                }
                            }

                            MouseArea {
                                anchors.fill: parent
                                cursorShape: Qt.PointingHandCursor
                                onClicked: root.openTarget(modelData.path)
                            }
                        }
                    }

                    Rectangle {
                        Layout.fillWidth: true
                        visible: root.recentItems.length === 0
                        Layout.preferredHeight: 176
                        radius: 12
                        color: pal.card
                        border.width: 1
                        border.color: pal.borderSoft

                        ColumnLayout {
                            anchors.centerIn: parent
                            spacing: 8
                            Text {
                                Layout.alignment: Qt.AlignHCenter
                                text: "\uf0f6"
                                font.family: iconFont.name
                                font.pixelSize: 22
                                color: pal.dim
                            }
                            Text {
                                text: loc.t("home.recentEmpty")
                                color: pal.dim
                                font.pixelSize: 11
                            }
                        }
                    }
                }

                ECard {
                    Layout.preferredWidth: 322
                    Layout.alignment: Qt.AlignTop
                    cardColor: pal.card
                    radius: 16

                    ColumnLayout {
                        Layout.fillWidth: true
                        spacing: 4
                        Text {
                            text: loc.t("home.formatsNote")
                            color: pal.text
                            font.pixelSize: 14
                            font.bold: true
                        }
                        Text {
                            Layout.fillWidth: true
                            text: loc.t("home.formatsHint")
                            color: pal.dim
                            font.pixelSize: 10
                            wrapMode: Text.WordWrap
                        }
                        GridLayout {
                            Layout.fillWidth: true
                            Layout.topMargin: 8
                            columns: 2
                            columnSpacing: 8
                            rowSpacing: 8
                            Repeater {
                                model: root.formatNames
                                delegate: Rectangle {
                                    Layout.fillWidth: true
                                    height: 34
                                    radius: 9
                                    color: "#0D1820"
                                    border.width: 1
                                    border.color: pal.borderSoft
                                    RowLayout {
                                        anchors.fill: parent
                                        anchors.leftMargin: 9
                                        anchors.rightMargin: 8
                                        spacing: 8
                                        Text {
                                            text: modelData.glyph
                                            font.family: iconFont.name
                                            font.pixelSize: 11
                                            color: modelData.accent
                                        }
                                        Text {
                                            Layout.fillWidth: true
                                            text: root.fmtLabel(modelData.key)
                                            color: pal.sub
                                            font.pixelSize: 10
                                            elide: Text.ElideRight
                                        }
                                    }
                                }
                            }
                        }
                    }
                }
            }
        }
    }
}
