"""Rooms the game spawns players in and the nav has no cells for (FTB234, switch spawn_rooms).

Dev tool. For every Demolition spawn whose mesh floor has no nav cell within 1.3 m of its
height, walks the collision mesh from the spawn on a lattice of 0.25 m cells (the stairs and
ramps out of such a room are a metre wide or less): a step to a neighbour cell is taken when the
step test along the move (runner/sweep.py: pieces of 2.5 units no higher than a step, the line
0.7 m over the ground free, 2.5 units past the step free) finds the way clear and the floor
there is within a step (6.5) up or down. The walk does not go where the nav has a cell within
1.3 m of the floor (the nav's own floor, stored a little off), and it ends at cells the nav has
at the walked height (within 3 units): those of them on the nav's main two-way part, as the
runner has it (floors, runs, slides, joins, links, wall cuts, the mesh mask), are the exits. Each cell then gets its number of
steps to the nearest exit, along the walked steps. data/rooms.json holds the cells' heights and
those numbers per room; work/bots/net/runner/rooms.py walks a body out by them. A walk that
never meets the nav is left out (and printed).

Usage: python build_rooms.py [--write] [map_id ...]
  --write   writes data/rooms.json (every map of the run replaces its own entry)
"""
import array
import base64
import collections
import json
import math
import os
import sys
import zlib

HERE = os.path.dirname(os.path.abspath(__file__))
NAV = os.path.abspath(os.path.join(HERE, ".."))
BOTS = os.path.abspath(os.path.join(HERE, "..", "..", "bots"))
for p in (NAV, BOTS, os.path.join(BOTS, "net")):
    if p not in sys.path:
        sys.path.insert(0, p)

from navmap import NavMap, list_maps            # noqa: E402
from brain_map import BrainMap                  # noqa: E402
from brain.interface import Vec3                # noqa: E402
from runner import floors as FLOORS             # noqa: E402
from runner import levels as LEVELS             # noqa: E402
from runner import links as LINKS               # noqa: E402
from runner import runs as RUNS                 # noqa: E402
from runner import seams as SEAMS               # noqa: E402
from runner import slides as SLIDES             # noqa: E402
from runner import sweep as SWEEP               # noqa: E402
from runner import walls as WALLS               # noqa: E402

PATH = os.path.join(NAV, "data", "rooms.json")
NOTE = ("Rooms the game spawns players in and the nav has no cells for: per map and room, floor heights "
        "on a 0.25 m lattice (null: not walked), each cell's number of steps to the nearest exit (flat, "
        "base64 of zlib of 16-bit numbers) and the exits (cell, nav node). Made by "
        "work/nav/tools/build_rooms.py, read by work/bots/net/runner/rooms.py (switch spawn_rooms, FTB234).")
CELL = 2.5           # lattice of the walk (units)
HAVE = 3.0           # the nav has the floor when one of its cells is this close to it in height
APART = 13.0         # the nav's own floor stored a little off when one of its cells is closer than
                     # this (more than navmap's 1.2 m cell step); Tripwire: the oil-rig room at 55 is
                     # 16 under the deck the nav has at 71
MODES = ("DEFAULT",) # Demolition, the mode the bots play
MIN_OUT = 4          # a spawn a metre or less from the nav is the nav's business (FTB172's walk to
                     # the nearest cell)
LIMIT = 60000        # cells a walk may take before it is given up
_N4 = ((1, 0), (-1, 0), (0, 1), (0, -1))


def floor_at(mesh, x, z, y):
    """The highest mesh floor at (x, z) within a step over y and down to a step under it, or None."""
    return mesh.ground_y(x, z, y, reach=SWEEP.STEP, depth=2.0 * SWEEP.STEP)


def nav_cell(nav, x, y, z, within):
    """A node of the nav at (x, z) whose height is within `within` of y, or None."""
    for g in nav.grids:
        lx, lz = g.local(x, z)
        if g.inside(lx, lz):
            o = lz * g.width + lx
            if g.walk[o] and abs(g.h[o] - y) < within:
                return g.base + o
    return None


def walk(nav, mesh, x, y, z, origin, main=None):
    """Walk the mesh from (x, y, z). (cells, edges, exits): cells {(kx, kz): height}, edges
    {cell: [cell it was stepped to]}, exits {cell: nav node one step on}. Empty when the start
    is the nav's own floor."""
    ox, oz = origin

    def centre(k):
        return ox + (k[0] + 0.5) * CELL, oz + (k[1] + 0.5) * CELL

    k0 = (int(math.floor((x - ox) / CELL)), int(math.floor((z - oz) / CELL)))
    cx, cz = centre(k0)
    h0 = floor_at(mesh, cx, cz, y)
    if h0 is None or nav_cell(nav, cx, h0, cz, APART) is not None:
        return {}, {}, {}
    cells, edges, exits = {k0: h0}, collections.defaultdict(list), {}
    q = collections.deque([k0])
    while q and len(cells) < LIMIT:
        k = q.popleft()
        h = cells[k]
        ax, az = centre(k)
        for dx, dz in _N4:
            n = (k[0] + dx, k[1] + dz)
            bx, bz = centre(n)
            if n in cells:
                if abs(cells[n] - h) <= SWEEP.STEP and SWEEP.blocked(mesh, ax, h, az, bx, bz, SWEEP.CLOSE) is False:
                    edges[k].append(n)
                continue
            nh = floor_at(mesh, bx, bz, h)
            if nh is None or SWEEP.blocked(mesh, ax, h, az, bx, bz, SWEEP.CLOSE) is not False:
                continue
            node = nav_cell(nav, bx, nh, bz, HAVE)
            if node is not None:
                if main is None or node in main:
                    exits.setdefault(k, node)      # only onto the nav's main two-way part
                continue
            if nav_cell(nav, bx, nh, bz, APART) is not None:
                continue
            cells[n] = nh
            edges[k].append(n)
            q.append(n)
    if len(cells) >= LIMIT:
        return {}, {}, {}
    return cells, edges, exits


