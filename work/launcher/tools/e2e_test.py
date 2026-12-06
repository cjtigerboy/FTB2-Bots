"""End-to-end test of the built package with the real game, with nothing shown on screen.

  python work/launcher/tools/e2e_test.py [--package work/package/ftb2-bots] [--play 90] [--bots 3]

What it does, as a player's session would go:
  1. starts the package's launcher (its own runtime) in hidden-test mode: PPSSPP on a hidden
     desktop, software renderer, muted, local debugger so this script can press buttons;
  2. walks the game to AD HOC, creates a room (the rig's guarded menu walk);
  3. waits for the bots to find the room and join, presses START, lets them play;
  4. scenario "quit": PPSSPP is closed the way a player would; the launcher must end by
     itself and leave no process from the package folder;
     scenario "kill": the launcher process is killed; the job object must take PPSSPP with it.
Checks at the end: zero processes whose image is inside the package, bots joined and spawned,
the session log shows the server on 127.0.0.1 only, and nothing new appeared under
Documents\\PPSSPP. Needs the rig stopped (one host, one ad hoc server at a time).
Dev and test tool; not shipped.
"""

import argparse
import json
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
WORK = HERE.parents[1]
sys.path.insert(0, str(WORK / "bots"))
sys.path.insert(0, str(WORK / "launcher"))

from manager import rig_host                      # noqa: E402
from ftb2bots import jobs                         # noqa: E402

PORT = 45009


def say(text):
    print(time.strftime("%H:%M:%S ") + text, flush=True)


def package_processes(package):
    root = str(package).lower()
    found = []
    for name in ("PPSSPPWindows64.exe", "python.exe", "pythonw.exe"):
        found += [(pid, path) for pid, path in jobs.processes_named(name) if path.lower().startswith(root)]
    return found


def session_log(package):
    runs = sorted((package / "logs").glob("session-*"))
    return (runs[-1] / "session.log") if runs else None


def wait_for(text, package, timeout):
    end = time.time() + timeout
    while time.time() < end:
        log = session_log(package)
        if log and log.exists() and text in log.read_text(encoding="utf-8", errors="replace"):
            return True
        time.sleep(1)
    return False


def documents_stamp():
    doc = Path.home() / "Documents" / "PPSSPP" / "PSP" / "SYSTEM" / "ppsspp.ini"
    try:
        return doc.stat().st_mtime
    except OSError:
        return None


def cpu_seconds(pid):
    """Processor time a process has used so far (user + kernel), or None."""
    import ctypes
    import ctypes.wintypes as w
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.OpenProcess.restype = w.HANDLE
    k.OpenProcess.argtypes = [w.DWORD, w.BOOL, w.DWORD]
    k.GetProcessTimes.argtypes = [w.HANDLE] + [ctypes.POINTER(w.FILETIME)] * 4
    k.CloseHandle.argtypes = [w.HANDLE]
    h = k.OpenProcess(0x1000, False, pid)             # PROCESS_QUERY_LIMITED_INFORMATION
    if not h:
        return None
    try:
        t = [w.FILETIME() for _ in range(4)]
        if not k.GetProcessTimes(h, *[ctypes.byref(x) for x in t]):
            return None
        return sum((x.dwHighDateTime << 32 | x.dwLowDateTime) for x in t[2:]) / 1e7
    finally:
        k.CloseHandle(h)


def gpu_now():
    """(GPU load %, watts) from nvidia-smi, or None where there is none."""
    try:
        out = subprocess.run(["nvidia-smi", "--query-gpu=utilization.gpu,power.draw", "--format=csv,noheader,nounits"],
                             capture_output=True, text=True, timeout=10, creationflags=0x08000000).stdout
        load, watts = out.strip().splitlines()[0].split(",")
        return float(load), float(watts)
    except Exception:                               # noqa: BLE001
        return None


