import QtQuick
import QtQuick.Layouts
import "."
import "../../ui/EvolveUI/components"

Rectangle {
    id: root
    property int currentIndex: 0
    signal navigate(int index)
    signal openRecent(string path)
    signal languageRequested(string lang)
    color: pal.bg2

    Rectangle {
        anchors.right: parent.right
        anchors.top: parent.top
        anchors.bottom: parent.bottom
        width: 1
        color: pal.borderSoft
    }

    ColumnLayout {
        anchors.fill: parent
        anchors.leftMargin: 14
        anchors.rightMargin: 14
        anchors.topMargin: 18
        anchors.bottomMargin: 14
        spacing: 6

        // ---- 品牌 ----
        RowLayout {
            Layout.fillWidth: true
            Layout.preferredHeight: 56
            spacing: 10
            Rectangle {
                width: 38
                height: 38
                radius: 11
                color: "#0F2B2A"
                border.width: 1
                border.color: "#1E4A47"
                Text {
                    anchors.centerIn: parent
                    text: "\uf1b3"
                    font.family: iconFont.name
                    font.pixelSize: 17
                    color: pal.accent
                }
            }
            ColumnLayout {
                spacing: 1
                Text {
                    text: "HFRCraft"
                    color: pal.text
                    font.pixelSize: 17
                    font.bold: true
                    font.letterSpacing: 0.3
                }
                Text {
                    text: loc.t("app.tagline")
                    color: pal.dim
                    font.pixelSize: 10
                    font.letterSpacing: 0.6
                }
            }
            Item { Layout.fillWidth: true }
        }

        EButton {
            Layout.fillWidth: true
            Layout.topMargin: 4
            Layout.bottomMargin: 6
            text: loc.t("home.ctaShort")
            iconCharacter: "\uf067"
            size: "xs"
            radius: 9
            backgroundVisible: true
            shadowEnabled: false
            containerColor: "#10302E"
            hoverColor: "#16403D"
            textColor: pal.accentSoft
            iconColor: pal.accentSoft
            onClicked: app.pick_target()
        }

        SectionTitle {
            Layout.fillWidth: true
            text: loc.t("nav.workbench")
            line: false
        }

        NavItem {
            Layout.fillWidth: true
            glyph: "\uf015"
            label: loc.t("nav.home")
            active: root.currentIndex === 0
            onClicked: root.navigate(0)
        }
        NavItem {
            Layout.fillWidth: true
            glyph: "\uf5fd"
            label: loc.t("nav.workspace")
            active: root.currentIndex === 1
            onClicked: root.navigate(1)
        }
        NavItem {
            Layout.fillWidth: true
            glyph: "\uf013"
            label: loc.t("nav.settings")
            active: root.currentIndex === 2
            onClicked: root.navigate(2)
        }

        Item { Layout.fillHeight: true; Layout.minimumHeight: 8 }

        Rectangle {
            Layout.fillWidth: true
            height: 1
            color: pal.borderSoft
        }

        SectionTitle {
            Layout.fillWidth: true
            Layout.topMargin: 4
            text: loc.t("nav.recent")
            hint: loc.t("nav.recentHint")
            line: false
        }

        Repeater {
            model: Math.min(hub.recent.length, 3)
            delegate: RecentRow {
                Layout.fillWidth: true
                item: hub.recent[index]
                onPicked: root.openRecent(item.path)
            }
        }

        Text {
            Layout.fillWidth: true
            visible: hub.recent.length === 0
            text: loc.t("home.recentEmpty")
            color: pal.dim
            font.pixelSize: 10
            wrapMode: Text.WordWrap
            lineHeight: 1.25
        }

        Item { Layout.fillHeight: true; Layout.minimumHeight: 6 }

        // ---- 语言切换 ----
        Rectangle {
            Layout.fillWidth: true
            height: 36
            radius: 10
            color: pal.panel
            border.width: 1
            border.color: pal.borderSoft

            RowLayout {
                anchors.fill: parent
                anchors.margins: 3
                spacing: 3

                Rectangle {
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    radius: 7
                    color: loc.lang === "zh" ? pal.accent : "transparent"
                    Text {
                        anchors.centerIn: parent
                        text: "中文"
                        color: loc.lang === "zh" ? "#04211E" : pal.sub
                        font.pixelSize: 11
                        font.bold: loc.lang === "zh"
                    }
                    MouseArea {
                        anchors.fill: parent
                        cursorShape: Qt.PointingHandCursor
                        onClicked: root.languageRequested("zh")
                    }
                }
                Rectangle {
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    radius: 7
                    color: loc.lang === "en" ? pal.accent : "transparent"
                    Text {
                        anchors.centerIn: parent
                        text: "EN"
                        color: loc.lang === "en" ? "#04211E" : pal.sub
                        font.pixelSize: 11
                        font.bold: loc.lang === "en"
                    }
                    MouseArea {
                        anchors.fill: parent
                        cursorShape: Qt.PointingHandCursor
                        onClicked: root.languageRequested("en")
                    }
                }
            }
        }

        // ---- 引擎状态 ----
        RowLayout {
            Layout.fillWidth: true
            Layout.topMargin: 2
            spacing: 7
            Rectangle {
                width: 7
                height: 7
                radius: 3.5
                color: hub.readyCount() > 0 ? pal.ok : pal.warn
            }
            Text {
                Layout.fillWidth: true
                text: hub.engines.length > 0 ? loc.t("sidebar.localReady") : loc.t("sidebar.noEngine")
                color: hub.engines.length > 0 ? pal.sub : pal.warn
                font.pixelSize: 10
                elide: Text.ElideRight
            }
            Text {
                text: "v" + (hub.info.version || "0.2")
                color: pal.dim
                font.pixelSize: 9
            }
        }
    }

    component RecentRow: Rectangle {
        id: recent
        property var item: ({})
        signal picked()
        height: 38
        radius: 8
        color: hover.hovered ? pal.panel : "transparent"

        HoverHandler { id: hover; cursorShape: Qt.PointingHandCursor }

        RowLayout {
            anchors.fill: parent
            anchors.leftMargin: 9
            anchors.rightMargin: 8
            spacing: 8
            Rectangle {
                width: 6
                height: 6
                radius: 3
                color: {
                    var k = recent.item.kind
                    if (k === "apk" || k === "aab" || k === "dex" || k === "jar" || k === "class") return "#7CD98A"
                    if (k === "dotnet") return "#A99CFF"
                    if (k === "native") return "#F5B84B"
                    if (k === "unity" || k === "unreal" || k === "godot" || k === "cocos") return "#6FB4FF"
                    if (k === "renpy" || k === "gamemaker") return "#FF8FB1"
                    return pal.dim
                }
            }
            ColumnLayout {
                Layout.fillWidth: true
                spacing: 0
                Text {
                    Layout.fillWidth: true
                    text: recent.item.name || recent.item.path
                    color: pal.sub
                    font.pixelSize: 11
                    elide: Text.ElideMiddle
                }
                Text {
                    Layout.fillWidth: true
                    text: util.kindLabel(recent.item.kind) + " · " + util.fmtClock(recent.item.at)
                    color: pal.dim
                    font.pixelSize: 9
                    elide: Text.ElideRight
                }
            }
        }
        MouseArea {
            anchors.fill: parent
            cursorShape: Qt.PointingHandCursor
            onClicked: recent.picked()
        }
    }
}
