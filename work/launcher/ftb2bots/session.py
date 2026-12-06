"""One play session: local ad hoc server, PPSSPP, the bots, and a clean end.

    python -m ftb2bots                 (the double-click)
    python -m ftb2bots --check         run the checks, write the config, start nothing
    python -m ftb2bots --selftest      three bots against a stand-in host, no game, 45 s

There is no window. The player hosts in the game's own AD HOC menus; the bots watch the
local ad hoc server, read map, mode and rules from the room, and fill it. Quitting PPSSPP
ends the session: the bots leave, the server stops, nothing keeps running.
"""

import json
import os
import sys
import threading
import time
from pathlib import Path

from . import jobs
from . import ppsspp
from .paths import find_root, add_code_paths


DEFAULTS = {
    "fullscreen": True,
    "graphics": "best",           # "best", "standard" (FTB271: the lower resolution of before) or "compatibility"
    "sound": True,
    "tune": True,                 # switch: PPSSPP features this folder has no use for are off and its engine
                                  # settings pinned (ppsspp.TUNE); false leaves those keys as PPSSPP has them
    "bots": None,                 # None: fill the room; a number: exactly that many
    "free_slots": 0,              # seats the bots leave open for other people
    "difficulty": 0.45,           # middle of the room's skill spread, 0..1
    "stagger": 7.0,               # mean seconds between bot arrivals
    "quick_fill": True,           # switch (FTB482): the room fills about twice as fast (the stagger is halved
                                  # and the first bot comes in about a second); false keeps the old slow trickle
    "tick": 0.033,                # seconds between passes over the bots: 30 a second, the setting every
                                  # test run uses; about a third less processor time than 50 a second
    "copy_my_controls": True,     # first run: start from the button mapping of the PPSSPP in Documents (read only)
    "bot_log": "notes+raw",       # per-bot logs in each session folder: every note of the session in
                                  # bot-NN.notes.jsonl plus the capped raw log ("full", "notes", "off" also work)
    "pos_log": True,              # once a second a position line per bot in its notes
    "bot_log_mb": 10.0,           # size cap per bot log file (one older file is kept beside it): with
                                  # 15 bots about an hour per file, two hours per session, 300 MB at most
    "keep_logs": 10,
    "keep_bot_logs": 3,           # sessions that keep their per-bot logs (older ones keep only the summaries)
}
SERVER_PORT = 27312
MIN_FREE_RAM_GB = 0.75           # PPSSPP and the bots need about 0.5 GB; the player must not be locked out on a busy PC


# FTB482 quick_fill: the lobby fills faster after the player enters it
QUICK_FILL_STAGGER = 0.5         # share of the set stagger kept
QUICK_FILL_FIRST_S = 1.0         # seconds before the first bot (3 before)


def fill_stagger(settings):
    stagger = float(settings.get("stagger", 7.0))
    if settings.get("quick_fill", True) and stagger > 0:
        return max(1.5, stagger * QUICK_FILL_STAGGER)
    return stagger


def fill_first_delay(settings):
    return QUICK_FILL_FIRST_S if settings.get("quick_fill", True) else 3.0


def load_settings(root):
    s = dict(DEFAULTS)
    path = root / "settings.json"
    if path.exists():
        try:
            for k, v in json.loads(path.read_text(encoding="utf-8-sig")).items():
                if k in s:
                    s[k] = v
        except (OSError, ValueError):
            pass
    else:
        try:
            path.write_text(json.dumps(DEFAULTS, indent=1), encoding="utf-8")
        except OSError:
            pass
    return s


class Log:
    def __init__(self, folder):
        folder.mkdir(parents=True, exist_ok=True)
        self.folder = folder
        self.f = open(folder / "session.log", "a", encoding="utf-8")

    def __call__(self, text):
        self.f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + text + "\n")
        self.f.flush()


def prune_logs(logs, keep):
    runs = sorted(p for p in logs.glob("session-*") if p.is_dir())
    for old in runs[:-keep] if keep > 0 else []:
        for f in sorted(old.rglob("*"), reverse=True):
            try:
                f.unlink() if f.is_file() else f.rmdir()
            except OSError:
                pass
        try:
            old.rmdir()
        except OSError:
            pass


