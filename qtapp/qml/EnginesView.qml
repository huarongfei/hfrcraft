import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "components"
import "../ui/EvolveUI/components"

Item {
    id: root

    property string categoryFilter: ""
    property string query: ""
    property bool onlyBuilt: false
    property var selected: null

    readonly property var categories: [
        "java", "dotnet", "native", "python", "unity", "unreal",
        "godot", "cocos", "renpy", "gamemaker", "plugin", "generic"
    ]

    readonly property int gridColumns: Math.max(2, Math.min(5, Math.floor((width - 130) / 268)))

    readonly property var groups: {
        var lang = loc.lang
        var all = hub.engines || []
        var q = root.query.trim().toLowerCase()
        var result = []
        var used = {}

        function matches(engine) {
            if (root.onlyBuilt && !engine.available)
                return false
            if (!q)
                return true
            var hay = (String(engine.name || "") + " " + String(engine.slug || "") + " " +
                       (engine.capabilities || []).join(" ")).toLowerCase()
            return hay.indexOf(q) >= 0
        }

        for (var i = 0; i < root.categories.length; i++) {
            var cat = root.categories[i]
            if (root.categoryFilter && root.categoryFilter !== cat)
                continue
            var list = []
            for (var j = 0; j < all.length; j++) {
                if (all[j] && all[j].category === cat && matches(all[j]))
                    list.push(all[j])
            }
            used[cat] = true
            if (list.length > 0)
                result.push({ key: cat, label: util.categoryLabel(cat), engines: list })
        }

        if (!root.categoryFilter) {
            for (var k = 0; k < all.length; k++) {
                var extra = all[k]
                if (!extra || used[extra.category] || !matches(extra))
                    continue
                var bucket = null
                for (var m = 0; m < result.length; m++) {
                    if (result[m].key === extra.category) {
                        bucket = result[m]
                        break
                    }
                }
                if (!bucket) {
                    bucket = { key: extra.category, label: util.categoryLabel(extra.category), engines: [] }
                    result.push(bucket)
                }
                bucket.engines.push(extra)
            }
        }
        return result
    }

    readonly property int shownCount: {
        var n = 0
        for (var i = 0; i < groups.length; i++)
            n += groups[i].engines.length
        return n
    }

    function countIn(cat) {
        var n = 0
        for (var i = 0; i < hub.engines.length; i++) {
            if (hub.engines[i] && hub.engines[i].category === cat)
                n++
        }
        return n
    }

    function clearFilters() {
        root.categoryFilter = ""
        root.query = ""
        root.onlyBuilt = false
        search.text = ""
    }

    ColumnLayout {
        anchors.fill: parent
        spacing: 0

        Flickable {
            id: flick
            Layout.fillWidth: true
            Layout.fillHeight: true
            clip: true
            contentWidth: width
            contentHeight: content.implicitHeight + 64
            boundsBehavior: Flickable.StopAtBounds
            ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }

            ColumnLayout {
                id: content
                x: 34
                y: 26
                width: flick.width - 68
                spacing: 16

                // 标题
                RowLayout {
                    Layout.fillWidth: true
                    spacing: 14
                    ColumnLayout {
                        spacing: 3
                        Text {
                            text: loc.t("engines.title")
                            color: pal.text
                            font.pixelSize: 24
                            font.bold: true
                        }
                        Text {
                            text: loc.t("engines.subtitle")
                            color: pal.dim
                            font.pixelSize: 11
                        }
                    }
                    Item { Layout.fillWidth: true }
                    ColumnLayout {
                        spacing: 1
                        Text {
                            Layout.alignment: Qt.AlignRight
                            text: loc.f("engines.total", hub.engines.length, hub.readyCount())
                            color: pal.sub
                            font.pixelSize: 11
                        }
                        Text {
                            Layout.alignment: Qt.AlignRight
                            text: loc.t("sidebar.coreMissing")
                            visible: !app.coreReady
                            color: pal.warn
                            font.pixelSize: 9
                        }
                    }
                }

                // 过滤条
                RowLayout {
                    Layout.fillWidth: true
                    spacing: 10

                    EInput {
                        id: search
                        Layout.preferredWidth: 360
                        Layout.preferredHeight: 40
                        placeholderText: loc.t("engines.search")
                        fontSize: 12
                        radius: 10
                        onTextChanged: root.query = text
                        onAccepted: root.query = text
                    }

                    ESwitchButton {
                        text: loc.t("engines.onlyBuilt")
                        checked: root.onlyBuilt
                        size: "xs"
                        onToggled: (checked) => root.onlyBuilt = checked
                    }

                    Item { Layout.fillWidth: true }

                    Text {
                        visible: root.categoryFilter !== ""
                        text: loc.t("engines.filtered").replace("%1", util.categoryLabel(root.categoryFilter))
                        color: pal.accentSoft
                        font.pixelSize: 10
                    }

                    EButton {
                        text: loc.t("engines.clearFilter")
                        visible: root.categoryFilter !== "" || root.query !== "" || root.onlyBuilt
                        size: "xs"
                        radius: 8
                        shadowEnabled: false
                        backgroundVisible: true
                        containerColor: pal.panel2
                        hoverColor: pal.cardHover
                        textColor: pal.sub
                        iconColor: pal.sub
                        onClicked: root.clearFilters()
                    }

                    EButton {
                        text: loc.t("engines.refresh")
                        iconCharacter: "\uf021"
                        size: "xs"
                        radius: 8
                        shadowEnabled: false
                        backgroundVisible: true
                        containerColor: pal.panel2
                        hoverColor: pal.cardHover
                        textColor: pal.sub
                        iconColor: pal.accent
                        onClicked: app.refresh_engines()
                    }
                }

                // 分类 chips
                Flow {
                    Layout.fillWidth: true
                    Layout.preferredHeight: implicitHeight
                    spacing: 6

                    Repeater {
                        model: [{ key: "", label: loc.t("home.allFiles"), count: hub.engines.length }].concat(
                                   root.categories.map(function (cat) {
                                       return { key: cat, label: util.categoryLabel(cat), count: root.countIn(cat) }
                                   }))
                        delegate: Rectangle {
                            height: 26
                            width: chipText.implicitWidth + (modelData.count > 0 ? 34 : 18)
                            radius: 13
                            color: root.categoryFilter === modelData.key ? "#123331" : (chipHover.hovered ? pal.panel2 : "transparent")
                            border.width: 1
                            border.color: root.categoryFilter === modelData.key ? "#1F5C55" : pal.borderSoft
                            visible: modelData.key === "" || modelData.count > 0

                            HoverHandler { id: chipHover; cursorShape: Qt.PointingHandCursor }

                            Row {
                                anchors.centerIn: parent
                                spacing: 6
                                Text {
                                    id: chipText
                                    anchors.verticalCenter: parent.verticalCenter
                                    text: modelData.label
                                    color: root.categoryFilter === modelData.key ? pal.accentSoft : pal.sub
                                    font.pixelSize: 10
                                }
                                Text {
                                    visible: modelData.count > 0
                                    anchors.verticalCenter: parent.verticalCenter
                                    text: String(modelData.count)
                                    color: pal.dim
                                    font.pixelSize: 9
                                }
                            }

                            MouseArea {
                                anchors.fill: parent
                                cursorShape: Qt.PointingHandCursor
                                onClicked: root.categoryFilter = modelData.key
                            }
                        }
                    }
                }

                Rectangle {
                    Layout.fillWidth: true
                    height: 1
                    color: pal.borderSoft
                }

                // 分组网格
                Repeater {
                    model: root.groups
                    delegate: ColumnLayout {
                        Layout.fillWidth: true
                        spacing: 10

                        RowLayout {
                            Layout.fillWidth: true
                            spacing: 8
                            Text {
                                text: modelData.label
                                color: pal.text
                                font.pixelSize: 15
                                font.bold: true
                            }
                            Rectangle {
                                width: 1
                                height: 11
                                color: pal.border
                            }
                            Text {
                                text: modelData.engines.length + " " + loc.t("home.engines")
                                color: pal.dim
                                font.pixelSize: 9
                            }
                            Item { Layout.fillWidth: true }
                        }

                        GridLayout {
                            Layout.fillWidth: true
                            columns: root.gridColumns
                            columnSpacing: 12
                            rowSpacing: 12

                            Repeater {
                                model: modelData.engines
                                delegate: EngineCard {
                                    Layout.fillWidth: true
                                    Layout.preferredHeight: 150
                                    engine: modelData
                                    onClicked: root.selected = modelData
                                }
                            }
                        }

                        Item { Layout.preferredHeight: 4 }
                    }
                }

                EmptyState {
                    Layout.fillWidth: true
                    Layout.preferredHeight: 360
                    visible: root.groups.length === 0
                    glyph: "\uf2db"
                    title: loc.t("engines.empty")
                    body: loc.t("engines.emptyHint")
                    actionText: loc.t("engines.clearFilter")
                    onAction: root.clearFilters()
                }
            }
        }

        // 详情条
        Rectangle {
            Layout.fillWidth: true
            Layout.preferredHeight: root.selected ? 104 : 0
            visible: root.selected !== null
            color: pal.bg2
            clip: true

            Rectangle {
                anchors.top: parent.top
                width: parent.width
                height: 1
                color: pal.borderSoft
            }

            RowLayout {
                anchors.fill: parent
                anchors.leftMargin: 26
                anchors.rightMargin: 20
                spacing: 18

                Rectangle {
                    width: 40
                    height: 40
                    radius: 11
                    color: "#10202B"
                    Text {
                        anchors.centerIn: parent
                        text: "\uf2db"
                        font.family: iconFont.name
                        font.pixelSize: 15
                        color: pal.accent
                    }
                }

                ColumnLayout {
                    Layout.fillWidth: true
                    spacing: 3
                    RowLayout {
                        spacing: 8
                        Text {
                            text: root.selected ? root.selected.name : ""
                            color: pal.text
                            font.pixelSize: 14
                            font.bold: true
                        }
                        Text {
                            text: root.selected ? (root.selected.version || "") : ""
                            color: pal.dim
                            font.pixelSize: 9
                        }
                        StatusPill {
                            text: root.selected && root.selected.available ? loc.t("engines.integrated") : loc.t("engines.notBuilt")
                            tone: root.selected && root.selected.available ? "ok" : "idle"
                        }
                    }
                    Text {
                        Layout.fillWidth: true
                        text: {
                            if (!root.selected) return ""
                            var bits = []
                            if (root.selected.notes) bits.push(root.selected.notes)
                            if (root.selected.entryAbs) bits.push(root.selected.entryAbs)
                            else if (root.selected.dir) bits.push(root.selected.dir)
                            if (root.selected.smoke && root.selected.smoke.detail) bits.push(root.selected.smoke.detail)
                            return bits.join("  ·  ")
                        }
                        color: pal.dim
                        font.pixelSize: 9
                        elide: Text.ElideRight
                    }
                }

                EButton {
                    text: loc.t("ws.output")
                    iconCharacter: "\uf07c"
                    size: "xs"
                    radius: 8
                    shadowEnabled: false
                    backgroundVisible: true
                    containerColor: pal.panel2
                    hoverColor: pal.cardHover
                    textColor: pal.sub
                    iconColor: pal.accent
                    onClicked: {
                        if (root.selected)
                            app.reveal(root.selected.entryAbs || root.selected.dir || "")
                    }
                }
                EButton {
                    text: "\uf00d"
                    size: "xs"
                    radius: 8
                    shadowEnabled: false
                    backgroundVisible: true
                    containerColor: "transparent"
                    hoverColor: pal.panel2
                    textColor: pal.dim
                    onClicked: root.selected = null
                }
            }
        }
    }
}
