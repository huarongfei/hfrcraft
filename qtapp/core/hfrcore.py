"""HFRCore controller: environment safety checks and the ring0 dynamic dump.

HFRCore is the offensive half of HFRCraft: when a target only materialises its
real code at runtime (Assembly.Load(byte[]), plugin DLLs, manual PE mapping),
static tools see nothing. HFRCore loads a small read-only kernel driver that
walks the target PEB and reads process memory from ring0, dumps every mapped
module plus hidden PE images found in MEM_PRIVATE regions, and hands the dump
to the normal analysis pipelines.

Nothing here starts a debugger or a virtual machine: the caller passes a running
PID or an executable to launch on this machine.

The module is Qt-free and only depends on the standard library so it can be
imported by tests and by the bridge alike.
"""
from __future__ import annotations

import ctypes
import json
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Callable

DRIVER_NAME = "HFRCore"
CTL_RELATIVE = Path("hfrcore") / "bin" / "hfrcorectl.exe"
INSTALL_CMD = Path("hfrcore") / "driver" / "install-driver.cmd"
UNINSTALL_CMD = Path("hfrcore") / "driver" / "uninstall-driver.cmd"
SETUP_PY = Path("hfrcore") / "driver" / "setup_elevated.py"
CERT_RELATIVE = Path("hfrcore") / "cert" / "HFRCoreTest.cer"
# Thumbprint of the self-signed code-signing certificate that signs HFRCore.sys.
CERT_THUMBPRINT = "5B5C6FA27711696E35B08923EA3BA6EE444FECFE"

ANTICHEAT_KEYWORDS = (
    "easyanticheat", "easyanticheat_eos", "beclient", "beservice", "battleye",
    "vgc", "vgk", "vanguard", "riotclientservices", "nprotect", "gameguard",
    "xigncode", "xtrap", "tenprotect", "tencentprotect", "ace-game", "sguard",
    "mhyprot", "mhyprot2", "anticheatexpert", "ehsvc", "blackcipher",
    "punkbuster", "fairfight", "denuvo", "vmprotect", "themida",
)

VM_KEYWORDS = (
    "vmware", "virtualbox", "vbox", "qemu", "hyper-v", "virtual machine",
    "parallels", "xen", "bochs", "sandboxie",
)

KERNEL_NAMES = ("ntoskrnl.exe", "ntkrnlmp.exe", "ntkrnlpa.exe", "hal.dll")


def _psi(*parts: str) -> str:
    return os.path.join(*parts)


def _run(cmd: list[str], timeout: float = 25.0) -> tuple[int, str]:
    """Run a console program, never raise, return (code, combined output)."""
    try:
        proc = subprocess.run(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            timeout=timeout,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        return proc.returncode, proc.stdout.decode("utf-8", errors="replace")
    except FileNotFoundError:
        return 127, "not found: " + cmd[0]
    except subprocess.TimeoutExpired:
        return 124, "timeout: " + " ".join(cmd)
    except OSError as exc:
        return 126, f"{type(exc).__name__}: {exc}"


def _powershell(script: str, timeout: float = 25.0) -> tuple[int, str]:
    return _run(
        ["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
        timeout=timeout,
    )


def _is_admin() -> bool:
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def _reg_values(path: str) -> list[str]:
    try:
        import winreg
    except Exception:
        return []
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, path) as key:
            count = winreg.QueryInfoKey(key)[1]
            return [winreg.EnumKey(key, index) for index in range(count)]
    except OSError:
        return []


def _read_reg(path: str, name: str) -> str:
    try:
        import winreg
    except Exception:
        return ""
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, path) as key:
            value, _ = winreg.QueryValueEx(key, name)
            return str(value)
    except OSError:
        return ""


