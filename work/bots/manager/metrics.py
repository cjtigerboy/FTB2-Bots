"""CPU and memory of this process, and how smoothly the bot loop runs.

Windows: GetProcessTimes / K32GetProcessMemoryInfo through ctypes (no installs).
Elsewhere: time.process_time and resource.getrusage.
"""

import os
import sys
import time

if sys.platform == "win32":
    import ctypes
    from ctypes import wintypes

    class _PMC(ctypes.Structure):
        _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD),
                    ("PeakWorkingSetSize", ctypes.c_size_t), ("WorkingSetSize", ctypes.c_size_t),
                    ("QuotaPeakPagedPoolUsage", ctypes.c_size_t), ("QuotaPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t), ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                    ("PagefileUsage", ctypes.c_size_t), ("PeakPagefileUsage", ctypes.c_size_t),
                    ("PrivateUsage", ctypes.c_size_t)]

    class _MEMSTAT(ctypes.Structure):
        _fields_ = [("dwLength", wintypes.DWORD), ("dwMemoryLoad", wintypes.DWORD),
                    ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                    ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                    ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                    ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]

    _k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _k32.GetCurrentProcess.restype = wintypes.HANDLE
    _k32.K32GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.POINTER(_PMC), wintypes.DWORD]

    def memory_mb():
        """(working set MB, private bytes MB) of this process."""
        pmc = _PMC()
        pmc.cb = ctypes.sizeof(_PMC)
        _k32.K32GetProcessMemoryInfo(_k32.GetCurrentProcess(), ctypes.byref(pmc), pmc.cb)
        return pmc.WorkingSetSize / 2 ** 20, pmc.PrivateUsage / 2 ** 20

    def free_ram_gb():
        m = _MEMSTAT()
        m.dwLength = ctypes.sizeof(_MEMSTAT)
        _k32.GlobalMemoryStatusEx(ctypes.byref(m))
        return m.ullAvailPhys / 2 ** 30
else:
    def memory_mb():
        try:
            import resource
            rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0
        except Exception:
            rss = 0.0
        return rss, rss

    def free_ram_gb():
        try:
            return os.sysconf("SC_AVPHYS_PAGES") * os.sysconf("SC_PAGE_SIZE") / 2 ** 30
        except (ValueError, OSError, AttributeError):
            return float("nan")


def cpu_count():
    return os.cpu_count() or 1


class LoopStats:
    """Per-window CPU % (of one core) and loop pass times."""

    def __init__(self):
        self.reset()

    def reset(self):
        self.t0 = time.perf_counter()
        self.c0 = time.process_time()
        self.passes = []

    def pass_time(self, seconds):
        self.passes.append(seconds)

    def snapshot(self):
        wall = max(1e-6, time.perf_counter() - self.t0)
        cpu = time.process_time() - self.c0
        ws, priv = memory_mb()
        p = sorted(self.passes) or [0.0]
        return {
            "wall_s": round(wall, 2),
            "cpu_pct_one_core": round(100.0 * cpu / wall, 1),
            "cpu_pct_machine": round(100.0 * cpu / wall / cpu_count(), 2),
            "working_set_mb": round(ws, 1),
            "private_mb": round(priv, 1),
            "loop_passes": len(self.passes),
            "pass_p50_ms": round(1000 * p[len(p) // 2], 2),
            "pass_p95_ms": round(1000 * p[min(len(p) - 1, int(len(p) * 0.95))], 2),
            "pass_max_ms": round(1000 * p[-1], 2),
        }


def go_easy(cores=2, idle=False):
    """Run this process, and everything it starts from now on, at below-normal (or idle)
    priority on the last `cores` logical processors, so tests stay out of the way of whatever
    the person at the PC is doing. Windows only; returns the affinity mask used (0 if not set)."""
    if sys.platform != "win32":
        return 0
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.GetCurrentProcess.restype = wintypes.HANDLE
    k.SetPriorityClass.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    k.SetProcessAffinityMask.argtypes = [wintypes.HANDLE, ctypes.c_size_t]
    me = k.GetCurrentProcess()
    k.SetPriorityClass(me, 0x00000040 if idle else 0x00004000)       # IDLE / BELOW_NORMAL priority class
    n = cpu_count()
    if not cores or cores >= n:
        return (1 << n) - 1                         # spread over every core, just at low priority
    cores = max(1, min(cores, n))
    mask = ((1 << cores) - 1) << (n - cores)
    return mask if k.SetProcessAffinityMask(me, mask) else 0
