"""Windows process plumbing for the launcher: no orphans, one launcher, plain error boxes.

hold_children(): the launcher puts itself in a job object that kills every process in it when
the last handle closes. Everything started afterwards (PPSSPP, and PPSSPP's own restart after
a graphics fallback) is in the job, so nothing outlives the launcher, even if it is ended
from Task Manager.
"""

import ctypes
import ctypes.wintypes as w
import sys

WIN = sys.platform == "win32"
if WIN:
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    u32 = ctypes.WinDLL("user32", use_last_error=True)


class _IoCounters(ctypes.Structure):
    _fields_ = [(n, ctypes.c_ulonglong) for n in
                ("ReadOps", "WriteOps", "OtherOps", "ReadBytes", "WriteBytes", "OtherBytes")]


class _BasicLimits(ctypes.Structure):
    _fields_ = [("PerProcessUserTimeLimit", ctypes.c_longlong), ("PerJobUserTimeLimit", ctypes.c_longlong),
                ("LimitFlags", w.DWORD), ("MinimumWorkingSetSize", ctypes.c_size_t),
                ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", w.DWORD),
                ("Affinity", ctypes.c_size_t), ("PriorityClass", w.DWORD), ("SchedulingClass", w.DWORD)]


class _ExtendedLimits(ctypes.Structure):
    _fields_ = [("Basic", _BasicLimits), ("Io", _IoCounters), ("ProcessMemoryLimit", ctypes.c_size_t),
                ("JobMemoryLimit", ctypes.c_size_t), ("PeakProcessMemoryUsed", ctypes.c_size_t),
                ("PeakJobMemoryUsed", ctypes.c_size_t)]


def hold_children():
    """Create the kill-on-close job and join it. Keep the returned handle for the launcher's life."""
    if not WIN:
        return None
    k32.CreateJobObjectW.restype = w.HANDLE
    k32.GetCurrentProcess.restype = w.HANDLE
    k32.SetInformationJobObject.argtypes = [w.HANDLE, ctypes.c_int, ctypes.c_void_p, w.DWORD]
    k32.AssignProcessToJobObject.argtypes = [w.HANDLE, w.HANDLE]
    job = k32.CreateJobObjectW(None, None)
    if not job:
        raise ctypes.WinError(ctypes.get_last_error())
    info = _ExtendedLimits()
    info.Basic.LimitFlags = 0x2000                      # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
    if not k32.SetInformationJobObject(job, 9, ctypes.byref(info), ctypes.sizeof(info)):
        raise ctypes.WinError(ctypes.get_last_error())
    if not k32.AssignProcessToJobObject(job, k32.GetCurrentProcess()):
        raise ctypes.WinError(ctypes.get_last_error())
    return job


def single_instance(name="Local\\ftb2-bots-launcher"):
    """A named mutex. Returns its handle, or None when another launcher already holds it."""
    if not WIN:
        return object()
    k32.CreateMutexW.restype = w.HANDLE
    handle = k32.CreateMutexW(None, False, name)
    if not handle or ctypes.get_last_error() == 183:    # ERROR_ALREADY_EXISTS
        return None
    return handle


TITLE = "FTB2 Bots"          # FTB270: "FTB2 Bots B1" once main() has read the build name


def build_title(root):
    """The launcher's title with the build's name (app\build.json "batch", B1, B2, B3.1 ...)
    when the package has one: "FTB2 Bots B1". Plain "FTB2 Bots" without it."""
    import json
    import re
    try:
        batch = str(json.loads((root / "app" / "build.json").read_text(encoding="utf-8")).get("batch") or "")
    except (OSError, ValueError, AttributeError):
        batch = ""
    return "FTB2 Bots %s" % batch if re.fullmatch(r"B\d+(\.\d+)*", batch) else "FTB2 Bots"


def message(text, title=None):
    """One plain message box (the launcher has no window of its own)."""
    title = title or TITLE
    if WIN:
        u32.MessageBoxW(None, text, title, 0x40 | 0x10000)   # information icon, set foreground
    else:
        print(text)


class _ProcessEntry(ctypes.Structure):
    _fields_ = [("dwSize", w.DWORD), ("cntUsage", w.DWORD), ("th32ProcessID", w.DWORD),
                ("th32DefaultHeapID", ctypes.c_size_t), ("th32ModuleID", w.DWORD), ("cntThreads", w.DWORD),
                ("th32ParentProcessID", w.DWORD), ("pcPriClassBase", ctypes.c_long), ("dwFlags", w.DWORD),
                ("szExeFile", ctypes.c_wchar * 260)]


def processes_named(*names):
    """[(pid, full image path or '')] of running processes with one of these exe names."""
    if not WIN:
        return []
    wanted = {n.lower() for n in names}
    k32.CreateToolhelp32Snapshot.restype = w.HANDLE
    k32.OpenProcess.restype = w.HANDLE
    snap = k32.CreateToolhelp32Snapshot(0x2, 0)
    out = []
    entry = _ProcessEntry()
    entry.dwSize = ctypes.sizeof(entry)
    ok = k32.Process32FirstW(w.HANDLE(snap), ctypes.byref(entry))
    while ok:
        if entry.szExeFile.lower() in wanted:
            path = ""
            h = k32.OpenProcess(0x1000, False, entry.th32ProcessID)      # QUERY_LIMITED_INFORMATION
            if h:
                buf = ctypes.create_unicode_buffer(1024)
                size = w.DWORD(1024)
                if k32.QueryFullProcessImageNameW(w.HANDLE(h), 0, buf, ctypes.byref(size)):
                    path = buf.value
                k32.CloseHandle(w.HANDLE(h))
            out.append((entry.th32ProcessID, path))
        ok = k32.Process32NextW(w.HANDLE(snap), ctypes.byref(entry))
    k32.CloseHandle(w.HANDLE(snap))
    return out


def free_ram_gb():
    if not WIN:
        return 99.0

    class _Mem(ctypes.Structure):
        _fields_ = [("dwLength", w.DWORD), ("dwMemoryLoad", w.DWORD)] + \
                   [(n, ctypes.c_ulonglong) for n in ("tp", "ap", "tf", "af", "tv", "av", "ae")]
    m = _Mem()
    m.dwLength = ctypes.sizeof(m)
    k32.GlobalMemoryStatusEx(ctypes.byref(m))
    return m.ap / 2 ** 30


def keep_awake(on=True):
    """Hold off sleep while a session runs (this process only, no system setting)."""
    if WIN:
        k32.SetThreadExecutionState(0x80000000 | (0x1 | 0x2 if on else 0))
