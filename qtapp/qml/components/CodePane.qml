import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../../ui/EvolveUI/components"

Rectangle {
    id: root
    property string path: ""
    property string text: ""
    property string language: ""
    property bool truncated: false
    signal revealRequested()

    color: pal.panel
    radius: 12
    border.width: 1
    border.color: pal.borderSoft
    clip: true

    ColumnLayout {
        anchors.fill: parent
        spacing: 0

        Rectangle {
            Layout.fillWidth: true
            Layout.preferredHeight: 42
            color: "transparent"

            RowLayout {
                anchors.fill: parent
                anchors.leftMargin: 13
                anchors.rightMargin: 10
                spacing: 9

                Text {
                    text: "\uf0f6"
                    font.family: iconFont.name
                    font.pixelSize: 11
                    color: pal.dim
                }
                Text {
                    Layout.fillWidth: true
                    text: root.path ? util.baseName(root.path) : loc.t("ws.codeEmpty")
                    color: root.path ? pal.text : pal.dim
                    font.pixelSize: 11
                    elide: Text.ElideMiddle
                }
                Text {
                    visible: root.language !== ""
                    text: root.language
                    color: pal.accentSoft
                    font.pixelSize: 9
                }
                Text {
                    visible: root.truncated
                    text: loc.t("ws.truncated")
                    color: pal.warn
                    font.pixelSize: 9
                }
                EButton {
                    visible: root.path !== ""
                    text: loc.t("ws.reveal")
                    size: "xs"
                    radius: 7
                    shadowEnabled: false
                    backgroundVisible: true
                    containerColor: pal.panel2
                    hoverColor: pal.cardHover
                    textColor: pal.sub
                    onClicked: root.revealRequested()
                }
            }
        }

        Rectangle {
            Layout.fillWidth: true
            height: 1
            color: pal.borderSoft
        }

        Item {
            Layout.fillWidth: true
            Layout.fillHeight: true

            ScrollView {
                anchors.fill: parent
                clip: true
                ScrollBar.horizontal.policy: ScrollBar.AsNeeded
                ScrollBar.vertical.policy: ScrollBar.AsNeeded

                TextArea {
                    id: area
                    text: root.text
                    readOnly: true
                    selectByMouse: true
                    wrapMode: TextEdit.NoWrap
                    color: pal.mono
                    selectionColor: pal.accent
                    selectedTextColor: "#04211E"
                    font.family: "Cascadia Mono"
                    font.pixelSize: 12
                    leftPadding: 16
                    topPadding: 12
                    bottomPadding: 16
                    background: null
                }
            }

            Column {
                anchors.centerIn: parent
                spacing: 10
                visible: root.path === "" || root.text === ""
                Text {
                    anchors.horizontalCenter: parent.horizontalCenter
                    text: "\uf15b"
                    font.family: iconFont.name
                    font.pixelSize: 26
                    color: pal.border
                }
                Text {
                    text: loc.t("ws.codeEmpty")
                    color: pal.dim
                    font.pixelSize: 11
                }
            }
        }

        Rectangle {
            Layout.fillWidth: true
            Layout.preferredHeight: 24
            color: "transparent"
            Text {
                anchors.left: parent.left
                anchors.leftMargin: 14
                anchors.verticalCenter: parent.verticalCenter
                text: root.path === "" ? "" : (loc.f("ws.lines", root.text.split("\n").length) + "  ·  " + loc.f("ws.bytes", root.text.length))
                color: pal.dim
                font.pixelSize: 9
            }
        }
    }
}
