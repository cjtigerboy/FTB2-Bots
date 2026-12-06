"""Focus-safe launcher for the portable bot PPSSPP.

Starts PPSSPP with SW_SHOWMINNOACTIVE, keeps every top-level window of our process
(and of any copy PPSSPP relaunches itself as) minimized without activation, and checks
that the foreground window never changes. On any dialog or focus change it kills only
its own PIDs and exits non-zero. Runs until --seconds elapse or the stop file appears.

  python launch_instance.py --instance 1 [--iso path] [--seconds 0] [--check-only]
"""
import argparse, ctypes, ctypes.wintypes as wt, json, os, subprocess, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pathlib import Path

WORK = Path(__file__).resolve().parents[3]
PP = WORK / "tools" / "ppsspp"
EXE = PP / "PPSSPPWindows64.exe"
LOGS = PP / "logs"
MIN_FREE_GB = 1.0  # watchdog: close our instance if free RAM drops below this


class MEMSTAT(ctypes.Structure):
    _fields_ = [("dwLength", wt.DWORD), ("dwMemoryLoad", wt.DWORD), ("ullTotalPhys", ctypes.c_ulonglong),
                ("ullAvailPhys", ctypes.c_ulonglong), ("ullTotalPageFile", ctypes.c_ulonglong),
                ("ullAvailPageFile", ctypes.c_ulonglong), ("ullTotalVirtual", ctypes.c_ulonglong),
                ("ullAvailVirtual", ctypes.c_ulonglong), ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]


LAST_READ = {}     # raw values of the last reading (logged with a close)


def free_gb(call=None):
    """Free physical memory in GB, or None when the reading failed: a failed GlobalMemoryStatusEx
    left the structure empty and read as 0.00 GB, which closed the 14:36 start (FTB152)."""
    m = MEMSTAT(); m.dwLength = ctypes.sizeof(m)
    ok = (call or ctypes.windll.kernel32.GlobalMemoryStatusEx)(ctypes.byref(m))
    LAST_READ.clear()
    LAST_READ.update(ok=int(bool(ok)), length=m.dwLength, total=m.ullTotalPhys, avail=m.ullAvailPhys,
                     load=m.dwMemoryLoad)
    if not ok or m.dwLength != ctypes.sizeof(m) or m.ullTotalPhys == 0:
        return None
    return m.ullAvailPhys / 2**30


class LowMemory:
    """The low-memory rule: close only after CONFIRM valid readings under the floor in a row,
    at least GAP_S apart. A failed reading (None) or a zero reading counts for nothing."""
    CONFIRM = 2
    GAP_S = 3.0

    def __init__(self, floor, read=free_gb, clock=time.time):
        self.floor, self.read, self.clock = floor, read, clock
        self.low = []           # (time, GB, raw) of the readings under the floor in a row

    def check(self):
        """True when the instance should close now."""
        gb = self.read()
        raw = dict(LAST_READ)
        if gb is None or gb <= 0.0:
            return False
        if gb >= self.floor:
            self.low = []
            return False
        now = self.clock()
        if not self.low or now - self.low[-1][0] >= self.GAP_S:
            self.low.append((now, gb, raw))
        return len(self.low) >= self.CONFIRM

if sys.platform == "win32":                       # importable elsewhere (the cloud test machines)
    u32 = ctypes.WinDLL("user32", use_last_error=True)
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.OpenProcess.restype = wt.HANDLE
    k32.GetExitCodeProcess.argtypes = (wt.HANDLE, ctypes.POINTER(wt.DWORD))
    k32.CloseHandle.argtypes = (wt.HANDLE,)
else:
    u32 = k32 = None
SW_SHOWMINNOACTIVE = 7
STARTF_USESHOWWINDOW = 1
CREATE_NEW_PROCESS_GROUP = 0x200


class STARTUPINFO(ctypes.Structure):
    _fields_ = [("cb", wt.DWORD), ("lpReserved", wt.LPWSTR), ("lpDesktop", wt.LPWSTR), ("lpTitle", wt.LPWSTR),
                ("dwX", wt.DWORD), ("dwY", wt.DWORD), ("dwXSize", wt.DWORD), ("dwYSize", wt.DWORD),
                ("dwXCountChars", wt.DWORD), ("dwYCountChars", wt.DWORD), ("dwFillAttribute", wt.DWORD),
                ("dwFlags", wt.DWORD), ("wShowWindow", wt.WORD), ("cbReserved2", wt.WORD),
                ("lpReserved2", ctypes.c_void_p), ("hStdInput", wt.HANDLE), ("hStdOutput", wt.HANDLE),
                ("hStdError", wt.HANDLE)]


class PROCESS_INFORMATION(ctypes.Structure):
    _fields_ = [("hProcess", wt.HANDLE), ("hThread", wt.HANDLE), ("dwProcessId", wt.DWORD), ("dwThreadId", wt.DWORD)]


