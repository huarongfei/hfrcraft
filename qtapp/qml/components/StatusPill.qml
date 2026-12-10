import QtQuick

Rectangle {
    id: root
    property string text: ""
    property string tone: "idle"
    property bool pulse: false

    readonly property color fg: {
        if (tone === "ok") return "#4CE0A5"
        if (tone === "run") return "#2BE0CE"
        if (tone === "warn") return "#F5B84B"
        if (tone === "err") return "#FF8080"
        if (tone === "accent") return "#2BE0CE"
        return "#93A7BB"
    }

    implicitWidth: pillRow.implicitWidth + 18
    implicitHeight: 22
    radius: 11
    color: Qt.rgba(fg.r, fg.g, fg.b, 0.10)
    border.width: 1
    border.color: Qt.rgba(fg.r, fg.g, fg.b, 0.30)

    Row {
        id: pillRow
        anchors.centerIn: parent
        spacing: 6

        Rectangle {
            width: 5
            height: 5
            radius: 2.5
            color: root.fg
            anchors.verticalCenter: parent.verticalCenter
            SequentialAnimation on opacity {
                running: root.pulse
                loops: Animation.Infinite
                NumberAnimation { from: 1; to: 0.25; duration: 620; easing.type: Easing.InOutQuad }
                NumberAnimation { from: 0.25; to: 1; duration: 620; easing.type: Easing.InOutQuad }
            }
        }
        Text {
            text: root.text
            color: root.fg
            font.pixelSize: 10
            font.bold: true
            font.letterSpacing: 0.4
            anchors.verticalCenter: parent.verticalCenter
        }
    }
}
