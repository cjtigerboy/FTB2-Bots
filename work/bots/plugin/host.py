"""FTB2-Bots — Created by Clayton Collins (@cjtigerboy), MIT License.

The plugin host (switch plugin_host): runs the package's small game-memory features
next to PPSSPP, about 10 times a second, through the package PPSSPP's own debugger on
127.0.0.1. One feature per file in this folder, each behind its own switch in
brain/switches.py; a feature that keeps failing is switched off for the rest of the session
and logged, never the game.

    host = PluginHost(port, root, log); host.start() ... host.stop()       (the launcher)
    python -m plugin.host --port 45200 --root <package> [--seconds N]       (by hand, tests)
    python -m plugin.host --exe <PPSSPP exe> --root <package> [--writes]    (process memory, FTB363)

Two ways to the game's memory: the PPSSPP debugger (port; every request briefly stops the
emulated CPU, so it costs game speed: test copies only) or, with exe given, the package PPSSPP's
own process memory (plugin/procmem.py: never stops the emulator). Process memory is opened
read-only unless writes are on (switch plugin_writes); features that write (my_name,
test_tools) are left off without it.

A feature is an object with tick(dbg, now); optional: name, start(dbg), stop(dbg).
dbg has read(addr, size), write(addr, data), call(event, **params) (plugin/dbg.py).
"""
import argparse
import os
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from plugin.dbg import Debugger, DebuggerGone          # noqa: E402

GAME_ID = "UCUS98645"
HZ = 10.0
FAIL_LIMIT = 30          # consecutive failed ticks before a feature is switched off for the session


def _switch(name):
    try:
        from brain import switches
        if name not in switches.DEFAULTS:            # switches.on() is True for unknown names: never trust that
            return False
        return bool(switches.on(name))
    except Exception:                                # noqa: BLE001
        return False


def registry(root):
    """(switch, factory) for every feature, in tick order. Factories get the package root."""
    def my_name(r):
        from plugin.names import MyName
        return MyName(str(Path(r) / "my-name.txt"))
    def own_readout(r):
        from plugin.readout import Readout
        return Readout(r)

    def draw_log(r):
        from plugin.readout import Readout
        return Readout(r, everyone=True)

    def test_tools(r):
        from plugin.spectate import TestTools
        return TestTools(r)

    def spawn_rotate(r):
        from plugin.spawns import SpawnRotate
        return SpawnRotate(r)

    return [
        ("my_name", my_name),
        ("spawn_rotate", spawn_rotate),
        ("pos_readout", own_readout),
        ("draw_log", draw_log),
        ("test_tools", test_tools),
    ]


WRITERS = ("my_name", "test_tools", "spawn_rotate")       # features that write game memory


