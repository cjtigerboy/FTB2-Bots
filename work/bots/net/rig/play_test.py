"""Hands-on play test: one VISIBLE window of the client test copy (tools/ppsspp-2,
profile "client"; never the user's own PPSSPP install) joined to our hidden host
(instance 1, tools/ppsspp). Logs PdpSend/PdpRecv payloads on both sides and every
controller change with epoch timestamps under work/re/capture/play-<time>/.

When the PPSSPP window is closed: stops the captures, closes the hidden host cleanly,
writes a changelog line and commits the capture folder (FTBnnn, tagged).

Started by play-test.bat next to this file.
  python play_test.py [--no-host] [--no-commit] [--seconds N]
"""
import argparse, ctypes, ctypes.wintypes as wt, json, subprocess, sys, threading, time
import logcap
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))

RIG = Path(__file__).resolve().parent
WORK = RIG.parents[2]
ROOT = WORK.parent
PP = WORK / "tools" / "ppsspp-2"
EXE = PP / "PPSSPPWindows64.exe"
HOST_LOGS = WORK / "tools" / "ppsspp" / "logs"
PY = WORK / "tools" / "venv" / "Scripts" / "python.exe"
PORT = 45003
HOST_PORT = 45001
MIN_FREE_GB = 1.0


class MEMSTAT(ctypes.Structure):
    _fields_ = [("dwLength", wt.DWORD), ("dwMemoryLoad", wt.DWORD)] + \
               [(n, ctypes.c_ulonglong) for n in ("tp", "ap", "tf", "af", "tv", "av", "ae")]


def free_gb():
    """Free physical memory in GB. A failed reading counts as plenty (FTB152: it used to read as
    0.00 GB and close the window); the rig's launcher has the two-reading rule."""
    m = MEMSTAT(); m.dwLength = ctypes.sizeof(m)
    ok = ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
    if not ok or m.tp == 0:
        return float("inf")
    return m.ap / 2**30


def write_ini():
    ini = PP / "instances" / "instance-3.ini"
    ini.parent.mkdir(exist_ok=True)
    ini.write_text(
        "[General]\r\nRemoteISOPort = %d\r\nRemoteDebuggerOnStartup = True\r\nRemoteDebuggerLocal = True\r\n"
        "PauseOnLostFocus = False\r\nCheckForNewVersion = False\r\n"
        "[Network]\r\nInfrastructureAutoDNS = False\r\nPrimaryDNSServer = 127.0.0.1\r\nAllowSavestateWhileConnected = True\r\nAdhocServerRelayMode = 2\r\n"
        "InfrastructureUsername = CLIENT\r\n[Sound]\r\nEnable = True\r\n"
        "[Control]\r\nGamepadOnlyFocused = True\r\n"
        "[Graphics]\r\nGraphicsBackend = 0 (OPENGL)\r\nSoftwareRenderer = False\r\nFullScreen = False\r\n"
        "WindowWidth = 960\r\nWindowHeight = 544\r\n" % PORT + logcap.LOG_INI, encoding="ascii")
    return ini


class HiddenProc:
    """Popen-like handle for a process started on the hidden desktop (dry runs only)."""

    def __init__(self, cmd, cwd):
        import launch_instance as li
        u32, k32 = li.u32, li.k32
        u32.CreateDesktopW.restype = wt.HANDLE
        u32.CreateDesktopW("ftb2-bots", None, None, 0, 0x10000000, None)
        si = li.STARTUPINFO(); si.cb = ctypes.sizeof(si)
        si.lpDesktop = "WinSta0\\ftb2-bots"
        pi = li.PROCESS_INFORMATION()
        line = ctypes.create_unicode_buffer(subprocess.list2cmdline(cmd))
        if not k32.CreateProcessW(None, line, None, None, False, 0, None, str(cwd), ctypes.byref(si), ctypes.byref(pi)):
            raise OSError("CreateProcess failed %d" % ctypes.get_last_error())
        self.k32, self.h, self.pid = k32, pi.hProcess, pi.dwProcessId

    def poll(self):
        return None if self.k32.WaitForSingleObject(self.h, 0) == 0x102 else 0

    def wait(self, timeout=None):
        self.k32.WaitForSingleObject(self.h, 0xFFFFFFFF if timeout is None else int(timeout * 1000))
        return self.poll()

    def terminate(self):
        self.k32.TerminateProcess(self.h, 0)


