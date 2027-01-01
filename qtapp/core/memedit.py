r"""HFRCore live-memory backend: regions, typed read/write, freeze, asm helpers.

Qt-free, standard library only. Two transport paths:
  * ring3 - OpenProcess + ReadProcessMemory / WriteProcessMemory / VirtualQueryEx /
            VirtualProtectEx from the bundled Python process.
  * ring0 - \\.\HFRCore (HFRCore.sys) through DeviceIoControl:
            READ  fn 0x803, WRITE fn 0x805 (METHOD_BUFFERED, FILE_ANY_ACCESS).

Freezing happens here, not in the kernel: every frozen address gets one daemon
thread that re-writes its bytes every intervalMs until it is released or the
session is closed. Nothing in this module launches, injects into or debugs a
process by itself; the caller supplies a live pid.
"""
from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import re
import struct
import subprocess
import tempfile
import threading
import time
from pathlib import Path
from typing import Any

DRIVER_PATH = r"\\.\HFRCore"
GENERIC_READ = 0x80000000
GENERIC_WRITE = 0x40000000
FILE_SHARE_READ = 0x00000001
FILE_SHARE_WRITE = 0x00000002
OPEN_EXISTING = 3
INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value

MEM_COMMIT = 0x1000
MEM_PRIVATE = 0x20000
MEM_MAPPED = 0x40000
MEM_IMAGE = 0x1000000

PAGE_NOACCESS = 0x01
PAGE_READONLY = 0x02
PAGE_READWRITE = 0x04
PAGE_WRITECOPY = 0x08
PAGE_EXECUTE = 0x10
PAGE_EXECUTE_READ = 0x20
PAGE_EXECUTE_READWRITE = 0x40
PAGE_EXECUTE_WRITECOPY = 0x80
PAGE_GUARD = 0x100
PAGE_NOCACHE = 0x200
PAGE_WRITECOMBINE = 0x400

PROCESS_VM_READ = 0x0010
PROCESS_VM_WRITE = 0x0020
PROCESS_VM_OPERATION = 0x0008
PROCESS_QUERY_INFORMATION = 0x0400

MAX_RW = 1024 * 1024
HFRO_FN_READ = 0x803
HFRO_FN_WRITE = 0x805
CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
USER_LIMIT = 0x00007FFFFFFF0000


class MemEditError(Exception):
    """Raised for any memory operation that could not be completed."""


def _ctl(fn: int) -> int:
    return (0x22 << 16) | ((fn & 0xFFF) << 2)


def _winerr(code: int | None = None) -> str:
    c = ctypes.get_last_error() if code is None else int(code)
    try:
        text = ctypes.FormatError(c).strip()
    except Exception:
        text = "Windows error"
    return "%s (WinError %d)" % (text or "Windows error", c)


_k32 = ctypes.WinDLL("kernel32", use_last_error=True)
_k32.OpenProcess.argtypes = [wt.DWORD, wt.BOOL, wt.DWORD]
_k32.OpenProcess.restype = wt.HANDLE
_k32.CloseHandle.argtypes = [wt.HANDLE]
_k32.CloseHandle.restype = wt.BOOL
_k32.CreateFileW.argtypes = [wt.LPCWSTR, wt.DWORD, wt.DWORD, ctypes.c_void_p, wt.DWORD, wt.DWORD, wt.HANDLE]
_k32.CreateFileW.restype = wt.HANDLE
_k32.DeviceIoControl.argtypes = [wt.HANDLE, wt.DWORD, ctypes.c_void_p, wt.DWORD, ctypes.c_void_p, wt.DWORD, ctypes.POINTER(wt.DWORD), ctypes.c_void_p]
_k32.DeviceIoControl.restype = wt.BOOL
_k32.ReadProcessMemory.argtypes = [wt.HANDLE, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t, ctypes.POINTER(ctypes.c_size_t)]
_k32.ReadProcessMemory.restype = wt.BOOL
_k32.WriteProcessMemory.argtypes = [wt.HANDLE, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t, ctypes.POINTER(ctypes.c_size_t)]
_k32.WriteProcessMemory.restype = wt.BOOL
_k32.VirtualQueryEx.argtypes = [wt.HANDLE, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t]
_k32.VirtualQueryEx.restype = ctypes.c_size_t
_k32.VirtualProtectEx.argtypes = [wt.HANDLE, ctypes.c_void_p, ctypes.c_size_t, wt.DWORD, ctypes.POINTER(wt.DWORD)]
_k32.VirtualProtectEx.restype = wt.BOOL


