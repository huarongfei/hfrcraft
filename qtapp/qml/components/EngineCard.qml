import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Rectangle {
    id: root
    property var engine: ({})
    signal clicked()

    implicitHeight: 150
    radius: 14
    color: hover.hovered ? pal.cardHover : pal.card

    ToolTip.visible: hover.hovered && !!(root.engine && root.engine.notes)
    ToolTip.delay: 400
    ToolTip.text: root.engine && root.engine.notes ? root.engine.notes : ""
    border.width: 1
    border.color: (root.engine && root.engine.available) ? "#1C3A38" : pal.borderSoft

    Behavior on color { ColorAnimation { duration: 140 } }

    HoverHandler { id: hover; cursorShape: Qt.PointingHandCursor }

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: 14
        spacing: 6

        RowLayout {
            Layout.fillWidth: true
            spacing: 8
            Text {
                Layout.fillWidth: true
                text: root.engine.name || root.engine.slug || ""
                color: (root.engine && root.engine.available) ? pal.text : pal.sub
                font.pixelSize: 14
                font.bold: true
                elide: Text.ElideRight
            }
            StatusPill {
                text: root.engine.available ? loc.t("engines.integrated") : loc.t("engines.notBuilt")
                tone: root.engine.available ? "ok" : "idle"
            }
        }

        Text {
            Layout.fillWidth: true
            text: (root.engine.slug || "") + (root.engine.version ? "  ·  " + root.engine.version : "")
            color: pal.dim
            font.pixelSize: 9
            elide: Text.ElideRight
        }

        RowLayout {
            Layout.fillWidth: true
            Layout.topMargin: 2
            spacing: 5
            Repeater {
                model: (root.engine.capabilities || []).slice(0, 3)
                delegate: Rectangle {
                    implicitWidth: tagLabel.implicitWidth + 10
                    implicitHeight: 18
                    radius: 5
                    color: "#0D1922"
                    border.width: 1
                    border.color: pal.borderSoft
                    Text {
                        id: tagLabel
                        anchors.centerIn: parent
                        text: modelData
                        color: pal.sub
                        font.pixelSize: 8
                    }
                }
            }
            Text {
                visible: (root.engine.capabilities || []).length > 3
                text: "+" + ((root.engine.capabilities || []).length - 3)
                color: pal.dim
                font.pixelSize: 8
            }
            Item { Layout.fillWidth: true }
        }

        Item { Layout.fillHeight: true }

        RowLayout {
            Layout.fillWidth: true
            spacing: 7
            Rectangle {
                implicitWidth: runtimeLabel.implicitWidth + 10
                height: 18
                radius: 5
                color: "#0D1922"
                Text {
                    id: runtimeLabel
                    anchors.centerIn: parent
                    text: root.engine.runtime || ""
                    color: pal.dim
                    font.pixelSize: 8
                }
            }
            Rectangle {
                width: 5
                height: 5
                radius: 2.5
                color: (root.engine.smoke && root.engine.smoke.ok) ? pal.ok : pal.dim
                visible: root.engine.smoke !== undefined
            }
            Item { Layout.fillWidth: true }
            Text {
                text: root.engine.builtFromSource ? loc.t("engines.source") : loc.t("engines.prebuilt")
                color: pal.dim
                font.pixelSize: 8
            }
        }
    }

    MouseArea {
        anchors.fill: parent
        cursorShape: Qt.PointingHandCursor
        onClicked: root.clicked()
    }
}
