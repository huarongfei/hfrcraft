import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "components"
import "../ui/EvolveUI/components"

Item {
    id: root

    property var analysis: ({})
    property var steps: []
    property var artifacts: []
    property var detection: ({})
    property var meta: ({})
    property var enginePlan: []
    property var logs: []
    property var outTree: []
    property var code: ({})
    property bool showTree: false
    property string selectedPath: ""
    property int tab: 0
    property bool tabPicked: false
    property real nowMs: Date.now()

    readonly property string status: root.analysis && root.analysis.status ? root.analysis.status : ""
    readonly property bool busy: status === "running" || status === "detecting"
    readonly property bool hasTarget: !!(root.analysis && root.analysis.input)

    readonly property var tabs: [
        { label: loc.t("ws.overview"), glyph: "\uf05a" },
        { label: loc.t("ws.sources"), glyph: "\uf121" },
        { label: loc.t("ws.resources"), glyph: "\uf1c0" },
        { label: loc.t("ws.assets"), glyph: "\uf1b2" },
        { label: loc.t("ws.reports"), glyph: "\uf15c" },
        { label: loc.t("ws.log"), glyph: "\uf120" }
    ]

    readonly property var filteredArtifacts: {
        if (root.tab === 1) return root.artifacts.filter(function (a) { return a.kind === "source" })
        if (root.tab === 2) return root.artifacts.filter(function (a) { return a.kind === "resource" })
        if (root.tab === 3) return root.artifacts.filter(function (a) { return a.kind === "asset" })
        if (root.tab === 4) return root.artifacts.filter(function (a) { return a.kind === "report" || a.kind === "manifest" })
        return []
    }

    readonly property int elapsedMs: {
        if (!root.analysis || !root.analysis.startedAt) return 0
        var end = root.analysis.finishedAt
        if (!end && root.busy) end = root.nowMs
        return Math.max(0, (end || 0) - root.analysis.startedAt)
    }

    function applyAnalysis(a) {
        if (!a || typeof a !== "object") return
        var previousId = root.analysis && root.analysis.id
        var previousOut = root.analysis && root.analysis.outDir
        var previousStatus = root.analysis && root.analysis.status

        if (a.id && a.id !== previousId) {
            root.logs = []
            root.selectedPath = ""
            root.code = ({})
            root.showTree = false
            root.tab = 0
            root.tabPicked = false
        }

        root.analysis = a
        root.steps = a.steps || []
        root.artifacts = a.artifacts || []
        root.detection = a.detection || ({})
        root.meta = a.meta || ({})
        root.enginePlan = a.enginePlan || []

        if (!root.tabPicked && root.artifacts.length > 0)
            root.tabPicked = root.chooseWorkTab()

        if (a.outDir && (a.outDir !== previousOut || (a.status === "done" && previousStatus !== "done")))
            root.outTree = app.tree(a.outDir)
        if (root.outTree && root.outTree.length > 0 && !root.selectedPath)
            root.openFirstSource()
    }

    function chooseWorkTab() {
        var kinds = ["source", "resource", "asset", "report", "manifest"]
        for (var i = 0; i < kinds.length; i++) {
            for (var j = 0; j < root.artifacts.length; j++) {
                if (root.artifacts[j] && root.artifacts[j].kind === kinds[i]) {
                    root.tab = root.tabForKind(kinds[i])
                    return true
                }
            }
        }
        return false
    }

    function openArtifact(path, artifact) {
        if (!path) return
        var res = app.read_file(path, 0)
        if (res && res.error) {
            root.showTree = true
            root.selectedPath = ""
            root.code = ({})
            return
        }
        root.showTree = false
        root.selectedPath = path
        root.code = res
    }

    function openTreePath(path, isDir) {
        if (!path) return
        if (isDir) {
            app.open_output(path)
            return
        }
        root.selectedPath = path
        root.code = app.read_file(path, 0)
    }

    function collectFiles(list, out) {
        if (!list) return
        for (var i = 0; i < list.length; i++) {
            var node = list[i]
            if (node.dir && node.children)
                collectFiles(node.children, out)
            else if (!node.dir && node.path)
                out.push(node.path)
        }
    }

    function firstSourceFile(list) {
        var files = []
        collectFiles(list, files)
        var re = /\.(java|kt|kts|py|cs|js|ts|lua|smali|xml|json|txt|md|cfg|ini|sh|gradle|properties)$/i
        for (var i = 0; i < files.length; i++) {
            if (re.test(files[i])) return files[i]
        }
        return files.length > 0 ? files[0] : ""
    }

    function openFirstSource() {
        var path = firstSourceFile(root.outTree)
        if (!path) return
        root.showTree = true
        root.selectedPath = path
        root.code = app.read_file(path, 0)
    }

    function tabForKind(kind) {
        if (kind === "source") return 1
        if (kind === "resource") return 2
        if (kind === "asset") return 3
        if (kind === "report" || kind === "manifest") return 4
        return 0
    }

    function logColor(line) {
        var text = String(line || "")
        if (text.indexOf("ERROR") >= 0 || text.indexOf("error:") >= 0 || text.indexOf("失败") >= 0) return pal.err
        if (text.indexOf("WARN") >= 0 || text.indexOf("warn") >= 0 || text.indexOf("跳过") >= 0) return pal.warn
        if (text.indexOf("DONE") >= 0 || text.indexOf("完成") >= 0) return pal.ok
        return "#8FA6B8"
    }

    Timer {
        interval: 250
        repeat: true
        running: root.busy
        onTriggered: root.nowMs = Date.now()
    }

    Connections {
        target: app
        function onTarget_changed(a) { root.applyAnalysis(a) }
        function onLog_line(line) {
            var text = String(line)
            var next = root.logs.slice()
            next.push(text)
            if (next.length > 2600)
                next = next.slice(next.length - 2600)
            root.logs = next
        }
    }

    // ================= EMPTY =================
    EmptyState {
        anchors.fill: parent
        visible: !root.hasTarget
        glyph: "\uf5fd"
        title: loc.t("ws.emptyTitle")
        body: loc.t("ws.emptyBody")
        actionText: loc.t("ws.emptyAction")
        onAction: app.pick_target()
    }

    // ================= BODY =================
    ColumnLayout {
        anchors.fill: parent
        visible: root.hasTarget
        spacing: 0

        // ---- 目标头部 ----
        Rectangle {
            Layout.fillWidth: true
            Layout.preferredHeight: 88
            color: "transparent"

            RowLayout {
                anchors.fill: parent
                anchors.leftMargin: 26
                anchors.rightMargin: 22
                spacing: 14

                Rectangle {
                    width: 46
                    height: 46
                    radius: 13
                    color: "#10202B"
                    border.width: 1
                    border.color: pal.border
                    Text {
                        anchors.centerIn: parent
                        text: util.kindGlyph(root.analysis.kind || (root.detection && root.detection.kind))
                        font.family: iconFont.name
                        font.pixelSize: 18
                        color: pal.accent
                    }
                }

                ColumnLayout {
                    Layout.fillWidth: true
                    spacing: 3
                    RowLayout {
                        Layout.fillWidth: true
                        spacing: 9
                        Text {
                            text: root.analysis.name || util.baseName(root.analysis.input)
                            color: pal.text
                            font.pixelSize: 19
                            font.bold: true
                            elide: Text.ElideMiddle
                            Layout.maximumWidth: 420
                        }
                        StatusPill {
                            text: loc.t("status." + (root.status || "pending"))
                            tone: util.statusTone(root.status)
                            pulse: root.busy
                        }
                    }
                    Text {
                        Layout.fillWidth: true
                        text: {
                            var bits = [root.analysis.input || ""]
                            if (root.analysis.size) bits.push(util.fmtSize(root.analysis.size))
                            if (root.analysis.startedAt) bits.push(util.fmtClock(root.analysis.startedAt))
                            return bits.join("  ·  ")
                        }
                        color: pal.dim
                        font.pixelSize: 10
                        elide: Text.ElideMiddle
                    }
                }

                ColumnLayout {
                    spacing: 2
                    Text {
                        text: util.fmtDuration(root.elapsedMs)
                        color: root.busy ? pal.accentSoft : pal.sub
                        font.pixelSize: 14
                        font.bold: true
                        horizontalAlignment: Text.AlignRight
                        Layout.alignment: Qt.AlignRight
                    }
                    Text {
                        text: loc.t("ws.elapsed")
                        color: pal.dim
                        font.pixelSize: 9
                        Layout.alignment: Qt.AlignRight
                    }
                }

                EButton {
                    visible: !root.busy
                    text: loc.t("ws.rerun")
                    iconCharacter: "\uf01e"
                    size: "xs"
                    radius: 9
                    shadowEnabled: false
                    backgroundVisible: true
                    containerColor: pal.panel2
                    hoverColor: pal.cardHover
                    textColor: pal.sub
                    iconColor: pal.accent
                    onClicked: {
                        if (root.analysis.input)
                            app.analyze(root.analysis.input)
                    }
                }
                EButton {
                    visible: root.busy
                    text: loc.t("ws.cancel")
                    iconCharacter: "\uf00d"
                    size: "xs"
                    radius: 9
                    shadowEnabled: false
                    backgroundVisible: true
                    containerColor: "#2A1518"
                    hoverColor: "#3A1B1F"
                    textColor: pal.err
                    iconColor: pal.err
                    onClicked: app.cancel()
                }
                EButton {
                    text: loc.t("ws.output")
                    iconCharacter: "\uf07c"
                    size: "xs"
                    radius: 9
                    shadowEnabled: false
                    backgroundVisible: true
                    containerColor: "#10302E"
                    hoverColor: "#16403D"
                    textColor: pal.accentSoft
                    iconColor: pal.accentSoft
                    onClicked: app.open_output(root.analysis.outDir || "")
                }
            }
        }

        Rectangle {
            Layout.fillWidth: true
            height: 1
            color: pal.borderSoft
        }

        RowLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            spacing: 0

            // ---------------- 左侧流水线 ----------------
            Rectangle {
                Layout.preferredWidth: 298
                Layout.fillHeight: true
                color: pal.bg2

                ColumnLayout {
                    anchors.fill: parent
                    anchors.margins: 18
                    spacing: 10

                    RowLayout {
                        Layout.fillWidth: true
                        spacing: 6
                        Text {
                            text: loc.t("ws.pipeline")
                            color: pal.text
                            font.pixelSize: 13
                            font.bold: true
                        }
                        Text {
                            text: loc.f("ws.steps", root.steps.length)
                            color: pal.dim
                            font.pixelSize: 9
                        }
                        Item { Layout.fillWidth: true }
                        Text {
                            text: root.steps.length > 0
                                  ? Math.round(100 * root.steps.filter(function (s) { return s.status === "done" || s.status === "skip" || s.status === "error" }).length / root.steps.length) + "%"
                                  : ""
                            color: pal.accent
                            font.pixelSize: 10
                        }
                    }

                    ScrollView {
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        clip: true
                        ScrollBar.vertical.policy: ScrollBar.AsNeeded

                        PipelineRail {
                            width: parent.width
                            steps: root.steps
                            nowMs: root.nowMs
                        }
                    }

                    Rectangle {
                        Layout.fillWidth: true
                        height: 1
                        color: pal.borderSoft
                    }

                    Text {
                        Layout.fillWidth: true
                        text: loc.t("ws.plan")
                        color: pal.dim
                        font.pixelSize: 9
                        font.letterSpacing: 0.7
                    }

                    Flow {
                        Layout.fillWidth: true
                        Layout.preferredHeight: implicitHeight
                        spacing: 5

                        Repeater {
                            model: root.enginePlan
                            delegate: Rectangle {
                                height: 22
                                width: chipLabel.implicitWidth + 16
                                radius: 6
                                color: "#0D1B24"
                                border.width: 1
                                border.color: hub.engineBySlug(modelData) && hub.engineBySlug(modelData).available ? "#1F403C" : pal.borderSoft
                                Text {
                                    id: chipLabel
                                    anchors.centerIn: parent
                                    text: hub.engineName(modelData)
                                    color: pal.sub
                                    font.pixelSize: 9
                                }
                            }
                        }

                        Text {
                            visible: root.enginePlan.length === 0
                            text: loc.t("ws.noPlan")
                            color: pal.dim
                            font.pixelSize: 9
                        }
                    }

                    Item { Layout.fillHeight: true }
                }

                Rectangle {
                    anchors.right: parent.right
                    anchors.top: parent.top
                    anchors.bottom: parent.bottom
                    width: 1
                    color: pal.borderSoft
                }
            }

            // ---------------- 右侧 ----------------
            ColumnLayout {
                Layout.fillWidth: true
                Layout.fillHeight: true
                spacing: 0

                Rectangle {
                    Layout.fillWidth: true
                    Layout.preferredHeight: 46
                    color: "transparent"

                    RowLayout {
                        anchors.fill: parent
                        anchors.leftMargin: 14
                        anchors.rightMargin: 14
                        spacing: 4

                        Repeater {
                            model: root.tabs
                            delegate: Rectangle {
                                height: 30
                                width: tabText.implicitWidth + 24
                                radius: 8
                                color: root.tab === index ? "#122B2C" : (tabHover.hovered ? pal.panel2 : "transparent")
                                border.width: 1
                                border.color: root.tab === index ? "#20504B" : "transparent"

                                HoverHandler { id: tabHover; cursorShape: Qt.PointingHandCursor }

                                Text {
                                    id: tabText
                                    anchors.centerIn: parent
                                    text: modelData.label
                                    color: root.tab === index ? pal.accentSoft : pal.dim
                                    font.pixelSize: 11
                                    font.bold: root.tab === index
                                }

                                MouseArea {
                                    anchors.fill: parent
                                    cursorShape: Qt.PointingHandCursor
                                    onClicked: root.tab = index
                                }
                            }
                        }

                        Item { Layout.fillWidth: true }

                        Text {
                            visible: root.tab >= 1 && root.tab <= 4
                            text: loc.f("ws.totalArtifacts", root.filteredArtifacts.length)
                            color: pal.dim
                            font.pixelSize: 9
                        }
                    }

                    Rectangle {
                        anchors.bottom: parent.bottom
                        width: parent.width
                        height: 1
                        color: pal.borderSoft
                    }
                }

                StackLayout {
                    currentIndex: root.tab === 0 ? 0 : (root.tab >= 5 ? 2 : 1)
                    Layout.fillWidth: true
                    Layout.fillHeight: true

                    // ============ OVERVIEW ============
                    Flickable {
                        id: overviewFlick
                        clip: true
                        contentWidth: width
                        contentHeight: overview.implicitHeight + 40
                        boundsBehavior: Flickable.StopAtBounds
                        ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }

                        ColumnLayout {
                            id: overview
                            x: 22
                            y: 20
                            width: overviewFlick.width - 44
                            spacing: 16

                            // 检测
                            Rectangle {
                                Layout.fillWidth: true
                                Layout.preferredHeight: detectionColumn.implicitHeight + 36
                                radius: 14
                                color: pal.card
                                border.width: 1
                                border.color: pal.borderSoft

                                ColumnLayout {
                                    id: detectionColumn
                                    anchors.fill: parent
                                    anchors.margins: 18
                                    spacing: 10

                                    RowLayout {
                                        Layout.fillWidth: true
                                        spacing: 8
                                        Text {
                                            text: loc.t("ws.detection")
                                            color: pal.dim
                                            font.pixelSize: 9
                                            font.letterSpacing: 0.8
                                        }
                                        Item { Layout.fillWidth: true }
                                        Text {
                                            text: loc.t("ws.confidence")
                                            color: pal.dim
                                            font.pixelSize: 9
                                        }
                                        Text {
                                            text: util.pct(root.detection.confidence)
                                            color: pal.accent
                                            font.pixelSize: 16
                                            font.bold: true
                                        }
                                    }

                                    Text {
                                        Layout.fillWidth: true
                                        text: (root.detection.label || util.kindLabel(root.detection.kind))
                                        color: pal.text
                                        font.pixelSize: 26
                                        font.bold: true
                                    }

                                    ConfidenceBar {
                                        Layout.fillWidth: true
                                        Layout.preferredHeight: 7
                                        value: root.detection.confidence || 0
                                    }

                                    RowLayout {
                                        Layout.fillWidth: true
                                        Layout.topMargin: 2
                                        spacing: 10
                                        Text {
                                            text: loc.t("ws.evidence")
                                            color: pal.dim
                                            font.pixelSize: 9
                                        }
                                        Item { Layout.fillWidth: true }
                                        Text {
                                            text: util.kindLabel(root.detection.kind)
                                            color: pal.sub
                                            font.pixelSize: 9
                                        }
                                    }

                                    ColumnLayout {
                                        Layout.fillWidth: true
                                        spacing: 3
                                        Repeater {
                                            model: root.detection.evidence || []
                                            delegate: RowLayout {
                                                Layout.fillWidth: true
                                                spacing: 7
                                                Text {
                                                    text: "·"
                                                    color: pal.accent
                                                    font.pixelSize: 12
                                                }
                                                Text {
                                                    Layout.fillWidth: true
                                                    text: modelData
                                                    color: pal.sub
                                                    font.pixelSize: 10
                                                    wrapMode: Text.WordWrap
                                                }
                                            }
                                        }
                                        Text {
                                            visible: !(root.detection.evidence || []).length
                                            text: loc.t("ws.noEvidence")
                                            color: pal.dim
                                            font.pixelSize: 9
                                        }
                                    }

                                    Repeater {
                                        model: (root.analysis.detections || []).filter(function (d) { return d.kind !== root.detection.kind })
                                        delegate: Text {
                                            Layout.fillWidth: true
                                            text: loc.t("ws.detections") + ": " + util.kindLabel(modelData.kind) + "  " + util.pct(modelData.confidence)
                                            color: pal.dim
                                            font.pixelSize: 9
                                        }
                                    }
                                }
                            }

                            // 产物统计
                            GridLayout {
                                Layout.fillWidth: true
                                columns: 4
                                columnSpacing: 10
                                rowSpacing: 10

                                Repeater {
                                    model: [
                                        { kind: "source", label: loc.t("ws.sources"), glyph: "\uf121", tab: 1 },
                                        { kind: "resource", label: loc.t("ws.resources"), glyph: "\uf1c0", tab: 2 },
                                        { kind: "asset", label: loc.t("ws.assets"), glyph: "\uf1b2", tab: 3 },
                                        { kind: "report", label: loc.t("ws.reports"), glyph: "\uf15c", tab: 4 }
                                    ]
                                    delegate: Rectangle {
                                        Layout.fillWidth: true
                                        Layout.preferredHeight: 62
                                        radius: 11
                                        color: tileHover.hovered ? pal.cardHover : pal.card
                                        border.width: 1
                                        border.color: pal.borderSoft
                                        HoverHandler { id: tileHover; cursorShape: Qt.PointingHandCursor }
                                        RowLayout {
                                            anchors.fill: parent
                                            anchors.margins: 12
                                            spacing: 9
                                            Text {
                                                text: modelData.glyph
                                                font.family: iconFont.name
                                                font.pixelSize: 14
                                                color: pal.accent
                                            }
                                            ColumnLayout {
                                                spacing: 0
                                                Text {
                                                    text: String(root.artifacts.filter(function (a) { return a.kind === modelData.kind }).length)
                                                    color: pal.text
                                                    font.pixelSize: 17
                                                    font.bold: true
                                                }
                                                Text {
                                                    text: modelData.label
                                                    color: pal.dim
                                                    font.pixelSize: 9
                                                }
                                            }
                                            Item { Layout.fillWidth: true }
                                        }
                                        MouseArea {
                                            anchors.fill: parent
                                            cursorShape: Qt.PointingHandCursor
                                            onClicked: root.tab = modelData.tab
                                        }
                                    }
                                }
                            }

                            // 引擎 + 元数据
                            RowLayout {
                                Layout.fillWidth: true
                                spacing: 16
                                Layout.alignment: Qt.AlignTop

                                Rectangle {
                                    Layout.fillWidth: true
                                    Layout.preferredHeight: enginesColumn.implicitHeight + 32
                                    Layout.alignment: Qt.AlignTop
                                    radius: 14
                                    color: pal.card
                                    border.width: 1
                                    border.color: pal.borderSoft

                                    ColumnLayout {
                                        id: enginesColumn
                                        anchors.fill: parent
                                        anchors.margins: 16
                                        spacing: 9
                                        Text {
                                            text: loc.t("ws.engines")
                                            color: pal.dim
                                            font.pixelSize: 9
                                            font.letterSpacing: 0.8
                                        }
                                        Flow {
                                            Layout.fillWidth: true
                                            Layout.preferredHeight: implicitHeight
                                            spacing: 5
                                            Repeater {
                                                model: {
                                                    var seen = []
                                                    var plan = root.enginePlan.slice()
                                                    for (var i = 0; i < root.steps.length; i++) {
                                                        var slug = root.steps[i].engine
                                                        if (slug && plan.indexOf(slug) < 0)
                                                            plan.push(slug)
                                                    }
                                                    return plan
                                                }
                                                delegate: Rectangle {
                                                    height: 24
                                                    width: engLabel.implicitWidth + 18
                                                    radius: 6
                                                    color: "#0D1B24"
                                                    border.width: 1
                                                    border.color: "#1F403C"
                                                    Text {
                                                        id: engLabel
                                                        anchors.centerIn: parent
                                                        text: hub.engineName(modelData)
                                                        color: pal.sub
                                                        font.pixelSize: 9
                                                    }
                                                }
                                            }
                                            Text {
                                                visible: root.enginePlan.length === 0
                                                text: loc.t("ws.noPlan")
                                                color: pal.dim
                                                font.pixelSize: 9
                                            }
                                        }
                                    }
                                }

                                Rectangle {
                                    Layout.fillWidth: true
                                    Layout.preferredHeight: metaColumn.implicitHeight + 32
                                    Layout.alignment: Qt.AlignTop
                                    radius: 14
                                    color: pal.card
                                    border.width: 1
                                    border.color: pal.borderSoft

                                    ColumnLayout {
                                        id: metaColumn
                                        anchors.fill: parent
                                        anchors.margins: 16
                                        spacing: 8
                                        Text {
                                            text: loc.t("ws.meta")
                                            color: pal.dim
                                            font.pixelSize: 9
                                            font.letterSpacing: 0.8
                                        }
                                        MetaTable {
                                            Layout.fillWidth: true
                                            meta: root.meta
                                        }
                                    }
                                }
                            }

                            Item { Layout.fillHeight: true }
                        }
                    }

                    // ============ ARTIFACT TABS ============
                    RowLayout {
                        spacing: 0

                        Rectangle {
                            Layout.preferredWidth: 292
                            Layout.fillHeight: true
                            color: pal.bg2

                            ColumnLayout {
                                anchors.fill: parent
                                anchors.margins: 14
                                spacing: 8

                                RowLayout {
                                    Layout.fillWidth: true
                                    spacing: 4
                                    Repeater {
                                        model: [
                                            { label: loc.t("ws.artifacts"), tree: false },
                                            { label: loc.t("ws.tree"), tree: true }
                                        ]
                                        delegate: Rectangle {
                                            height: 26
                                            width: segText.implicitWidth + 20
                                            radius: 7
                                            color: root.showTree === modelData.tree ? pal.panel2 : "transparent"
                                            border.width: 1
                                            border.color: root.showTree === modelData.tree ? pal.border : "transparent"
                                            Text {
                                                id: segText
                                                anchors.centerIn: parent
                                                text: modelData.label
                                                color: root.showTree === modelData.tree ? pal.text : pal.dim
                                                font.pixelSize: 10
                                            }
                                            MouseArea {
                                                anchors.fill: parent
                                                cursorShape: Qt.PointingHandCursor
                                                onClicked: root.showTree = modelData.tree
                                            }
                                        }
                                    }
                                    Item { Layout.fillWidth: true }
                                }

                                Rectangle {
                                    Layout.fillWidth: true
                                    height: 1
                                    color: pal.borderSoft
                                }

                                ArtifactList {
                                    Layout.fillWidth: true
                                    Layout.fillHeight: true
                                    visible: !root.showTree
                                    artifacts: root.filteredArtifacts
                                    selectedPath: root.selectedPath
                                    onActivated: (path, artifact) => root.openArtifact(path, artifact)
                                }

                                FileTree {
                                    Layout.fillWidth: true
                                    Layout.fillHeight: true
                                    visible: root.showTree
                                    nodes: root.outTree
                                    onActivated: (path, isDir) => root.openTreePath(path, isDir)
                                }
                            }

                            Rectangle {
                                anchors.right: parent.right
                                anchors.top: parent.top
                                anchors.bottom: parent.bottom
                                width: 1
                                color: pal.borderSoft
                            }
                        }

                        CodePane {
                            Layout.fillWidth: true
                            Layout.fillHeight: true
                            Layout.margins: 14
                            path: root.code.path || ""
                            text: root.code.text || ""
                            language: root.code.language || ""
                            truncated: root.code.truncated || false
                            onRevealRequested: {
                                if (root.selectedPath)
                                    app.reveal(root.selectedPath)
                            }
                        }
                    }

                    // ============ LOG ============
                    ColumnLayout {
                        spacing: 0

                        Rectangle {
                            Layout.fillWidth: true
                            Layout.preferredHeight: 40
                            color: "transparent"

                            RowLayout {
                                anchors.fill: parent
                                anchors.leftMargin: 18
                                anchors.rightMargin: 14
                                spacing: 8
                                Rectangle {
                                    width: 6
                                    height: 6
                                    radius: 3
                                    color: pal.ok
                                }
                                Text {
                                    text: loc.t("ws.log")
                                    color: pal.sub
                                    font.pixelSize: 11
                                    font.bold: true
                                }
                                Text {
                                    text: loc.f("ws.lines", root.logs.length)
                                    color: pal.dim
                                    font.pixelSize: 9
                                }
                                Item { Layout.fillWidth: true }
                                Text {
                                    text: "\uf019"
                                    font.family: iconFont.name
                                    font.pixelSize: 9
                                    color: logAuto.checked ? pal.accent : pal.dim
                                    MouseArea {
                                        anchors.fill: parent
                                        anchors.margins: -6
                                        cursorShape: Qt.PointingHandCursor
                                        onClicked: logAuto.checked = !logAuto.checked
                                    }
                                }
                                EButton {
                                    text: loc.t("ws.logClear")
                                    size: "xs"
                                    radius: 7
                                    shadowEnabled: false
                                    backgroundVisible: true
                                    containerColor: pal.panel2
                                    hoverColor: pal.cardHover
                                    textColor: pal.dim
                                    iconColor: pal.dim
                                    onClicked: root.logs = []
                                }
                            }
                        }

                        Rectangle {
                            Layout.fillWidth: true
                            Layout.fillHeight: true
                            Layout.leftMargin: 14
                            Layout.rightMargin: 14
                            Layout.bottomMargin: 14
                            color: "#070C11"
                            radius: 12
                            border.width: 1
                            border.color: pal.borderSoft
                            clip: true

                            ListView {
                                id: logList
                                anchors.fill: parent
                                anchors.margins: 10
                                clip: true
                                model: root.logs
                                spacing: 1
                                boundsBehavior: Flickable.StopAtBounds
                                ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }

                                delegate: Text {
                                    width: logList.width
                                    text: modelData
                                    color: root.logColor(modelData)
                                    font.family: "Cascadia Mono"
                                    font.pixelSize: 11
                                    wrapMode: Text.WrapAnywhere
                                }

                                onCountChanged: {
                                    if (logAuto.checked)
                                        Qt.callLater(function () { logList.positionViewAtEnd() })
                                }
                            }

                            Text {
                                anchors.centerIn: parent
                                visible: root.logs.length === 0
                                text: loc.t("ws.logEmpty")
                                color: pal.dim
                                font.pixelSize: 10
                            }

                            QtObject {
                                id: logAuto
                                property bool checked: true
                            }
                        }
                    }
                }
            }
        }
    }
}