def prune_bot_logs(logs, keep):
    """Per-bot logs are the bulk of a session folder: only the newest few sessions keep them."""
    runs = sorted(p for p in logs.glob("session-*") if p.is_dir())
    for old in runs[:-keep] if keep > 0 else runs:
        for f in old.rglob("bot-*.jsonl*"):          # raw logs and notes files alike
            try:
                f.unlink()
            except OSError:
                pass


def port_free(port):
    import socket
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        s.bind(("127.0.0.1", port))
        return True
    except OSError:
        return False
    finally:
        s.close()


def checks(root, allow_other_ppsspp=False):
    """Everything that must hold before anything is started. Returns the disc image path."""
    ppsspp.check_portable(root)
    iso = ppsspp.check_iso(root)
    if not allow_other_ppsspp and ppsspp.others_running(root):
        raise ppsspp.Problem("Another PPSSPP is open. Close it first, then start again.")
    if jobs.free_ram_gb() < MIN_FREE_RAM_GB:
        raise ppsspp.Problem("Not enough free memory (%.1f GB free, %.1f needed). Close some programs first."
                             % (jobs.free_ram_gb(), MIN_FREE_RAM_GB))
    if not port_free(SERVER_PORT):
        raise ppsspp.Problem("Something on this PC already uses the local game port %d. "
                             "Close other PSP emulators or game servers first." % SERVER_PORT)
    return iso


class Fleet(threading.Thread):
    """Runs the bot manager again and again while the session lasts: one run per room. A run
    ends when the room goes away (the host quit to the menus) and the next one waits for the
    next room."""

    def __init__(self, settings, session_dir, server, log, own_macs_known=None):
        super().__init__(daemon=True, name="fleet")
        self.settings = settings
        self.session_dir = session_dir
        self.server = server
        self.log = log
        self.stop_event = threading.Event()
        self.manager = None
        self.runs = 0

    def player_in_lobby(self):
        """Is anybody (the player's PPSSPP) in the game's ad hoc group on our server?"""
        try:
            return len(self.server.group_members("SOCOMPSP")) > 0
        except Exception:                           # noqa: BLE001
            return False

    def run(self):
        from manager import settings as S
        from manager.manager import BotManager
        while not self.stop_event.is_set():
            if not self.player_in_lobby():
                self.stop_event.wait(0.25 if self.settings.get("quick_fill", True) else 1.0)
                continue
            self.runs += 1
            s = S.load(str(self.session_dir / "no-config.json"),
                       bots=self.settings.get("bots"), free_slots=int(self.settings.get("free_slots") or 0),
                       difficulty=float(self.settings.get("difficulty", 0.45)),
                       stagger=fill_stagger(self.settings),
                       first_delay=fill_first_delay(self.settings),
                       wire_log=False, bot_log=str(self.settings.get("bot_log", "notes+raw")),
                       pos_log=bool(self.settings.get("pos_log", True)),
                       bot_log_mb=float(self.settings.get("bot_log_mb", 10.0)),
                       tick=float(self.settings.get("tick", 0.033)),
                       log_dir=str(self.session_dir), room_wait=6 * 3600.0,
                       server_port=self.settings.get("server_port", SERVER_PORT),
                       port_offset=self.settings.get("port_offset", 10000),
                       subnet=self.settings.get("subnet", "127.0.2"))
            try:
                self.manager = BotManager(s, on_log=lambda text: self.log("bots: " + text))
                code = self.manager.run(self.stop_event)
                self.log("bots: run %d ended (%s)" % (self.runs, code))
            except Exception as e:                  # noqa: BLE001
                self.log("bots: run %d failed: %s: %s" % (self.runs, type(e).__name__, e))
                self.stop_event.wait(5.0)
            self.manager = None
            self.stop_event.wait(2.0)

    def stop(self, wait=12.0):
        self.stop_event.set()
        self.join(timeout=wait)