def driver_state() -> dict[str, Any]:
    """Service registration, load state, test-signing and admin rights."""
    state: dict[str, Any] = {
        "installed": False,
        "running": False,
        "testSigning": False,
        "secureBoot": False,
        "admin": _is_admin(),
        "path": "",
        "detail": "",
    }
    try:
        import winreg
        key = winreg.OpenKey(
            winreg.HKEY_LOCAL_MACHINE,
            r"SYSTEM\CurrentControlSet\Services" + "\\" + DRIVER_NAME,
        )
        with key:
            state["installed"] = True
            state["path"] = str(winreg.QueryValueEx(key, "ImagePath")[0])
    except OSError:
        state["installed"] = False
    if state["installed"]:
        code, out = _run(["sc", "query", DRIVER_NAME])
        state["running"] = code == 0 and "RUNNING" in out.upper()
        state["detail"] = out.strip()
    code, out = _run(["bcdedit", "/enum", "{current}"])
    # Only the testsigning line counts: other BCD entries also say "Yes".
    for line in (out or "").splitlines():
        low = line.strip().lower()
        if low.startswith("testsigning"):
            state["testSigning"] = "yes" in low
            break
    try:
        state["secureBoot"] = bool(int(_read_reg(
            r"SYSTEM\CurrentControlSet\Control\SecureBoot\State", "UEFISecureBootEnabled") or 0))
    except ValueError:
        state["secureBoot"] = False
    return state


def vm_traits() -> list[str]:
    """Evidence that this machine is a virtual machine (empty for bare metal)."""
    found: list[str] = []
    code, out = _powershell(
        "$cs=Get-CimInstance Win32_ComputerSystem;"
        "$b=Get-CimInstance Win32_BIOS;"
        "Write-Output ($cs.Manufacturer + '|' + $cs.Model + '|' + $b.Manufacturer + '|' + $b.SerialNumber)"
    )
    text = (out or "").lower()
    if code == 0:
        for word in VM_KEYWORDS:
            if word in text:
                found.append(f"firmware: {word}")
    for service in ("VBoxGuest", "VBoxMouse", "VMTools", "vmhgfs", "vmci", "vmusbmouse"):
        try:
            import winreg
            with winreg.OpenKey(
                winreg.HKEY_LOCAL_MACHINE,
                r"SYSTEM\CurrentControlSet\Services" + "\\" + service,
            ):
                found.append(f"service: {service}")
        except OSError:
            continue
    disk = _read_reg(r"HARDWARE\DEVICEMAP\Scsi\Scsi Port 0\Scsi Bus 0\Target Id 0\Logical Unit Id 0", "Identifier")
    if disk and any(word in disk.lower() for word in ("vmware", "vbox", "qemu", "virtual")):
        found.append(f"disk: {disk}")
    return found


def running_processes() -> list[str]:
    code, out = _run(["tasklist", "/fo", "csv", "/nh"], timeout=20)
    names: list[str] = []
    if code != 0:
        return names
    for line in out.splitlines():
        if not line.startswith('"'):
            continue
        name = line.split('","')[0].strip('"').lower()
        if name:
            names.append(name)
    return names


def anticheat_hits() -> list[dict[str, str]]:
    """Running processes or registered drivers that guard against ring0 access."""
    hits: list[dict[str, str]] = []
    seen: set[str] = set()
    for name in running_processes():
        for word in ANTICHEAT_KEYWORDS:
            if word in name and name not in seen:
                seen.add((name))
                hits.append({"name": name, "kind": "process"})
                break
    services = _reg_values(r"SYSTEM\CurrentControlSet\Services")
    for name in services:
        low = name.lower()
        if any(word in low for word in ANTICHEAT_KEYWORDS) and low not in seen:
            seen.add(low)
            hits.append({"name": name, "kind": "driver"})
    return hits


def cert_installed() -> bool:
    """Is the HFRCore self-signed certificate trusted at machine level?"""
    code, out = _run(["certutil", "-store", "Root", CERT_THUMBPRINT], timeout=20)
    return code == 0 and "CN=HFRCoreTest" in (out or "")


