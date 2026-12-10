import QtQuick
import QtQuick.Layouts

Item {
    id: root
    property var meta: ({})
    implicitHeight: column.implicitHeight

    property var keys: {
        var out = []
        for (var key in root.meta)
            out.push(key)
        out.sort()
        return out
    }

    Column {
        id: column
        width: parent.width
        spacing: 1

        Repeater {
            model: root.keys
            delegate: Rectangle {
                width: column.width
                height: Math.max(30, keyText.implicitHeight + 10, valueText.implicitHeight + 10)
                color: index % 2 === 0 ? "transparent" : "#0C141C"
                radius: 4

                RowLayout {
                    anchors.fill: parent
                    anchors.leftMargin: 9
                    anchors.rightMargin: 9
                    spacing: 12

                    Text {
                        id: keyText
                        Layout.preferredWidth: Math.min(170, column.width * 0.36)
                        text: modelData
                        color: pal.dim
                        font.pixelSize: 10
                        font.family: "Cascadia Mono"
                        elide: Text.ElideRight
                    }
                    Text {
                        id: valueText
                        Layout.fillWidth: true
                        text: root.meta[modelData]
                        color: pal.sub
                        font.pixelSize: 10
                        wrapMode: Text.WrapAnywhere
                    }
                }
            }
        }

        Text {
            visible: root.keys.length === 0
            text: loc.t("ws.noMeta")
            color: pal.dim
            font.pixelSize: 10
        }
    }
}