class JoinList(threading.Thread):
    """The fake rooms of the Ad Hoc Join list (net/lobbies, switch fake_lobbies), run inside the
    launcher. They are up while the player's PPSSPP sits in the game's ad hoc group and no game
    is hosted. The service itself closes every room the moment a PPSSPP instance hosts (its
    stand-down), so the bots that join his room meet real players only; when that room is over
    (the fleet starts its next run) the rooms come back. Everything stays on the launcher's own
    server on 127.0.0.1; a fake room cannot be joined."""

    def __init__(self, settings, fleet, log):
        super().__init__(daemon=True, name="join-list")
        self.settings = settings
        self.fleet = fleet
        self.log = log
        self.stop_event = threading.Event()
        self.rounds = 0

    def run(self):
        try:
            from manager import netpath          # noqa: F401  (puts the network library on the path)
            from lobbies.fake_lobbies import FakeLobbies, Settings
        except Exception as e:                      # noqa: BLE001
            self.log("lobby: fake rooms not available in this build (%s: %s)" % (type(e).__name__, e))
            return
        import random
        seen_run = -1
        while not self.stop_event.is_set():
            # one stretch of fake rooms per fleet run: a new run means the last room is over. The
            # fleet must have begun that run (its manager exists), or the count read here is the
            # old one and a second stretch would open the moment the first has stood down.
            if not self.fleet.player_in_lobby() or self.fleet.manager is None or self.fleet.runs == seen_run:
                self.stop_event.wait(2.0)
                continue
            seen_run = self.fleet.runs
            lobbies = None
            try:
                lobbies = FakeLobbies(
                    Settings(server=("127.0.0.1", int(self.settings.get("server_port", SERVER_PORT))),
                             port_offset=int(self.settings.get("port_offset", 10000)),
                             subnet=str(self.settings.get("lobby_subnet", "127.0.3")), stand_down=True,
                             full_rows=FULL_JOIN_ROWS if full_join_list_on() else 0),
                    random.Random(), lambda text: self.log(text if text.startswith("lobby") else "lobby: " + text))
                self.rounds += 1
                lobbies.run(0.0, should_stop=lambda: self.stop_event.is_set() or not self.fleet.player_in_lobby())
            except Exception as e:                  # noqa: BLE001  the Join list is decoration: never the session
                self.log("lobby: fake rooms stopped (%s: %s)" % (type(e).__name__, e))
                self.stop_event.wait(10.0)
            finally:
                if lobbies is not None:
                    try:
                        lobbies.close()
                    except Exception:               # noqa: BLE001
                        pass

    def stop(self, wait=6.0):
        self.stop_event.set()
        self.join(timeout=wait)


FULL_JOIN_ROWS = 10       # FTB513: the Join list shows 8 rows; 10 rooms keep it full and scrolling


def full_join_list_on():
    """The switch full_join_list (FTB513), read like fake_lobbies."""
    try:
        from brain import switches
        return "full_join_list" in switches.DEFAULTS and bool(switches.on("full_join_list"))
    except Exception:                       # noqa: BLE001
        return True


def fake_lobbies_on():
    """The switch fake_lobbies (switches.json beside settings.json), read like every other switch."""
    try:
        from manager import netpath              # noqa: F401
        from brain import switches
        return bool(switches.on("fake_lobbies"))
    except Exception:                               # noqa: BLE001
        return False


def package_switch(root, name):
    """A launcher-side switch from switches.json beside settings.json (default: brain/switches.py
    DEFAULTS, on when unknown). Read straight from the file: the bots' switch module caches its
    values and is loaded only after the config is written."""
    try:
        vals = json.loads((root / "switches.json").read_text(encoding="utf-8"))
        if name in vals:
            return bool(vals[name])
    except (OSError, ValueError, AttributeError, TypeError):
        pass
    return True


VIEW_TUNES = ("cam_pullback", "lock_tune", "wide_fov")   # FTB510-512, the player's own game only


def tune_view(root, iso, log):
    """FTB510-512: camera pull-back, lock-on tune and wider field of view on the package's own disc copy,
    set before PPSSPP opens it (exactly the switches that are on; the rest go back to the original)."""
    try:
        from plugin import view_tune
    except Exception as e:                          # noqa: BLE001
        log("view tune unavailable: %r" % (e,))
        return None
    return view_tune.apply(iso, [n for n in VIEW_TUNES if package_switch(root, n)], log)


