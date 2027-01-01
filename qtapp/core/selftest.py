"""Self-test: detect + pipeline on the three bundled fixtures.

Run with the bundled interpreter from the repo root:

    runtime/python/python.exe qtapp/core/selftest.py

Prints one compact JSON summary and exits non-zero if any target fails.
"""

from __future__ import annotations

import json
import os
import shutil
import sys
import threading
import time
import traceback

if __package__ in (None, ""):
    _ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    if _ROOT not in sys.path:
        sys.path.insert(0, _ROOT)
    from qtapp.core import pipeline as pipeline_mod  # type: ignore
    from qtapp.core.detect import detect  # type: ignore
    from qtapp.core.engines import load_engines, repo_root, runtime_paths  # type: ignore
    from qtapp.core.pipeline import Pipeline  # type: ignore
    from qtapp.core.store import load_settings, target_signature  # type: ignore
else:  # pragma: no cover - module invocation
    from . import pipeline as pipeline_mod
    from .detect import detect
    from .engines import load_engines, repo_root, runtime_paths
    from .pipeline import Pipeline
    from .store import load_settings, target_signature

TARGETS = [
    ("demo.jar", os.path.join("testdata", "demo.jar"), "jar"),
    ("Hello.dll", os.path.join("testdata", "dotnet", "bin", "Release", "net10.0", "Hello.dll"), "dotnet"),
    ("hello.pyc", os.path.join("testdata", "python", "__pycache__", "hello.cpython-312.pyc"), "python"),
]


def _clean_steps(steps) -> list[dict[str, str]]:
    out = []
    for step in steps:
        item = {"id": step.id, "status": step.status}
        if step.engine:
            item["engine"] = step.engine
        if step.detail:
            item["detail"] = step.detail[:160]
        out.append(item)
    return out


def run_target(
    root: str,
    settings: dict,
    label: str,
    rel: str,
    expected: str,
    force: bool = True,
) -> dict:
    path = os.path.join(root, rel)
    result: dict = {"name": label, "path": rel, "exists": os.path.isfile(path)}
    if not result["exists"]:
        result["ok"] = False
        result["error"] = "missing fixture"
        return result

    detection = detect(path)
    primary = detection["primary"]
    result["detected"] = primary.kind
    result["label"] = primary.label
    result["confidence"] = round(primary.confidence, 2)
    result["detections"] = [d.kind for d in detection["all"]]
    result["metaKeys"] = sorted(detection["meta"].keys())
    if primary.kind != expected:
        result["ok"] = False
        result["error"] = "expected kind " + expected + ", got " + primary.kind
        return result

    updates = {"count": 0}
    lines: list[str] = []

    def on_update(_analysis: dict) -> None:
        updates["count"] += 1

    def on_log(line: str) -> None:
        lines.append(line)
        if len(lines) > 4000:
            del lines[:2000]

    pipeline = Pipeline(
        settings=settings,
        on_update=on_update,
        on_log=on_log,
    )
    started = time.time()
    try:
        analysis = pipeline.run(path, force=force)
    except Exception:
        result["ok"] = False
        result["error"] = traceback.format_exc(limit=3)
        return result
    elapsed = time.time() - started

    result["status"] = analysis.status
    result["error"] = analysis.error
    result["steps"] = _clean_steps(analysis.steps)
    result["artifacts"] = [a.label for a in analysis.artifacts]
    result["outDir"] = analysis.outDir
    result["logCount"] = analysis.logCount
    result["updates"] = updates["count"]
    result["enginePlan"] = analysis.enginePlan
    result["duration"] = analysis.meta.get("Duration")
    result["cached"] = analysis.cached
    result["seconds"] = round(elapsed, 1)
    result["logTail"] = lines[-6:]

    failures = []
    if analysis.status != "done":
        failures.append("status " + str(analysis.status))
    if not analysis.steps:
        failures.append("no steps recorded")
    if not analysis.artifacts:
        failures.append("no artifacts produced")
    done_steps = [s for s in analysis.steps if s.status == "done"]
    if not done_steps:
        failures.append("no successful step")
    if not os.path.isdir(analysis.outDir):
        failures.append("outDir missing")
    if analysis.cached:
        failures.append("force run was served from cache")
    result["ok"] = not failures
    if failures:
        result["failures"] = failures
    return result


def _counted_run(settings: dict, target: str, force: bool, cancel=None) -> dict:
    """Run one analysis while counting every spawned engine process."""
    calls = {"spawn": 0}
    original_launch = pipeline_mod.launch_engine
    original_spawn = pipeline_mod.spawn_run

    def counted_launch(*args, **kwargs):
        calls["spawn"] += 1
        return original_launch(*args, **kwargs)

    def counted_spawn(*args, **kwargs):
        calls["spawn"] += 1
        return original_spawn(*args, **kwargs)

    pipeline_mod.launch_engine = counted_launch
    pipeline_mod.spawn_run = counted_spawn
    started = time.time()
    try:
        pipe = pipeline_mod.Pipeline(settings=settings, cancel=cancel)
        analysis = pipe.run(target, force=force)
    finally:
        pipeline_mod.launch_engine = original_launch
        pipeline_mod.spawn_run = original_spawn
    return {
        "cached": bool(analysis.cached),
        "status": analysis.status,
        "outDir": analysis.outDir,
        "steps": len(analysis.steps),
        "artifacts": len(analysis.artifacts),
        "spawns": calls["spawn"],
        "seconds": round(time.time() - started, 2),
        "cache": analysis.meta.get("Cache"),
        "error": analysis.error,
    }


