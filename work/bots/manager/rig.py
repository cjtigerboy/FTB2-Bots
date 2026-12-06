"""The self-hosted test rig, unattended: hidden host + fleet + audit watchers, kept alive.

  python -m manager.rig [--bots 15] [--hours 0] [-- extra manager options]

One loop:
  * host: brings the hidden test host (rig_host) to the Game Lobby; if the emulated game
    halts or the process dies, closes it and brings up a new one;
  * fleet: runs `python -m manager` as a child. A file named `swap` in the log folder does
    a rolling swap to the code then on disk without ever emptying the room (two anchor bots
    of the old fleet stay until the new one is in). Exit 3 (a file named `restart`: the
    whole fleet leaves at a round break; the host then usually ends its match) and exit 4
    (host gone) start a new run after checking the host; any other exit ends the rig;
  * match: presses START on the host when it sits in the Game Lobby and a bot is ready;
  * audits: runs the network thread's read-only watchers (feed_watch, state_watch) beside
    every fleet run and stops them with it.

Stop: a file named `stop-rig` in the log folder (the fleet leaves cleanly, the host closes).
Hold: while a file named `hold` is in the log folder, no new host and no new fleet start (a
run in progress plays on to its end); remove the file and the loop goes on.
Everything it starts is its own child process; nothing else is ever closed. State goes to
logs/rig-state.json, a line per event to logs/rig.log. Dev and test tool only.
"""

import argparse
import json
import subprocess
import sys
import time
from pathlib import Path

from . import rig_host
from .metrics import free_ram_gb, go_easy

HERE = Path(__file__).resolve().parent
BOTS = HERE.parent
LOGS = HERE / "logs"
RIG = BOTS / "net" / "rig"
NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0
RAM_FLOOR_GB = 1.0
ROTATION_FILE = LOGS / "room-rotation.json"      # {"rooms": [{"name": ..., "maps": [...]}, ...]}
ROTATION_POS = LOGS / "room-rotation.pos"        # index of the room the next run plays
RUNS_FILE = LOGS / "rig-runs.jsonl"              # one line per run that reached a match
COUNTS_FROM_MIN = 5.0                            # a run cut short still counts from this many minutes
CYCLE_MINUTES = 10.0         # a run is 10 minutes of match (asked 2026-11-16: "5-10 min runs")
GAP_S = 60                   # pause between runs with no fleet, so code can land (longer: the hold file)
PRETEST = ["-W", "ignore", "-m", "unittest", "discover", "-s", "manager/tests", "-t", "."]
QUICK_MINUTES = 5.0          # --quick: a quick check
RAM_START_GB = 1.7           # an instance starts only with this much free (it takes 0.3 to 0.5 GB itself;
                             # 2.0 kept the rig waiting for minutes while the PC idled at 1.7 to 2.0)
RAM_STEADY_S = 60            # ... and only after memory has stayed that free for this long


def say(text):
    line = time.strftime("%H:%M:%S ") + text
    print(line, flush=True)
    with (LOGS / "rig.log").open("a", encoding="utf-8") as f:
        f.write(time.strftime("%Y-%m-%d ") + line + "\n")


FLEET_BOTS = BOTS            # where the fleet and its tests run from; --fleet-tree points it at another
FLEET_LABEL = ""             # tree (bot code of one commit under today's manager), named by --fleet-label


def commit():
    if FLEET_LABEL:
        return FLEET_LABEL
    try:
        return subprocess.run(["git", "log", "-1", "--format=%h %s"], cwd=str(BOTS), capture_output=True,
                              text=True, timeout=15).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return "?"


