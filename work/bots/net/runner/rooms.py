"""Rooms the game spawns players in and the nav has no cells for (switch spawn_rooms, FTB234).

Tripwire: two of the Mercenaries' round-start spawns, (-176.6, 55.0, 1247.9) and (-176.6, 55.0,
1277.9), are in the oil-rig room at 55 (player report, 2026-11-16: "as mercs we spawn in like oil
rig room", ramps all over). The nav has no cells there: the deck over it at 71 and the ground
under it at 10. node_at gave the deck's cell, every step was refused (no cell at the body's
height), and the bot stood at its spawn until the round ended (sweep cards on 9e19a89 and
b470e99: up to 608 alive bot-seconds by 7 bots within 6 m, a longest spell of 275 s, "inside
solid" at the deck's cell (-157, 1258) for 7.2 % of alive samples).

work/nav/data/rooms.json (work/nav/tools/build_rooms.py) holds each such room as the collision
mesh walked from the spawn on a 0.25 m lattice with the body's step test, and for each cell the
number of walked steps to the nearest cell where the nav's own floor carries on (an exit).
While a body stands on a room's cell, exit_point() gives the next cell toward the exit and
exit_step() its floor; once the body is on the nav's floor the plan takes over again. The nav
itself is not changed: nothing plans into the room, and no other map is touched.
"""
import array
import base64
import json
import math
import os
import zlib

from . import floors as FLOORS
from . import room_floor as ROOM_FLOOR
from . import room_air as ROOM_AIR

STEP = 6.5           # the game's step (runner/sweep.py STEP)
FAR = 65535          # a cell with no walked way out
CLOSE = 2.5          # within a cell of the next place
_lists = {}          # (map id, data dir) -> [room] or None
_N4 = ((1, 0), (-1, 0), (0, 1), (0, -1))


def _on():
    try:
        from brain import switches
        return switches.on("spawn_rooms")
    except ImportError:
        return True


class Room(object):
    def __init__(self, d):
        self.name = d.get("name", "room")
        self.x_min, self.z_min = float(d["x_min"]), float(d["z_min"])
        self.cell = float(d["cell"])
        self.ix0, self.iz0 = int(d["ix0"]), int(d["iz0"])
        self.width, self.rows = int(d["width"]), int(d["rows"])
        self.h = d["h"]
        out = array.array("H")
        out.frombytes(zlib.decompress(base64.b64decode(d["out"])))
        if array.array("H", [1]).tobytes() != b"\x01\x00":
            out.byteswap()
        self.out = out
        if len(self.h) != self.width * self.rows or len(out) != len(self.h):
            raise ValueError("room size")
        self.exits = dict((int(o), int(n)) for o, n in d.get("exits", ()))

    def key(self, x, z):
        return int(math.floor((x - self.x_min) / self.cell)) - self.ix0, int(math.floor((z - self.z_min) / self.cell)) - self.iz0

    def centre(self, lx, lz):
        return self.x_min + (lx + self.ix0 + 0.5) * self.cell, self.z_min + (lz + self.iz0 + 0.5) * self.cell

    def at(self, x, y, z):
        """The walked cell (lx, lz, offset) under (x, z) within a step of y, or, a body being a
        little off the walked cells (a step overshoots a corner), the neighbour cell nearest the
        exit; None when there is none."""
        lx, lz = self.key(x, z)
        best = None
        for dz in (0, -1, 1):
            for dx in (0, -1, 1):
                cx, cz = lx + dx, lz + dz
                if 0 <= cx < self.width and 0 <= cz < self.rows:
                    o = cz * self.width + cx
                    if self.h[o] is not None and abs(self.h[o] - y) <= STEP and self.out[o] < FAR:
                        if dx == 0 and dz == 0:
                            return cx, cz, o
                        if best is None or self.out[o] < self.out[best[2]]:
                            best = (cx, cz, o)
        return best


def _entry(map_id, data_dir=None):
    key = (map_id, data_dir)
    if key not in _lists:
        entry = None
        try:
            with open(os.path.join(data_dir or FLOORS._data_dir(), "rooms.json")) as f:
                d = json.load(f)
            if d.get("format") == 1:
                entry = [Room(r) for r in d["maps"][map_id]["rooms"]]
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            entry = None
        _lists[key] = entry
    return _lists[key]


def rooms(nav, data_dir=None):
    if not _on() or nav is None:
        return ()
    return _entry(getattr(nav, "map_id", None), data_dir) or ()


def exit_point(nav, x, y, z, data_dir=None):
    """(x, y, z) of the next place toward the room's exit while the body stands in a room, else
    None. On an exit cell it is the nav cell the walk stepped onto."""
    for r in rooms(nav, data_dir):
        c = r.at(x, y, z)
        if c is None:
            continue
        lx, lz, o = c
        d = r.out[o]
        if d == 0:
            n = r.exits.get(o)
            return nav.pos(n) if n is not None else None
        best = None
        for dx, dz in _N4:
            nx, nz = lx + dx, lz + dz
            if 0 <= nx < r.width and 0 <= nz < r.rows:
                no = nz * r.width + nx
                if r.h[no] is not None and r.out[no] < d and abs(r.h[no] - r.h[o]) <= STEP:
                    if best is None or r.out[no] < r.out[best[2]]:
                        best = (nx, nz, no)
        if best is None:
            return None
        cx, cz = r.centre(best[0], best[1])
        return cx, r.h[best[2]], cz
    return ROOM_FLOOR.back_to_floor(nav, rooms(nav, data_dir), x, y, z)   # FTB290: off the walked floor


def exit_step(nav, x, y, z, to, nx, nz, mesh=None, data_dir=None):
    """Height for a step toward `to` (from exit_point), or None. Taken when it gets closer, or
    ends within a cell of `to` (a step is longer than a cell, and the pad's stick turns the
    heading in steps), and lands on a walked cell of the room or on the nav's own floor (a
    step never leaves the walked way); the height is the mesh's floor within a step there,
    else the cell's."""
    left = math.hypot(to[0] - x, to[2] - z)
    after = math.hypot(to[0] - nx, to[2] - nz)
    if after >= left and after > CLOSE:
        return None
    h = None
    if mesh is not None:
        try:
            h = mesh.ground_y(nx, nz, y, reach=STEP, depth=2.0 * STEP)
        except Exception:
            h = None
        if h is not None and abs(h - y) > STEP:
            h = None
    if h is None:
        here = rooms(nav, data_dir)                                        # FTB290: never in the air
        h = ROOM_FLOOR.cell_height(here, nx, y, nz, ROOM_FLOOR.drop_for(here, x, y, z))
        if h is None:
            h = y + (to[1] - y) * min(1.0, max(0.0, left - after) / max(left, 1e-6))
            if ROOM_FLOOR._on() and not _nav_floor(nav, nx, h, nz):
                return ROOM_AIR.step(nav, here, mesh, x, y, z, to, left, after, _nav_floor)   # FTB340
    if any(r.at(nx, h, nz) is not None for r in rooms(nav, data_dir)) or _nav_floor(nav, nx, h, nz):
        return h
    return ROOM_AIR.step(nav, rooms(nav, data_dir), mesh, x, y, z, to, left, after, _nav_floor)   # FTB340


def _nav_floor(nav, x, y, z):
    """True when a walkable cell of the nav at (x, z) is within 3.5 units of y (an exit's cell)."""
    try:
        n = nav.node_at(x, y, z)
        return n is not None and abs(nav.pos(n)[1] - y) <= 3.5
    except Exception:
        return False
