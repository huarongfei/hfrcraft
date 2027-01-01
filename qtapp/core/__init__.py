"""HFRCraft analysis core (pure Python 3.12, no Qt imports).

Public entry points:

    from core.engines import load_engines, runtime_paths
    from core.detect import detect
    from core.pipeline import Pipeline
    from core import store, catalog
"""

from __future__ import annotations

__version__ = "0.1.0"

_LAZY = {
    "Pipeline": ("pipeline", "Pipeline"),
    "detect": ("detect", "detect"),
    "load_engines": ("engines", "load_engines"),
    "runtime_paths": ("engines", "runtime_paths"),
    "engine_root": ("engines", "ENGINE_ROOT"),
    "repo_root": ("engines", "repo_root"),
    "load_settings": ("store", "load_settings"),
    "load_recent": ("store", "load_recent"),
}

__all__ = ["__version__", *_LAZY]


def __getattr__(name: str):
    if name in _LAZY:
        module_name, attr = _LAZY[name]
        import importlib

        module = importlib.import_module("." + module_name, __name__)
        return getattr(module, attr)
    raise AttributeError(name)
