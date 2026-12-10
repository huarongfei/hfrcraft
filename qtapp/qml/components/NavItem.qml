import QtQuick
import QtQuick.Layouts

Rectangle {
    id: root
    property string glyph: ""
    property string label: ""
    property bool active: false
    property string badge: ""
    signal clicked()

    height: 44
    radius: 10
    color: active ? "#122A2B" : (hover.hovered ? "#111C25" : "transparent")
    border.width: 1
    border.color: active ? "#1D4846" : "transparent"

    Behavior on color { ColorAnimation { duration: 140 } }
    Behavior on border.color { ColorAnimation { duration: 140 } }

    Rectangle {
        width: 3
        height: 18
        radius: 1.5
        color: pal.accent
        visible: root.active
        anchors.left: parent.left
        anchors.leftMargin: -1
        anchors.verticalCenter: parent.verticalCenter
    }

    HoverHandler { id: hover; cursorShape: Qt.PointingHandCursor }

    RowLayout {
        anchors.fill: parent
        anchors.leftMargin: 13
        anchors.rightMargin: 12
        spacing: 11

        Text {
            text: root.glyph
            font.family: iconFont.name
            font.pixelSize: 14
            color: root.active ? pal.accent : pal.sub
            Layout.preferredWidth: 18
            horizontalAlignment: Text.AlignHCenter
        }
        Text {
            text: root.label
            color: root.active ? pal.text : pal.sub
            font.pixelSize: 14
            font.bold: root.active
            Layout.fillWidth: true
            elide: Text.ElideRight
        }
        Text {
            text: root.badge
            visible: root.badge !== ""
            color: pal.dim
            font.pixelSize: 10
            font.bold: true
        }
    }

    MouseArea {
        anchors.fill: parent
        cursorShape: Qt.PointingHandCursor
        onClicked: root.clicked()
    }
}
