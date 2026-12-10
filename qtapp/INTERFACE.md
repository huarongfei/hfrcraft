# HFRCraft Qt/QML app contract (EvolveUI)

The product is being rebuilt as a Qt 6 application: Python 3.12 backend + QML/EvolveUI front end.
The Electron/React app under src/ is legacy and must not be extended.

## Layout / ownership
- qtapp/core/*.py        -> owned by the pycore agent (pure Python, no Qt imports)
- qtapp/main.py, qtapp/bridge.py, qtapp/qml/** -> owned by the pyshell agent (Qt only, no engine logic)
- qtapp/ui/EvolveUI/**   -> vendored component library, do not edit
- pycore must not import PySide6. pyshell must not spawn engines directly.

## Run
  runtime/python/Scripts/python.exe qtapp/main.py [target]

## Core module API (pycore)
qtapp/core/models.py  plain dataclasses: Engine, Detection, Step, Artifact, Analysis, RecentItem, Settings, AppInfo
qtapp/core/engines.py
  ENDGINE_ROOT: path to engines (repo root /engines; packaged: sys._MEIPASS/../engines fallback to repo root)
  def load_engines(root: str) -> list[Engine]      # reads engines/*/engine.json, resolves entryAbs, cp (jar list), available
  def runtime_paths(root: str) -> dict             # {"java":..., "python":..., "dotnet":..., "jreBundled":bool, "pythonBundled":bool}
qtapp/core/detect.py
  def detect(input_path: str) -> dict              # {"primary": Detection, "all": [Detection], "meta": {str:str}}
qtapp/core/pipeline.py
  class Pipeline:  # one instance per run
    def __init__(self, settings: dict, on_update: callable, on_log: callable, cancel: threading.Event)
    def run(self, input_path: str) -> Analysis     # blocking; out dir under settings.outputRoot
qtapp/core/store.py
  load_settings(root)->dict, save_settings(root, s), load_recent(root)->list, save_recent(root,list)

Detection/meta/artifact/step shapes must match the legacy src/main/types.ts exactly
(Analysis fields: id, input, name, isDir, size, detection, detections, enginePlan, steps,
artifacts, meta, status, error, startedAt, finishedAt, outDir, logCount).
Engine fields: slug,name,category,version,source,ref,builtFromSource,builtAt,runtime,entry,mainClass,
module,entryCli,capabilities,smoke{ok,detail},notes,dir,available,entryAbs,cp.

## Bridge (pyshell) exposed to QML as context property "app"
Slots:
  QVariantMap info()                       # AppInfo dict: name,version,root,packaged,engines,settings,recent,runtime
  QVariantList engines()
  QVariantMap settings(); void set_setting(str key, QVariant value)
  QVariantList recent(); void clear_recent()
  QVariantList tree(str dir); QVariantMap read_file(str path, int limit)
  void analyze(str path); void cancel(); void refresh_engines()
  bool reveal(str path); void open_output(str out_dir); void pick_target()
  void set_language(str lang)              # "zh" default | "en"
Signals:
  target_changed(QVariantMap analysis)    # emitted on every step/artifact/status change
  log_line(str line)
  app_error(str message)
  toast(str message)
  recent_changed(QVariantList items)
  info_changed()                           # after refresh_engines / settings changes
  language_changed(str lang)

## UI requirements (pyshell)
- One window, frameless optional; sidebar: Home / Workspace / Engines / Settings; language switch in sidebar footer; engine count.
- Home: hero, drop target (drag & drop file/folder), 8 format cards with live counts, recent list.
- Workspace: pipeline step rail, tabs Overview/Sources/Resources/Assets/Reports/Log, detection+meta table,
  engines engaged, artifact browser (tree) and code view with plain TextArea + monospace (no web view).
- Engines: catalog grouped by category with status pills, search, only-built toggle; plugin category label 插件.
- Settings: output root, JVM heap, max preview bytes, keep intermediate, runtime rows, clear recents.
- Chinese first (all labels), EN toggle persisted in QSettings.
- Use EvolveUI components (import "../ui/EvolveUI/components"): ETheme { id: theme }, FontLoader id iconFont
  pointing at ../ui/EvolveUI/fonts/fontawesome-free-6.7.2-desktop/otfs/Font Awesome 6 Free-Solid-900.otf.
- Dark theme by default (theme.isDark = true), accent #00C4B3.

## Acceptance
  runtime/python/Scripts/python.exe qtapp/main.py testdata/demo.jar
must open a window, auto-detect and run, and fill steps/artifacts; screenshot verified by lead.
