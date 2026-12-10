import QtQuick
import QtQuick.Layouts

Rectangle {
    id: root
    property string glyph: ""
    property string title: ""
    property string subtitle: ""
    property string countLabel: ""
    property color accent: pal.accent
    signal clicked()

    implicitHeight: 96
    radius: 14
    color: hover.hovered ? pal.cardHover : pal.card
    border.width: 1
    border.color: hover.hovered ? Qt.rgba(accent.r, accent.g, accent.b, 0.45) : pal.borderSoft

    Behavior on color { ColorAnimation { duration: 150 } }
    Behavior on border.color { ColorAnimation { duration: 150 } }

    HoverHandler { id: hover; cursorShape: Qt.PointingHandCursor }

    RowLayout {
        anchors.fill: parent
        anchors.leftMargin: 14
        anchors.rightMargin: 14
        spacing: 11

        Rectangle {
            width: 38
            height: 38
            radius: 11
            color: Qt.rgba(root.accent.r, root.accent.g, root.accent.b, 0.12)
            border.width: 1
            border.color: Qt.rgba(root.accent.r, root.accent.g, root.accent.b, 0.28)
            Text {
                anchors.centerIn: parent
                text: root.glyph
                font.family: iconFont.name
                font.pixelSize: 18
                color: root.accent
            }
        }

        ColumnLayout {
            Layout.fillWidth: true
            spacing: 3
            Text {
                text: root.title
                color: pal.text
                font.pixelSize: 13
                font.bold: true
                elide: Text.ElideRight
                Layout.fillWidth: true
            }
            Text {
                text: root.subtitle
                color: pal.dim
                font.pixelSize: 9
                elide: Text.ElideRight
                Layout.fillWidth: true
            }
        }

        ColumnLayout {
            spacing: 0
            Text {
                text: root.countLabel
                color: root.accent
                font.pixelSize: 17
                font.bold: true
                horizontalAlignment: Text.AlignRight
                Layout.alignment: Qt.AlignRight
            }
            Text {
                text: loc.t("home.engines")
                color: pal.dim
                font.pixelSize: 9
                horizontalAlignment: Text.AlignRight
                Layout.alignment: Qt.AlignRight
            }
        }
    }

    MouseArea {
        anchors.fill: parent
        cursorShape: Qt.PointingHandCursor
        onClicked: root.clicked()
    }
}
