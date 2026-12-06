"""Self-hosted test rig: a hidden PPSSPP test copy hosting an FTB2 ad hoc game for the fleet.

  python -m manager.rig_host up        launch the hidden instance and walk it to the Game Lobby
  python -m manager.rig_host start     press START in the Game Lobby (starts the match)
  python -m manager.rig_host status    what the host screen shows, written to the state file
  python -m manager.rig_host down      close the instance cleanly

Dev and test tool only (docs/portability.md): the shipped product has the player's own
visible PPSSPP as host. It drives the network thread's rig (work/bots/net/rig: launch_instance
for the hidden desktop and focus watchdog, menus for the guarded menu walk, ppsspp_dbg for
input and VRAM screenshots) and never touches the user's own PPSSPP install. The instance is
tools/ppsspp-2 with instance-2.ini: offline DNS lock, sound off, debugger on 45002. One host
only; the launcher closes it under 1 GB free RAM.

State file: work/bots/manager/logs/rig-state.json (pid, address, screen, times).
"""

import argparse
import json
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
WORK = HERE.parents[1]
RIG = WORK / "bots" / "net" / "rig"
PP_LOGS = WORK / "tools" / "ppsspp" / "logs"
BASE_INSTANCE = 2                # the rig's instance-2.ini is the template for ours
INSTANCE = 4                     # our own ini, pid, stop and log names (instance-4.*)
PP_DIR = WORK / "tools" / "ppsspp-2"
PORT = 45002
FRAME_SKIP = 0                   # frame skipping made the menus lag behind the key presses: off
LOST_AFTER = 150.0               # seconds on an unrecognised screen before the walk gives up
STATE = HERE / "logs" / "rig-state.json"
SHOTS = HERE / "logs" / "rig-shots"
PROFILE = "host"
TRACE = None                     # set to a folder to keep every screenshot of a walk
ISO = None                       # disc image for the host (None = the rig's default copy)

sys.path.insert(0, str(RIG))

_SCREENS = json.loads((HERE / "data" / "screens.json").read_text(encoding="utf-8"))


def make_menu(port=None):
    import numpy as np
    import menus
    from PIL import Image

    class RigMenu(menus.Menu):
        """The rig's Menu with screenshots and the input log kept in the manager's log folder."""

        def log(self, s):
            SHOTS.mkdir(parents=True, exist_ok=True)
            with (SHOTS.parent / "rig-inputs.txt").open("a", encoding="utf-8") as f:
                f.write("%s %s\n" % (time.strftime("%H:%M:%S"), s))

        def shot(self, name="cur"):
            SHOTS.mkdir(parents=True, exist_ok=True)
            p = SHOTS / ("%s.png" % name)
            self.d.vram_shot(str(p))
            im = Image.open(p).convert("RGB")
            if TRACE is not None:                   # keep every screenshot, in order (for debugging a walk)
                TRACE.mkdir(parents=True, exist_ok=True)
                self.count = getattr(self, "count", 0) + 1
                im.crop((0, 0, 480, 272)).save(TRACE / ("%04d-%s-%s.png" % (self.count, time.strftime("%H%M%S"), name)))
            return np.asarray(im).astype(int)[:, :480]

    return RigMenu(port or PORT), menus


def classify(im):
    """Name of the screen in a VRAM screenshot (480x272 RGB array)."""
    if im.mean() < 3:
        return "black"
    y0, y1, x0, x1 = _SCREENS["band"]
    sig = (im[y0:y1, x0:x1].mean(axis=2) > _SCREENS["threshold"]).astype(int).flatten()
    best, score = None, 0.0
    for name in ("main_lobby", "adhoc_lobby", "game_lobby"):
        ref = _SCREENS["screens"][name]
        s = sum(1 for a, b in zip(sig, ref) if a == int(b)) / len(ref)
        if s > score:
            best, score = name, s
    if score >= 0.95:
        return best
    box = im[100:180, 150:330]
    if box[..., 2].mean() > 90 and box[..., 0].mean() < 60:      # a dialog dims the header, so it
        return "dialog"                                          # is only looked for after the lobbies
    if title_match(im) > 0.9:
        return "title"
    keys = im[105:205, 5:300]
    if keys[..., 2].mean() > 60 and keys[..., 0].mean() < 35:    # the blue on-screen keyboard
        return "keyboard"
    return "other"


