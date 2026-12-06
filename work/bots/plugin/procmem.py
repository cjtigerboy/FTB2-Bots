"""Game memory without the debugger (FTB363): read and write the package PPSSPP's own process
memory, the way speedrun autosplitters and memory viewers do.

Why: in PPSSPP 1.20.4 every debugger memory.read / memory.write (LockMemoryAndCPU in
Core/Debugger/WebSocket/MemorySubscriber.cpp) waits for the CPU, breaks it, waits until it is
idle, and resumes it afterwards. Each request stops the emulated game for a moment, and on a busy PC
even 0.2 requests a second cost about 3 % game speed (B3.1 cards, 2026-11-18). Reading the
process's memory touches nothing in the emulator.

Windows: the package PPSSPP is found by its exe path (never by window title alone). Its main
window (class PPSSPPWnd) of that same process answers WM_APP+0x3118 with Memory::base
(lParam 0 = low half, 1 = high half), WM_APP+0x3119 with "a game is running" and
WM_APP+0x311A with the game id, 4 characters per wParam. PSP address A is then at base + A,
and ReadProcessMemory / WriteProcessMemory reach it. The process is opened with read rights
only unless writes are asked for.
Linux (cloud test rigs): PPSSPP's PSP RAM mapping found in /proc/<pid>/maps, read through
its /dev/shm file when it has one (no ptrace rights needed), else /proc/<pid>/mem.

    mem = attach(exe_path, writable=False)     # None when anything does not match: callers stay off
    mem.read(addr, size) -> bytes; mem.write(addr, data); mem.alive(); mem.close()

Failures while attached raise MemoryGone (a DebuggerGone, so the host's reconnect path applies).
"""
import os
import struct
import sys

from plugin.dbg import DebuggerGone

GAME_ID = "UCUS98645"
RAM_LO, RAM_HI = 0x08000000, 0x0A000000          # what may be read or written: PSP user memory only
WM_APP = 0x8000
WM_GET_BASE, WM_GET_STATE, WM_GET_GAMEID = WM_APP + 0x3118, WM_APP + 0x3119, WM_APP + 0x311A


class MemoryGone(DebuggerGone):
    pass


def _check(addr, size):
    if not (RAM_LO <= addr and addr + size <= RAM_HI and size >= 0):
        raise ValueError("outside PSP user memory: 0x%08x+%d" % (addr, size))


# ---------------------------------------------------------------------------------- Windows
class _WinMem:
    def __init__(self, k32, handle, pid, hwnd, base, writable):
        self.k32, self.handle, self.pid, self.hwnd, self.base, self.writable = k32, handle, pid, hwnd, base, writable

    def read(self, addr, size):
        import ctypes
        _check(addr, size)
        buf = ctypes.create_string_buffer(size)
        got = ctypes.c_size_t()
        ok = self.k32.ReadProcessMemory(self.handle, ctypes.c_void_p(self.base + addr), buf, size, ctypes.byref(got))
        if not ok or got.value != size:
            raise MemoryGone("ReadProcessMemory failed at 0x%08x" % addr)
        return buf.raw

    def write(self, addr, data):
        import ctypes
        if not self.writable:
            raise PermissionError("opened read-only")
        _check(addr, len(data))
        done = ctypes.c_size_t()
        ok = self.k32.WriteProcessMemory(self.handle, ctypes.c_void_p(self.base + addr), bytes(data), len(data),
                                         ctypes.byref(done))
        if not ok or done.value != len(data):
            raise MemoryGone("WriteProcessMemory failed at 0x%08x" % addr)

    def in_game(self):
        return _send(self.hwnd, WM_GET_STATE, 0, 0) == 1

    def alive(self):
        import ctypes
        code = ctypes.c_ulong()
        return bool(self.k32.GetExitCodeProcess(self.handle, ctypes.byref(code))) and code.value == 259

    def close(self):
        if self.handle:
            self.k32.CloseHandle(self.handle)
            self.handle = None


def _send(hwnd, msg, wparam, lparam):
    import ctypes
    from ctypes import wintypes as w
    out = ctypes.c_size_t()
    u32 = ctypes.windll.user32
    u32.SendMessageTimeoutW.argtypes = [w.HWND, w.UINT, w.WPARAM, w.LPARAM, w.UINT, w.UINT,
                                        ctypes.POINTER(ctypes.c_size_t)]
    if not u32.SendMessageTimeoutW(hwnd, msg, wparam, lparam, 0x0002, 1000, ctypes.byref(out)):  # abort if hung
        return None
    return out.value & 0xFFFFFFFF


