import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Item {
    id: root
    property var nodes: []
    property var flat: []
    signal activated(string path, bool isDir)

    onNodesChanged: rebuild()

    function rebuild() {
        var out = []
        function walk(list, depth) {
            if (!list) return
            for (var i = 0; i < list.length; i++) {
                var node = list[i]
                out.push({ name: node.name, path: node.path, dir: node.dir, size: node.size || 0, depth: depth })
                if (node.dir && node.children)
                    walk(node.children, depth + 1)
            }
        }
        walk(root.nodes, 0)
        root.flat = out
    }

    ListView {
        id: list
        anchors.fill: parent
        clip: true
        model: root.flat
        spacing: 0
        boundsBehavior: Flickable.StopAtBounds
        ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }

        delegate: Rectangle {
            width: list.width
            height: 24
            color: hover.hovered ? pal.panel2 : "transparent"
            HoverHandler { id: hover; cursorShape: Qt.PointingHandCursor }

            RowLayout {
                anchors.fill: parent
                anchors.leftMargin: 4 + modelData.depth * 13
                anchors.rightMargin: 6
                spacing: 6
                Text {
                    text: modelData.dir ? "\uf07b" : "\uf15b"
                    font.family: iconFont.name
                    font.pixelSize: 9
                    color: modelData.dir ? pal.accent : pal.dim
                    Layout.preferredWidth: 11
                }
                Text {
                    Layout.fillWidth: true
                    text: modelData.name
                    color: modelData.dir ? pal.sub : pal.dim
                    font.pixelSize: 10
                    elide: Text.ElideMiddle
                }
                Text {
                    visible: !modelData.dir && modelData.size > 0
                    text: util.fmtSize(modelData.size)
                    color: pal.dim
                    font.pixelSize: 8
                }
            }
            MouseArea {
                anchors.fill: parent
                onClicked: root.activated(modelData.path, modelData.dir)
            }
        }
    }

    Text {
        anchors.centerIn: parent
        visible: root.flat.length === 0
        text: "—"
        color: pal.dim
        font.pixelSize: 12
    }
}
