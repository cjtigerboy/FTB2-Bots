"""The player's own spawn moves every round (FTB364, switch spawn_rotate; needs plugin_writes).

Player report (2026-11-18 3:56 AM): "my spawn is the same on each map, it never rotates or
changes, my spawn needs to change each round just like the bots". His game always places his
soldier on his own slot's spawn record (slot 1 set 0 at a round start, slot 1 set 1 at a Classic
respawn; slot 0 on the cloud rig's Market Day).

The level's spawn records sit in game memory in the same 12-byte layout as the map files
(work/nav/tools/aimission.py): u32 packed cell (bits 0-5 grid, 6-18 x cell, 19-31 z cell),
u16 flags (bits 0-2 facing, bit 4 set, bit 5 side), u8 group, u8 slot, u32. Found on the rig
2026-11-18: with his slot's cell and flags swapped for another base record's, the game put him on
that record at the next round reset. Nothing else changes: the records stay a permutation of
the game's own (cells and facings swapped in pairs, group and slot bytes untouched), only group
0 (his side's base) of his own set is used, and the next level loads fresh records.

Each time the game has put him on one of his slot's records (his soldier's cell, body +0xF4,
equals that record's cell), HOLD seconds later (the bots pick their own reset spots about a
second after his, reading the file, which still names the spot he is on) that record is swapped with a random other base record of the same
side and set, so the NEXT placement differs. The next spot of both sets is written to
<root>/logs/plugin/next-spawn.json for the bots ({"t", "map", "spots": [{"set", "x", "z",
"cell"}]}), so a bot can keep clear of it before the game puts him there.
"""
import json
import os
import random
import struct
import time
from pathlib import Path

from plugin import soldiers as S

REC = 12
CELL_OFF = 0xF4                     # body +0xF4: the soldier's current packed cell
SEARCH = (0x08800000, 0x0A000000)
CHECK = 0.5                         # seconds between checks
NEAR = 40                           # cells: base records lie within a few metres of each other
HOLD = 6.0                          # seconds the record (and the file) keep the spot he was just put on


def unpack(c):
    return c & 0x3F, (c >> 6) & 0x1FFF, c >> 19


def side_alt(flags):
    return (flags >> 5) & 1, (flags >> 4) & 1


