"""Test tools (FTB357, switch test_tools, off; test copies only): a spectator cam that follows
any soldier, and mark and recall for the room host's own soldier, driven by a command file.

<root>/plugin-cmd.json (read when it changes), any of:
    {"follow": 102}         the camera and HUD follow soldier 102 (null or 4: back to your own)
    {"mark": "bad-corner"}  remember where your soldier stands now (kept in plugin-marks.json)
    {"recall": "bad-corner"} put your soldier back there
    {"goto": [x, y, z]}     put your soldier at these game units
Following works like NitePR's "Stick to Player": the game's focus pointer (0x08D06218) is held on
the chosen soldier's body and put back on stop. Recall writes the body position (it sticks).
"""
import json
import struct
from pathlib import Path

from plugin import soldiers as S


class TestTools:
    name = "test_tools"

    def __init__(self, root, log=print):
        self.root = Path(root)
        self.cmd = self.root / "plugin-cmd.json"
        self.marks_path = self.root / "plugin-marks.json"
        self.log = log
        self.seen = None
        self.follow = None
        self.own = None

    def _marks(self):
        try:
            return json.loads(self.marks_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    def _command(self):
        try:
            st = self.cmd.stat()
        except OSError:
            return None
        key = (st.st_mtime_ns, st.st_size)
        if key == self.seen:
            return None
        self.seen = key
        try:
            return json.loads(self.cmd.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            self.log("plugin: test_tools: plugin-cmd.json is not valid JSON")
            return None

    def tick(self, dbg, now):
        cmd = self._command()
        bodies = None
        if cmd:
            bodies = S.bodies(dbg)
            mine = bodies.get(S.HOST_OBJECT)
            if "follow" in cmd:
                f = cmd["follow"]
                self.follow = None if f in (None, S.HOST_OBJECT) else int(f)
                if self.follow is None:
                    self._restore(dbg, bodies)
                self.log("plugin: test_tools: camera follows %s" % (self.follow or "your soldier"))
            if mine and "mark" in cmd:
                marks = self._marks()
                marks[str(cmd["mark"])] = mine[1]["pos"]
                self.marks_path.write_text(json.dumps(marks, indent=1), encoding="utf-8")
                self.log("plugin: test_tools: marked %s at %s" % (cmd["mark"], mine[1]["pos"]))
            dst = None
            if "recall" in cmd:
                dst = self._marks().get(str(cmd["recall"]))
            if "goto" in cmd:
                dst = cmd["goto"]
            if mine and dst and len(dst) == 3:
                dbg.write(mine[0] + S.POS, struct.pack("<3f", *[float(c) for c in dst]))
                S._cache.clear()
                self.log("plugin: test_tools: your soldier put at %s" % (dst,))
        if self.follow is not None:
            bodies = bodies or S.bodies(dbg)
            target = bodies.get(self.follow)
            if target is not None:
                dbg.write(S.FOCUS, struct.pack("<I", target[0]))

    def _restore(self, dbg, bodies):
        mine = bodies.get(S.HOST_OBJECT)
        if mine is not None:
            dbg.write(S.FOCUS, struct.pack("<I", mine[0]))

    def stop(self, dbg):
        if self.follow is not None:
            try:
                self._restore(dbg, S.bodies(dbg))
            except Exception:                        # noqa: BLE001
                pass
