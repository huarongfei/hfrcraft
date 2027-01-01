import QtQuick
import QtQuick.Layouts
import QtQuick.Window

Rectangle {
    id: root
    property var win: null
    property string section: ""
    color: pal.bg

    Rectangle {
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.bottom: parent.bottom
        height: 1
        color: pal.borderSoft
    }

    RowLayout {
        anchors.fill: parent
        anchors.leftMargin: 18
        anchors.rightMargin: 146
        spacing: 9

        Rectangle {
            width: 18
            height: 18
            radius: 6
            color: pal.accent
            Rectangle {
                anchors.centerIn: parent
                width: 6
                height: 6
                radius: 3
                color: "#04211E"
            }
        }
        Text {
            text: "HFRCraft"
            color: pal.text
            font.pixelSize: 13
            font.bold: true
            font.letterSpacing: 0.4
        }
        Text {
            text: "/"
            color: pal.border
            font.pixelSize: 12
        }
        Text {
            text: root.section
            color: pal.sub
            font.pixelSize: 12
        }
        Item { Layout.fillWidth: true }
        Rectangle {
            visible: root.width > 1120
            height: 20
            implicitWidth: badgeLabel.implicitWidth + 14
            radius: 6
            color: "transparent"
            border.color: pal.borderSoft
            border.width: 1
            Text {
                id: badgeLabel
                anchors.centerIn: parent
                text: loc.t("titlebar.badge")
                color: pal.dim
                font.pixelSize: 9
                font.letterSpacing: 1.1
            }
        }
    }

    MouseArea {
        anchors.left: parent.left
        anchors.right: controls.left
        anchors.top: parent.top
        anchors.bottom: parent.bottom
        hoverEnabled: false
        onPressed: (mouse) => {
            if (mouse.button === Qt.LeftButton)
                root.win.startSystemMove()
        }
        onDoubleClicked: root.toggleMax()
    }

    Row {
        id: controls
        anchors.right: parent.right
        anchors.top: parent.top
        anchors.bottom: parent.bottom

        WindowButton {
            glyph: "\u2212"
            onClicked: root.win.showMinimized()
        }
        WindowButton {
            glyph: (root.win && root.win.visibility === Window.Maximized) ? "\u2750" : "\u25A1"
            onClicked: root.toggleMax()
        }
        WindowButton {
            glyph: "\u2715"
            danger: true
            onClicked: root.win.close()
        }
    }

    function toggleMax() {
        if (!root.win)
            return
        if (root.win.visibility === Window.Maximized)
            root.win.showNormal()
        else
            root.win.showMaximized()
    }

    component WindowButton: Rectangle {
        id: button
        property string glyph: ""
        property bool danger: false
        signal clicked()
        width: 46
        height: root.height
        color: hover.hovered ? (danger ? "#7A2331" : pal.panel2) : "transparent"

        Behavior on color { ColorAnimation { duration: 120 } }

        HoverHandler { id: hover; cursorShape: Qt.PointingHandCursor }
        Text {
            anchors.centerIn: parent
            text: button.glyph
            color: hover.hovered ? (button.danger ? "#FFD7DC" : pal.text) : pal.sub
            font.pixelSize: 13
        }
        MouseArea {
            anchors.fill: parent
            cursorShape: Qt.PointingHandCursor
            onClicked: button.clicked()
        }
    }
}
