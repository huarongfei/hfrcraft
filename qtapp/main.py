#!/usr/bin/env python3
"""HFRCraft Qt 6 desktop shell entry point.

    runtime/python/python.exe qtapp/main.py [target]
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

# Bootstrap sys.path before importing the bridge.  When frozen the engine and
# runtime folders sit next to HFRCraft.exe, while Qt resources (qtapp/qml,
# qtapp/ui) live in the PyInstaller extraction directory.
if getattr(sys, "frozen", False):
    _EXE_DIR = Path(sys.executable).resolve().parent
    _MEIPASS = Path(getattr(sys, "_MEIPASS", str(_EXE_DIR)))
    for _entry in (str(_EXE_DIR), str(_MEIPASS)):
        if _entry not in sys.path:
            sys.path.insert(0, _entry)
else:
    _MEIPASS = Path(__file__).resolve().parent
    _EXE_DIR = _MEIPASS.parent
    if str(_EXE_DIR) not in sys.path:
        sys.path.insert(0, str(_EXE_DIR))

from PySide6.QtCore import QTimer, QUrl
from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtQuickControls2 import QQuickStyle


def main() -> int:
    # During development the QML disk cache can serve stale bytecode after quick
    # edits; frozen builds ship immutable resources so the cache is safe there.
    if not getattr(sys, "frozen", False):
        os.environ.setdefault("QML_DISABLE_DISK_CACHE", "1")

    QQuickStyle.setStyle("Basic")

    app = QGuiApplication(sys.argv)
    app.setApplicationName("HFRCraft")
    app.setOrganizationName("HFRCraft")
    app.setApplicationDisplayName("HFRCraft")

    from qtapp.bridge import HFRCraftBridge, resolve_bundle

    root, base = resolve_bundle()
    bridge = HFRCraftBridge(root)

    engine = QQmlApplicationEngine()
    engine.addImportPath(str(base / "ui" / "EvolveUI"))
    engine.rootContext().setContextProperty("app", bridge)
    engine.rootContext().setContextProperty("initialView", os.environ.get("HFRCRAFT_VIEW", ""))
    engine.rootContext().setContextProperty("initialMem", os.environ.get("HFRCRAFT_MEM", ""))
    engine.load(QUrl.fromLocalFile(str(base / "qml" / "Main.qml")))
    if not engine.rootObjects():
        sys.stderr.write("[HFRCraft] QML failed to load\n")
        return 1

    window = engine.rootObjects()[0]
    window.setTitle("HFRCraft")
    # Honour HFRCRAFT_VIEW even though Component.onCompleted already ran during
    # engine.load(); the startView setter re-applies the requested page.
    window.setProperty("startView", os.environ.get("HFRCRAFT_VIEW", ""))
    app.aboutToQuit.connect(bridge.shutdown)

    target = next((arg for arg in sys.argv[1:] if not arg.startswith("-")), "")
    if target:
        QTimer.singleShot(600, lambda: bridge.analyze(target))

    dyn = os.environ.get("HFRCRAFT_DYN", "")
    if dyn:
        # QA hook: drive the HFRCore dialog path headlessly on a given exe.
        QTimer.singleShot(700, lambda: bridge.dynamic_analyze(dyn, 8000))

    shot = os.environ.get("HFRCRAFT_SHOT", "")
    if shot:
        delay = int(os.environ.get("HFRCRAFT_SHOT_DELAY", "6000"))
        QTimer.singleShot(delay, lambda: _save_shot(window, shot))

    return app.exec()


def _save_shot(window, path: str) -> None:
    from PySide6.QtCore import QCoreApplication

    image = window.grabWindow()
    image.save(path, "PNG")
    sys.stderr.write("[HFRCraft] screenshot saved to " + path + "\n")
    if os.environ.get("HFRCRAFT_SHOT_QUIT", "1") == "1":
        app = QCoreApplication.instance()
        if app is not None:
            app.quit()


if __name__ == "__main__":
    raise SystemExit(main())