class _MBI(ctypes.Structure):
    _fields_ = [
        ("BaseAddress", ctypes.c_void_p),
        ("AllocationBase", ctypes.c_void_p),
        ("AllocationProtect", wt.DWORD),
        ("PartitionId", wt.WORD),
        ("RegionSize", ctypes.c_size_t),
        ("State", wt.DWORD),
        ("Protect", wt.DWORD),
        ("Type", wt.DWORD),
    ]


_k32.VirtualQueryEx.argtypes = [wt.HANDLE, ctypes.c_void_p, ctypes.POINTER(_MBI), ctypes.c_size_t]


# ----------------------------------------------------------------- value types
SCALARS: dict[str, str] = {
    "int8": "<b", "uint8": "<B",
    "int16": "<h", "uint16": "<H",
    "int32": "<i", "uint32": "<I",
    "int64": "<q", "uint64": "<Q",
    "float32": "<f", "float64": "<d",
}
VALUE_TYPES = ["uint8", "int8", "uint16", "int16", "uint32", "int32",
               "uint64", "int64", "float32", "float64", "hex", "utf8", "utf16le"]


def parse_value(kind: str, text: str) -> bytes:
    """Encode a user-typed value as the little-endian bytes to write."""
    k = str(kind or "").strip().lower()
    s = "" if text is None else str(text)
    if k in SCALARS:
        fmt = SCALARS[k]
        try:
            v = float(s.strip()) if fmt[-1] in "fd" else int(s.strip(), 0)
            return struct.pack(fmt, v)
        except (ValueError, struct.error, OverflowError) as exc:
            raise MemEditError("invalid %s value: %s (%s)" % (k, s, exc)) from None
    if k in ("hex", "bytes"):
        cleaned = re.sub(r"0[xX]", "", s)
        cleaned = re.sub(r"[\s,;:\-_]+", "", cleaned)
        if not cleaned:
            raise MemEditError("no hex bytes given")
        if len(cleaned) % 2:
            raise MemEditError("hex needs an even number of digits")
        try:
            return bytes.fromhex(cleaned)
        except ValueError:
            raise MemEditError("invalid hex bytes") from None
    if k in ("utf8", "string"):
        return s.encode("utf-8")
    if k in ("utf16le", "utf16", "wstring"):
        return s.encode("utf-16-le")
    raise MemEditError("unknown value type: " + k)


def parse_address(value: Any) -> int:
    """Accept a hex address (with/without 0x, spaces or 64-bit grouping)."""
    if isinstance(value, bool):
        raise MemEditError("invalid address")
    if isinstance(value, int):
        addr = int(value)
    else:
        s = str(value or "").strip().replace("_", "").replace(" ", "")
        if not s:
            raise MemEditError("address is empty")
        if s.lower().startswith("0x"):
            s = s[2:]
        elif s.lower().endswith("h"):
            s = s[:-1]
        try:
            addr = int(s, 16)
        except ValueError:
            raise MemEditError("invalid address: " + str(value)) from None
    if addr <= 0 or addr >= USER_LIMIT:
        raise MemEditError("address outside user-mode range: 0x%X" % (addr & 0xFFFFFFFFFFFFFFFF))
    return addr


class ScanCancelled(Exception):
    """Raised when a memory scan is cancelled by the user."""


def parse_scan_pattern(kind: str, text: str) -> dict[str, Any]:
    """Build a byte pattern (+ optional bit mask) for a brute-force memory scan.

    Scalar kinds (uint32, float64, ...) search for the exact little-endian
    encoding aligned to their element size. hex/bytes/pattern/aob additionally
    accept wildcards: ?? (whole byte), ?F / F? (one nibble), e.g. 48 8B ?? ??.
    utf8/utf16le search the encoded text with alignment 1 / 2.
    """
    k = str(kind or "").strip().lower()
    if k in ("hex", "bytes", "pattern", "aob"):
        s = re.sub(r"0[xX]", "", "" if text is None else str(text))
        s = re.sub(r"[\s,;:\-_]+", "", s)
        if not s:
            raise MemEditError("scan pattern is empty")
        if len(s) % 2:
            raise MemEditError("a byte pattern needs two hex digits per byte (use ?? for a wildcard byte)")
        pat = bytearray()
        msk = bytearray()
        wild = 0
        for i in range(0, len(s), 2):
            b = 0
            m = 0
            for ch in s[i:i + 2]:
                b <<= 4
                m <<= 4
                if ch == "?":
                    continue
                if ch not in "0123456789abcdefABCDEF":
                    raise MemEditError("invalid character in scan pattern: " + ch)
                b |= int(ch, 16)
                m |= 0xF
            if m == 0:
                wild += 1
            pat.append(b & 0xFF)
            msk.append(m & 0xFF)
        if wild == len(pat):
            raise MemEditError("scan pattern is all wildcards")
        exact = all(v == 0xFF for v in msk)
        return {"kind": k, "pattern": bytes(pat), "mask": None if exact else bytes(msk),
                "alignment": 1, "size": len(pat), "scalar": False}
    raw = parse_value(k, text)
    if not raw:
        raise MemEditError("scan value is empty")
    align = len(raw) if k in SCALARS else (2 if k in ("utf16le", "utf16", "wstring") else 1)
    return {"kind": k, "pattern": raw, "mask": None, "alignment": align,
            "size": len(raw), "scalar": k in SCALARS}


