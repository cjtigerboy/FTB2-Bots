"""Save a PPSSPP state for the hidden-desktop instance and keep a named copy.

Posts the "Save State" menu command to the PPSSPP window on the ftb2-bots desktop
(no focus needed), waits for the new .ppst in our memstick, copies it to
work\\re\\capture\\states\\<name>.ppst. Load later with launch_instance.py --state <name>.

  python save_state.py <name> [instance]
"""
import ctypes, ctypes.wintypes as wt, shutil, sys, time
from pathlib import Path

WORK = Path(__file__).resolve().parents[3]
STATE_DIR = WORK / "tools" / "ppsspp" / "memstick" / "PSP" / "PPSSPP_STATE"
OUT = WORK / "re" / "capture" / "states"
u32 = ctypes.WinDLL("user32", use_last_error=True)
WNDENUMPROC = ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
WM_COMMAND, ID_FILE_QUICKSAVESTATE = 0x111, 40034  # Windows/resource.h, PPSSPP v1.20.4


def find_window(pids=None):
    u32.OpenDesktopW.restype = wt.HANDLE
    hd = u32.OpenDesktopW("ftb2-bots", 0, False, 0x0001 | 0x0040)  # READOBJECTS | ENUMERATE
    found = []
    def cb(h, _):
        cls = ctypes.create_unicode_buffer(64)
        u32.GetClassNameW(h, cls, 64)
        pid = wt.DWORD(); u32.GetWindowThreadProcessId(h, ctypes.byref(pid))
        if cls.value == "PPSSPPWnd" and (not pids or pid.value in pids):
            found.append(h)
        return True
    u32.EnumDesktopWindows(hd, WNDENUMPROC(cb), 0)
    return found[0] if found else None


def main():
    name = sys.argv[1]
    inst = int(sys.argv[2]) if len(sys.argv) > 2 else 1
    pidfile = WORK / "tools" / "ppsspp" / "logs" / f"instance-{inst}.pid"
    pids = {int(x) for x in pidfile.read_text().split()} if pidfile.exists() else None
    global STATE_DIR
    if inst > 1:
        STATE_DIR = WORK / "tools" / f"ppsspp-{inst}" / "memstick" / "PSP" / "PPSSPP_STATE"
    h = find_window(pids)
    if not h:
        sys.exit("PPSSPP window not found on the ftb2-bots desktop")
    before = {p: p.stat().st_mtime for p in STATE_DIR.glob("*.ppst")} if STATE_DIR.exists() else {}
    t0 = time.time()
    u32.PostMessageW(h, WM_COMMAND, ID_FILE_QUICKSAVESTATE, 0)  # File > Save State (current slot)
    for _ in range(100):
        time.sleep(0.2)
        if STATE_DIR.exists():
            new = [p for p in STATE_DIR.glob("*.ppst") if p.stat().st_mtime > before.get(p, 0) and p.stat().st_mtime >= t0 - 1]
            if new:
                time.sleep(1.0)  # let the write finish
                OUT.mkdir(parents=True, exist_ok=True)
                dst = OUT / f"{name}.ppst"
                shutil.copy2(new[0], dst)
                print(f"saved {dst} ({dst.stat().st_size} bytes) from {new[0].name}")
                return
    sys.exit("no new state file appeared (hotkey not received?)")


if __name__ == "__main__":
    main()