def run_cache_checks(root: str, settings: dict) -> dict:
    """Prove: fresh run -> cached run -> touch invalidates -> force bypasses."""
    source = os.path.join(root, "testdata", "demo.jar")
    result: dict = {"name": "cache", "fixture": "testdata/demo.jar"}
    if not os.path.isfile(source):
        result.update({"ok": False, "error": "missing testdata/demo.jar"})
        return result

    output_root = str(settings.get("outputRoot") or "")
    work = os.path.join(output_root, "_cache")
    os.makedirs(work, exist_ok=True)
    target = os.path.join(work, "demo.jar")
    shutil.copyfile(source, target)
    result["target"] = target

    first = _counted_run(settings, target, force=True)
    before = set(os.listdir(output_root))
    second = _counted_run(settings, target, force=False)
    after = set(os.listdir(output_root))

    info = os.stat(target)
    os.utime(target, ns=(info.st_atime_ns, info.st_mtime_ns + 2_000_000_000))
    touched = _counted_run(settings, target, force=False)
    forced = _counted_run(settings, target, force=True)

    cancelled = _counted_run(settings, target, force=True, cancel=_cancelled_event())

    checks = {
        "first_run_executed_engines": (not first["cached"])
        and first["spawns"] > 0
        and first["status"] == "done"
        and first["artifacts"] > 0,
        "second_run_cached": second["cached"] and second["spawns"] == 0 and second["status"] == "done",
        "second_run_reused_outdir": bool(second["outDir"]) and second["outDir"] == first["outDir"],
        "second_run_reused_artifacts": second["artifacts"] == first["artifacts"] and second["artifacts"] > 0,
        "second_run_created_no_outdir": after == before,
        "second_run_faster": second["seconds"] < max(first["seconds"], 0.25),
        "touch_invalidated_cache": (not touched["cached"]) and touched["spawns"] > 0,
        "force_bypasses_cache": (not forced["cached"]) and forced["spawns"] > 0,
        "cache_meta_flags": first["cache"] == "fresh" and second["cache"] == "hit",
        "cancel_skips_engines": cancelled["status"] == "cancelled" and cancelled["spawns"] == 0,
    }
    result.update(
        {
            "ok": all(checks.values()),
            "checks": checks,
            "first": first,
            "second": second,
            "touched": touched,
            "forced": forced,
            "cancelled": cancelled,
            "signature": (target_signature(target).get("sha1") or "")[:12],
        }
    )
    return result


def _cancelled_event() -> threading.Event:
    event = threading.Event()
    event.set()
    return event


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    root = repo_root()
    out_root = os.path.join(root, "output", "selftest")
    if "--out-root" in argv:
        out_root = argv[argv.index("--out-root") + 1]

    settings = load_settings(root)
    settings = dict(settings)
    settings["outputRoot"] = out_root

    engines = load_engines(root)
    runtimes = runtime_paths(root)
    available = {e.slug: e.available for e in engines}

    print("selftest root: " + root, file=sys.stderr)
    print(
        "engines: "
        + str(len(engines))
        + " (jadx=%s cfr=%s ilspy=%s pycdc=%s)"
        % (
            available.get("jadx"),
            available.get("cfr"),
            available.get("ilspy"),
            available.get("pycdc"),
        ),
        file=sys.stderr,
    )
    print("runtimes: " + json.dumps(runtimes), file=sys.stderr)

    started = time.time()
    targets = []
    for label, rel, expected in TARGETS:
        print("running " + label + " ...", file=sys.stderr)
        try:
            targets.append(run_target(root, settings, label, rel, expected))
        except Exception:
            targets.append({"name": label, "ok": False, "error": traceback.format_exc(limit=4)})

    print("running cache checks ...", file=sys.stderr)
    try:
        cache = run_cache_checks(root, settings)
    except Exception:
        cache = {"name": "cache", "ok": False, "error": traceback.format_exc(limit=4)}

    summary = {
        "ok": all(t.get("ok") for t in targets) and bool(cache.get("ok")),
        "root": root,
        "engines": len(engines),
        "available": {k: v for k, v in available.items() if k in ("jadx", "cfr", "ilspy", "pycdc", "apktool", "unrpyc", "repak")},
        "runtimes": runtimes,
        "seconds": round(time.time() - started, 1),
        "targets": targets,
        "cache": cache,
    }
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    return 0 if summary["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