def format_value(kind: str, data: bytes) -> str:
    """Human-readable rendering of bytes read at a scanned address."""
    k = str(kind or "").strip().lower()
    if k in SCALARS and len(data) == struct.calcsize(SCALARS[k]):
        try:
            v = struct.unpack(SCALARS[k], data)[0]
            return ("%g" % v) if isinstance(v, float) else str(v)
        except struct.error:
            pass
    if k in ("utf8", "string"):
        return data.decode("utf-8", errors="replace")
    if k in ("utf16le", "utf16", "wstring"):
        return data.decode("utf-16-le", errors="replace")
    if k in ("hex", "bytes", "pattern", "aob") and data:
        return " ".join("%02X" % b for b in data)
    return data.hex()


def hexdump(data: bytes, base: int, width: int = 16) -> str:
    lines = []
    for i in range(0, len(data), width):
        chunk = data[i:i + width]
        hx = " ".join("%02X" % b for b in chunk)
        asc = "".join(chr(b) if 32 <= b < 127 else "." for b in chunk)
        lines.append("%016X  %-*s  %s" % (base + i, width * 3 - 1, hx, asc))
    return "\n".join(lines)


def _protect_name(prot: int) -> str:
    base = prot & 0xFF
    names = {
        PAGE_NOACCESS: "NOACCESS", PAGE_READONLY: "R", PAGE_READWRITE: "RW",
        PAGE_WRITECOPY: "WC", PAGE_EXECUTE: "X", PAGE_EXECUTE_READ: "RX",
        PAGE_EXECUTE_READWRITE: "RWX", PAGE_EXECUTE_WRITECOPY: "XWC",
    }
    name = names.get(base, "0x%X" % base)
    if prot & PAGE_GUARD:
        name += "|GUARD"
    if prot & PAGE_NOCACHE:
        name += "|NOCACHE"
    if prot & PAGE_WRITECOMBINE:
        name += "|WC"
    return name


def _base_protect(prot: int) -> int:
    return prot & 0xFF


def _readable(prot: int) -> bool:
    if prot & PAGE_GUARD:
        return False
    return _base_protect(prot) in (PAGE_READONLY, PAGE_READWRITE, PAGE_WRITECOPY,
                                   PAGE_EXECUTE_READ, PAGE_EXECUTE_READWRITE, PAGE_EXECUTE_WRITECOPY)


def _writable(prot: int) -> bool:
    if prot & PAGE_GUARD:
        return False
    return _base_protect(prot) in (PAGE_READWRITE, PAGE_WRITECOPY,
                                   PAGE_EXECUTE_READWRITE, PAGE_EXECUTE_WRITECOPY)


# ------------------------------------------------------------- assembler tools
def _find_rizin(root: str | Path, name: str) -> str | None:
    base = Path(root) / "engines" / "rizin" / "bin"
    for cand in (base / name, base / (name + ".exe")):
        if cand.is_file():
            return str(cand)
    return None


def _run_tool(cmd: list[str], timeout: float = 40.0) -> tuple[int, str]:
    try:
        proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                              timeout=timeout, creationflags=CREATE_NO_WINDOW)
        return proc.returncode, proc.stdout.decode("utf-8", errors="replace")
    except FileNotFoundError:
        return 127, "not found: " + cmd[0]
    except subprocess.TimeoutExpired:
        return 124, "timed out after %.0fs" % timeout
    except OSError as exc:
        return 126, "%s: %s" % (type(exc).__name__, exc)


def _tmp_raw(data: bytes) -> str:
    with tempfile.NamedTemporaryFile(prefix="hfr-mem-", suffix=".bin", delete=False) as fh:
        fh.write(data)
        return fh.name