def start_plugins(root, settings, log):
    """FTB355/FTB363: the plugin host beside PPSSPP (switch plugin_host), on the package PPSSPP's
    own process memory (never the debugger: each debugger request stops the emulated CPU).
    Anything going wrong here is logged and the session carries on without it."""
    if not settings.get("plugin_host") or settings.get("debugger_port"):   # off, or the self-test owns it
        return None
    try:
        from plugin.host import PluginHost
        host = PluginHost(0, root, log, exe=str(ppsspp.exe(root)))
        return host if host.start() else None
    except Exception as e:                          # noqa: BLE001
        log("plugin host could not start: %r" % (e,))
        return None


def play(root, hidden=False, allow_other_ppsspp=False, extra_settings=None, on_started=None, test_seconds=0):
    """The whole session. Returns 0 on a normal end; raises ppsspp.Problem for the player's attention."""
    settings = load_settings(root)
    settings.update(extra_settings or {})
    logs = root / "logs"
    session_dir = logs / time.strftime("session-%Y%m%d-%H%M%S")
    log = Log(session_dir)
    prune_logs(logs, int(settings.get("keep_logs", 10)))
    prune_bot_logs(logs, int(settings.get("keep_bot_logs", 3)))
    log("session start, folder %s" % root.name)
    try:
        build = json.loads((root / "app" / "build.json").read_text(encoding="utf-8"))
        log("%s, built %s, bots from %s%s" % (jobs.build_title(root), build.get("built"), build.get("bots_from"),
                                           ", batch %s" % build["batch"] if build.get("batch") else ""))
    except (OSError, ValueError):
        log("build: unknown (no app/build.json)")
    iso = checks(root, allow_other_ppsspp)
    settings.setdefault("psp_stick", package_switch(root, "psp_stick"))
    settings.setdefault("plugin_host", package_switch(root, "plugin_host"))
    ppsspp.write_ini(root, settings)
    log("config written and verified; disc image %s" % iso.name)
    if not hidden and settings.get("copy_my_controls", True) and ppsspp.copy_controls(root):
        log("button mapping copied from the PPSSPP in Documents (read only)")
    switches = root / "switches.json"               # optional on/off switches for bot changes; lives beside
    if switches.exists():                           # settings.json so that code patches do not remove it
        os.environ["FTB2_SWITCHES"] = str(switches)
        log("switches: %s" % switches.read_text(encoding="utf-8", errors="replace").strip()[:300])
    add_code_paths(root)
    tune_view(root, iso, log)
    from adhoc.mock_server import MockAdhocServer
    server = MockAdhocServer("127.0.0.1", settings.get("server_port", SERVER_PORT))
    server.start()
    log("ad hoc server on 127.0.0.1:%d (this PC only)" % server.address[1])
    fleet = Fleet(settings, session_dir, server, log)
    join_list = JoinList(settings, fleet, log) if fake_lobbies_on() else None
    game = None
    plugins = None
    try:
        game = ppsspp.start(root, iso, settings, hidden=hidden)
        log("PPSSPP started, pid %d" % game.pid)
        plugins = start_plugins(root, settings, log)
        jobs.keep_awake(True)
        fleet.start()
        if join_list is not None:
            join_list.start()
            log("lobby: fake rooms in the Join list are on (this PC only; they close when a game is hosted)")
        if on_started:
            on_started(game, fleet, server)
        t0 = time.time()
        seen = 0
        while True:
            if not game.alive():
                # a graphics fallback restarts PPSSPP as a new process a moment after the first exits
                again = None
                if time.time() - t0 < 60:
                    time.sleep(2.0)
                    again = ppsspp.adopt_restarted(root, game.pid)
                if again is None:
                    break
                log("PPSSPP restarted itself as pid %d (graphics fallback); carrying on" % again.pid)
                again.desktop = game.desktop
                game = again
            time.sleep(0.5)
            events = list(server.log)               # who logged in to the local server, joined, left
            for event in events[seen:]:
                log("server: %s" % (event,))
            seen = len(events)
            if test_seconds and (time.time() - t0 > test_seconds or (root / "logs" / "test-quit").exists()):
                log("test: closing PPSSPP the way the player would")
                game.close()
                break
        log("PPSSPP closed; ending the session")
    finally:
        jobs.keep_awake(False)
        if plugins is not None:
            plugins.stop()
        if join_list is not None:
            join_list.stop()
        fleet.stop()
        if game is not None and game.alive():
            game.close()
        server.stop()
        log("session end")
    return 0