def steps_out(cells, edges, exits):
    """Each cell's number of walked steps to the nearest exit cell (0 on an exit), or None."""
    back = collections.defaultdict(list)
    for a, bs in edges.items():
        for b in bs:
            back[b].append(a)
    dist = {k: 0 for k in exits}
    q = collections.deque(exits)
    while q:
        b = q.popleft()
        for a in back[b]:
            if a not in dist:
                dist[a] = dist[b] + 1
                q.append(a)
    return dist


def pack(cells, dist, exits, origin, name):
    kx0 = min(k[0] for k in cells)
    kz0 = min(k[1] for k in cells)
    w = max(k[0] for k in cells) - kx0 + 1
    r = max(k[1] for k in cells) - kz0 + 1
    h = [None] * (w * r)
    d = array.array("H", [65535]) * (w * r)
    for (kx, kz), y in cells.items():
        o = (kz - kz0) * w + (kx - kx0)
        h[o] = round(y, 2)
        if (kx, kz) in dist:
            d[o] = min(65534, dist[(kx, kz)])
    if array.array("H", [1]).tobytes() != b"\x01\x00":
        d.byteswap()
    out = [[(kz - kz0) * w + (kx - kx0), node] for (kx, kz), node in sorted(exits.items())]
    return {"name": name, "x_min": origin[0], "z_min": origin[1], "cell": CELL, "ix0": kx0, "iz0": kz0,
            "width": w, "rows": r, "h": h, "out": base64.b64encode(zlib.compress(d.tobytes())).decode("ascii"),
            "exits": out}


def spawns(nav):
    out = []
    for mode in nav.modes():
        if mode not in MODES:
            continue
        for side in (0, 1):
            for group in range(8):
                for s in nav.spawns(mode, side=side, group=group) or ():
                    out.append((mode, (s["x"], s["y"], s["z"])))
    return out


def runner_nav(map_id):
    """The nav as the runner has it before its first path (floors, runs, slides, joins, links,
    wall cuts, the mesh mask) and its main two-way part."""
    for cache in ("_blocked", "_pocket", "_masked"):
        getattr(LEVELS, cache, {}).clear()
    nav = NavMap.load(map_id)
    mesh = BrainMap(nav, mode=nav.modes()[0], vec3=Vec3).mesh
    for m in (FLOORS, RUNS, SLIDES, SEAMS, LINKS, WALLS):
        m.apply(nav)
    LEVELS.mask_mesh_blocked(nav, mesh)
    return nav, mesh, LEVELS._main_scc(LEVELS._adjacency(nav))


def build(map_id, verbose=True):
    """The rooms of one map: [room entry, ...]."""
    nav, mesh, main = runner_nav(map_id)
    origin = (nav.grids[0].x_min, nav.grids[0].z_min)
    rooms, seen = [], []
    for mode, (x, y, z) in spawns(nav):
        fy = floor_at(mesh, x, z, y)
        if fy is None:
            continue
        k = (int(math.floor((x - origin[0]) / CELL)), int(math.floor((z - origin[1]) / CELL)))
        if any(k in c and abs(c[k] - fy) <= HAVE for c in seen):
            continue
        cells, edges, exits = walk(nav, mesh, x, fy, z, origin, main)
        if not cells:
            continue
        seen.append(cells)
        dist = steps_out(cells, edges, exits)
        if k in dist and dist[k] <= MIN_OUT:
            continue
        if k not in dist:
            if verbose:
                print("  %s: the walk from the %s spawn (%.1f, %.1f, %.1f) takes %d cells and finds no way out: left out"
                      % (map_id, mode, x, y, z, len(cells)))
            continue
        name = "room %d (%s spawn %.0f, %.0f, %.0f)" % (len(rooms) + 1, mode, x, y, z)
        rooms.append(pack(cells, dist, exits, origin, name))
        if verbose:
            ys = sorted(cells.values())
            print("  %s: %s, %d cells (heights %.0f to %.0f), %d exit cells, %d out of reach, %.0f m from the spawn out"
                  % (map_id, name, len(cells), ys[0], ys[-1], len(exits), len(cells) - len(dist),
                     dist[k] * CELL / 10.0))
    return rooms


def main(argv):
    write = "--write" in argv
    ids = [a for a in argv if not a.startswith("--")] or [m["map_id"] for m in list_maps()]
    try:
        with open(PATH) as f:
            d = json.load(f)
    except (OSError, ValueError):
        d = {}
    d = {"format": 1, "note": NOTE, "maps": dict(d.get("maps") or {})}
    for map_id in ids:
        rooms = build(map_id)
        if rooms:
            d["maps"][map_id] = {"rooms": rooms}
        else:
            d["maps"].pop(map_id, None)
        print("%-20s %d rooms" % (map_id, len(rooms)))
    if write:
        with open(PATH, "w") as f:
            f.write('{"format": 1,\n "note": %s,\n "maps": {\n' % json.dumps(d["note"]))
            f.write(",\n".join('  %s: %s' % (json.dumps(k), json.dumps(d["maps"][k], separators=(",", ":")))
                               for k in sorted(d["maps"])))
            f.write("\n }\n}\n")


if __name__ == "__main__":
    main(sys.argv[1:])
