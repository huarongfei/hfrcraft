import QtQuick
import QtQuick.Layouts

RowLayout {
    id: root
    property string text: ""
    property string hint: ""
    property bool line: true
    spacing: 9

    Rectangle {
        width: 3
        height: 12
        radius: 1.5
        color: pal.accent
    }
    Text {
        text: root.text
        color: pal.dim
        font.pixelSize: 11
        font.bold: true
        font.letterSpacing: 1.2
    }
    Text {
        text: root.hint
        visible: root.hint !== ""
        color: pal.dim
        font.pixelSize: 10
    }
    Rectangle {
        Layout.fillWidth: true
        height: 1
        color: pal.borderSoft
        visible: root.line
    }
}