WNDENUMPROC = ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)


HDESK = None  # set when running on the hidden desktop


def windows_of(pids):
    out = []
    def cb(h, _):
        pid = wt.DWORD()
        u32.GetWindowThreadProcessId(h, ctypes.byref(pid))
        if pid.value in pids:
            cls = ctypes.create_unicode_buffer(128)
            u32.GetClassNameW(h, cls, 128)
            title = ctypes.create_unicode_buffer(256)
            u32.GetWindowTextW(h, title, 256)
            out.append((h, pid.value, cls.value, title.value, bool(u32.IsWindowVisible(h)), bool(u32.IsIconic(h))))
        return True
    if HDESK:
        u32.EnumDesktopWindows(HDESK, WNDENUMPROC(cb), 0)
    else:
        u32.EnumWindows(WNDENUMPROC(cb), 0)
    return out


def our_pids(root_pid):
    """root pid plus PPSSPP processes it started (PPSSPP relaunches itself after a backend
    failure). Never other copies: the user may be running a visible window of the same exe."""
    pids = {root_pid}
    try:
        r = subprocess.run(["powershell", "-NoProfile", "-Command",
                            "Get-CimInstance Win32_Process -Filter \"Name='PPSSPPWindows64.exe'\" | "
                            "Select-Object ProcessId,ParentProcessId,ExecutablePath | ConvertTo-Json"],
                           capture_output=True, text=True, timeout=20)
        data = json.loads(r.stdout or "[]")
        for p in data if isinstance(data, list) else [data]:
            if p and p.get("ExecutablePath") and Path(p["ExecutablePath"]).resolve() == EXE.resolve()                     and int(p.get("ParentProcessId") or 0) in pids:
                pids.add(int(p["ProcessId"]))
    except Exception:
        pass
    return pids


def kill(pids, log):
    """Close our PPSSPP gracefully first (WM_CLOSE lets it release its instance slot in
    shared memory; a hard kill leaves a stale slot and the next instance gets a higher
    127.0.0.N address), then force anything still alive after 8 s."""
    for h, pid, cls, title, vis, icon in windows_of(pids):
        if cls == "PPSSPPWnd":
            u32.PostMessageW(h, 0x0010, 0, 0)  # WM_CLOSE
            log(f"asked pid {pid} to close")
    end = time.time() + 8
    while time.time() < end and any(alive(p) for p in pids):
        time.sleep(0.25)
    for pid in pids:
        if alive(pid):
            subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True)
            log(f"killed pid {pid}")
        else:
            log(f"pid {pid} closed")


def alive(pid):
    h = k32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not h:
        return False
    code = wt.DWORD()
    k32.GetExitCodeProcess(h, ctypes.byref(code))
    k32.CloseHandle(h)
    return code.value == 259  # STILL_ACTIVE