def _win_pids(exe_path):
    """PIDs of running processes whose image is exactly exe_path."""
    import ctypes
    from ctypes import wintypes as w
    k32 = ctypes.windll.kernel32
    want = os.path.normcase(os.path.abspath(str(exe_path)))

    class PE(ctypes.Structure):
        _fields_ = [("dwSize", w.DWORD), ("cntUsage", w.DWORD), ("th32ProcessID", w.DWORD),
                    ("th32DefaultHeapID", ctypes.c_size_t), ("th32ModuleID", w.DWORD), ("cntThreads", w.DWORD),
                    ("th32ParentProcessID", w.DWORD), ("pcPriClassBase", ctypes.c_long), ("dwFlags", w.DWORD),
                    ("szExeFile", ctypes.c_wchar * 260)]
    k32.CreateToolhelp32Snapshot.restype = w.HANDLE
    k32.OpenProcess.restype = w.HANDLE
    snap = k32.CreateToolhelp32Snapshot(0x2, 0)
    out = []
    try:
        e = PE()
        e.dwSize = ctypes.sizeof(PE)
        ok = k32.Process32FirstW(snap, ctypes.byref(e))
        while ok:
            if e.szExeFile.lower() == os.path.basename(want).lower():
                h = k32.OpenProcess(0x1000, False, e.th32ProcessID)          # query limited information
                if h:
                    buf = ctypes.create_unicode_buffer(1024)
                    n = w.DWORD(1024)
                    if k32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(n)) \
                            and os.path.normcase(os.path.abspath(buf.value)) == want:
                        out.append(e.th32ProcessID)
                    k32.CloseHandle(h)
            ok = k32.Process32NextW(snap, ctypes.byref(e))
    finally:
        k32.CloseHandle(snap)
    return out


def _win_main_window(pid):
    import ctypes
    from ctypes import wintypes as w
    u32 = ctypes.windll.user32
    found = []
    proto = ctypes.WINFUNCTYPE(ctypes.c_bool, w.HWND, w.LPARAM)

    def each(hwnd, _):
        p = w.DWORD()
        u32.GetWindowThreadProcessId(hwnd, ctypes.byref(p))
        if p.value == pid:
            cls = ctypes.create_unicode_buffer(64)
            u32.GetClassNameW(hwnd, cls, 64)
            if cls.value == "PPSSPPWnd":
                found.append(hwnd)
        return True
    u32.EnumWindows(proto(each), 0)
    return found[0] if found else None


def _attach_windows(exe_path, writable):
    import ctypes
    k32 = ctypes.windll.kernel32
    k32.OpenProcess.restype = ctypes.c_void_p
    k32.ReadProcessMemory.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t,
                                      ctypes.POINTER(ctypes.c_size_t)]
    k32.WriteProcessMemory.argtypes = k32.ReadProcessMemory.argtypes
    k32.GetExitCodeProcess.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_ulong)]
    k32.CloseHandle.argtypes = [ctypes.c_void_p]
    pids = _win_pids(exe_path)
    if len(pids) != 1:                               # none, or two package PPSSPPs: do not guess
        return None
    pid = pids[0]
    hwnd = _win_main_window(pid)
    if hwnd is None or _send(hwnd, WM_GET_STATE, 0, 0) != 1:
        return None
    gid = b"".join(struct.pack("<I", _send(hwnd, WM_GET_GAMEID, i, 0) or 0) for i in range(4))
    if not gid.split(b"\0", 1)[0].decode("ascii", "replace").startswith(GAME_ID):
        return None
    lo, hi = _send(hwnd, WM_GET_BASE, 0, 0), _send(hwnd, WM_GET_BASE, 0, 1)
    if not lo and not hi:
        return None
    base = ((hi or 0) << 32) | (lo or 0)
    rights = 0x0010 | 0x1000 | 0x00100000            # VM read, query limited information, synchronize
    if writable:
        rights |= 0x0020 | 0x0008                    # VM write, VM operation
    handle = k32.OpenProcess(rights, False, pid)
    if not handle:
        return None
    mem = _WinMem(k32, handle, pid, hwnd, base, writable)
    try:
        mem.read(0x08804000, 4)
    except (MemoryGone, ValueError):
        mem.close()
        return None
    return mem