def enable_ring0(root: str | Path, timeout_s: float = 240.0) -> dict[str, Any]:
    """Trust the self-signed certificate, enable test signing, start the driver.

    The work happens in hfrcore/driver/setup_elevated.py, started through
    ShellExecuteW("runas") so the user sees exactly one UAC prompt. The helper
    cannot inherit our pipes, so it drops a JSON result that we poll for.
    """
    root_path = Path(root)
    script = root_path / SETUP_PY
    result: dict[str, Any] = {
        "ok": False, "reboot": False, "driverRunning": False, "cert": False,
        "installed": False, "testSigning": False, "secureBoot": False,
        "log": "", "error": "",
    }
    if not script.is_file():
        result["error"] = f"missing helper: {script}"
        return result
    # The frozen GUI is HFRCraft.exe, so sys.executable is not a Python
    # interpreter there; always prefer the bundled one.
    python = str(root_path / "runtime" / "python" / "python.exe")
    if not os.path.isfile(python):
        python = sys.executable if "python" in os.path.basename(sys.executable).lower() else "python"
    out = Path(os.environ.get("TEMP") or ".") / "hfrcore-setup.json"
    try:
        out.unlink()
    except OSError:
        pass
    argv = f'"{script}" --root "{root_path}" --out "{out}"'
    try:
        code = int(ctypes.windll.shell32.ShellExecuteW(
            None, "runas", python, argv, str(script.parent), 0))
    except Exception as exc:  # pragma: no cover - shell32 is Windows-only
        result["error"] = f"{type(exc).__name__}: {exc}"
        return result
    if code <= 32:
        result["error"] = "elevation refused" if code == 5 else f"ShellExecuteW code {code}"
        return result
    deadline = time.time() + max(60.0, float(timeout_s))
    data: dict[str, Any] = {}
    while time.time() < deadline:
        if out.is_file():
            try:
                data = json.loads(out.read_text(encoding="utf-8", errors="replace"))
                break
            except (OSError, ValueError):
                data = {}
        time.sleep(0.6)
    state = driver_state()
    result.update({
        "cert": cert_installed() or bool(data.get("cert")),
        "installed": bool(state.get("installed")) or bool(data.get("installed")),
        "driverRunning": bool(state.get("running")) or bool(data.get("driverRunning")),
        "testSigning": bool(state.get("testSigning")) or bool(data.get("testSigning")),
        "secureBoot": bool(state.get("secureBoot")) or bool(data.get("secureBoot")),
        "reboot": bool(data.get("reboot")),
        "log": json.dumps(data, ensure_ascii=False)[-4000:] if data else "",
    })
    result["ok"] = bool(result["cert"] and result["driverRunning"])
    if not result["ok"] and not result["error"]:
        errors = data.get("errors") or []
        if errors:
            result["error"] = str(errors[0])
        elif not data:
            result["error"] = "the elevated helper did not report back (cancelled?)"
    return result


def environment(root: str | Path | None = None) -> dict[str, Any]:
    """Aggregate safety state for the HFRCore dialog."""
    root_path = Path(root) if root else Path(__file__).resolve().parents[2]
    ctl = root_path / CTL_RELATIVE
    state = driver_state()
    try:
        code, out = _run([str(ctl), "ping"], timeout=10) if ctl.is_file() else (127, "")
    except Exception:
        code, out = 126, ""
    return {
        "vm": vm_traits(),
        "anticheat": anticheat_hits(),
        "driver": state,
        "cert": cert_installed(),
        "certBuilt": (root_path / CERT_RELATIVE).is_file(),
        "setup": (root_path / SETUP_PY).is_file(),
        "driverBuilt": ctl.is_file(),
        "ctl": str(ctl),
        "ping": (out or "").strip(),
        "pingOk": code == 0,
        "ctlBuilt": ctl.is_file(),
        "admin": state.get("admin", False),
    }


def _find_ctl(root: Path) -> Path | None:
    candidates = [root / CTL_RELATIVE, root / "build" / "hfrcore" / "hfrcorectl.exe"]
    for item in candidates:
        if item.is_file():
            return item
    return None


def _safe_name(text: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "_", text)[:80] or "image"


def launch_target(target: str) -> subprocess.Popen | None:
    try:
        return subprocess.Popen(
            [target],
            cwd=str(Path(target).parent),
            creationflags=getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0),
        )
    except OSError:
        return None


