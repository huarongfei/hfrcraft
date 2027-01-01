import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Item {
    id: root
    property var artifacts: []
    property string selectedPath: ""
    property string emptyText: loc.t("ws.noArtifacts")
    signal activated(string path, var artifact)

    ListView {
        id: list
        anchors.fill: parent
        clip: true
        model: root.artifacts
        spacing: 2
        boundsBehavior: Flickable.StopAtBounds
        ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }

        delegate: Rectangle {
            id: row
            width: list.width
            height: 40
            radius: 8
            color: root.selectedPath === modelData.path ? "#122A2B" : (hover.hovered ? pal.panel2 : "transparent")
            border.width: 1
            border.color: root.selectedPath === modelData.path ? "#1D4846" : "transparent"

            HoverHandler { id: hover; cursorShape: Qt.PointingHandCursor }

            RowLayout {
                anchors.fill: parent
                anchors.leftMargin: 9
                anchors.rightMargin: 8
                spacing: 8
                Text {
                    text: util.artifactGlyph(modelData.kind)
                    font.family: iconFont.name
                    font.pixelSize: 11
                    color: root.selectedPath === modelData.path ? pal.accent : pal.dim
                    Layout.preferredWidth: 14
                }
                ColumnLayout {
                    Layout.fillWidth: true
                    spacing: 0
                    Text {
                        Layout.fillWidth: true
                        text: modelData.label || util.baseName(modelData.path)
                        color: root.selectedPath === modelData.path ? pal.text : pal.sub
                        font.pixelSize: 11
                        elide: Text.ElideMiddle
                    }
                    Text {
                        Layout.fillWidth: true
                        text: loc.t("art." + modelData.kind) + (modelData.isFile === false ? "  ·  " + loc.f("ws.files", modelData.fileCount || 0) : "")
                        color: pal.dim
                        font.pixelSize: 9
                        elide: Text.ElideRight
                    }
                }
                Text {
                    text: modelData.language || ""
                    color: pal.dim
                    font.pixelSize: 8
                }
            }

            MouseArea {
                anchors.fill: parent
                cursorShape: Qt.PointingHandCursor
                onClicked: root.activated(modelData.path, modelData)
            }
        }
    }

    Text {
        anchors.centerIn: parent
        width: parent.width - 24
        visible: root.artifacts.length === 0
        text: root.emptyText
        color: pal.dim
        font.pixelSize: 10
        wrapMode: Text.WordWrap
        horizontalAlignment: Text.AlignHCenter
    }
}