# ---------------------------------------------------------------------------------- Linux
PRX_MARK = (0x08807A00, bytes.fromhex("e0ffbd27d008043c"))   # first words of the game's code (UCUS98645 v1.00)


class _ProcMem:
    """Linux: the RAM file itself when PPSSPP maps a /dev/shm file (plain file access, no ptrace
    rights needed), else /proc/<pid>/mem (needs ptrace rights over the process)."""

    def __init__(self, pid, base, writable, path=None, offset=0):
        self.pid, self.base, self.writable = pid, base, writable
        self.offset = offset                         # file offset of PSP address RAM_LO
        self.path = path
        if path:
            self.fh = open(path, "r+b" if writable else "rb", buffering=0)
        else:
            self.fh = open("/proc/%d/mem" % pid, "r+b" if writable else "rb", buffering=0)

    def _at(self, addr):
        return self.offset + (addr - RAM_LO) if self.path else self.base + addr

    def read(self, addr, size):
        _check(addr, size)
        try:
            self.fh.seek(self._at(addr))
            b = self.fh.read(size)
        except OSError as e:
            raise MemoryGone(str(e))
        if len(b) != size:
            raise MemoryGone("short read")
        return b

    def write(self, addr, data):
        if not self.writable:
            raise PermissionError("opened read-only")
        _check(addr, len(data))
        try:
            self.fh.seek(self._at(addr))
            self.fh.write(bytes(data))
        except OSError as e:
            raise MemoryGone(str(e))

    def in_game(self):
        try:
            return self.read(PRX_MARK[0], len(PRX_MARK[1])) == PRX_MARK[1]
        except MemoryGone:
            return False

    def alive(self):
        return os.path.exists("/proc/%d" % self.pid)

    def close(self):
        if self.fh:
            self.fh.close()
            self.fh = None


last_why = ""                                        # why the last attach() gave None (for the host's log)


def _attach_linux(exe_path, writable, pid=None):
    global last_why
    want = os.path.realpath(str(exe_path))
    pids = []
    for p in ([pid] if pid else [int(x) for x in os.listdir("/proc") if x.isdigit()]):
        try:
            if os.path.realpath("/proc/%d/exe" % p) == want:
                pids.append(p)
        except OSError:
            continue
    if len(pids) != 1:
        last_why = "%d processes run %s (need exactly one; pass pid)" % (len(pids), want)
        return None
    p = pids[0]
    found = []                                       # (address, size, file offset, path)
    try:
        for line in open("/proc/%d/maps" % p):
            parts = line.split(None, 5)
            lo, hi = [int(x, 16) for x in parts[0].split("-")]
            name = parts[5].strip() if len(parts) > 5 else ""
            if lo & 0xFFFFFFFF == RAM_LO and hi - lo >= 0x1800000 and "rw" in parts[1]:
                found.append((lo, hi - lo, int(parts[2], 16), name))
    except (OSError, ValueError, IndexError) as e:
        last_why = "cannot read /proc/%d/maps: %r" % (p, e)
        return None
    if not found:
        last_why = "no PSP RAM mapping in /proc/%d/maps" % p
        return None
    lo, size, off, name = min(found)
    base = lo - RAM_LO
    tries = []
    if name.startswith("/dev/shm/") and not name.endswith("(deleted)"):
        tries.append((name, off))
    tries.append((None, 0))
    for path, offset in tries:
        try:
            mem = _ProcMem(p, base, writable, path, offset)
        except OSError as e:
            last_why = "cannot open %s: %r" % (path or "/proc/%d/mem" % p, e)
            continue
        if mem.in_game():
            last_why = ""
            return mem
        try:
            got = mem.read(PRX_MARK[0], len(PRX_MARK[1])).hex()
        except MemoryGone as e:
            got = repr(e)
        last_why = "game check failed via %s (0x%08x reads %s)" % (path or "/proc/%d/mem" % p, PRX_MARK[0], got)
        mem.close()
    return None


def attach(exe_path, writable=False, pid=None):
    """The package PPSSPP's memory, or None when anything does not match (callers stay off;
    last_why says what did not match)."""
    global last_why
    last_why = ""
    try:
        if sys.platform == "win32":
            return _attach_windows(exe_path, writable)
        return _attach_linux(exe_path, writable, pid)
    except Exception as e:                           # noqa: BLE001  fail safe: off
        last_why = "attach failed: %r" % (e,)
        return None