def dump(
    root: str | Path,
    pid: int,
    out_dir: str | Path,
    *,
    use_driver: bool | None = None,
    max_mb: int = 256,
    timeout_s: float = 300.0,
    hidden_only: bool = True,
    on_log: Callable[[str], None] | None = None,
) -> dict[str, Any]:
    """Dump mapped + hidden PE images of one process through hfrcorectl."""
    root_path = Path(root)
    ctl = _find_ctl(root_path)
    out_path = Path(out_dir)
    out_path.mkdir(parents=True, exist_ok=True)
    log = on_log or (lambda _line: None)
    if ctl is None:
        return {"ok": False, "error": "hfrcorectl.exe is not built (run hfrcore build)", "pid": pid}
    if use_driver is None:
        use_driver = driver_state().get("running", False)
    cmd = [str(ctl), "dump", "--pid", str(pid), "--out", str(out_path), "--max-mb", str(max_mb)]
    if not use_driver:
        cmd.append("--no-driver")
    if hidden_only:
        # Framework assemblies are never worth decompiling; only images that
        # exist solely in memory are the point of a dynamic dump.
        cmd.append("--hidden-only")
    log(f"[HFRCore] {' '.join(cmd)}")
    t0 = time.time()
    try:
        proc = subprocess.run(
            cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            timeout=timeout_s, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        text = proc.stdout.decode("utf-8", errors="replace")
        code = proc.returncode
    except subprocess.TimeoutExpired:
        return {"ok": False, "error": f"dump timed out after {timeout_s:.0f}s", "pid": pid}
    except OSError as exc:
        return {"ok": False, "error": f"{type(exc).__name__}: {exc}", "pid": pid}
    log(text.strip())
    manifest_path = out_path / "hfrcore-dump.json"
    manifest: dict[str, Any] = {}
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        pass
    return {
        "ok": code == 0 and bool(manifest.get("ok")),
        "code": code,
        "pid": pid,
        "driver": bool(use_driver),
        "dumpDir": str(out_path),
        "manifest": str(manifest_path),
        "images": manifest.get("images") or [],
        "dumped": int(manifest.get("dumped") or 0),
        "found": int(manifest.get("found") or 0),
        "seconds": round(time.time() - t0, 2),
        "log": text.strip()[-4000:],
        "error": "" if manifest.get("ok") else (text.strip()[-500:] or "dump failed"),
    }


def analyze_target(
    root: str | Path,
    target: str,
    out_root: str | Path,
    *,
    pid: int | None = None,
    wait_s: float = 8.0,
    max_mb: int = 256,
    use_driver: bool | None = None,
    hidden_only: bool = True,
    on_log: Callable[[str], None] | None = None,
    cancel=None,
) -> dict[str, Any]:
    """Launch (or attach to) a target, dump it, and stop the process we started.

    Returns the dump descriptor plus the name of the folder the normal analysis
    pipeline can chew on.
    """
    log = on_log or (lambda _line: None)
    started: subprocess.Popen | None = None
    work_pid = int(pid or 0)
    if work_pid <= 0:
        if not target or not Path(target).is_file():
            return {"ok": False, "error": "target executable not found"}
        log(f"[HFRCore] launching {target}")
        started = launch_target(target)
        if started is None:
            return {"ok": False, "error": "failed to launch target"}
        work_pid = int(started.pid)
    try:
        end = time.time() + max(0.0, wait_s)
        while time.time() < end:
            if cancel is not None and getattr(cancel, "is_set", lambda: False)():
                return {"ok": False, "error": "cancelled"}
            time.sleep(0.2)
        if cancel is not None and getattr(cancel, "is_set", lambda: False)():
            return {"ok": False, "error": "cancelled"}
        stamp = time.strftime("%Y%m%d-%H%M%S")
        out_dir = Path(out_root) / ("hfrcore-" + stamp)
        result = dump(root, work_pid, out_dir, use_driver=use_driver, max_mb=max_mb,
                      hidden_only=hidden_only, on_log=log)
        result["launched"] = bool(started)
        result["target"] = target
        return result
    finally:
        if started is not None and started.poll() is None:
            log("[HFRCore] stopping the process started for the dump")
            try:
                started.terminate()
                started.wait(timeout=5)
            except Exception:
                try:
                    started.kill()
                except Exception:
                    pass


def report_lines(env: dict[str, Any]) -> list[str]:
    """Human-readable safety summary used by the CLI probe and the dialog."""
    driver = env.get("driver") or {}
    lines = [
        f"driver built : {'yes' if env.get('driverBuilt') else 'no'} ({env.get('ctl')})",
        f"cert trusted : {'yes' if env.get('cert') else 'no'}",
        f"driver installed: {'yes' if driver.get('installed') else 'no'}",
        f"driver running  : {'yes' if driver.get('running') else 'no'}",
        f"test signing    : {'on' if driver.get('testSigning') else 'off'}",
        f"secure boot     : {'on' if driver.get('secureBoot') else 'off'}",
        f"administrator   : {'yes' if driver.get('admin') else 'no'}",
    ]
    vm = env.get("vm") or []
    lines.append("virtual machine : " + (", ".join(vm) if vm else "not detected"))
    hits = env.get("anticheat") or []
    lines.append("anti-cheat      : " + (", ".join(f"{h['name']}({h['kind']})" for h in hits) if hits else "none"))
    return lines


if __name__ == "__main__":
    info = environment(Path(__file__).resolve().parents[2])
    for line in report_lines(info):
        print(line)