SELFTEST_OFF = ("lobby_life", "mid_drop")     # FTB485: chance draws the self-test never waits on


def selftest(root, seconds=45.0):
    """No game: three bots against the stand-in host on test ports. Returns 0 when all three
    joined, spawned and left, and the folder rules hold."""
    add_code_paths(root)
    from manager import settings as S
    from manager.manager import BotManager
    from manager.mock_host import MockRoom
    from brain import switches
    switches.on("lobby_life")                    # load the folder's switches, then pin the chance draws off:
    for name in SELFTEST_OFF:                    # FTB485: a slow ready-up (35-90 s, FTB486) or a mid-match
        switches._values[name] = False           # drop (FTB408) must not fail a 45 s self-test on luck
    session_dir = root / "logs" / time.strftime("selftest-%Y%m%d-%H%M%S")
    log = Log(session_dir)
    stop = threading.Event()
    s = S.load(str(session_dir / "no-config.json"), bots=3, stagger=0, ready_min=5, ready_max=6,
               server_port=27415, port_offset=23000, subnet="127.0.6", first_index=1, wire_log=False,
               log_dir=str(session_dir), seconds=seconds, hold_last_seat=False)
    with MockRoom(27415, 23000, host_name="selftest", auto_match=1.0) as room:
        mgr = BotManager(s, on_log=lambda text: log("bots: " + text))
        mgr.run(stop)
        rows = room.host.report()
    ok = len(rows) == 3 and all(r["seal"] for r in rows) and all(r["left"] for r in rows)
    log("selftest %s: %s" % ("passed" if ok else "FAILED", [(r["name"], r["seal"], r["left"]) for r in rows]))
    print("selftest %s" % ("passed" if ok else "FAILED"))
    return 0 if ok else 1


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    root = find_root()
    jobs.TITLE = jobs.build_title(root)             # FTB270: message boxes say "FTB2 Bots B1"
    if "--selftest" in argv:
        return selftest(root)
    job = jobs.hold_children()                      # noqa: F841  (held for the life of the launcher)
    lock = jobs.single_instance()
    if lock is None:
        jobs.message("%s is already running." % jobs.TITLE)
        return 1
    try:
        if "--check" in argv:
            iso = checks(root, "--allow-other-ppsspp" in argv)
            ppsspp.write_ini(root, load_settings(root))
            print("checks passed; %s; disc image %s" % (jobs.TITLE, iso.name))
            return 0
        if "--hidden-test" in argv:
            # end-to-end test of the package without showing anything: PPSSPP on a hidden
            # desktop, software renderer, muted, debugger on a local port so the test can
            # press the buttons a player would
            seconds = float(argv[argv.index("--test-seconds") + 1]) if "--test-seconds" in argv else 0
            extra = {"graphics": "test", "debugger_port": 45009, "fullscreen": False}
            if "--hidden-graphics" in argv:          # measurements: the real renderer, still on the hidden desktop
                extra["graphics"] = argv[argv.index("--hidden-graphics") + 1]
                extra["sound"] = False               # ... and still silent
            if "--tune" in argv:
                extra["tune"] = argv[argv.index("--tune") + 1] == "on"
            return play(root, hidden=True, allow_other_ppsspp="--allow-other-ppsspp" in argv,
                        extra_settings=extra, test_seconds=seconds)
        return play(root, allow_other_ppsspp="--allow-other-ppsspp" in argv)
    except ppsspp.Problem as e:
        if "--quiet" in argv:
            print("problem: %s" % e)
        else:
            jobs.message(str(e))
        return 2


if __name__ == "__main__":
    sys.exit(main())
