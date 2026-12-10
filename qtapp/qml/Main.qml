import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtQuick.Dialogs
import QtQuick.Window
import QtCore
import "components"
import "../ui/EvolveUI/components"

ApplicationWindow {
    id: window
    width: 1480
    height: 940
    minimumWidth: 1180
    minimumHeight: 760
    visible: true
    title: "HFRCraft"
    color: "#FF0000"
    flags: Qt.Window | Qt.FramelessWindowHint

    // 启动页（HFRCRAFT_VIEW）以及最近一次分析的 id
    property string startView: ""
    property string lastTargetId: ""

    // 全局主题 —— EvolveUI 组件通过上下文查找这两个 id
    ETheme { id: theme; isDark: true; focusColor: "#00C4B3" }
    FontLoader {
        id: iconFont
        source: "../ui/EvolveUI/fonts/fontawesome-free-6.7.2-desktop/otfs/Font Awesome 6 Free-Solid-900.otf"
    }

    Settings {
        id: prefs
        category: "hfrccraft-desktop"
        property string language: "zh"
    }

    QtObject {
        id: pal
        readonly property color bg: "#0A0E13"
        readonly property color bg2: "#0C1218"
        readonly property color panel: "#0F1720"
        readonly property color panel2: "#131E28"
        readonly property color card: "#111A23"
        readonly property color cardHover: "#16222D"
        readonly property color border: "#1F2C39"
        readonly property color borderSoft: "#18232E"
        readonly property color text: "#E8F0F7"
        readonly property color sub: "#93A7BB"
        readonly property color dim: "#5C7186"
        readonly property color accent: "#00C4B3"
        readonly property color accentSoft: "#2BE0CE"
        readonly property color ok: "#3DDC97"
        readonly property color warn: "#F5B84B"
        readonly property color err: "#FF6B6B"
        readonly property color mono: "#C8D6E5"
    }

    QtObject {
        id: hub
        property var info: ({})
        property var engines: []
        property var recent: []

        function reload() {
            info = app.info()
            engines = info.engines || []
            recent = info.recent || []
        }
        function engineBySlug(slug) {
            for (var i = 0; i < engines.length; i++) {
                if (engines[i] && engines[i].slug === slug)
                    return engines[i]
            }
            return null
        }
        function engineName(slug) {
            var e = engineBySlug(slug)
            return e ? e.name : (slug || "")
        }
        function readyCount() {
            var n = 0
            for (var i = 0; i < engines.length; i++) {
                if (engines[i] && engines[i].available)
                    n++
            }
            return n
        }
    }

    QtObject {
        id: loc
        property string lang: "zh"

        function t(key) {
            var table = lang === "en" ? en : zh
            var value = table[key]
            if (value === undefined)
                value = en[key]
            return value === undefined ? key : value
        }
        function f(key, value, value2) {
            var text = t(key).replace("%1", value)
            if (value2 !== undefined)
                text = text.replace("%2", value2)
            return text
        }

        readonly property var zh: ({
            "app.tagline": "逆向工程套件",
            "nav.home": "首页",
            "nav.workspace": "工作区",
            "nav.engines": "引擎",
            "nav.settings": "设置",
            "nav.recent": "最近目标",
            "nav.recentHint": "RECENT",
            "nav.workbench": "工作台",
            "nav.newAnalysis": "新建分析",
            "nav.language": "语言",
            "sidebar.ready": "%1 / %2 引擎就绪",
            "sidebar.localReady": "本地 · 就绪",
            "sidebar.noEngine": "引擎未就绪",
            "sidebar.coreMissing": "核心未就绪",
            "titlebar.badge": "QT 6 · EVOLVEUI",

            "home.heroTitle": "拆解任意构建产物。",
            "home.heroSub": "拖入 APK、JAR、.NET 程序集或原生二进制，HFRCraft 自动识别格式、编排引擎流水线，并把源码、资源与报告摊开在桌面上。",
            "home.cta": "开始分析",
            "home.ctaShort": "新建分析",
            "home.dropTitle": "将文件或文件夹拖到这里",
            "home.dropHint": "支持 APK · DEX · JAR · DLL · EXE · Rust · PYC · Unity · Unreal · Godot · Ren'Py · 音频 · 文本",
            "home.browse": "选择文件",
            "home.dragHint": "松开即可开始",
            "home.formats": "支持的格式",
            "home.formatsHint": "自动识别并分派到对应引擎",
            "home.recent": "最近分析",
            "home.recentEmpty": "还没有分析记录，拖入一个构建产物开始。",
            "home.workTitle": "工作台",
            "home.workSub": "拖入构建产物即可开始拆解；源码、资源与报告全部保存在本地。",
            "home.cached": "已缓存",
            "home.recentHint": "点击任意记录重新分析",
            "home.formatsNote": "支持格式",
            "home.fmt.android": "Android / JAR / APK",
            "home.fmt.dotnet": ".NET 程序集",
            "home.fmt.native": "原生二进制",
            "home.fmt.unity": "Unity",
            "home.fmt.unreal": "Unreal",
            "home.fmt.godot": "Godot",
            "home.fmt.renpy": "Ren'Py",
            "home.fmt.gamemaker": "GameMaker",
            "home.engines": "引擎",
            "home.statEngines": "引擎总数",
            "home.statReady": "可用引擎",
            "home.statRecent": "历史记录",
            "home.allFiles": "所有文件",
            "home.pickFile": "选择构建产物",
            "home.open": "打开",
            "home.count": "%1 个引擎",

            "format.android": "Android / Java",
            "format.android.sub": "APK · DEX · JAR · AAB",
            "format.dotnet": ".NET",
            "format.dotnet.sub": "DLL · EXE · IL",
            "format.native": "Native",
            "format.native.sub": "ELF · PE · Mach-O",
            "format.unity": "Unity",
            "format.unity.sub": "AssetBundle · IL2CPP",
            "format.unreal": "Unreal",
            "format.unreal.sub": "PAK · UAsset · UELib",
            "format.godot": "Godot",
            "format.godot.sub": "PCK · GDSCript",
            "format.renpy": "Ren'Py",
            "format.renpy.sub": "RPA · RPYC",
            "format.gamemaker": "GameMaker",
            "format.gamemaker.sub": "data.win · GMK",

            "ws.emptyTitle": "尚未打开任何目标",
            "ws.emptyBody": "从首页拖入一个构建产物，或在下方直接投放文件，流水线会自动开始。",
            "ws.emptyAction": "选择文件",
            "ws.rerun": "重新运行",
            "ws.output": "输出",
            "ws.cancel": "取消",
            "ws.pipeline": "流水线",
            "ws.steps": "步骤",
            "ws.plan": "编排引擎",
            "ws.noPlan": "尚未编排引擎",
            "ws.detection": "检测结果",
            "ws.confidence": "置信度",
            "ws.evidence": "证据",
            "ws.noEvidence": "没有额外证据",
            "ws.meta": "元数据",
            "ws.noMeta": "暂无元数据",
            "ws.engines": "参与的引擎",
            "ws.artifacts": "产物",
            "ws.noArtifacts": "这个分类下没有产物",
            "ws.overview": "概览",
            "ws.sources": "源码",
            "ws.resources": "资源",
            "ws.assets": "素材",
            "ws.reports": "报告",
            "ws.log": "日志",
            "ws.tree": "输出目录",
            "ws.codeEmpty": "从左侧选择一个文件查看内容",
            "ws.binary": "二进制文件",
            "ws.truncated": "已截断",
            "ws.reveal": "定位",
            "ws.lines": "%1 行",
            "ws.bytes": "%1 字节",
            "ws.logEmpty": "分析日志会在这里滚动。",
            "ws.logClear": "清空",
            "ws.size": "大小",
            "ws.elapsed": "耗时",
            "ws.status": "状态",
            "ws.target": "目标",
            "ws.started": "开始时间",
            "ws.finished": "结束时间",
            "ws.outDir": "输出目录",
            "ws.totalArtifacts": "%1 个产物",
            "ws.files": "%1 个文件",
            "ws.detections": "其它命中",
            "ws.pending": "等待中",

            "engines.title": "引擎目录",
            "engines.subtitle": "按类别浏览全部逆向引擎，只有已构建的引擎会参与流水线。",
            "engines.search": "搜索名称、标识或能力…",
            "engines.onlyBuilt": "仅已构建",
            "engines.refresh": "刷新",
            "engines.integrated": "已集成",
            "engines.notBuilt": "未构建",
            "engines.empty": "没有匹配的引擎",
            "engines.emptyHint": "换一个关键词，或关闭“仅已构建”过滤。",
            "engines.capabilities": "能力",
            "engines.runtime": "运行时",
            "engines.total": "%1 个引擎 · %2 个可用",
            "engines.filtered": "筛选：%1",
            "engines.clearFilter": "清除筛选",
            "engines.source": "源码构建",
            "engines.prebuilt": "预构建",

            "settings.title": "设置",
            "settings.subtitle": "输出位置、运行时与预览限制。修改会立即写入本机配置。",
            "settings.outputRoot": "输出根目录",
            "settings.outputHint": "每次分析的产物会写入该目录下独立的文件夹。",
            "settings.jvm": "JVM 堆大小",
            "settings.jvmHint": "JADX、CFR 等 Java 引擎使用的最大堆（MB）。",
            "settings.maxBytes": "预览上限",
            "settings.maxBytesHint": "源码预览单文件读取的字节上限。",
            "settings.keep": "保留中间文件",
            "settings.keepHint": "关闭后，流水线会清理临时解包目录。",
            "settings.runtime": "运行时",
            "settings.runtimeHint": "当前探测到的 Java / Python / .NET 可执行文件。",
            "settings.bundled": "内置",
            "settings.system": "系统",
            "settings.apply": "应用",
            "settings.open": "打开目录",
            "settings.danger": "危险操作",
            "settings.clearRecent": "清空最近记录",
            "settings.clearHint": "只删除历史列表，不会删除已生成的输出目录。",
            "settings.clearConfirm": "再次点击确认",
            "settings.appInfo": "应用信息",
            "settings.version": "版本",
            "settings.root": "安装目录",
            "settings.packaged": "打包运行",
            "settings.yes": "是",
            "settings.no": "否",
            "settings.coreWarn": "Python 核心尚未就绪：分析不可用，设置仅保存在本地。",
            "settings.coreReady": "Python 核心已连接",
            "settings.mb": "MB",
            "settings.saved": "设置已保存",

            "status.detecting": "检测中",
            "status.running": "运行中",
            "status.done": "已完成",
            "status.error": "失败",
            "status.cancelled": "已取消",
            "status.pending": "等待",
            "status.skip": "跳过",

            "kind.apk": "APK",
            "kind.aab": "AAB",
            "kind.dex": "DEX",
            "kind.jar": "JAR",
            "kind.class": "Java 类",
            "kind.dotnet": ".NET 程序集",
            "kind.native": "原生二进制",
            "kind.unity": "Unity",
            "kind.unreal": "Unreal",
            "kind.godot": "Godot",
            "kind.cocos": "Cocos",
            "kind.renpy": "Ren'Py",
            "kind.gamemaker": "GameMaker",
            "kind.python": "Python 字节码",
            "kind.archive": "压缩包",
            "kind.unknown": "未知格式",

            "cat.java": "Java",
            "cat.dotnet": ".NET",
            "cat.native": "Native",
            "cat.python": "Python",
            "cat.unity": "Unity",
            "cat.unreal": "Unreal",
            "cat.godot": "Godot",
            "cat.cocos": "Cocos",
            "cat.renpy": "Ren'Py",
            "cat.gamemaker": "GameMaker",
            "cat.plugin": "插件",
            "cat.generic": "通用",

            "art.source": "源码",
            "art.resource": "资源",
            "art.asset": "素材",
            "art.report": "报告",
            "art.manifest": "清单",
            "art.disasm": "反汇编"
        })

        readonly property var en: ({
            "app.tagline": "Reverse Engineering Suite",
            "nav.home": "Home",
            "nav.workspace": "Workspace",
            "nav.engines": "Engines",
            "nav.settings": "Settings",
            "nav.recent": "Recent targets",
            "nav.recentHint": "RECENT",
            "nav.workbench": "Workbench",
            "nav.newAnalysis": "New analysis",
            "nav.language": "Language",
            "sidebar.ready": "%1 / %2 engines ready",
            "sidebar.localReady": "Local · ready",
            "sidebar.noEngine": "No engines ready",
            "sidebar.coreMissing": "Core not connected",
            "titlebar.badge": "QT 6 · EVOLVEUI",

            "home.heroTitle": "Take apart any build artifact.",
            "home.heroSub": "Drop an APK, JAR, .NET assembly or native binary. HFRCraft identifies the format, orchestrates the engine pipeline and lays sources, resources and reports out on your desktop.",
            "home.cta": "Start analysis",
            "home.ctaShort": "New analysis",
            "home.dropTitle": "Drop a file or folder here",
            "home.dropHint": "APK · DEX · JAR · DLL · EXE · Rust · PYC · Unity · Unreal · Godot · Ren'Py · Audio · Text",
            "home.browse": "Choose file",
            "home.dragHint": "Release to start",
            "home.formats": "Supported formats",
            "home.formatsHint": "Detected and routed automatically",
            "home.recent": "Recent analyses",
            "home.recentEmpty": "No analyses yet — drop a build artifact to begin.",
            "home.workTitle": "Workbench",
            "home.workSub": "Drop a build artifact to start. Sources, resources and reports stay on this machine.",
            "home.cached": "Cached",
            "home.recentHint": "Click any entry to analyze it again",
            "home.formatsNote": "Supported formats",
            "home.fmt.android": "Android / JAR / APK",
            "home.fmt.dotnet": ".NET assembly",
            "home.fmt.native": "Native binary",
            "home.fmt.unity": "Unity",
            "home.fmt.unreal": "Unreal",
            "home.fmt.godot": "Godot",
            "home.fmt.renpy": "Ren'Py",
            "home.fmt.gamemaker": "GameMaker",
            "home.engines": "engines",
            "home.statEngines": "Engines",
            "home.statReady": "Available",
            "home.statRecent": "History",
            "home.allFiles": "All files",
            "home.pickFile": "Choose a build artifact",
            "home.open": "Open",
            "home.count": "%1 engines",

            "format.android": "Android / Java",
            "format.android.sub": "APK · DEX · JAR · AAB",
            "format.dotnet": ".NET",
            "format.dotnet.sub": "DLL · EXE · IL",
            "format.native": "Native",
            "format.native.sub": "ELF · PE · Mach-O",
            "format.unity": "Unity",
            "format.unity.sub": "AssetBundle · IL2CPP",
            "format.unreal": "Unreal",
            "format.unreal.sub": "PAK · UAsset · UELib",
            "format.godot": "Godot",
            "format.godot.sub": "PCK · GDScript",
            "format.renpy": "Ren'Py",
            "format.renpy.sub": "RPA · RPYC",
            "format.gamemaker": "GameMaker",
            "format.gamemaker.sub": "data.win · GMK",

            "ws.emptyTitle": "No target open yet",
            "ws.emptyBody": "Drop a build artifact from the home view, or drop one below — the pipeline starts automatically.",
            "ws.emptyAction": "Choose file",
            "ws.rerun": "Re-run",
            "ws.output": "Output",
            "ws.cancel": "Cancel",
            "ws.pipeline": "Pipeline",
            "ws.steps": "steps",
            "ws.plan": "Engine plan",
            "ws.noPlan": "No engines planned yet",
            "ws.detection": "Detection",
            "ws.confidence": "confidence",
            "ws.evidence": "Evidence",
            "ws.noEvidence": "No extra evidence",
            "ws.meta": "Metadata",
            "ws.noMeta": "No metadata",
            "ws.engines": "Engines engaged",
            "ws.artifacts": "Artifacts",
            "ws.noArtifacts": "No artifacts in this category",
            "ws.overview": "Overview",
            "ws.sources": "Sources",
            "ws.resources": "Resources",
            "ws.assets": "Assets",
            "ws.reports": "Reports",
            "ws.log": "Log",
            "ws.tree": "Output tree",
            "ws.codeEmpty": "Select a file on the left to preview it",
            "ws.binary": "Binary file",
            "ws.truncated": "truncated",
            "ws.reveal": "Reveal",
            "ws.lines": "%1 lines",
            "ws.bytes": "%1 bytes",
            "ws.logEmpty": "Pipeline logs will stream here.",
            "ws.logClear": "Clear",
            "ws.size": "Size",
            "ws.elapsed": "Elapsed",
            "ws.status": "Status",
            "ws.target": "Target",
            "ws.started": "Started",
            "ws.finished": "Finished",
            "ws.outDir": "Output",
            "ws.totalArtifacts": "%1 artifacts",
            "ws.files": "%1 files",
            "ws.detections": "Other matches",
            "ws.pending": "pending",

            "engines.title": "Engine catalog",
            "engines.subtitle": "Every reverse-engineering engine, grouped by category. Only built engines join a pipeline.",
            "engines.search": "Search name, slug or capability…",
            "engines.onlyBuilt": "Built only",
            "engines.refresh": "Refresh",
            "engines.integrated": "Integrated",
            "engines.notBuilt": "Not built",
            "engines.empty": "No engines match",
            "engines.emptyHint": "Try another keyword or turn off the built-only filter.",
            "engines.capabilities": "capabilities",
            "engines.runtime": "runtime",
            "engines.total": "%1 engines · %2 available",
            "engines.filtered": "Filter: %1",
            "engines.clearFilter": "Clear filter",
            "engines.source": "From source",
            "engines.prebuilt": "Prebuilt",

            "settings.title": "Settings",
            "settings.subtitle": "Output location, runtimes and preview limits. Changes are written to local config immediately.",
            "settings.outputRoot": "Output root",
            "settings.outputHint": "Every analysis writes its artifacts into a dedicated folder here.",
            "settings.jvm": "JVM heap",
            "settings.jvmHint": "Maximum heap in MB for Java engines such as JADX and CFR.",
            "settings.maxBytes": "Preview limit",
            "settings.maxBytesHint": "Maximum bytes read for a single source preview.",
            "settings.keep": "Keep intermediate files",
            "settings.keepHint": "When off, temporary unpack folders are cleaned up.",
            "settings.runtime": "Runtimes",
            "settings.runtimeHint": "Detected Java / Python / .NET executables.",
            "settings.bundled": "Bundled",
            "settings.system": "System",
            "settings.apply": "Apply",
            "settings.open": "Open folder",
            "settings.danger": "Danger zone",
            "settings.clearRecent": "Clear recent targets",
            "settings.clearHint": "Only clears the history list; generated output folders are kept.",
            "settings.clearConfirm": "Click again to confirm",
            "settings.appInfo": "Application",
            "settings.version": "Version",
            "settings.root": "Install root",
            "settings.packaged": "Packaged",
            "settings.yes": "Yes",
            "settings.no": "No",
            "settings.coreWarn": "Python core is not ready: analysis is disabled and settings stay local.",
            "settings.coreReady": "Python core connected",
            "settings.mb": "MB",
            "settings.saved": "Settings saved",

            "status.detecting": "Detecting",
            "status.running": "Running",
            "status.done": "Done",
            "status.error": "Error",
            "status.cancelled": "Cancelled",
            "status.pending": "Pending",
            "status.skip": "Skipped",

            "kind.apk": "APK",
            "kind.aab": "AAB",
            "kind.dex": "DEX",
            "kind.jar": "JAR",
            "kind.class": "Java class",
            "kind.dotnet": ".NET assembly",
            "kind.native": "Native binary",
            "kind.unity": "Unity",
            "kind.unreal": "Unreal",
            "kind.godot": "Godot",
            "kind.cocos": "Cocos",
            "kind.renpy": "Ren'Py",
            "kind.gamemaker": "GameMaker",
            "kind.python": "Python bytecode",
            "kind.archive": "Archive",
            "kind.unknown": "Unknown",

            "cat.java": "Java",
            "cat.dotnet": ".NET",
            "cat.native": "Native",
            "cat.python": "Python",
            "cat.unity": "Unity",
            "cat.unreal": "Unreal",
            "cat.godot": "Godot",
            "cat.cocos": "Cocos",
            "cat.renpy": "Ren'Py",
            "cat.gamemaker": "GameMaker",
            "cat.plugin": "Plugins",
            "cat.generic": "Generic",

            "art.source": "Sources",
            "art.resource": "Resources",
            "art.asset": "Assets",
            "art.report": "Reports",
            "art.manifest": "Manifests",
            "art.disasm": "Disassembly"
        })
    }

    QtObject {
        id: util

        function fmtSize(n) {
            n = Number(n) || 0
            if (n < 1024) return n + " B"
            if (n < 1024 * 1024) return (n / 1024).toFixed(1) + " KB"
            if (n < 1024 * 1024 * 1024) return (n / (1024 * 1024)).toFixed(1) + " MB"
            return (n / (1024 * 1024 * 1024)).toFixed(2) + " GB"
        }
        function fmtDuration(ms) {
            ms = Number(ms) || 0
            if (ms < 1000) return Math.max(0, Math.round(ms)) + " ms"
            if (ms < 60000) return (ms / 1000).toFixed(1) + " s"
            var m = Math.floor(ms / 60000)
            var s = Math.round((ms % 60000) / 1000)
            return m + "m " + s + "s"
        }
        function fmtClock(ms) {
            if (!ms) return "—"
            return Qt.formatDateTime(new Date(ms), "MM-dd HH:mm")
        }
        function pct(value) {
            return Math.round(Math.max(0, Math.min(1, Number(value) || 0)) * 100) + "%"
        }
        function kindLabel(kind) {
            var key = "kind." + (kind || "unknown")
            var label = loc.t(key)
            return label === key ? String(kind || loc.t("kind.unknown")).toUpperCase() : label
        }
        function categoryLabel(cat) {
            var key = "cat." + (cat || "generic")
            var label = loc.t(key)
            return label === key ? String(cat || "generic") : label
        }
        function statusTone(status) {
            if (status === "done") return "ok"
            if (status === "running" || status === "detecting") return "run"
            if (status === "error") return "err"
            if (status === "cancelled" || status === "skip") return "warn"
            return "idle"
        }
        function kindGlyph(kind) {
            if (kind === "apk" || kind === "aab" || kind === "dex" || kind === "jar" || kind === "class") return "\uf3cf"
            if (kind === "dotnet") return "\uf121"
            if (kind === "native") return "\uf2db"
            if (kind === "unity") return "\uf1b2"
            if (kind === "unreal") return "\uf441"
            if (kind === "godot") return "\uf6e2"
            if (kind === "renpy") return "\uf004"
            if (kind === "gamemaker") return "\uf11b"
            if (kind === "python") return "\uf121"
            if (kind === "archive") return "\uf1c6"
            return "\uf15b"
        }
        function artifactGlyph(kind) {
            if (kind === "source") return "\uf121"
            if (kind === "resource") return "\uf1c0"
            if (kind === "asset") return "\uf1b2"
            if (kind === "report") return "\uf15c"
            if (kind === "manifest") return "\uf0f6"
            if (kind === "disasm") return "\uf2db"
            return "\uf15b"
        }
        function baseName(path) {
            if (!path) return ""
            var parts = String(path).split(/[\\/]/)
            return parts[parts.length - 1] || path
        }
        function engineName(slug) {
            return hub.engineName(slug)
        }
    }

    function go(index) {
        pages.currentIndex = index
        sidebar.currentIndex = index
    }

    function applyStartView() {
        var v = String(window.startView || "").toLowerCase()
        if (v === "workspace") go(1)
        else if (v === "settings") go(2)
        else if (v === "home") go(0)
    }

    onStartViewChanged: applyStartView()

    function setLanguage(lang) {
        loc.lang = lang === "en" ? "en" : "zh"
        prefs.language = loc.lang
        app.set_language(loc.lang)
    }

    readonly property string pageName: {
        var index = pages.currentIndex
        if (index === 0) return loc.t("nav.home")
        if (index === 1) return loc.t("nav.workspace")
        return loc.t("nav.settings")
    }

    Component.onCompleted: {
        loc.lang = prefs.language === "en" ? "en" : "zh"
        app.set_language(loc.lang)
        hub.reload()
        applyStartView()
    }

    Connections {
        target: app
        function onInfo_changed() { hub.reload() }
        function onTarget_changed(target) {
            if (target && target.id && target.id !== window.lastTargetId) {
                window.lastTargetId = target.id
                if (pages.currentIndex !== 1)
                    window.go(1)
            }
        }
        function onRecent_changed(items) {
            hub.recent = items
            hub.info.recent = items
        }
        function onLanguage_changed(lang) {
            loc.lang = lang
            prefs.language = lang
        }
        function onToast(message) { toast.show(message) }
        function onApp_error(message) {
            if (toast.text !== message)
                toast.show(message)
        }
        function onPick_requested() { filePicker.open() }
    }

    Rectangle {
        id: shell
        anchors.fill: parent
        color: pal.bg

        TitleBar {
            id: titleBar
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.top: parent.top
            height: 48
            win: window
            section: window.pageName
        }

        Sidebar {
            id: sidebar
            anchors.left: parent.left
            anchors.top: titleBar.bottom
            anchors.bottom: parent.bottom
            width: 256
            currentIndex: 0
            onNavigate: (index) => window.go(index)
            onOpenRecent: (path) => {
                window.go(1)
                app.analyze(path)
            }
            onLanguageRequested: (lang) => window.setLanguage(lang)
        }

        Item {
            id: mainArea
            anchors.left: sidebar.right
            anchors.top: titleBar.bottom
            anchors.right: parent.right
            anchors.bottom: parent.bottom
            clip: true

            StackLayout {
                id: pages
                anchors.fill: parent
                currentIndex: 0

                HomeView {
                    onOpenTarget: (path) => {
                        window.go(1)
                        app.analyze(path)
                    }
                }

                WorkspaceView { id: workspaceView }

                SettingsView { id: settingsView }
            }
        }
    }

    ResizeHandle { edges: Qt.LeftEdge; win: window; width: 5; anchors.left: parent.left; anchors.top: parent.top; anchors.bottom: parent.bottom; z: 500 }
    ResizeHandle { edges: Qt.RightEdge; win: window; width: 5; anchors.right: parent.right; anchors.top: parent.top; anchors.bottom: parent.bottom; z: 500 }
    ResizeHandle { edges: Qt.TopEdge; win: window; height: 5; anchors.top: parent.top; anchors.left: parent.left; anchors.right: parent.right; z: 500 }
    ResizeHandle { edges: Qt.BottomEdge; win: window; height: 5; anchors.bottom: parent.bottom; anchors.left: parent.left; anchors.right: parent.right; z: 500 }
    ResizeHandle { edges: Qt.LeftEdge | Qt.TopEdge; win: window; width: 10; height: 10; anchors.left: parent.left; anchors.top: parent.top; z: 501 }
    ResizeHandle { edges: Qt.RightEdge | Qt.TopEdge; win: window; width: 10; height: 10; anchors.right: parent.right; anchors.top: parent.top; z: 501 }
    ResizeHandle { edges: Qt.LeftEdge | Qt.BottomEdge; win: window; width: 10; height: 10; anchors.left: parent.left; anchors.bottom: parent.bottom; z: 501 }
    ResizeHandle { edges: Qt.RightEdge | Qt.BottomEdge; win: window; width: 10; height: 10; anchors.right: parent.right; anchors.bottom: parent.bottom; z: 501 }

    EToast {
        id: toast
        theme: theme
        z: 2000
        anchors.horizontalCenter: parent.horizontalCenter
        anchors.bottom: parent.bottom
        anchors.bottomMargin: 26
        bgColor: "#0E1B22"
        fgColor: pal.text
        radius: 12
        duration: 2800
    }

    FileDialog {
        id: filePicker
        title: loc.t("home.pickFile")
        fileMode: FileDialog.OpenFile
        nameFilters: [loc.t("home.allFiles") + " (*)"]
        onAccepted: {
            window.go(1)
            app.analyze(selectedFile)
        }
    }
}
