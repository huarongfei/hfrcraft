import QtQuick

Item {
    id: root
    property real value: 0
    property color accent: pal.accent
    implicitHeight: 7

    Rectangle {
        anchors.fill: parent
        radius: height / 2
        color: pal.borderSoft
    }
    Rectangle {
        width: Math.max(0, Math.min(1, root.value)) * parent.width
        height: parent.height
        radius: height / 2
        color: root.accent
        Behavior on width { NumberAnimation { duration: 420; easing.type: Easing.OutCubic } }
    }
}
