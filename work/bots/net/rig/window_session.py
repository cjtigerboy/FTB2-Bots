"""One VISIBLE PPSSPP window of our test copies, played by hand, with logging.

  python window_session.py --role host     tools/ppsspp   (debugger 45001), title "FTB2 HOST"
  python window_session.py --role client   tools/ppsspp-2 (debugger 45003), title "FTB2 CLIENT"

Start the host window first: PPSSPP numbers instances in start order, so the host gets
127.0.0.1 and runs the local ad hoc server, the client gets 127.0.0.2.
Logs PdpSend/PdpRecv (pdp.jsonl) and every controller change (inputs.jsonl, epoch stamped)
into work/re/capture/hands-<date>/<role>/ until the window is closed. Nothing is committed
here; the session is committed once both windows are closed.
Network safety: the ini forces InfrastructureAutoDNS = False and PrimaryDNSServer = 127.0.0.1.
"""
import argparse, ctypes, ctypes.wintypes as wt, json, subprocess, sys, threading, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
from play_test import connect, start_capture, stop_capture, free_gb, WORK, PY
import logcap

ROLES = {
    "host": (WORK / "tools" / "ppsspp", 45001, "FTB2 HOST", "HOST"),
    "client": (WORK / "tools" / "ppsspp-2", 45003, "FTB2 CLIENT", "CLIENT"),
}
u32 = ctypes.WinDLL("user32", use_last_error=True)
WNDENUMPROC = ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)


def write_ini(pdir, port, user):
    ini = pdir / "instances" / "hands-window.ini"
    ini.parent.mkdir(exist_ok=True)
    ini.write_text(
        "[General]\r\nRemoteISOPort = %d\r\nRemoteDebuggerOnStartup = True\r\nRemoteDebuggerLocal = True\r\n"
        "PauseOnLostFocus = False\r\nCheckForNewVersion = False\r\n"
        "[Network]\r\nInfrastructureAutoDNS = False\r\nPrimaryDNSServer = 127.0.0.1\r\n"
        "AllowSavestateWhileConnected = True\r\nAdhocServerRelayMode = 2\r\nInfrastructureUsername = %s\r\n"
        "[Sound]\r\nEnable = True\r\n[Control]\r\nGamepadOnlyFocused = True\r\n"
        "[Graphics]\r\nGraphicsBackend = 0 (OPENGL)\r\nSoftwareRenderer = False\r\nFullScreen = False\r\n"
        % (port, user) + logcap.LOG_INI, encoding="ascii")
    return ini


def keep_title(pid, title, proc):
    """PPSSPP sets its own title when a game boots; put ours back every 2 s."""
    def cb(h, _):
        p = wt.DWORD(); u32.GetWindowThreadProcessId(h, ctypes.byref(p))
        if p.value == pid:
            buf = ctypes.create_unicode_buffer(64)
            u32.GetClassNameW(h, buf, 64)
            if buf.value == "PPSSPPWnd":
                cur = ctypes.create_unicode_buffer(256)
                u32.GetWindowTextW(h, cur, 256)
                if cur.value != title:
                    u32.SetWindowTextW(h, title)
        return True
    f = WNDENUMPROC(cb)
    while proc.poll() is None:
        u32.EnumWindows(f, 0)
        time.sleep(2)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--role", choices=sorted(ROLES), required=True)
    a = ap.parse_args()
    pdir, port, title, user = ROLES[a.role]
    out = WORK / "re" / "capture" / ("hands-" + time.strftime("%Y%m%d")) / a.role
    out.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%H%M%S")
    if free_gb() < 1.5:
        print("only %.2f GB RAM free; close something and run again" % free_gb())
        return 2
    if connect(port, tries=1) is not None:
        print("a %s window is already open (debugger port %d busy); close it first" % (a.role, port))
        return 2
    ini = write_ini(pdir, port, user)
    cmd = [str(pdir / "PPSSPPWindows64.exe"), f"--appendconfig={ini}", "--windowed",
           f"--log={out / ('ppsspp-%s.log' % stamp)}", str(WORK / "iso" / "FTB2.iso")]
    proc = subprocess.Popen(cmd, cwd=str(pdir))
    logcap.watch(out / ('ppsspp-%s.log' % stamp), lambda: proc.poll() is None)
    print("%s window started (pid %d). Logging to %s. Close the window to finish." % (title, proc.pid, out))
    threading.Thread(target=keep_title, args=(proc.pid, title, proc), daemon=True).start()
    t0 = time.time()
    d = connect(port)
    cap_out = out / ("pdp-%s.jsonl" % stamp)
    cap = None
    n = 0
    if d is None:
        print("debugger did not come up; play anyway, this window is not logged")
    else:
        cap = start_capture(port, cap_out)
        with (out / ("inputs-%s.jsonl" % stamp)).open("w") as f:
            f.write(json.dumps({"ev": "start", "epoch": t0, "role": a.role}) + "\n")
            while proc.poll() is None:
                try:
                    ev = d.events.get(timeout=0.5)
                except Exception:
                    continue
                if ev.get("event", "").startswith("input."):
                    ev["epoch"] = round(time.time(), 4)
                    ev["t"] = round(time.time() - t0, 4)
                    f.write(json.dumps(ev) + "\n"); f.flush()
                    n += 1
        d.close()
    proc.wait()
    stop_capture(cap, cap_out)
    print("%s closed after %.1f min, %d input events logged. Files in %s" % (title, (time.time() - t0) / 60, n, out))
    (out / ("done-%s.txt" % stamp)).write_text("closed %s\n" % time.strftime("%Y-%m-%d %H:%M:%S"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
