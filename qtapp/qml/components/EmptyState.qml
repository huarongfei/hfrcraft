import QtQuick
import QtQuick.Layouts
import "../../ui/EvolveUI/components"

Item {
    id: root
    property string glyph: "\uf15b"
    property string title: ""
    property string body: ""
    property string actionText: ""
    signal action()

    ColumnLayout {
        anchors.centerIn: parent
        width: Math.min(460, parent.width - 80)
        spacing: 14

        Rectangle {
            Layout.alignment: Qt.AlignHCenter
            width: 74
            height: 74
            radius: 22
            color: "#0F1B24"
            border.width: 1
            border.color: pal.border
            Text {
                anchors.centerIn: parent
                text: root.glyph
                font.family: iconFont.name
                font.pixelSize: 26
                color: pal.accent
                opacity: 0.85
            }
        }
        Text {
            Layout.fillWidth: true
            text: root.title
            color: pal.text
            font.pixelSize: 20
            font.bold: true
            horizontalAlignment: Text.AlignHCenter
        }
        Text {
            Layout.fillWidth: true
            text: root.body
            color: pal.dim
            font.pixelSize: 12
            lineHeight: 1.35
            wrapMode: Text.WordWrap
            horizontalAlignment: Text.AlignHCenter
        }
        EButton {
            Layout.alignment: Qt.AlignHCenter
            Layout.topMargin: 4
            visible: root.actionText !== ""
            text: root.actionText
            iconCharacter: "\uf07c"
            size: "s"
            radius: 10
            shadowEnabled: false
            containerColor: pal.accent
            hoverColor: pal.accentSoft
            textColor: "#04211E"
            iconColor: "#04211E"
            onClicked: root.action()
        }
    }
}