def title_match(im):
    """Correlation of a coarse 24x16 brightness thumbnail with the title screen's."""
    import numpy as np
    g = im.mean(axis=2)
    t = g[:272].reshape(16, 17, 480).mean(axis=1).reshape(16, 24, 20).mean(axis=2)
    ref = np.array(_SCREENS["title_thumb"])
    if t.std() < 1e-6:
        return 0.0
    return float(np.corrcoef(t.flatten(), ref.flatten())[0, 1])


def dialog_cursor(im):
    """Which dialog button is highlighted: 'left' (YES), 'right' (NO) or 'centre' (OK)."""
    boxes = {"left": im[160:176, 162:220], "centre": im[160:176, 214:270], "right": im[160:176, 260:318]}
    return max(boxes, key=lambda k: boxes[k].mean())


def answer_dialog(m, im):
    """Dialogs are answered OK, or NO when there is a choice: never retry a load, never
    overwrite the save data on the test copy's memory stick."""
    if dialog_cursor(im) == "left":
        m.press("right", 0.6)
        if dialog_cursor(m.shot("walk")) == "left":
            return                                  # the cursor did not move: look again next pass
    m.press("cross", 3)


def host_pids():
    try:
        return [int(x) for x in (PP_LOGS / ("instance-%d.pid" % INSTANCE)).read_text().split()]
    except (OSError, ValueError):
        return []


def alive(pid):
    if sys.platform != "win32":
        return False
    import ctypes
    h = ctypes.windll.kernel32.OpenProcess(0x1000, False, pid)
    if not h:
        return False
    code = ctypes.c_ulong()
    ctypes.windll.kernel32.GetExitCodeProcess(h, ctypes.byref(code))
    ctypes.windll.kernel32.CloseHandle(h)
    return code.value == 259


def host_alive():
    return any(alive(p) for p in host_pids())


def halted():
    """The emulated game crashed (PPSSPP logs 'halting' and stops the CPU). The instance log is
    appended to across launches, so only the part written since this launch counts."""
    try:
        offset = json.loads(STATE.read_text(encoding="utf-8")).get("log_offset", 0)
    except (OSError, ValueError):
        offset = 0
    try:
        data = (PP_LOGS / ("instance-%d.log" % INSTANCE)).read_bytes()
    except OSError:
        return False
    return b"halting" in data[offset:]


def log_size():
    try:
        return (PP_LOGS / ("instance-%d.log" % INSTANCE)).stat().st_size
    except OSError:
        return 0


def host_address():
    """Loopback address of the instance's game socket (UDP 13658), from netstat."""
    pids = {str(p) for p in host_pids()}
    try:
        out = subprocess.run(["netstat", "-ano", "-p", "UDP"], capture_output=True, text=True, timeout=15).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    for line in out.splitlines():
        parts = line.split()
        if len(parts) >= 4 and parts[-1] in pids and parts[1].endswith(":13658"):
            return parts[1].rsplit(":", 1)[0]
    return None