def connect(port, tries=60):
    from ppsspp_dbg import Dbg
    for _ in range(tries):
        try:
            return Dbg(port)
        except Exception:
            time.sleep(1)
    return None


def start_capture(port, out):
    return subprocess.Popen([str(PY), "-I", str(RIG / "pdp_capture.py"), "--port", str(port), "--out", str(out)])


def stop_capture(proc, out):
    if proc is None:
        return
    Path(str(out) + ".stop").touch()
    try:
        proc.wait(timeout=15)
    except Exception:
        proc.kill()


def stop_host(log):
    pidfile = HOST_LOGS / "instance-1.pid"
    if not pidfile.exists():
        return
    (HOST_LOGS / "instance-1.stop").touch()
    for _ in range(40):
        if not pidfile.exists():
            log("hidden host closed")
            return
        time.sleep(0.5)
    log("hidden host did not confirm close; its launcher kills only its own PIDs on the stop file")


def client_ready(path):
    """True once the host has received the client's PersonaState ready flag (field 8 = 2)."""
    from ftb2proto.capture import read_capture
    for _, dg in read_capture(path):
        if dg.direction != "recv":
            continue
        for m in dg.messages:
            fu = m.decoded
            if m.name == "FieldUpdate" and fu.cls == 1 and fu.obj >= 100 and dict(fu.fields).get(8) == 2:
                return True
    return False


def auto_start(host_cap_path, proc, log):
    """Host side of the game lobby: when the player presses START (ready), the hidden
    host readies too and launches the match (START, X, right, X as in the scripted run)."""
    sys.path.insert(0, str(RIG.parent))
    from ppsspp_dbg import Dbg
    started = False
    while proc.poll() is None:
        time.sleep(2)
        try:
            ready = host_cap_path.exists() and client_ready(host_cap_path)
        except Exception:
            ready = False
        if ready and not started:
            log("player is ready: host starts the match")
            d = Dbg(HOST_PORT)
            for b, wait in (("start", 3), ("cross", 3), ("right", 0.6), ("cross", 3)):
                d.press(b, 6)
                time.sleep(wait)
            d.close()
            started = True
            return


def git(*args):
    return subprocess.run(["git", *args], cwd=str(ROOT), capture_output=True, text=True)