class PluginHost:
    def __init__(self, port, root, log=print, hz=HZ, features=None, exe=None, writes=None, pid=None):
        self.port, self.root, self.log, self.period = int(port or 0), Path(root), log, 1.0 / hz
        self.exe = exe
        self.pid = pid
        self.writes = (_switch("plugin_writes") if writes is None else writes) if exe else True
        self._features = features          # tests hand in their own
        self._stop = threading.Event()
        self._thread = None
        self.active = []
        self.fails = {}
        self.ticks = 0

    def build(self):
        if self._features is not None:
            return list(self._features)
        out = []
        for switch, factory in registry(self.root):
            if not _switch(switch):
                self.log("plugin: %s off (switch)" % switch)
                continue
            if switch in WRITERS and not self.writes:
                self.log("plugin: %s off (it writes game memory; switch plugin_writes is off)" % switch)
                continue
            try:
                f = factory(self.root)
                f.name = getattr(f, "name", None) or switch
                out.append(f)
                self.log("plugin: %s on" % switch)
            except Exception as e:                   # noqa: BLE001
                self.log("plugin: %s could not start: %r" % (switch, e))
        return out

    def start(self):
        self.active = self.build()
        if not self.active:
            self.log("plugin: no features on; host not started")
            return False
        self._thread = threading.Thread(target=self._run, name="plugin-host", daemon=True)
        self._thread.start()
        return True

    def stop(self, wait=3.0):
        self._stop.set()
        if self._thread is not None:
            self._thread.join(wait)

    def _connect(self):
        """Wait for PPSSPP's debugger (or its process memory) and for our game to be running."""
        if self.exe:
            from plugin import procmem
            said = None
            while not self._stop.is_set():
                m = procmem.attach(self.exe, writable=self.writes, pid=self.pid)
                if m is not None:
                    return m
                if procmem.last_why != said:         # say why once per change, not every 2 s
                    said = procmem.last_why
                    self.log("plugin: waiting for the package PPSSPP's memory: %s" % said)
                self._stop.wait(2.0)
            return None
        while not self._stop.is_set():
            try:
                d = Debugger(self.port)
                gid = d.game_id()
                if gid == GAME_ID:
                    return d
                d.close()
            except (DebuggerGone, RuntimeError, OSError, ValueError):
                pass
            self._stop.wait(2.0)
        return None

    def _run(self):
        connects = 0
        while not self._stop.is_set() and self.active:
            d = self._connect()
            if d is None:
                return
            connects += 1
            how = ("the package PPSSPP's memory (%s)" % ("read and write" if self.writes else "read only")) \
                if self.exe else "the package PPSSPP's debugger (127.0.0.1:%d)" % self.port
            self.log("plugin: connected to %s%s" % (how, "" if connects == 1 else ", again"))
            for f in list(self.active):
                if hasattr(f, "start"):
                    self._guard(f, lambda f=f: f.start(d))
            try:
                while not self._stop.is_set() and self.active:
                    t0 = time.monotonic()
                    for f in list(self.active):
                        self._guard(f, lambda f=f: f.tick(d, time.time()))
                    self.ticks += 1
                    if self.exe and self.ticks % 20 == 0 and not (d.alive() and d.in_game()):
                        raise DebuggerGone("the game is no longer running")
                    self._stop.wait(max(0.0, self.period - (time.monotonic() - t0)))
            except DebuggerGone:
                self.log("plugin: debugger connection lost; waiting for PPSSPP")
            finally:
                for f in list(self.active):
                    if hasattr(f, "stop"):
                        try:
                            f.stop(d)
                        except Exception:            # noqa: BLE001
                            pass
                d.close()

    def _guard(self, f, fn):
        try:
            fn()
            self.fails[f.name] = 0
        except DebuggerGone:
            raise
        except Exception as e:                       # noqa: BLE001
            n = self.fails.get(f.name, 0) + 1
            self.fails[f.name] = n
            if n == 1:
                self.log("plugin: %s error: %r" % (f.name, e))
            if n >= FAIL_LIMIT:
                self.active.remove(f)
                self.log("plugin: %s switched off for this session after %d failures in a row" % (f.name, n))


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=0)
    ap.add_argument("--exe", help="the PPSSPP executable whose process memory to use (instead of the debugger)")
    ap.add_argument("--writes", action="store_true", help="with --exe: open for writing too")
    ap.add_argument("--pid", type=int, help="with --exe on Linux: which PPSSPP when several run the same exe")
    ap.add_argument("--root", default=os.getcwd())
    ap.add_argument("--seconds", type=float, default=0)
    a = ap.parse_args(argv)
    if not a.port and not a.exe:
        ap.error("give --port or --exe")
    host = PluginHost(a.port, a.root, exe=a.exe, writes=a.writes if a.exe else None, pid=a.pid)
    if not host.start():
        return 1
    t0 = time.time()
    try:
        while not a.seconds or time.time() - t0 < a.seconds:
            time.sleep(0.5)
    except KeyboardInterrupt:
        pass
    host.stop()
    print("ticks %d, features %s" % (host.ticks, [f.name for f in host.active]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