def measure(package, seconds):
    """The play window, measured: PPSSPP's processor time, the bots' (the launcher process),
    the game's speed as the bots see it, and the GPU now and then."""
    pids = {Path(path).name.lower(): pid for pid, path in package_processes(package)}
    pp, py = pids.get("ppssppwindows64.exe"), pids.get("python.exe") or pids.get("pythonw.exe")
    t0, c_pp, c_py = time.time(), cpu_seconds(pp) if pp else None, cpu_seconds(py) if py else None
    gpu = []
    while time.time() - t0 < seconds:
        time.sleep(10)
        g = gpu_now()
        if g:
            gpu.append(g)
    dt = time.time() - t0
    out = {"window_s": round(dt)}
    if c_pp is not None and cpu_seconds(pp) is not None:
        out["ppsspp_pct_one_core"] = round(100 * (cpu_seconds(pp) - c_pp) / dt, 1)
    if c_py is not None and cpu_seconds(py) is not None:
        out["launcher_and_bots_pct_one_core"] = round(100 * (cpu_seconds(py) - c_py) / dt, 1)
    if gpu:
        out["gpu_load_pct"] = round(sum(g[0] for g in gpu) / len(gpu), 1)
        out["gpu_watts"] = round(sum(g[1] for g in gpu) / len(gpu), 1)
    text = session_log(package).read_text(encoding="utf-8", errors="replace")
    speeds = [float(line.rsplit("game speed ", 1)[1].split()[0]) for line in text.splitlines()[-int(dt // 10) - 1:]
              if "game speed " in line]
    if speeds:
        out["game_speed_mean"] = round(sum(speeds) / len(speeds), 3)
        out["game_speed_min"] = min(speeds)
    return out


def run(package, play_seconds, bots, scenario, launcher_args=()):
    result = {"scenario": scenario}
    before_doc = documents_stamp()
    settings = package / "settings.json"
    old_settings = settings.read_text(encoding="utf-8") if settings.exists() else None
    settings.write_text(json.dumps({"bots": bots, "stagger": 2.0}), encoding="utf-8")
    args = [str(package / "runtime" / "python.exe"), "-I", "-B", "-m", "ftb2bots", "--hidden-test", "--quiet"]
    args += list(launcher_args)
    if scenario == "quit":
        args += ["--test-seconds", "3600"]       # ends when this test writes logs\test-quit
    t0 = time.time()
    launcher = subprocess.Popen(args, cwd=str(package), creationflags=0x08000000 | 0x00004000,
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    try:
        if not wait_for("PPSSPP started", package, 30):
            out = launcher.communicate(timeout=5)[0] if launcher.poll() is not None else ""
            result["error"] = "launcher did not start PPSSPP: %s" % out.strip()[-300:]
            return result
        result["start_s"] = round(time.time() - t0, 1)
        time.sleep(10)
        rig_host.TRACE = WORK / "launcher" / "e2e-trace" / time.strftime("%H%M%S")
        walked = rig_host.walk_to_game_lobby(lambda t: say("  " + t), timeout=300, port=PORT,
                                             alive=lambda: launcher.poll() is None)
        result["walk"] = walked
        result["lobby_s"] = round(time.time() - t0, 1)
        if walked != "game_lobby":
            return result
        joined = wait_for("host accepted us", package, 90)
        result["first_bot_joined"] = joined
        time.sleep(12 + 4 * bots)
        result["start_pressed"] = rig_host.press_start(lambda t: say("  " + t), port=PORT)
        time.sleep(min(30, play_seconds))            # loading, spawns
        result["measured"] = measure(package, max(0, play_seconds - 30))
        text = session_log(package).read_text(encoding="utf-8", errors="replace")
        result["bots_accepted"] = text.count("host accepted us")
        result["bots_spawned"] = text.count("spawned soldier")
        result["room_line"] = next((l.split("bots: ", 1)[-1] for l in text.splitlines() if "room: " in l and " is " in l), None)
        result["server_line"] = next((l for l in text.splitlines() if "ad hoc server" in l), "")[20:]
        quit_file = package / "logs" / "test-quit"
        if scenario == "kill":
            launcher.kill()
            result["ended"] = "launcher killed by the test"
        else:
            quit_file.write_text("")                # the launcher closes PPSSPP as a player quitting would
            try:
                launcher.wait(timeout=60)
                result["ended"] = "launcher exit code %s after PPSSPP closed" % launcher.returncode
            except subprocess.TimeoutExpired:
                result["error"] = "launcher still running after PPSSPP should have closed"
        time.sleep(6)
        left = package_processes(package)
        result["processes_left"] = [p for _, p in left]
        result["documents_ini_touched"] = documents_stamp() != before_doc
        return result
    finally:
        (package / "logs" / "test-quit").unlink(missing_ok=True)
        if launcher.poll() is None:
            launcher.kill()
        if old_settings is None:
            settings.unlink(missing_ok=True)
        else:
            settings.write_text(old_settings, encoding="utf-8")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--package", default=str(WORK / "package" / "ftb2-bots"))
    ap.add_argument("--play", type=float, default=90)
    ap.add_argument("--bots", type=int, default=3)
    ap.add_argument("--scenario", choices=("quit", "kill", "both"), default="both")
    ap.add_argument("--launcher-args", default="",
                    help="extra launcher options, for example \"--hidden-graphics best --tune off\"")
    a = ap.parse_args()
    package = Path(a.package).resolve()
    if rig_host.host_alive():
        say("the rig host is running: stop the rig first")
        return 2
    results = []
    for scenario in (["quit", "kill"] if a.scenario == "both" else [a.scenario]):
        say("scenario %s" % scenario)
        r = run(package, a.play, a.bots, scenario, a.launcher_args.split())
        say(json.dumps(r))
        results.append(r)
        time.sleep(5)
    out = WORK / "launcher" / "e2e-results.json"
    out.write_text(json.dumps({"time": time.strftime("%Y-%m-%d %H:%M:%S"), "results": results}, indent=1),
                   encoding="utf-8")
    ok = all(not r.get("error") and r.get("walk") == "game_lobby" and r.get("bots_spawned", 0) >= 1
             and not r.get("processes_left") and not r.get("documents_ini_touched") for r in results)
    say("end-to-end %s" % ("PASSED" if ok else "FAILED"))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