class SpawnRotate:
    switch = "spawn_rotate"

    def __init__(self, root, rng=None, nav_dir=None):
        self.root = Path(root)
        self.rng = rng or random.Random(os.urandom(8))
        self.nav_dir = nav_dir
        self.next_check = 0.0
        self.table = None           # (lo, hi): addresses of the first and last record
        self.mine = {}              # set (alt) -> address of his slot's record
        self.side = None
        self.own = S.OwnBody()
        self.map_id = None
        self.out = self.root / "logs" / "plugin" / "next-spawn.json"
        self.moves = 0
        self.home = {}              # record address -> the cell the game had there (his own first spots)
        self._navcells = None
        self._navmap = None
        self.pending = {}           # record address -> time to move it on (he was just put there)

    # ------------------------------------------------------------------ table
    def _rec(self, dbg, a):
        c, fl, g, s = struct.unpack("<IHBB", dbg.read(a, 8))
        return c, fl, g, s

    def _near(self, c, g0, x0, z0):
        """A real base record: same grid, within NEAR cells of his own slot's first spot, and
        (when the nav map is known) one of the map's spawn records. Keeps junk at the table's
        edges out."""
        g, x, z = unpack(c)
        if g != g0 or abs(x - x0) > NEAR or abs(z - z0) > NEAR:
            return False
        return self._navcells is None or (g, x, z) in self._navcells

    @staticmethod
    def _plausible(c, fl, g, s):
        return c != 0 and (c & 0x3F) < 16 and g < 3 and s < 16 and fl < 0x40

    def _find(self, dbg, cell):
        """His record: a plausible group-0 record whose cell is his; then the table around it."""
        pat = struct.pack("<I", cell)
        for base in range(SEARCH[0], SEARCH[1], 0x100000):
            mem = dbg.read(base, 0x100000)
            i = mem.find(pat)
            while i >= 0:
                if i % 4 == 0 and i + REC <= len(mem):
                    c, fl, g, s = struct.unpack_from("<IHBB", mem, i)
                    if g == 0 and self._plausible(c, fl, g, s):
                        a = base + i
                        lo = hi = a
                        while self._plausible(*self._rec(dbg, lo - REC)):
                            lo -= REC
                        while self._plausible(*self._rec(dbg, hi + REC)):
                            hi += REC
                        if (hi - lo) // REC + 1 >= 8:
                            return a, (lo, hi)
                i = mem.find(pat, i + 1)
        return None, None

    def _records(self, dbg):
        lo, hi = self.table
        blob = dbg.read(lo, hi - lo + REC)
        return [(lo + k, ) + struct.unpack_from("<IHBB", blob, k) for k in range(0, len(blob), REC)]

    # ------------------------------------------------------------------ the move
    def _rotate(self, dbg, recs, addr):
        me = [r for r in recs if r[0] == addr][0]
        side, alt = side_alt(me[2])
        g0, x0, z0 = unpack(self.home.get(addr, me[1]))
        others = [r for r in recs if r[0] != addr and r[3] == 0 and side_alt(r[2]) == (side, alt)
                  and r[1] != me[1] and self._near(r[1], g0, x0, z0)]
        if not others:
            return
        t = self.rng.choice(others)
        a6, b6 = dbg.read(addr, 6), dbg.read(t[0], 6)
        dbg.write(addr, b6)
        dbg.write(t[0], a6)
        self.moves += 1

    def _publish(self, dbg, now):
        spots = []
        nav = self._nav()
        for alt, addr in sorted(self.mine.items()):
            c, fl, g, s = self._rec(dbg, addr)
            grid, ix, iz = unpack(c)
            x = z = None
            if nav is not None:
                n = nav.node_from_cell(grid, ix, iz)
                if n is not None:
                    x, _, z = nav.pos(n)
            spots.append({"set": alt, "cell": [grid, ix, iz], "facing": fl & 7,
                          "x": None if x is None else round(x, 1), "z": None if z is None else round(z, 1)})
        try:
            self.out.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.out.with_suffix(".tmp")
            tmp.write_text(json.dumps({"t": round(now, 1), "map": self.map_id, "spots": spots}), encoding="utf-8")
            os.replace(tmp, self.out)
        except OSError:
            pass

    def _nav(self):
        """The nav map whose base spawn cells match this table (for world x, z), or None."""
        if self.map_id is not None:
            return self._navmap
        self.map_id, self._navmap = "", None
        try:
            import sys
            folder = self.nav_dir
            if folder is None:
                from brain.worldmap import nav_folder
                folder = nav_folder()
            if folder is None:
                return None
            if folder not in sys.path:
                sys.path.insert(0, folder)
            from navmap import NavMap, list_maps
            cells = self._cells
            for info in list_maps():
                nav = NavMap.load(info["map_id"])
                have = {(s["grid"], s["ix"], s["iz"]) for mode in nav.modes() for s in nav.spawns(mode)}
                if len(cells & have) >= 0.9 * len(cells):   # a junk record at the table's edge is allowed
                    self.map_id, self._navmap, self._navcells = info["map_id"], nav, have
                    break
        except Exception:                            # noqa: BLE001  world x, z are a convenience
            pass
        return self._navmap

    # ------------------------------------------------------------------ tick
    def tick(self, dbg, now):
        if now < self.next_check:
            return
        self.next_check = now + CHECK
        v = self.own.read(dbg, now)
        if v is None:
            return
        cell = struct.unpack("<I", dbg.read(self.own.ptr + CELL_OFF, 4))[0]
        if self.table is not None:
            recs = self._records(dbg)
            if not any(self._plausible(*r[1:]) for r in recs[:1]):
                self.table, self.mine, self.map_id, self.pending = None, {}, None, {}   # a new level
        if self.table is None:
            if now < getattr(self, "retry", 0.0):
                return
            addr, table = self._find(dbg, cell)
            if addr is None:
                self.retry = now + 10.0              # a full search reads 24 MB: not every half second
                return
            self.table = table
            recs = self._records(dbg)
            me = [r for r in recs if r[0] == addr][0]
            side, alt = side_alt(me[2])
            self.side = side
            self.mine = {alt: addr}
            for r in recs:                           # his slot's record in the other set
                if r[3] == 0 and r[4] == me[4] and side_alt(r[2]) == (side, 1 - alt):
                    self.mine[1 - alt] = r[0]
            self._cells = {unpack(r[1]) for r in recs if r[3] == 0}
            self.map_id, self._navcells, self._navmap = None, None, None
            self.home = {a: [r for r in recs if r[0] == a][0][1] for a in self.mine.values()}
            self._nav()
            for a in self.mine.values():             # both sets move on from the start
                self._rotate(dbg, self._records(dbg), a)
            self._publish(dbg, now)
            return
        recs = self._records(dbg)
        placed = [a for a in self.mine.values() if [r for r in recs if r[0] == a][0][1] == cell]
        for a in placed:
            self.pending.setdefault(a, now + HOLD)
        due = [a for a, t in self.pending.items() if now >= t]
        if due:
            for a in due:                            # the bots have picked their spots by now
                del self.pending[a]
                self._rotate(dbg, self._records(dbg), a)
            self._publish(dbg, now)
        elif not placed and any(r[1] == cell and r[3] == 0 and side_alt(r[2])[0] != self.side for r in recs):
            self.table, self.mine, self.pending = None, {}, {}   # the teams changed sides: find his slot again
