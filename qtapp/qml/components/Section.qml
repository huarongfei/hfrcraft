import QtQuick
import QtQuick.Layouts

// Card section with a title, hint and a default content slot.
Rectangle {
    id: root

    property string title: ""
    property string hint: ""
    default property alias content: body.data

    Layout.fillWidth: true
    Layout.preferredHeight: layout.implicitHeight + 34
    radius: 12
    color: pal.card
    border.width: 1
    border.color: pal.borderSoft

    ColumnLayout {
        id: layout
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.top: parent.top
        anchors.margins: 17
        spacing: 9

        ColumnLayout {
            Layout.fillWidth: true
            spacing: 2

            Text {
                Layout.fillWidth: true
                text: root.title
                color: pal.text
                font.pixelSize: 13
                font.bold: true
                elide: Text.ElideRight
            }

            Text {
                Layout.fillWidth: true
                visible: root.hint !== ""
                text: root.hint
                color: pal.dim
                font.pixelSize: 10
                wrapMode: Text.WordWrap
            }
        }

        ColumnLayout {
            id: body
            Layout.fillWidth: true
            Layout.topMargin: 4
            spacing: 9
        }
    }
}