_ADDR_LINE = re.compile(r"^(\s*)0x([0-9a-fA-F]+)(.*)$")


def disassemble(root: str | Path, data: bytes, base: int = 0, count: int = 48,
                bits: int = 64, arch: str = "x86") -> dict[str, Any]:
    """Disassemble raw bytes with the bundled Rizin; addresses are rebased."""
    rizin = _find_rizin(root, "rizin")
    if not rizin:
        return {"ok": False, "text": "", "error": "rizin not found under engines/rizin/bin"}
    if not data:
        return {"ok": False, "text": "", "error": "no bytes to disassemble"}
    try:
        count = max(1, min(int(count or 48), 4000))
        bits = 64 if int(bits) == 64 else 32
    except (TypeError, ValueError):
        count, bits = 48, 64
    tmp = ""
    try:
        tmp = _tmp_raw(data)
        script = "e scr.color=0; e asm.bytes=true; pd %d" % count
        code, out = _run_tool([rizin, "-q", "-a", str(arch), "-b", str(bits), "-c", script, "-c", "q", tmp])
        text = (out or "").strip("\r\n")
        if code != 0 and not text.strip():
            return {"ok": False, "text": "", "error": text.strip() or "rizin exited with %d" % code}
        if base:
            fixed = []
            for line in text.splitlines():
                m = _ADDR_LINE.match(line)
                if m:
                    off = int(m.group(2), 16)
                    line = "%s0x%08X%s" % (m.group(1), (base + off) & 0xFFFFFFFFFFFFFFFF, m.group(3))
                fixed.append(line)
            text = "\n".join(fixed)
        ok = bool(text.strip())
        return {"ok": ok, "text": text, "error": "" if ok else "rizin produced no instructions"}
    finally:
        if tmp:
            try:
                Path(tmp).unlink()
            except OSError:
                pass


def assemble(root: str | Path, text: str, bits: int = 64, arch: str = "x86") -> dict[str, Any]:
    """Assemble one or more instructions (Rizin syntax, ; separated) into bytes."""
    rzasm = _find_rizin(root, "rz-asm")
    if not rzasm:
        return {"ok": False, "hex": "", "bytes": b"", "size": 0, "error": "rz-asm not found under engines/rizin/bin"}
    src = (text or "").strip()
    if not src:
        return {"ok": False, "hex": "", "bytes": b"", "size": 0, "error": "assembly text is empty"}
    try:
        bits = 64 if int(bits) == 64 else 32
    except (TypeError, ValueError):
        bits = 64
    code, out = _run_tool([rzasm, "-a", str(arch), "-b", str(bits), src], timeout=20.0)
    clean = re.sub(r"\s+", "", out or "")
    if code != 0 or not clean or not re.fullmatch(r"(?:[0-9a-fA-F]{2})+", clean):
        return {"ok": False, "hex": "", "bytes": b"", "size": 0,
                "error": (out or "").strip()[:400] or "assembler produced no bytes"}
    raw = bytes.fromhex(clean)
    return {"ok": True, "hex": raw.hex(), "bytes": raw, "size": len(raw), "error": ""}


def decompile(root: str | Path, data: bytes, base: int = 0, bits: int = 64,
              arch: str = "x86", timeout: float = 60.0) -> dict[str, Any]:
    """Quick pseudo-C for the function starting at the first byte (Rizin pdc).

    For real decompilation of whole images use the normal pipeline (ILSpy /
    RetDec / Ghidra / angr) on a dumped image; this is the instant view.
    """
    rizin = _find_rizin(root, "rizin")
    if not rizin:
        return {"ok": False, "text": "", "error": "rizin not found under engines/rizin/bin"}
    if not data:
        return {"ok": False, "text": "", "error": "no bytes to decompile"}
    try:
        bits = 64 if int(bits) == 64 else 32
    except (TypeError, ValueError):
        bits = 64
    tmp = ""
    try:
        tmp = _tmp_raw(data)
        script = "e scr.color=0; af; pdc"
        code, out = _run_tool([rizin, "-q", "-a", str(arch), "-b", str(bits), "-c", script, "-c", "q", tmp], timeout=timeout)
        text = (out or "").strip("\r\n")
        ok = bool(text.strip()) and code in (0, 124) and "Cannot" not in text[:120]
        header = "; pseudo-C @ 0x%X (%d bytes sampled)\n" % (base, len(data))
        return {"ok": bool(text.strip()), "text": header + text, "error": "" if text.strip() else "rizin pdc produced nothing"}
    finally:
        if tmp:
            try:
                Path(tmp).unlink()
            except OSError:
                pass