def commit(out, minutes, stats):
    tags = git("tag", "-l", "FTB*").stdout.split()
    n = max([int(t[3:]) for t in tags if t[3:].isdigit()] or [0]) + 1
    tag = "FTB%03d" % n
    rel = out.relative_to(ROOT).as_posix()
    cl = ROOT / "docs" / "changelog.md"
    if cl.exists():
        text = cl.read_text(encoding="utf-8-sig")
        entry = ("## %s: hands-on play-test capture %s (%s)\n\n- capture: %s (client window + hidden host, %.0f min): %s.\n\n"
                 % (tag, out.name[5:], time.strftime("%Y-%m-%d"), rel.replace("/", "\\"), minutes, stats))
        cl.write_text(text.replace("# Changelog\n\n", "# Changelog\n\n" + entry, 1), encoding="utf-8-sig")
        git("add", "--", rel, "docs/changelog.md")
        r = git("commit", "-q", "-m", "%s: hands-on play-test capture" % tag, "--", rel, "docs/changelog.md")
    else:
        git("add", "--", rel)
        r = git("commit", "-q", "-m", "%s: hands-on play-test capture" % tag, "--", rel)
    if r.returncode == 0:
        git("tag", tag)
        return tag
    return "commit failed: " + (r.stderr or r.stdout).strip()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-host", action="store_true", help="do not touch the hidden host")
    ap.add_argument("--no-commit", action="store_true")
    ap.add_argument("--seconds", type=float, default=0, help="close the window after N s (dry run)")
    ap.add_argument("--hidden", action="store_true", help="dry run: client window on the hidden desktop")
    a = ap.parse_args()

    stamp = time.strftime("%Y%m%d-%H%M%S")
    out = WORK / "re" / "capture" / f"play-{stamp}"
    out.mkdir(parents=True, exist_ok=True)
    notes = (out / "session.txt").open("w")

    def log(s):
        line = "%s %s" % (time.strftime("%H:%M:%S"), s)
        print(line); notes.write(line + "\n"); notes.flush()

    if free_gb() < MIN_FREE_GB + 0.5:
        log("only %.2f GB RAM free; close something and run again" % free_gb())
        return 2
    ini = write_ini()
    host_cap = None
    host_ready = threading.Event()
    if not a.no_host:
        # never trust a host that is already running: replace it with a fresh one
        if (HOST_LOGS / "instance-1.pid").exists() or connect(HOST_PORT, tries=1) is not None:
            log("closing the previous hidden host")
            stop_host(log)
        subprocess.Popen([str(PY), "-I", str(RIG / "launch_instance.py"), "--instance", "1", "--seconds", "0"],
                         cwd=str(RIG))
        log("waiting for host... (fresh hidden host: Silent Canyon, Demolition)")
        if connect(HOST_PORT) is None:
            log("hidden host debugger did not come up; giving up")
            stop_host(log)
            return 3
        for step in (["boot", "host"], ["adhoc"], ["host"]):
            print("waiting for host... (%s)" % step[0], flush=True)
            r = subprocess.run([str(PY), "-I", str(RIG / "menus.py"), "--port", str(HOST_PORT), *step],
                               cwd=str(RIG), capture_output=True, text=True)
            if r.returncode:
                log("host menu step %s failed: %s" % (step[0], r.stderr.strip()[-200:]))
                stop_host(log)
                return 3
        log("hidden host is in its game lobby: host's Game. Opening your window.")
        host_ready.set()
    cmd = [str(EXE), f"--appendconfig={ini}", "--windowed", f"--log={out / 'ppsspp.log'}",
           str(WORK / "iso" / "FTB2.iso")]
    proc = HiddenProc(cmd, PP) if a.hidden else subprocess.Popen(cmd, cwd=str(PP))
    log(f"client window started (pid {proc.pid}), logs in {out}")
    logcap.watch(out / 'ppsspp.log', lambda: proc.poll() is None)
    t0 = time.time()
    d = connect(PORT)
    cap_out = out / "pdp-client.jsonl"
    cap = None
    nin = 0
    if d is None:
        log("debugger did not come up; play anyway, client side not logged")
    else:
        cap = start_capture(PORT, cap_out)
        log("client capture on")
        if not a.no_host:
            def host_capture():
                nonlocal host_cap
                host_ready.wait()
                if proc.poll() is None:
                    host_cap = start_capture(HOST_PORT, out / "pdp-host.jsonl")
                    log("host capture on")
                    auto_start(out / "pdp-host.jsonl", proc, log)
            threading.Thread(target=host_capture, daemon=True).start()
        with (out / "inputs.jsonl").open("w") as f:
            f.write(json.dumps({"ev": "start", "epoch": t0}) + "\n")
            while proc.poll() is None:
                if a.seconds and time.time() - t0 > a.seconds:
                    proc.terminate()
                    break
                if free_gb() < MIN_FREE_GB:
                    log("LOW RAM %.2f GB: closing the test window" % free_gb())
                    proc.terminate()
                    break
                try:
                    ev = d.events.get(timeout=0.5)
                except Exception:
                    continue
                if ev.get("event", "").startswith("input."):
                    ev["epoch"] = round(time.time(), 4)
                    ev["t"] = round(time.time() - t0, 4)
                    f.write(json.dumps(ev) + "\n"); f.flush()
                    nin += 1
        d.close()
    proc.wait()
    minutes = (time.time() - t0) / 60
    log("client window closed after %.1f min" % minutes)
    stop_capture(cap, cap_out)
    stop_capture(host_cap, out / "pdp-host.jsonl")
    if not a.no_host:
        stop_host(log)
    count = lambda p: sum(1 for _ in p.open()) if p.exists() else 0
    stats = "%d client datagrams, %d host datagrams, %d input events" % (
        count(cap_out), count(out / "pdp-host.jsonl"), nin)
    log(stats)
    notes.close()
    if not a.no_commit:
        print("commit:", commit(out, minutes, stats))
    print("Session ended. Files are in", out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