class Rig:
    def __init__(self, bots, extra, hours, cycle_minutes=CYCLE_MINUTES, gap=GAP_S, until=None, runs=0):
        self.bots = bots
        self.extra = extra
        self.t_end = time.time() + hours * 3600 if hours else None
        self.cycle = cycle_minutes * 60.0     # 0 = one run until told otherwise
        self.max_runs = runs                  # full runs after which the rig stops (0 = no limit)
        self.full_runs = 0
        self.gap = gap
        self.until = until                    # "HH:MM" local time: stop the rig then
        self.match_since = None
        self.fleet = None
        self.fleet_log = None
        self.watchers = []
        self.run_dir = None
        self.fleet_runs = 0
        self.host_starts = 0
        self.ram_ok_since = None
        self.run_commit = "?"
        self.held = False
        self.pretests = {}                    # commit -> the manager tests passed on it
        self.hosted_maps = None               # the recipe the running instance was started with
        self.ram_said = 0.0
        self.last_start_press = 0.0
        self.last_screen = None
        self.old = None                 # (process, log file, run folder) of the fleet being replaced
        self.swap_at = None
        self.out_of_game = 0
        self.last_play_at = 0.0         # rig walk guard: last pass the bots reported a round in play
        self.lobby_since = None

    # -- host ---------------------------------------------------------------------------
    def ensure_host(self):
        """True when a host is up and not halted; (re)starts it otherwise."""
        if rig_host.host_alive() and not rig_host.halted():
            self.ram_ok_since = None                # the next start measures a fresh minute
            return True
        if rig_host.host_alive():
            say("host: the game halted; closing the instance")
            rig_host.down(say)
        # A host that was up before and is gone was closed under us (its launcher closes it when
        # the PC runs short of memory): the run it carried is over, and the next instance waits
        # until memory has stayed free for a minute, not just for one reading.
        if self.host_starts and self.match_since:
            say("host: the instance is gone in mid-run (see rig-launch-history.log); this run ends here")
            self.end_run("host closed (low memory)")
            rig_host.write_state(run_ended=time.strftime("%Y-%m-%d %H:%M:%S"), next_run_at=None,
                                 last_run=self.run_dir.name if self.run_dir else None)
        if (LOGS / "hold").exists():                # somebody is landing code: start nothing
            if not self.held:
                say("hold: logs\\hold is there; no host and no fleet until it is gone")
            self.held = True
            self.ram_ok_since = None
            return False
        if self.held:
            say("hold: released")
            self.held = False
        if not self.ram_steady():
            return False
        self.host_starts += 1
        self.pick_room()
        try:
            ok = rig_host.up(lambda t: None, should_stop=lambda: (LOGS / "stop-rig").exists())
        except Exception as e:                      # noqa: BLE001  the instance closed during the walk
            say("host: start %d lost the instance during the walk (%s)" % (self.host_starts, type(e).__name__))
            try:
                rig_host.down(say)
            except Exception:                       # noqa: BLE001
                pass
            self.ram_ok_since = 0
            return False
        say("host: start %d -> %s, pids %s, %s" % (self.host_starts, "game lobby" if ok else "FAILED",
                                                  rig_host.host_pids(), rig_host.host_address()))
        return ok

    def pick_room(self):
        """With logs/room-rotation.json present, the next instance hosts the room the rotation
        is at (written to logs/room.json, which the host walk reads). The rotation moves on
        after every run that counted, so a run lost early plays its map again."""
        got = self.rotation_room()
        if got is None:
            self.hosted_maps = "room.json"
            return
        pos, rooms, room = got
        self.hosted_maps = json.dumps(room.get("maps"))
        if room.get("maps"):
            rig_host.ROOM_FILE.write_text(json.dumps({"maps": room["maps"]}), encoding="utf-8")
        else:
            rig_host.ROOM_FILE.unlink(missing_ok=True)      # the game's default room
        say("room: rotation %d of %d: %s" % (pos % len(rooms) + 1, len(rooms), room.get("name", "?")))

    def rotation_room(self):
        """(position, rooms, room) the rotation is at, or None without a rotation file."""
        try:
            rooms = json.loads(ROTATION_FILE.read_text(encoding="utf-8")).get("rooms") or []
        except (OSError, ValueError):
            return None
        if not rooms:
            return None
        try:
            pos = int(ROTATION_POS.read_text().strip())
        except (OSError, ValueError):
            pos = 0
        return pos, rooms, rooms[pos % len(rooms)]

    def same_room_next(self):
        """True when the next run plays the room the instance already hosts: then the instance
        stays up over the gap (the game ends its match about 15 s after the last bot left and
        sits in its Game Lobby again), which saves the boot and the menu walk."""
        if not rig_host.host_alive() or self.hosted_maps is None:
            return False
        got = self.rotation_room()
        if got is None:
            return self.hosted_maps == "room.json"
        return json.dumps(got[2].get("maps")) == self.hosted_maps

    def pretest(self):
        """The manager's own tests (mock host, three bots, about 36 s, no PPSSPP) once for every
        new commit before a live run. A commit that fails gets no live run; the next commit is
        tested again."""
        head = commit()
        key = head.split(" ", 1)[0]
        if key in self.pretests:
            return self.pretests[key]
        t0 = time.time()
        for attempt in (1, 2):                      # the three-bot run in the tests is timing bound: a
            try:                                    # busy PC can fail it once, so a failure is tried again
                r = subprocess.run([sys.executable] + PRETEST, cwd=str(FLEET_BOTS), capture_output=True,
                                   text=True, timeout=300, creationflags=NO_WINDOW)
                ok = r.returncode == 0
                tail = (r.stderr or "").strip().splitlines()[-3:]
            except (OSError, subprocess.SubprocessError) as e:
                ok, tail = False, [type(e).__name__]
            if ok:
                break
            if attempt == 1:
                failed = [ln for ln in (r.stderr or "").splitlines() if ln.startswith(("FAIL:", "ERROR:"))]                     if "r" in locals() else []
                say("pretest: first try failed on %s (%s); trying once more" % (key, "; ".join(failed)[:160]))
                time.sleep(10)
        self.pretests[key] = ok
        say("pretest: %s on %s in %.0f s%s" % ("passed" if ok else "FAILED", key, time.time() - t0,
                                             "" if ok else ": " + " | ".join(tail)))
        if not ok:
            try:
                with RUNS_FILE.open("a", encoding="utf-8") as f:
                    f.write(json.dumps({"run": None, "commit": head, "pretest": "failed", "tail": tail,
                                        "counts": False, "ended": time.strftime("%Y-%m-%d %H:%M:%S")}) + "\n")
            except OSError:
                pass
        return ok

    def room_label(self):
        """What the fleet read back from the room it joined ("Market Day Demolition")."""
        try:
            name = getattr(self.fleet_log, "name", None)
            for line in open(name, encoding="utf-8", errors="replace"):
                if " room: " in line and " is " in line and "(mission" in line:
                    return line.split(" is ", 1)[1].split(" (mission", 1)[0].strip()
        except (OSError, TypeError, AttributeError):
            pass
        return "?"

    def end_run(self, cut=""):
        """Close the books on a run that reached a match: one line in logs/rig-runs.jsonl (run
        folder, commit, room, minutes of match, cut or full) and the rotation moves on when
        the run counted. Logs and stats of a cut run are kept exactly like a full one."""
        if not self.match_since:
            return
        minutes = (time.time() - self.match_since) / 60.0
        self.match_since = None
        row = {"run": self.run_dir.name if self.run_dir else None, "commit": self.run_commit,
               "room": self.room_label(), "minutes": round(minutes, 1), "cut": bool(cut), "why": cut,
               "counts": minutes >= COUNTS_FROM_MIN, "ended": time.strftime("%Y-%m-%d %H:%M:%S")}
        try:
            with RUNS_FILE.open("a", encoding="utf-8") as f:
                f.write(json.dumps(row) + "\n")
        except OSError:
            pass
        say("run: %s on %s, %s, %.1f minutes of match, %s" % (
            row["run"], row["commit"][:7], row["room"], minutes, "cut: " + cut if cut else "full"))
        if row["counts"] and ROTATION_FILE.exists():
            try:
                pos = int(ROTATION_POS.read_text().strip())
            except (OSError, ValueError):
                pos = 0
            ROTATION_POS.write_text(str(pos + 1))

    def ram_steady(self):
        """True once free memory has stayed at RAM_START_GB or more for RAM_STEADY_S. Called
        every few seconds while the rig waits, so one good reading between two bad ones does
        not start an instance that the launcher closes again minutes later."""
        free = free_ram_gb()
        now = time.time()
        if free < RAM_START_GB:
            if self.ram_ok_since != 0 or now - self.ram_said > 600:
                say("host: %.2f GB free, waiting for %.1f GB held for %d s before starting an instance" % (
                    free, RAM_START_GB, RAM_STEADY_S))
                self.ram_said = now
            self.ram_ok_since = 0
            return False
        if not self.ram_ok_since:
            self.ram_ok_since = now
        return now - self.ram_ok_since >= RAM_STEADY_S

    # -- fleet --------------------------------------------------------------------------
    def swap_step(self):
        """Rolling swap to the code now on disk, asked for with a file named `swap` in the log
        folder. The room is never emptied (the host ends its match about 15 s after the last
        client leaves): the running fleet shrinks to two anchor bots at the round break, the
        new fleet joins around them, then the anchors leave and the new fleet fills up."""
        trigger = LOGS / "swap"
        now = time.time()
        if self.old is None:
            if not trigger.exists() or self.fleet is None or self.fleet.poll() is not None or self.run_dir is None:
                return
            trigger.unlink(missing_ok=True)
            (self.run_dir / "handover").write_text("")
            self.old = (self.fleet, self.fleet_log, self.run_dir)
            self.swap_at = now
            self.swap_phase = "shrinking"
            say("swap: asked run %d to shrink to its anchors at the round break" % self.fleet_runs)
            return
        proc, log, run_dir = self.old
        if self.swap_phase == "shrinking":
            try:
                handed = json.loads((run_dir / "status.json").read_text(encoding="utf-8")).get("handed_over")
            except (OSError, ValueError):
                handed = False
            if handed or proc.poll() is not None or now - self.swap_at > 600:
                self.stop_watchers()
                self.fleet = None                       # the main loop starts the new run
                self.swap_phase = "joining"
                self.swap_at = now
                say("swap: anchors holding the room; starting the new fleet")
        elif self.swap_phase == "joining" and self.fleet is not None:
            accepted = self.fleet_status().get("accepted", 0)
            if accepted >= 2 or proc.poll() is not None or now - self.swap_at > 150:
                if proc.poll() is None:
                    (run_dir / "stop").write_text("")
                    try:
                        proc.wait(timeout=45)
                    except subprocess.TimeoutExpired:
                        proc.kill()
                log.close()
                say("swap: done, %d new bots were in when the anchors left" % accepted)
                rig_host.write_state(swapped_at=time.strftime("%Y-%m-%d %H:%M:%S"))
                self.old = None

    def start_fleet(self, rejoin):
        before = set(LOGS.glob("run-*"))
        args = [sys.executable, "-m", "manager", "--bots", str(self.bots), "--human-name", rig_host.PROFILE]
        if rejoin:
            args += ["--stagger", "1.5", "--first-delay", "0.5"]      # the same crowd coming back
        args += self.extra
        if FLEET_BOTS != BOTS:
            args += ["--log-dir", str(LOGS)]        # run folders stay where the rig and the audits look
        self.fleet_runs += 1
        name = "rig-fleet-%s.log" % time.strftime("%Y%m%d-%H%M%S")
        self.fleet_log = open(LOGS / name, "w")
        self.fleet = subprocess.Popen(args, cwd=str(FLEET_BOTS), stdout=self.fleet_log, stderr=subprocess.STDOUT,
                                      creationflags=NO_WINDOW)
        end = time.time() + 20
        self.run_dir = None
        while time.time() < end and self.run_dir is None:
            new = sorted(set(LOGS.glob("run-*")) - before)
            self.run_dir = new[-1] if new else None
            time.sleep(0.5)
        self.run_commit = commit()
        say("fleet: run %d started on %s, log %s, run folder %s" % (
            self.fleet_runs, self.run_commit, name, self.run_dir.name if self.run_dir else "?"))
        rig_host.write_state(fleet_run=self.run_dir.name if self.run_dir else None, fleet_log=name,
                             fleet_started=time.strftime("%Y-%m-%d %H:%M:%S"), commit=commit(),
                             fleet_pid=self.fleet.pid)
        self.start_watchers()

    def start_watchers(self):
        self.stop_watchers()
        if self.run_dir is None:
            return
        for tool in ("feed_watch.py", "state_watch.py"):
            if not (RIG / tool).exists():
                continue
            out = open(self.run_dir / (tool.replace(".py", "") + ".log"), "w")
            p = subprocess.Popen([sys.executable, "-I", str(RIG / tool), "--port", str(rig_host.PORT),
                                  "--run", str(self.run_dir), "--seconds", "86400"], cwd=str(RIG), stdout=out,
                                 stderr=subprocess.STDOUT, creationflags=NO_WINDOW)
            self.watchers.append((p, out))

    def stop_watchers(self, grace=0):
        """grace: seconds to let the watchers end by themselves (they write their audit files
        when the host closes) before they are terminated."""
        end = time.time() + grace
        while time.time() < end and any(p.poll() is None for p, _ in self.watchers):
            time.sleep(0.5)
        for p, out in self.watchers:
            if p.poll() is None:
                p.terminate()
                try:
                    p.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    p.kill()
            out.close()
        self.watchers = []

    def fleet_status(self):
        try:
            return json.loads((self.run_dir / "status.json").read_text(encoding="utf-8"))
        except (OSError, ValueError, AttributeError):
            return {}

    def stop_fleet(self, keep_watchers=False):
        if self.old is not None and self.old[0].poll() is None:
            (self.old[2] / "stop").write_text("")
            try:
                self.old[0].wait(timeout=45)
            except subprocess.TimeoutExpired:
                self.old[0].kill()
        if self.fleet is not None and self.fleet.poll() is None:
            (LOGS / "stop").write_text("")
            try:
                self.fleet.wait(timeout=60)
            except subprocess.TimeoutExpired:
                self.fleet.kill()
        (LOGS / "stop").unlink(missing_ok=True)
        if not keep_watchers:
            self.stop_watchers()
        if self.fleet_log:
            self.fleet_log.close()

    # -- match --------------------------------------------------------------------------
    def fresh_status(self):
        """The fleet's status.json if it was written in the last 30 s, else {}."""
        st = self.fleet_status()
        try:
            age = time.time() - time.mktime(time.strptime(st.get("time", ""), "%Y-%m-%d %H:%M:%S"))
        except (ValueError, TypeError):
            return {}
        return st if age < 30 else {}

    def tend_match(self):
        """Keep the match going. What phase the room is in comes from the bots themselves (the
        host's GameState, in the fleet's status.json): that is the game's own word and does not
        need the debugger, which the audit watchers keep busy during a match. In the Game Lobby
        with bots in and nobody mid-join, START is pressed. Screenshots are only used to notice
        a host that fell back to the menus or sits on a dialog."""
        now = time.time()
        if now - self.last_start_press < 12:
            return
        self.last_start_press = now
        st = self.fresh_status()
        phase = st.get("round_phase", 0)
        states = st.get("states", {})
        joined = sum(states.get(k, 0) for k in ("lobby", "ready", "match"))
        joining = sum(states.get(k, 0) for k in ("starting", "connect", "hello", "connected", "arbitrate"))
        if phase in (3, 4):
            self.last_play_at = now
            if self.match_since is None:
                self.match_since = now
                say("match running (the bots report phase %d); this run's clock starts" % phase)
            self.lobby_since = None
            return
        if phase in (1, 2) and joined >= 1:
            self.lobby_since = self.lobby_since or now
            if joining == 0 and now - self.lobby_since >= 8:
                ok = rig_host.press_button("start")
                say("host: START pressed in the lobby (%d bots in) -> %s" % (joined, "sent" if ok else "debugger busy"))
            return
        # no word from the bots: look at the screen (host walk leftovers, menus, dialogs)
        try:
            screen = rig_host.screen_now("tend")
        except Exception as e:                      # noqa: BLE001  the debugger can stall
            if type(e).__name__ != self.last_screen:
                say("host: screen read failed (%s)" % type(e).__name__)
                self.last_screen = type(e).__name__
            return
        if screen != self.last_screen:
            say("host screen: %s" % screen)
            self.last_screen = screen
            rig_host.write_state(screen=screen)
        if screen in ("dialog", "main_lobby", "adhoc_lobby", "title", "keyboard"):
            # rig walk guard: a host that was in a round a minute ago is between games (map load,
            # end screens), not lost; walking it then pulls it out of the match the bots are in.
            # Walk only after 3 out-of-game reads and 60 s with no round in play.
            self.out_of_game += 1
            if self.out_of_game >= 3 and now - self.last_play_at >= 60:
                result = rig_host.walk_to_game_lobby(lambda t: None, timeout=240,
                                                     should_stop=lambda: (LOGS / "stop-rig").exists())
                if result in ("lost", "timeout"):
                    rig_host.down(say)             # the next pass starts a fresh instance
                say("host: walked back to a game -> %s" % result)
                rig_host.write_state(state=result, lobby_at=time.strftime("%Y-%m-%d %H:%M:%S"))
                self.out_of_game = 0
        else:
            self.out_of_game = 0

    # -- loop ---------------------------------------------------------------------------
    def run(self):
        LOGS.mkdir(parents=True, exist_ok=True)
        stop = LOGS / "stop-rig"
        stop.unlink(missing_ok=True)
        say("rig: %d bots, extra options %s" % (self.bots, self.extra))
        rejoin = False
        t_started = time.time()
        try:
            while not stop.exists() and (self.t_end is None or time.time() < self.t_end):
                if not rig_host.host_alive() and not (LOGS / "hold").exists():
                    self.pretest()                  # before an instance boots: the PC is quiet then
                if not self.ensure_host():
                    for _ in range(12):
                        if stop.exists():
                            break
                        time.sleep(5)
                        if self.ram_steady():
                            break
                    continue
                if self.until and time.strftime("%H:%M") >= self.until and time.strftime("%H:%M") < "23:59"                         and time.time() - t_started > 120:
                    say("rig: it is %s, stopping as asked (--until %s)" % (time.strftime("%H:%M"), self.until))
                    break
                if self.cycle and self.match_since and time.time() - self.match_since >= self.cycle:
                    # a run is a fixed stretch of match time: end it, give the audit a moment and
                    # the tree time to move on, then start over on whatever is on disk
                    say("cycle: run %d played %.1f minutes; closing the fleet, next run in %d s" % (
                        self.fleet_runs, (time.time() - self.match_since) / 60.0, self.gap))
                    self.end_run()
                    self.stop_fleet(keep_watchers=True)
                    if self.same_room_next():
                        say("cycle: the next run plays the same room; the host stays up")
                    else:
                        rig_host.down(lambda t: None)
                    self.stop_watchers(grace=20)
                    rig_host.write_state(run_ended=time.strftime("%Y-%m-%d %H:%M:%S"),
                                         last_run=self.run_dir.name if self.run_dir else None,
                                         next_run_at=time.strftime("%Y-%m-%d %H:%M:%S",
                                                                   time.localtime(time.time() + self.gap)))
                    self.fleet = None
                    self.last_screen = None
                    self.full_runs += 1
                    if self.max_runs and self.full_runs >= self.max_runs:
                        say("rig: %d full run(s) done, stopping as asked (--runs %d)" % (self.full_runs, self.max_runs))
                        break
                    end_gap = time.time() + self.gap
                    self.pretest()                  # inside the gap: about 36 s of it
                    while time.time() < end_gap and not stop.exists():
                        time.sleep(2)
                    continue
                self.swap_step()
                if self.old is not None and self.swap_phase == "shrinking":
                    self.tend_match()
                    time.sleep(3)
                    continue
                if self.fleet is None or self.fleet.poll() is not None:
                    if self.fleet is not None:
                        rc = self.fleet.returncode
                        say("fleet: run %d ended with exit code %s" % (self.fleet_runs, rc))
                        self.stop_watchers()
                        if rc not in (3, 4):
                            say("rig: fleet exit %s is not a restart; stopping" % rc)
                            break
                        rejoin = rc == 3
                        if rc == 4:
                            self.fleet = None        # host checked on the next pass, then a new run
                            time.sleep(5)
                            continue
                    if not self.pretest():
                        self.fleet = None            # a new commit is tested again
                        time.sleep(15)
                        continue
                    self.start_fleet(rejoin or self.old is not None)
                    rejoin = False
                self.tend_match()
                time.sleep(5)
        except KeyboardInterrupt:
            pass
        finally:
            say("rig: stopping")
            self.end_run("rig stopped")
            rig_host.write_state(run_ended=time.strftime("%Y-%m-%d %H:%M:%S"),
                                 last_run=self.run_dir.name if self.run_dir else None, next_run_at=None)
            self.stop_fleet(keep_watchers=True)
            rig_host.down(say)
            self.stop_watchers(grace=20)
            stop.unlink(missing_ok=True)
        return 0


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    extra = []
    if "--" in argv:
        i = argv.index("--")
        argv, extra = argv[:i], argv[i + 1:]
    ap = argparse.ArgumentParser(prog="python -m manager.rig")
    ap.add_argument("--bots", type=int, default=15)
    ap.add_argument("--hours", type=float, default=0, help="stop after this many hours (0 = until stop-rig)")
    ap.add_argument("--cycle-minutes", type=float, default=CYCLE_MINUTES,
                    help="end each run after this many minutes of match, then start a new host and fleet "
                         "(default 10; 0 = one run until stop-rig)")
    ap.add_argument("--quick", action="store_true", help="5-minute runs, for a quick check")
    ap.add_argument("--runs", type=int, default=0,
                    help="stop the rig after this many full runs (0 = keep cycling)")
    ap.add_argument("--gap", type=int, default=GAP_S,
                    help="seconds between cycled runs (default 60; a file named hold keeps the next start back)")
    ap.add_argument("--until", help="local time HH:MM at which the rig stops by itself")
    ap.add_argument("--iso", help="disc image the host boots (default: the rig's copy work/iso/FTB2.iso)")
    ap.add_argument("--fleet-tree", help="folder with a work/bots tree the fleet runs from instead of this one "
                                         "(to try the bot code of one commit under today's manager)")
    ap.add_argument("--fleet-label", default="", help="what to call that tree in logs and run records")
    ap.add_argument("--own-server", action="store_true",
                    help="serve the ad hoc lobby ourselves on 127.0.0.1:27312 (the packaged product's mode A) "
                         "instead of PPSSPP's built-in server, which then stays off")
    ap.add_argument("--cores", type=int, default=0,
                    help="pin the rig to this many logical processors (0 = spread over all of them, the "
                         "default: no single core runs hot)")
    ap.add_argument("--normal-priority", action="store_true", help="do not lower the rig's priority")
    a = ap.parse_args(argv)
    LOGS.mkdir(parents=True, exist_ok=True)
    if not a.normal_priority:
        # the host, the fleet and the watchers are all started from here and inherit both
        mask = go_easy(a.cores)
        say("rig: below-normal priority, processor mask 0x%X" % mask)
    if a.fleet_tree:
        global FLEET_BOTS, FLEET_LABEL
        FLEET_BOTS = Path(a.fleet_tree).resolve() / "work" / "bots"
        FLEET_LABEL = a.fleet_label or "tree %s" % Path(a.fleet_tree).name
        if not (FLEET_BOTS / "manager" / "__main__.py").exists():
            print("no work/bots/manager in %s" % a.fleet_tree)
            return 2
        say("rig: fleet runs from %s (%s)" % (FLEET_BOTS, FLEET_LABEL))
    if a.iso:
        rig_host.ISO = Path(a.iso).resolve()
        say("rig: host boots %s" % rig_host.ISO)
    server = None
    if a.own_server:
        from . import netpath  # noqa: F401
        from adhoc.mock_server import MockAdhocServer
        server = MockAdhocServer("127.0.0.1", 27312)
        server.start()
        LOGS.mkdir(parents=True, exist_ok=True)
        say("rig: own ad hoc server on 127.0.0.1:27312")
    try:
        return Rig(a.bots, extra, a.hours, QUICK_MINUTES if a.quick else a.cycle_minutes, a.gap, a.until,
                   a.runs).run()
    finally:
        if server is not None:
            server.stop()


if __name__ == "__main__":
    sys.exit(main())