def write_state(**fields):
    STATE.parent.mkdir(parents=True, exist_ok=True)
    try:
        state = json.loads(STATE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        state = {}
    state.update(fields)
    state["updated"] = time.strftime("%Y-%m-%d %H:%M:%S")
    STATE.write_text(json.dumps(state, indent=1), encoding="utf-8")
    return state


def keep_launch_log():
    """The rig launcher rewrites its log on every start; keep the last one (it says why an
    instance ended: low RAM, a dialog, a focus change, a stop request)."""
    src = PP_LOGS / ("launch-%d.log" % INSTANCE)
    try:
        text = src.read_text(errors="replace")
    except OSError:
        return
    dst = HERE / "logs" / "rig-launch-history.log"
    with dst.open("a", encoding="utf-8") as f:
        f.write("---- kept %s ----\n%s\n" % (time.strftime("%Y-%m-%d %H:%M:%S"), text[-4000:]))


def write_instance_ini():
    """instance-4.ini = the rig's instance-2.ini (offline DNS lock, sound off, software renderer,
    debugger on 45002) plus frame skipping, so the hidden host costs as little CPU as it can.
    Game speed is untouched; only fewer frames are drawn."""
    src = WORK / "tools" / "ppsspp" / "instances" / ("instance-%d.ini" % BASE_INSTANCE)
    lines = src.read_text(encoding="ascii", errors="replace").splitlines()
    out = []
    for line in lines:
        key = line.split("=", 1)[0].strip()
        if key in ("FrameSkip", "FrameSkipType", "AutoFrameSkip"):
            continue
        out.append(line)
        if line.strip() == "[Graphics]":
            out += ["FrameSkip = %d" % FRAME_SKIP, "FrameSkipType = 0", "AutoFrameSkip = False"]
    dst = src.with_name("instance-%d.ini" % INSTANCE)
    dst.write_bytes(("\r\n".join(out) + "\r\n").encode("ascii", "replace"))
    return dst


def launch():
    """Start the hidden instance through the rig launcher (which stays as its watchdog)."""
    if host_alive():
        return False
    keep_launch_log()
    write_state(log_offset=log_size())
    flags = 0x08000000 | 0x00000200 if sys.platform == "win32" else 0     # no window, own process group
    log = open(HERE / "logs" / "rig-launcher.log", "a")
    write_instance_ini()
    args = [sys.executable, "-I", str(RIG / "launch_instance.py"), "--instance", str(INSTANCE),
            "--ppsspp-dir", str(PP_DIR)]
    if ISO:
        args += ["--iso", str(ISO)]              # another copy of the disc image than work/iso/FTB2.iso
    subprocess.Popen(args,
                     cwd=str(RIG), stdout=log, stderr=subprocess.STDOUT, creationflags=flags)
    end = time.time() + 30
    while time.time() < end and not host_alive():
        time.sleep(0.5)
    return host_alive()


RULE_ROWS = {"game_type": 50, "variants": 69, "round_count": 88, "round_time": 107,
             "friendly_fire": 126, "respawn": 145, "done": 221}
PLAYLIST_ROWS = {"add": 69, "edit": 88, "done": 221}
ROOM_FILE = HERE / "logs" / "room.json"


def load_room():
    """The room the rig host should create, from logs/room.json (re-read before every walk):

        {"maps": [{"map": 1, "mode": 4, "rounds": -4, "minutes": -2, "respawn": 0}, {"map": 0}]}

    map: steps down in the game's map list (0 Silent Canyon, 1 Bad Habit, 2 Getaway, 3 Surge,
    4 Tripwire, 5 Siege, 6 Frosty's Revenge, 7 Cutoff, 8 Market Day, 9 Rockslide, 10 Rift,
    11 Thin Ice); mode, rounds, minutes, respawn: presses on that rule row (positive = right,
    negative = left). What the game made of it is read back from the room afterwards (the
    fleet logs "room: ... is <map> <mode> (... rounds, ... minutes)"), so a wrong guess shows.
    No file: one map, the game's defaults (Silent Canyon Demolition, 11 rounds, 6 minutes)."""
    try:
        room = json.loads(ROOM_FILE.read_text(encoding="utf-8"))
        return room if room.get("maps") else None
    except (OSError, ValueError):
        return None


def _row(m, rows, target, tries=12):
    """Move the cursor to a row, by reading the highlight; False if it never gets there."""
    for _ in range(tries):
        if m.selected(rows) == target:
            return True
        m.press("down", 0.45)
    return m.selected(rows) == target


def _nudge(m, count):
    for _ in range(abs(int(count))):
        m.press("right" if count > 0 else "left", 0.5)


def host_game(m, menus, room):
    """Ad Hoc Lobby -> Create Game -> a playlist built from `room` -> Start Game. The same
    steps as the rig's host(), with the map picked from the list and the rule rows nudged."""
    m.press("right", 0.8)               # tab: Create Game
    m.press("cross", 1.5)
    m.press("cross", 1.5)               # Load Game Settings = New Game -> enables the rows
    if not m.goto_row(menus.CREATE_ROWS, "playlist"):
        return False
    m.press("cross", 2)                 # Create/Edit Playlist
    for spec in room["maps"]:
        if not _row(m, PLAYLIST_ROWS, "add", tries=6):
            for _ in range(6):          # the cursor may sit below: walk up to Add Map
                if m.selected(PLAYLIST_ROWS) == "add":
                    break
                m.press("up", 0.45)
        m.press("cross", 2)             # Add Map -> the map list
        for _ in range(int(spec.get("map", 0))):
            m.press("down", 0.45)
        m.press("cross", 2)             # pick the map -> its rules, cursor on Game Type
        _nudge(m, spec.get("mode", 0))
        for key, row in (("rounds", "round_count"), ("minutes", "round_time"), ("respawn", "respawn")):
            if spec.get(key):
                if _row(m, RULE_ROWS, row):
                    _nudge(m, spec[key])
        if not _row(m, RULE_ROWS, "done"):
            return False
        m.press("cross", 2)             # rules Done -> back in the playlist
    if not _row(m, PLAYLIST_ROWS, "done", tries=6):
        return False
    m.press("cross", 2)                 # playlist Done
    if not m.goto_row(menus.CREATE_ROWS, "start"):
        return False
    m.press("cross", 6)                 # Start Game -> Game Lobby
    return True


def walk_to_game_lobby(say=print, timeout=420, should_stop=None, port=None, alive=None):
    """From wherever the instance is to the Game Lobby of a new hosted game, driven only by
    what the screen shows. A button is pressed only on a screen that was recognised (twice in a
    row for the menus): dialogs are answered OK or NO, the title gets X, the profile keyboard
    gets the name, the Main Lobby goes through the rig's guarded adhoc() (cursor checked before
    the confirm), the Ad Hoc Lobby through host(). On anything it does not recognise it waits
    and presses nothing; if that lasts LOST_AFTER seconds it gives up ("lost") so the caller
    can close the instance. Blind key sequences are never sent: a slow emulator once turned
    one into a walk through the campaign menus."""
    global TRACE
    if TRACE is None and port is None:
        # the rig keeps the screenshots of its last few walks (small PNGs) for looking back
        root = HERE / "logs" / "rig-shots"
        old = sorted(p for p in root.glob("walk-*") if p.is_dir())
        for stale in old[:-4]:
            for f in stale.glob("*.png"):
                f.unlink()
            try:
                stale.rmdir()
            except OSError:
                pass
        TRACE = root / time.strftime("walk-%Y%m%d-%H%M%S")
        own_trace = True
    else:
        own_trace = False
    m, menus = make_menu(port)
    try:
        end = time.time() + timeout
        unknown_since = None
        last = None
        title_passes = 0
        while time.time() < end:
            if should_stop is not None and should_stop():
                return "stopped"
            if (alive is None and (halted() or not host_alive())) or (alive is not None and not alive()):
                return "crashed"
            im = m.shot("walk")
            screen = classify(im)
            if screen != last:
                say("screen: %s" % screen)
            confirmed = screen == last              # the same recognised screen twice in a row
            last = screen
            if screen == "game_lobby":
                return screen
            if screen in ("black", "other"):
                unknown_since = unknown_since or time.time()
                if time.time() - unknown_since > LOST_AFTER:
                    return "lost"
                time.sleep(2)
                continue
            unknown_since = None
            if not confirmed:
                time.sleep(0.7)
                continue
            if screen == "dialog":
                answer_dialog(m, im)
            elif screen == "title":
                title_passes += 1
                m.press("start" if title_passes % 3 == 0 else "cross", 4)   # START GAME is the first row
            elif screen == "keyboard":
                m.type_text(PROFILE)
                wait_end = time.time() + 12          # typed once: wait for the keyboard to go away
                while time.time() < wait_end and classify(m.shot("walk")) == "keyboard":
                    time.sleep(1)
            elif screen == "main_lobby":
                menus.adhoc(m)
            elif screen == "adhoc_lobby":
                room = load_room()
                if room is None:
                    menus.host(m)
                else:
                    say("creating the room from %s: %s" % (ROOM_FILE.name, room))
                    host_game(m, menus, room)
            last = None                             # look twice again after every action
        return "timeout"
    finally:
        m.d.close()
        if own_trace:
            TRACE = None


def screen_now(name="status", port=None):
    m, _ = make_menu(port)
    try:
        return classify(m.shot(name))
    finally:
        m.d.close()


def press_start(say=print, port=None):
    """START in the Game Lobby. Returns True when the lobby is left (match loading)."""
    m, _ = make_menu(port)
    try:
        im = m.shot("start")
        screen = classify(im)
        if screen == "dialog":
            answer_dialog(m, im)
            screen = classify(m.shot("start"))
        if screen != "game_lobby":
            say("not in the game lobby (%s)" % screen)
            return screen == "other"
        m.press("start", 6)
        screen = classify(m.shot("start"))
        if screen == "dialog":                      # "At least two players are required"
            m.press("cross", 2)
            say("the game refused to start (dialog)")
            return False
        return screen != "game_lobby"
    finally:
        m.d.close()


def press_button(button, frames=4, port=None):
    """One button press on the host without looking at the screen first. True when the
    debugger took it."""
    from ppsspp_dbg import Dbg
    try:
        d = Dbg(port or PORT)
    except Exception:                               # noqa: BLE001
        return False
    try:
        d.send("input.buttons.press", button=button, duration=frames)
        time.sleep(0.3)
        return True
    except Exception:                               # noqa: BLE001
        return False
    finally:
        d.close()


def down(say=print):
    (PP_LOGS / ("instance-%d.stop" % INSTANCE)).touch()
    end = time.time() + 25
    while time.time() < end and host_alive():
        time.sleep(0.5)
    say("host %s" % ("still running" if host_alive() else "closed"))
    write_state(state="down", pid=None)
    return not host_alive()


def up(say=print, should_stop=None):
    started = launch()
    say("instance %s, pids %s" % ("launched" if started else "already running", host_pids()))
    write_state(state="booting", pid=host_pids(), debugger_port=PORT, instance=INSTANCE,
                launched=time.strftime("%Y-%m-%d %H:%M:%S"))
    time.sleep(12 if started else 0)
    result = walk_to_game_lobby(say, should_stop=should_stop)
    if result in ("lost", "timeout"):
        say("host: %s on the way to the lobby; closing the instance" % result)
        down(say)
    write_state(state=result, address=host_address(), game="host's Game, Silent Canyon, Demolition",
                lobby_at=time.strftime("%Y-%m-%d %H:%M:%S"))
    say("host: %s at %s" % (result, host_address()))
    return result == "game_lobby"


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m manager.rig_host")
    ap.add_argument("cmd", choices=("up", "start", "status", "down"))
    a = ap.parse_args(argv)
    say = lambda text: print(time.strftime("%H:%M:%S ") + text, flush=True)  # noqa: E731
    if a.cmd == "up":
        return 0 if up(say) else 1
    if a.cmd == "start":
        ok = press_start(say)
        write_state(state="match" if ok else "game_lobby", started_match=time.strftime("%Y-%m-%d %H:%M:%S") if ok else None)
        return 0 if ok else 1
    if a.cmd == "down":
        return 0 if down(say) else 1
    if not host_alive():
        say("host not running")
        write_state(state="down", pid=None)
        return 1
    screen = "crashed" if halted() else screen_now()
    say("host pids %s at %s, screen %s" % (host_pids(), host_address(), screen))
    write_state(screen=screen, pid=host_pids(), address=host_address())
    return 0


if __name__ == "__main__":
    sys.exit(main())
