r"""Elevated helper: trust HFRCore's self-signed certificate and load the driver.

Started by hfrcore.enable_ring0() through ShellExecuteW("runas"), or manually
from an elevated prompt:

    python setup_elevated.py --root D:\HFRCraft --out %TEMP%\hfr-setup.json

It only touches the certificate stores, the test-signing flag and the HFRCore
service; it never loads the driver at boot and never changes Secure Boot.
"""
from __future__ import annotations

import argparse
import json
import subprocess
from pathlib import Path

CERT_THUMBPRINT = "5B5C6FA27711696E35B08923EA3BA6EE444FECFE"
CREATE_NO_WINDOW = 0x08000000


def run(cmd: list[str], timeout: float = 120.0) -> tuple[int, str]:
    """Run one console program; never raise, return (exit code, output)."""
    try:
        proc = subprocess.run(
            cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            creationflags=CREATE_NO_WINDOW, timeout=timeout,
        )
        return proc.returncode, proc.stdout.decode("utf-8", "replace")
    except Exception as exc:  # pragma: no cover - defensive
        return 127, f"{type(exc).__name__}: {exc}"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", required=True, help="HFRCraft install directory")
    ap.add_argument("--out", required=True, help="JSON result written here")
    args = ap.parse_args()
    root = Path(args.root)
    cert = root / "hfrcore" / "cert" / "HFRCoreTest.cer"
    driver = root / "hfrcore" / "bin" / "HFRCore.sys"
    res: dict = {
        "cert": False, "testSigning": False, "reboot": False,
        "secureBoot": False, "installed": False, "driverRunning": False,
        "errors": [], "steps": [],
    }

    def step(name: str, code: int, out: str) -> None:
        res["steps"].append({"name": name, "code": code,
                             "out": [l for l in (out or "").strip().splitlines() if l][-3:]})
        if code != 0:
            res["errors"].append(f"{name}: exit {code}")

    code, out = run(["reg", "query",
                     r"HKLM\SYSTEM\CurrentControlSet\Control\SecureBoot\State",
                     "/v", "UEFISecureBootEnabled"])
    res["secureBoot"] = "0x1" in out.replace(" ", "")

    if cert.is_file():
        code, out = run(["certutil", "-addstore", "-f", "Root", str(cert)])
        step("cert-root", code, out)
        code, out = run(["certutil", "-addstore", "-f", "TrustedPublisher", str(cert)])
        step("cert-publisher", code, out)
        code, out = run(["certutil", "-store", "Root", CERT_THUMBPRINT])
        res["cert"] = code == 0 and "CN=HFRCoreTest" in out
    else:
        res["errors"].append(f"certificate missing: {cert}")

    code, out = run(["bcdedit", "/enum", "{current}"])
    signed = any(l.strip().lower().startswith("testsigning") and "yes" in l.lower()
                 for l in (out or "").splitlines())
    if signed:
        res["testSigning"] = True
    elif res["secureBoot"]:
        res["errors"].append("secure boot is on: disable Secure Boot before using a self-signed driver")
    else:
        code, out = run(["bcdedit", "/set", "testsigning", "on"])
        step("testsigning", code, out)
        res["testSigning"] = code == 0
        res["reboot"] = code == 0

    if driver.is_file():
        code, out = run(["sc", "query", "HFRCore"])
        if code != 0:
            code, out = run([
                "sc", "create", "HFRCore", "type=", "kernel", "start=", "demand",
                "binPath=", str(driver), "DisplayName=", "HFRCore dynamic analysis driver",
            ])
            step("sc-create", code, out)
        code, out = run(["sc", "start", "HFRCore"])
        step("sc-start", code, out)
        res["installed"] = True
        code, out = run(["sc", "query", "HFRCore"])
        res["driverRunning"] = "RUNNING" in (out or "").upper()
    else:
        res["errors"].append(f"driver missing: {driver}")

    res["ok"] = bool(res["cert"] and res["driverRunning"])
    Path(args.out).write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
    return 0 if res["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