# --------------------------------------------------------------------- session
class MemorySession:
    """One attached process: read / write / freeze / query memory regions."""

    def __init__(self, pid: int, root: str | Path, *, use_driver: bool = False) -> None:
        self.pid = int(pid)
        self.root = str(root)
        self._lock = threading.RLock()
        self._closed = False
        self._dev: Any = None
        self._proc: Any = None
        self.driver = False
        self.driver_error = ""
        self.open_error = ""
        self._freezes: dict[int, dict[str, Any]] = {}
        self._next_freeze = 1
        if use_driver:
            try:
                h = _k32.CreateFileW(DRIVER_PATH, GENERIC_READ | GENERIC_WRITE,
                                     FILE_SHARE_READ | FILE_SHARE_WRITE, None, OPEN_EXISTING, 0, None)
                if not h or h == INVALID_HANDLE_VALUE:
                    self.driver_error = _winerr()
                else:
                    # Only use the ring0 path when the driver speaks the write
                    # interface (PING version >= 1.1); an older read-only driver
                    # would accept READ but reject WRITE, so fall back to ring3.
                    v = (wt.DWORD * 2)()
                    got = wt.DWORD(0)
                    okp = _k32.DeviceIoControl(h, _ctl(0x800), None, 0, ctypes.cast(v, ctypes.c_void_p), 8, ctypes.byref(got), None)
                    if okp and int(v[0]) == 0x48524631 and int(v[1]) >= 0x00010001:
                        self._dev = h
                        self.driver = True
                    else:
                        self.driver_error = "HFRCore.sys lacks the write interface (ping version 0x%X); rebuild and reinstall the driver - using ring3" % int(v[1])
                        _k32.CloseHandle(h)
            except Exception as exc:
                self.driver_error = "%s: %s" % (type(exc).__name__, exc)
        try:
            h = _k32.OpenProcess(PROCESS_VM_READ | PROCESS_VM_WRITE | PROCESS_VM_OPERATION | PROCESS_QUERY_INFORMATION, False, self.pid)
            if not h:
                self.open_error = _winerr()
            else:
                self._proc = h
        except Exception as exc:
            self.open_error = "%s: %s" % (type(exc).__name__, exc)

    # ---- handles ---------------------------------------------------------
    @property
    def attached(self) -> bool:
        return (not self._closed) and (self._dev is not None or self._proc is not None)

    def _require_open(self) -> None:
        if self._closed:
            raise MemEditError("memory session is closed")
        if self._dev is None and self._proc is None:
            raise MemEditError("no handle to process %d: %s" % (self.pid, self.open_error or self.driver_error or "ring0 unavailable"))

    # ---- raw transport ---------------------------------------------------
    def _driver_read(self, addr: int, size: int) -> bytes:
        out = bytearray()
        done = 0
        while done < size:
            chunk = min(MAX_RW, size - done)
            req = struct.pack("<IIQII", self.pid, 0, addr + done, chunk, 0)
            inbuf = ctypes.create_string_buffer(req, len(req))
            outbuf = ctypes.create_string_buffer(chunk)
            got = wt.DWORD(0)
            ok = _k32.DeviceIoControl(self._dev, _ctl(HFRO_FN_READ),
                                      ctypes.cast(inbuf, ctypes.c_void_p), len(req),
                                      ctypes.cast(outbuf, ctypes.c_void_p), chunk,
                                      ctypes.byref(got), None)
            if not ok or got.value == 0:
                raise MemEditError("ring0 read failed at 0x%X: %s" % (addr + done, _winerr()))
            out.extend(outbuf.raw[:got.value])
            done += int(got.value)
            if got.value < chunk:
                break
        return bytes(out)

    def _ring3_read(self, addr: int, size: int) -> bytes:
        h = self._proc
        buf = ctypes.create_string_buffer(size)
        got = ctypes.c_size_t(0)
        ok = _k32.ReadProcessMemory(h, ctypes.c_void_p(addr), ctypes.cast(buf, ctypes.c_void_p), size, ctypes.byref(got))
        if not ok:
            raise MemEditError("ReadProcessMemory(0x%X, %d) failed: %s" % (addr, size, _winerr()))
        return buf.raw[:got.value]

    def _driver_write(self, addr: int, data: bytes) -> None:
        done = 0
        size = len(data)
        while done < size:
            chunk = data[done:done + MAX_RW]
            req = struct.pack("<IIQII", self.pid, 0, addr + done, len(chunk), 0)
            inbuf = ctypes.create_string_buffer(req + chunk, len(req) + len(chunk))
            got = wt.DWORD(0)
            ok = _k32.DeviceIoControl(self._dev, _ctl(HFRO_FN_WRITE),
                                      ctypes.cast(inbuf, ctypes.c_void_p), len(req) + len(chunk),
                                      None, 0, ctypes.byref(got), None)
            if not ok:
                raise MemEditError("ring0 write failed at 0x%X: %s" % (addr + done, _winerr()))
            done += len(chunk)

    def _ring3_write(self, addr: int, data: bytes) -> None:
        h = self._proc
        size = len(data)
        buf = ctypes.create_string_buffer(data, size)
        got = ctypes.c_size_t(0)
        ok = _k32.WriteProcessMemory(h, ctypes.c_void_p(addr), ctypes.cast(buf, ctypes.c_void_p), size, ctypes.byref(got))
        if ok and int(got.value) == size:
            return
        err = ctypes.get_last_error()
        old = wt.DWORD(0)
        flipped = _k32.VirtualProtectEx(h, ctypes.c_void_p(addr), size, PAGE_EXECUTE_READWRITE, ctypes.byref(old))
        if not flipped:
            raise MemEditError("WriteProcessMemory(0x%X, %d) failed: %s" % (addr, size, _winerr(err)))
        got = ctypes.c_size_t(0)
        ok = _k32.WriteProcessMemory(h, ctypes.c_void_p(addr), ctypes.cast(buf, ctypes.c_void_p), size, ctypes.byref(got))
        err2 = ctypes.get_last_error()
        ignored = wt.DWORD(0)
        _k32.VirtualProtectEx(h, ctypes.c_void_p(addr), size, old.value, ctypes.byref(ignored))
        if not ok or int(got.value) != size:
            raise MemEditError("WriteProcessMemory(0x%X, %d) failed after unprotect: %s" % (addr, size, _winerr(err2)))

    # ---- public memory API ----------------------------------------------
    def read(self, addr: int, size: int) -> bytes:
        addr = int(addr)
        size = int(size)
        if addr <= 0 or addr >= USER_LIMIT:
            raise MemEditError("address outside user-mode range: 0x%X" % (addr & 0xFFFFFFFFFFFFFFFF))
        if size <= 0:
            raise MemEditError("read size must be positive")
        if size > 16 * 1024 * 1024:
            raise MemEditError("read size is limited to 16 MB")
        with self._lock:
            self._require_open()
            if self._dev is not None:
                return self._driver_read(addr, size)
            return self._ring3_read(addr, size)

    def write(self, addr: int, data: bytes, *, protect: bool = True) -> int:
        addr = int(addr)
        if isinstance(data, str):
            data = bytes.fromhex(data)
        data = bytes(data or b"")
        if addr <= 0 or addr >= USER_LIMIT or addr + len(data) > USER_LIMIT:
            raise MemEditError("address outside user-mode range: 0x%X" % (addr & 0xFFFFFFFFFFFFFFFF))
        if not data:
            raise MemEditError("nothing to write")
        if len(data) > 16 * 1024 * 1024:
            raise MemEditError("write size is limited to 16 MB")
        with self._lock:
            self._require_open()
            if self._dev is not None:
                self._driver_write(addr, data)
            else:
                self._ring3_write(addr, data)
            return len(data)

    def regions(self, max_regions: int = 20000) -> list[dict[str, Any]]:
        """Committed memory regions of the target (needs a ring3 handle)."""
        with self._lock:
            self._require_open()
            h = self._proc
        if h is None:
            raise MemEditError("region list needs a ring3 process handle: " + (self.open_error or "OpenProcess failed (ring0 read/write by address still works)"))
        out: list[dict[str, Any]] = []
        addr = 0
        mbi = _MBI()
        size_mbi = ctypes.sizeof(_MBI)
        while addr < USER_LIMIT and len(out) < max_regions:
            res = _k32.VirtualQueryEx(h, ctypes.c_void_p(addr), ctypes.byref(mbi), size_mbi)
            if not res:
                break
            base = int(mbi.BaseAddress or 0)
            size = int(mbi.RegionSize or 0)
            if size <= 0:
                break
            if mbi.State == MEM_COMMIT:
                prot = int(mbi.Protect or 0)
                typ = {MEM_IMAGE: "image", MEM_MAPPED: "mapped", MEM_PRIVATE: "private"}.get(int(mbi.Type), "other")
                out.append({
                    "base": base, "size": size, "protect": prot, "protectName": _protect_name(prot),
                    "type": typ, "readable": _readable(prot), "writable": _writable(prot),
                    "executable": _base_protect(prot) in (PAGE_EXECUTE, PAGE_EXECUTE_READ, PAGE_EXECUTE_READWRITE, PAGE_EXECUTE_WRITECOPY),
                })
            nxt = base + size
            if nxt <= addr:
                break
            addr = nxt
        return out

    # ---- brute-force scan ----------------------------------------------
    def _read_tolerant(self, addr: int, size: int) -> bytes:
        """Read a block in 64 KB pieces; unreadable pieces are zero-padded."""
        out = bytearray()
        done = 0
        step = 64 * 1024
        while done < size:
            part = min(step, size - done)
            try:
                chunk = self.read(addr + done, part)
            except Exception:
                chunk = b""
            out.extend(chunk)
            if len(chunk) < part:
                out.extend(b"\x00" * (part - len(chunk)))
            done += part
        return bytes(out)

    @staticmethod
    def _search_chunk(data: bytes, base: int, pattern: bytes, mask: bytes | None,
                      alignment: int, anchor: int, hits: list[int], max_hits: int,
                      limit: int) -> None:
        plen = len(pattern)
        n = min(len(data) - plen + 1, int(limit))
        if n <= 0:
            return
        if mask is None:
            idx = data.find(pattern)
            while idx != -1 and idx < n and len(hits) < max_hits:
                addr = base + idx
                if alignment <= 1 or addr % alignment == 0:
                    hits.append(addr)
                idx = data.find(pattern, idx + 1)
            return
        if anchor >= 0:
            ab = bytes([pattern[anchor]])
            idx = data.find(ab, anchor)
            while idx != -1 and len(hits) < max_hits:
                start = idx - anchor
                if start >= n:
                    break
                if start >= 0 and (alignment <= 1 or (base + start) % alignment == 0):
                    ok = True
                    for j in range(plen):
                        m = mask[j]
                        if m and (data[start + j] & m) != (pattern[j] & m):
                            ok = False
                            break
                    if ok:
                        hits.append(base + start)
                idx = data.find(ab, idx + 1)
            return
        # Only nibble wildcards: no full-byte anchor to jump with, check each start.
        start = 0
        while start < n and len(hits) < max_hits:
            if alignment <= 1 or (base + start) % alignment == 0:
                ok = True
                for j in range(plen):
                    m = mask[j]
                    if m and (data[start + j] & m) != (pattern[j] & m):
                        ok = False
                        break
                if ok:
                    hits.append(base + start)
            start += 1

    def scan(self, pattern: bytes, mask: bytes | None = None, alignment: int = 1, *,
             writable_only: bool = True, max_hits: int = 2000, cancel: Any = None,
             progress: Any = None, chunk_size: int = 2 * 1024 * 1024) -> dict[str, Any]:
        """Brute-force every readable (optionally writable-only) committed region.

        Reads the process in chunk_size pieces with overlap so a match crossing a
        chunk boundary is still found exactly once. Read-only image mappings are
        skipped by default (writable_only=True); pass False to include them.
        """
        pattern = bytes(pattern or b"")
        if not pattern:
            raise MemEditError("scan pattern is empty")
        if len(pattern) > 4096:
            raise MemEditError("scan pattern is limited to 4096 bytes")
        if mask is not None:
            mask = bytes(mask)
            if len(mask) != len(pattern):
                raise MemEditError("mask length must equal pattern length")
            if not any(mask):
                raise MemEditError("scan pattern is all wildcards")
        try:
            alignment = max(1, int(alignment or 1))
        except (TypeError, ValueError):
            alignment = 1
        try:
            max_hits = max(1, min(int(max_hits or 2000), 20000))
        except (TypeError, ValueError):
            max_hits = 2000
        chunk_size = max(len(pattern) + alignment, min(int(chunk_size), 8 * 1024 * 1024))
        with self._lock:
            self._require_open()
        t0 = time.time()
        regs = self.regions()
        targets = [r for r in regs if r.get("readable") and (r.get("writable") or not writable_only) and int(r.get("size") or 0) > 0]
        hits: list[int] = []
        scanned = 0
        truncated = False
        plen = len(pattern)
        overlap = plen - 1
        anchor = -1
        if mask is not None:
            for i, m in enumerate(mask):
                if m == 0xFF:
                    anchor = i
                    break
        for r in targets:
            if truncated:
                break
            rbase = int(r["base"])
            rsize = int(r["size"])
            pos = 0
            while pos < rsize:
                if cancel is not None and cancel.is_set():
                    raise ScanCancelled("scan cancelled")
                primary = min(chunk_size, rsize - pos)
                want = min(primary + overlap, rsize - pos)
                try:
                    data = self.read(rbase + pos, want)
                except Exception:
                    data = self._read_tolerant(rbase + pos, want)
                if data:
                    self._search_chunk(data, rbase + pos, pattern, mask, alignment, anchor, hits, max_hits, primary)
                    scanned += primary
                if len(hits) >= max_hits:
                    truncated = True
                if progress is not None:
                    try:
                        progress(scanned, len(hits))
                    except Exception:
                        pass
                pos += primary
                if truncated:
                    break
        return {"ok": True, "hits": hits, "count": len(hits), "truncated": truncated,
                "scanned": scanned, "seconds": round(time.time() - t0, 2), "regionCount": len(targets)}


    # ---- freeze ----------------------------------------------------------
    def freeze(self, addr: int, data: bytes, interval_ms: int = 100) -> int:
        addr = int(addr)
        if isinstance(data, str):
            data = bytes.fromhex(data)
        data = bytes(data or b"")
        if not data:
            raise MemEditError("nothing to freeze")
        if addr <= 0 or addr >= USER_LIMIT or addr + len(data) > USER_LIMIT:
            raise MemEditError("address outside user-mode range")
        try:
            interval_ms = max(10, min(int(interval_ms or 100), 60000))
        except (TypeError, ValueError):
            interval_ms = 100
        with self._lock:
            self._require_open()
            fid = self._next_freeze
            self._next_freeze += 1
            entry: dict[str, Any] = {
                "id": fid, "addr": addr, "data": data, "intervalMs": interval_ms,
                "hits": 0, "errors": 0, "lastError": "", "startedAt": time.time(),
                "stop": threading.Event(),
            }
            thread = threading.Thread(target=self._freeze_loop, args=(entry,), name="hfr-freeze-%d" % fid, daemon=True)
            entry["thread"] = thread
            self._freezes[fid] = entry
            thread.start()
            return fid

    def _freeze_loop(self, entry: dict[str, Any]) -> None:
        stop = entry["stop"]
        while not stop.is_set() and not self._closed:
            try:
                self.write(entry["addr"], entry["data"])
                entry["hits"] = int(entry["hits"]) + 1
                entry["lastError"] = ""
            except Exception as exc:
                entry["errors"] = int(entry["errors"]) + 1
                entry["lastError"] = str(exc)
                if self._closed:
                    break
            stop.wait(entry["intervalMs"] / 1000.0)

    def unfreeze(self, fid: int) -> bool:
        try:
            fid = int(fid)
        except (TypeError, ValueError):
            return False
        with self._lock:
            entry = self._freezes.pop(fid, None)
        if entry is None:
            return False
        entry["stop"].set()
        thread = entry.get("thread")
        if thread is not None and thread is not threading.current_thread():
            thread.join(timeout=1.5)
        return True

    def unfreeze_all(self) -> int:
        with self._lock:
            ids = list(self._freezes.keys())
        n = 0
        for fid in ids:
            if self.unfreeze(fid):
                n += 1
        return n

    def freeze_list(self) -> list[dict[str, Any]]:
        with self._lock:
            entries = list(self._freezes.values())
        rows = []
        for e in entries:
            t = e.get("thread")
            rows.append({
                "id": int(e["id"]), "addr": int(e["addr"]), "addrHex": "0x%X" % int(e["addr"]),
                "size": len(e["data"]), "hex": e["data"].hex(), "intervalMs": int(e["intervalMs"]),
                "hits": int(e["hits"]), "errors": int(e["errors"]), "lastError": str(e.get("lastError") or ""),
                "running": bool(t is not None and t.is_alive()), "startedAt": float(e.get("startedAt") or 0),
            })
        return rows

    # ---- lifecycle -------------------------------------------------------
    def close(self) -> None:
        try:
            self.unfreeze_all()
        except Exception:
            pass
        with self._lock:
            self._closed = True
            if self._dev is not None:
                try:
                    _k32.CloseHandle(self._dev)
                except Exception:
                    pass
                self._dev = None
            if self._proc is not None:
                try:
                    _k32.CloseHandle(self._proc)
                except Exception:
                    pass
                self._proc = None

    def __enter__(self) -> "MemorySession":
        return self

    def __exit__(self, *exc: Any) -> None:
        self.close()