def dns_locked(ini_path):
    """Our instances must never resolve a real game server (offline safety check)."""
    try:
        lines = {l.split("=", 1)[0].strip(): l.split("=", 1)[1].strip()
                 for l in Path(ini_path).read_text(encoding="ascii", errors="replace").splitlines() if "=" in l}
    except OSError:
        return False
    return lines.get("InfrastructureAutoDNS") == "False" and lines.get("PrimaryDNSServer") == "127.0.0.1"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--instance", type=int, default=1)
    ap.add_argument("--iso", default=str(WORK / "iso" / "FTB2.iso"))
    ap.add_argument("--seconds", type=float, default=0, help="0 = run until stop file")
    ap.add_argument("--check-only", action="store_true", help="launch, verify focus for 20 s, close")
    ap.add_argument("--visible-desktop", action="store_true",
                    help="launch on the user's desktop (minimized) instead of the hidden desktop")
    ap.add_argument("--ppsspp-dir", default=None, help="PPSSPP copy to run (default tools/ppsspp; instance 2 uses tools/ppsspp-2)")
    a = ap.parse_args()
    global HDESK, EXE
    pdir = Path(a.ppsspp_dir) if a.ppsspp_dir else (WORK / "tools" / ("ppsspp" if a.instance == 1 else f"ppsspp-{a.instance}"))
    if not (pdir / "PPSSPPWindows64.exe").exists():
        pdir = PP
    EXE = pdir / "PPSSPPWindows64.exe"

    LOGS.mkdir(exist_ok=True)
    n = a.instance
    ini_path = PP / 'instances' / f'instance-{n}.ini'
    if not dns_locked(ini_path):
        print(f"refusing to start: {ini_path} must set InfrastructureAutoDNS = False and PrimaryDNSServer = 127.0.0.1")
        sys.exit(6)
    report = LOGS / f"launch-{n}.log"
    stopfile = LOGS / f"instance-{n}.stop"
    pidfile = LOGS / f"instance-{n}.pid"
    stopfile.unlink(missing_ok=True)
    rf = report.open("w")
    def log(s):
        line = f"{time.strftime('%H:%M:%S')} {s}"
        rf.write(line + "\n"); rf.flush()

    args = [str(EXE), f"--appendconfig={PP / 'instances' / f'instance-{n}.ini'}", "--windowed",
            f"--log={LOGS / f'instance-{n}.log'}", a.iso]
    cmd = subprocess.list2cmdline(args)
    si = STARTUPINFO(); si.cb = ctypes.sizeof(si)
    si.dwFlags = STARTF_USESHOWWINDOW; si.wShowWindow = SW_SHOWMINNOACTIVE
    if not a.visible_desktop:
        # separate desktop in the same window station: never shown, can't take input focus
        u32.CreateDesktopW.restype = wt.HANDLE
        HDESK = u32.CreateDesktopW("ftb2-bots", None, None, 0, 0x10000000, None)  # GENERIC_ALL
        if not HDESK:
            log(f"CreateDesktop failed {ctypes.get_last_error()}"); sys.exit(1)
        si.lpDesktop = "WinSta0\\ftb2-bots"
        log("using hidden desktop WinSta0\\ftb2-bots")
    pi = PROCESS_INFORMATION()
    fg0 = u32.GetForegroundWindow()
    log(f"foreground before launch: {fg0:#x}")
    ok = k32.CreateProcessW(None, ctypes.create_unicode_buffer(cmd), None, None, False, CREATE_NEW_PROCESS_GROUP,
                            None, str(EXE.parent), ctypes.byref(si), ctypes.byref(pi))
    if not ok:
        log(f"CreateProcess failed {ctypes.get_last_error()}"); sys.exit(1)
    root = pi.dwProcessId
    pidfile.write_text(str(root))
    log(f"started pid {root}: {cmd}")

    import logcap
    logcap.watch(LOGS / f'instance-{n}.log', lambda: alive(root))
    t0 = time.time()
    checkpoints = [1, 5, 15]
    pids = {root}
    last_scan = 0
    lowmem = LowMemory(MIN_FREE_GB)
    status = 0
    limit = 20 if a.check_only else a.seconds
    try:
        while True:
            el = time.time() - t0
            if time.time() - last_scan > 3 and lowmem.check():
                log("LOW RAM %s -> closing our instance" % "; ".join(
                    "%.2f GB free (raw %s)" % (gb, raw) for _, gb, raw in lowmem.low))
                status = 5; raise SystemExit
            if time.time() - last_scan > 3:
                pids = our_pids(root); last_scan = time.time()
                pidfile.write_text(" ".join(map(str, sorted(pids))))
            for h, pid, cls, title, vis, icon in windows_of(pids):
                if cls == "#32770":  # dialog box: never let one sit on screen
                    log(f"DIALOG from pid {pid}: '{title}' -> killing our processes")
                    status = 3; raise SystemExit
                if HDESK:
                    # hidden desktop: nobody can see it, keep the main window restored so the
                    # renderer has a real backbuffer (screenshots fail on a minimized window)
                    if cls == "PPSSPPWnd" and icon:
                        u32.ShowWindow(h, 4)  # SW_SHOWNOACTIVATE
                        log(f"restored main window {h:#x} on hidden desktop")
                elif vis and not icon:
                    u32.ShowWindow(h, SW_SHOWMINNOACTIVE)
                    log(f"re-minimized window {h:#x} pid {pid} '{title}'")
            fg = u32.GetForegroundWindow()
            fgpid = wt.DWORD(); u32.GetWindowThreadProcessId(fg, ctypes.byref(fgpid))
            if fgpid.value in pids:
                log(f"FOCUS TAKEN by our pid {fgpid.value} at {el:.1f}s -> killing")
                status = 4; raise SystemExit
            if checkpoints and el >= checkpoints[0]:
                log(f"check {checkpoints.pop(0)}s: foreground {fg:#x} (pid {fgpid.value}) "
                    f"{'unchanged' if fg == fg0 else 'changed by another app'}; our windows: "
                    f"{[(hex(w[0]), w[2], 'visible' if w[4] else 'hidden', 'min' if w[5] else 'normal') for w in windows_of(pids)]}")
            if not any(alive(p) for p in pids):
                log("our process exited"); break
            if stopfile.exists() or (limit and el > limit):
                log("stop requested"); break
            time.sleep(0.1)
    except SystemExit:
        pass
    finally:
        if status or a.check_only or stopfile.exists() or (limit and time.time() - t0 > limit):
            kill(our_pids(root), log)
            pidfile.unlink(missing_ok=True)
        log(f"exit status {status}")
        rf.close()
    sys.exit(status)


if __name__ == "__main__":
    main()
