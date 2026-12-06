"""Floor the body walks that the nav grid has no cell for (for runner/fill_cells.py, switch fill_cells).

Dev tool. The game's grid leaves some floor out: Thin Ice's ramp from the floor at 28 up to the
rooms at 34 (x 700 to 744, z 1240 to 1252) has no cells, so plans went over a top at 53 and back
down, and a body that walked the ramp anyway was turned back to the plan. This tool finds such
holes from the collision mesh and the body's own sweep (runner/sweep.py), on the nav as the
runner has it before sealed_rooms and the mesh mask (floors, runs, slides, seams, links, walls,
stalls, tents):

- A hole is a straight run (along x or z) of 1 to MAX_GAP cells that are not walkable, between
  two walkable cells of the same grid.
- Each hole cell needs collision floor at its centre within a step (6.5) of the cell before it in
  the run, and the body's sweep must be clear both ways for every step of the run, from one kept
  cell through the hole to the other.
- A cell found is kept only if its joins to every walkable neighbour the planner would join it to
  (8 neighbours, height within the nav's step) are clear both ways, it is not cluttered (the
  runner's stand test), and not inside a closed tent or stall.

- Climb and floor-change cells (kinds 6, 7) are never walked into or filled; one stored more than
  CLIMB_OFF from every floor at its centre goes in the "climb" list at the nearest floor (FTB308).

Cells are only ever added between kept cells, never past the nav's edge, so floor outside the
playing area stays out. work/nav/data/fill.json gets, per map, [grid, lx, lz, height] for each
cell. Usage: python build_fill.py [--write] [map_id ...]
"""
import argparse
import json
import os
import sys

import route_check as RC
from route_check import NavMap, BrainMap, Vec3, list_maps, switches   # noqa: F401
from runner import levels as LEVELS
from runner import sweep as SWEEP
from runner import stalls as STALLS
from runner import tents as TENTS

MAX_GAP = 3
STEP = SWEEP.STEP
OUT = os.path.join(RC.NAV, "data", "fill.json")


def prepare(map_id):
    """nav and mesh as the runner has them where fill_cells applies (before sealed_rooms and the mask)."""
    for cache in ("_blocked", "_pocket", "_masked"):
        getattr(LEVELS, cache, {}).clear()
    nav = NavMap.load(map_id)
    world = BrainMap(nav, mode="DEM", vec3=Vec3)
    for mod in (RC.FLOORS, RC.RUNS, RC.SLIDES, RC.SEAMS, RC.LINKS, RC.WALLS, RC.STALLS, RC.TENTS):
        mod.apply(nav)
    return nav, world.mesh


def _centre(g, lx, lz):
    return (g.x_min + (lx + g.ix0 + 0.5) * g.cell, g.z_min + (lz + g.iz0 + 0.5) * g.cell)


def _floor(mesh, x, z, y):
    """Collision floor at (x, z) within a step of y, or None."""
    return mesh.ground_y(x, z, y, reach=STEP, depth=2.0 * STEP)


def _clear(mesh, a, b):
    """The body's sweep is clear from a to b and back (a, b are (x, y, z))."""
    return SWEEP.blocked(mesh, a[0], a[1], a[2], b[0], b[2], 0.0) is False and \
        SWEEP.blocked(mesh, b[0], b[1], b[2], a[0], a[2], 0.0) is False


def _run(nav, mesh, g, lx, lz, dx, dz):
    """Hole cells [(lx, lz, y)] from walkable (lx, lz) along (dx, dz) to the next walkable cell, or []."""
    o = lz * g.width + lx
    x0, z0 = _centre(g, lx, lz)
    prev = (x0, g.h[o], z0)
    cells = []
    for k in range(1, MAX_GAP + 2):
        cx, cz = lx + dx * k, lz + dz * k
        if not g.inside(cx, cz):
            return []
        co = cz * g.width + cx
        x, z = _centre(g, cx, cz)
        if g.walk[co]:
            if not cells:
                return []
            end = (x, g.h[co], z)
            if abs(end[1] - prev[1]) > STEP or not _clear(mesh, prev, end):
                return []
            return cells
        if k > MAX_GAP:
            return []
        y = _floor(mesh, x, z, prev[1])
        if y is None:
            return []
        here = (x, y, z)
        if not _clear(mesh, prev, here):
            return []
        cells.append((cx, cz, y))
        prev = here
    return []


TOL = 6.0            # a stored height is right when the mesh has floor this close to it (3 re-heights ramp feet: Frosty lost 9 Demolition routes)
CLIMB_KINDS = (6, 7)  # climb and floor-change cells keep the grid's heights: the climb moves read them
MAX_HOPS = 4         # a wrong height is put right this many cells from a cell whose height is right


UP_TOL = 2.0         # ... and none more than this over it (a cell under its floor: Getaway's bodies sent under the ground)


def _height_right(mesh, g, o):
    x, z = _centre(g, o % g.width, o // g.width)
    return mesh.ground_y(x, z, g.h[o], reach=UP_TOL, depth=UP_TOL + TOL) is not None


def _standable(nav, mesh, x, y, z):
    return not LEVELS.cluttered(mesh, x, y, z) and not STALLS.closed(nav, x, y, z) \
        and not TENTS.closed(nav, x, y, z)


def _wrong_heights(nav, mesh, g, right):
    """{(lx, lz): y} for walkable cells whose stored height has no floor under it, entered by the
    body from a cell whose height is right (or one put right), within MAX_HOPS."""
    from collections import deque
    out = {}
    q = deque()
    for o in range(g.size):
        if right[o]:
            q.append((o % g.width, o // g.width, g.h[o], 0))
    while q:
        lx, lz, y, hops = q.popleft()
        if hops >= MAX_HOPS:
            continue
        x, z = _centre(g, lx, lz)
        for dx, dz in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            nx, nz = lx + dx, lz + dz
            if not g.inside(nx, nz):
                continue
            no = nz * g.width + nx
            if not g.walk[no] or right[no] or (nx, nz) in out or g.kind[no] in CLIMB_KINDS:
                continue
            bx, bz = _centre(g, nx, nz)
            by = _floor(mesh, bx, bz, y)
            if by is None or not _clear(mesh, (x, y, z), (bx, by, bz)) or not _standable(nav, mesh, bx, by, bz):
                continue
            out[(nx, nz)] = by
            q.append((nx, nz, by, hops + 1))
    return out


def _cuts(g, mesh, heights):
    """Joins the planner makes to or from a changed cell (8 neighbours, the nav's step) that the
    body's sweep does not walk both ways: [(lx, lz, lx2, lz2)]."""
    out = set()
    for (lx, lz), y in heights.items():
        x, z = _centre(g, lx, lz)
        for dx, dz in ((1, 0), (-1, 0), (0, 1), (0, -1), (1, 1), (1, -1), (-1, 1), (-1, -1)):
            nx, nz = lx + dx, lz + dz
            if not g.inside(nx, nz):
                continue
            no = nz * g.width + nx
            if (nx, nz) in heights:
                ny = heights[(nx, nz)]
            elif g.walk[no]:
                ny = g.h[no]
            else:
                continue
            if abs(ny - y) > 12.0 * (1.5 if dx and dz else 1.0):
                continue                  # the planner does not join these as a plain step
            bx, bz = _centre(g, nx, nz)
            if not _clear(mesh, (x, y, z), (bx, ny, bz)):
                out.add(tuple(sorted(((lx, lz), (nx, nz)))))
    return sorted(a + b for a, b in out)


def find(map_id):
    """{"cells": [[grid, lx, lz, height]], "cuts": [[grid, lx, lz, lx2, lz2]]} for a map."""
    nav, mesh = prepare(map_id)
    cells, cuts, air, climb, void, land, settle, settle_cuts = [], [], [], [], [], [], [], []
    for gi, g in enumerate(nav.grids):
        right = bytearray(1 if g.walk[o] and _height_right(mesh, g, o) else 0 for o in range(g.size))
        heights = _wrong_heights(nav, mesh, g, right)
        for o in range(g.size):           # holes: runs of cells the grid left out between two kept cells
            if not right[o]:
                continue
            lx, lz = o % g.width, o // g.width
            for dx, dz in ((1, 0), (0, 1)):
                run = _run(nav, mesh, g, lx, lz, dx, dz)
                if all(_standable(nav, mesh, *(lambda c: (c[0], y, c[1]))(_centre(g, cx, cz))) and
                       g.kind[cz * g.width + cx] not in CLIMB_KINDS for cx, cz, y in run):
                    for cx, cz, y in run:
                        heights.setdefault((cx, cz), y)
        cells += [[gi, cx, cz, round(y, 2)] for (cx, cz), y in sorted(heights.items())]
        cuts += [[gi] + list(c) for c in _cuts(g, mesh, heights)]
        a = _air(g, mesh, right, heights)
        air += [[gi, cx, cz] for cx, cz in a]
        void += [[gi, cx, cz] for cx, cz in _void(g, mesh, right, heights, a)]
        st = _settle(nav, g, mesh, right, heights, a)
        settle += [[gi, cx, cz, round(y, 2)] for (cx, cz), y in sorted(st.items())]
        base_cuts = set(tuple(c) for c in _cuts(g, mesh, heights))
        settle_cuts += [[gi] + list(c) for c in _cuts(g, mesh, {**heights, **st})
                        if tuple(c) not in base_cuts]
        ch = _climb_heights(g, mesh, heights)
        climb += [[gi, cx, cz, round(y, 2)] for (cx, cz), y in sorted(ch.items())]
        gone = set(a) | set(_void(g, mesh, right, heights, a))
        _as_applied(g, {**heights, **st}, ch, gone)     # FTB318: the landing test sees the grid as fill_cells leaves it
        land += [[gi, cx, cz, round(y, 2)] for (cx, cz), y in sorted(_land_heights(nav, g, mesh, heights, ch).items())]
    return {"cells": cells, "cuts": cuts, "air": air, "climb": climb, "void": void, "land": land,
            "settle": settle, "settle_cuts": settle_cuts}


CLIMB_SNAP = 8.0     # a climb or stair cell's floor is the mesh surface at its centre this close to its stored height
CLIMB_OFF = 2.0      # ... put there when the stored height is more than this off it


def _surfaces(mesh, x, z, lo, hi):
    """The collision floor heights at (x, z) from hi down to lo."""
    out, y = [], hi
    while y >= lo:
        t = mesh.ground_y(x, z, y, reach=0.0, depth=y - lo)
        if t is None or t < lo:
            break
        out.append(t)
        y = t - 0.5
    return out


def _climb_heights(g, mesh, heights):
    """{(lx, lz): y} for climb and floor-change cells (kinds 6, 7) whose stored height is more than
    CLIMB_OFF from the floor at their centre: the grid stores a parapet or a stair's foot between
    the floors round it (Frosty: a parapet cell at 25.3 over a deck at 22.5 with the wall top at 30
    beside it), and a body on it stands in the air. The nearest floor within CLIMB_SNAP."""
    out = {}
    for o in range(g.size):
        if not g.walk[o] or g.kind[o] not in CLIMB_KINDS:
            continue
        lx, lz = o % g.width, o // g.width
        if (lx, lz) in heights:
            continue
        x, z = _centre(g, lx, lz)
        h = g.h[o]
        s = _surfaces(mesh, x, z, h - CLIMB_SNAP, h + CLIMB_SNAP)
        if not s:
            continue
        best = min(s, key=lambda t: abs(t - h))
        if abs(best - h) > CLIMB_OFF:
            out[(lx, lz)] = best
    return out


AIR_DEPTH = 40.0     # an air cell has collision floor this far under it at most
AIR_GAP = 4.0        # ... and at least this far under it (a slope's cell is up to 35 cm off: FTB261)
AIR_NEAR = 2.0       # a cell with floor this close to its height anywhere in its footprint is not air
FOOT = 3.0           # the footprint's points, this far from the centre


def _air(g, mesh, right, heights):
    """Walkable cells whose stored height has no floor within TOL and were not put right, with
    collision floor under them (within AIR_DEPTH): a body there stands in the air over it (Bad
    Habit: a sunken yard 5 under the roof, behind a rail, stored at the roof's height). Climb and
    floor-change cells are left alone. [(lx, lz)]"""
    out = []
    for o in range(g.size):
        if not g.walk[o] or g.kind[o] in CLIMB_KINDS:
            continue
        lx, lz = o % g.width, o // g.width
        if (lx, lz) in heights:
            continue
        x, z, h = _centre(g, lx, lz) + (g.h[o],)
        if any(mesh.ground_y(px, pz, h, reach=TOL, depth=TOL + AIR_NEAR) is not None   # floor at or over it: not air
               for px, pz in ((x, z), (x + FOOT, z), (x - FOOT, z), (x, z + FOOT), (x, z - FOOT))):
            continue
        under = mesh.ground_y(x, z, h, reach=0.0, depth=AIR_DEPTH)
        if under is not None and h - under >= AIR_GAP:
            out.append((lx, lz))
    return out


LAND_OFF = 3.0       # FTB317: a landing cell is put on its floor when it is more than this off it
LEVEL_REACH = 16.0   # ... a climb cell on a top this far off, level (within LEVEL_TOL) with LEVEL_MIN walkable neighbours
LEVEL_TOL = 1.0
LEVEL_MIN = 2


def _level_top(g, mesh, o, x, z, diag=False):
    """A floor at (x, z) within LEVEL_REACH of cell o's height, level with at least LEVEL_MIN of
    its walkable 4 neighbours (8 with diag) (the nearest such), or None."""
    h = g.h[o]
    lx, lz = o % g.width, o // g.width
    near = []
    for dx, dz in ((1, 0), (-1, 0), (0, 1), (0, -1)) + (((1, 1), (1, -1), (-1, 1), (-1, -1)) if diag else ()):
        if g.inside(lx + dx, lz + dz):
            no = (lz + dz) * g.width + lx + dx
            if g.walk[no]:
                near.append(g.h[no])
    best = None
    for t in _surfaces(mesh, x, z, h - LEVEL_REACH, h + LEVEL_REACH):
        if sum(1 for n in near if abs(n - t) <= LEVEL_TOL) >= LEVEL_MIN and (best is None or abs(t - h) < abs(best - h)):
            best = t
    return best


def _as_applied(g, heights, climb, gone):
    """Writes the heights (and the hole cells' walk) and the climb list into g, and takes out the air
    and void cells, as fill_cells.write does: the landing test then reads the neighbours' heights
    the runner has (Thin Ice: the ramp cells round (744, 1242) were stored at 53 until FTB306's list)."""
    for name in ("walk", "h"):
        if not isinstance(getattr(g, name), (bytearray, list)):
            setattr(g, name, (bytearray if name == "walk" else list)(getattr(g, name)))
    for (lx, lz), y in list(heights.items()) + list(climb.items()):
        o = lz * g.width + lx
        g.walk[o] = 1
        g.h[o] = y
    for lx, lz in gone:
        g.walk[lz * g.width + lx] = 0


def _land_heights(nav, g, mesh, heights, climb):
    """FTB317. {(lx, lz): y} for two kinds of cell a climb or a drop lands on, off its floor:
    - a climb or floor-change cell with no floor within CLIMB_SNAP, put on a floor within
      LEVEL_REACH that is level with at least two of its walkable neighbours (Tripwire: climb cells
      at -5.3 at (163, 928 to 938) under a slab whose top at 9.4 is level with the cells either
      side; the slab's underside at 3.3 was the only face within reach);
    - a plain cell a climb or a drop of the grid lands on (climb.edge, from any neighbour), more
      than LAND_OFF off every floor at its centre within TOL, put on the nearest (Surge: landings at
      83.8 over the floor at 80 below the dam's walkways; the height test counts 6 under as right)."""
    from runner import climb as C
    out = {}
    for o in range(g.size):
        if not g.walk[o]:
            continue
        lx, lz = o % g.width, o // g.width
        if (lx, lz) in heights or (lx, lz) in climb:
            continue
        x, z = _centre(g, lx, lz)
        h = g.h[o]
        if g.kind[o] in CLIMB_KINDS:
            if _surfaces(mesh, x, z, h - CLIMB_SNAP, h + CLIMB_SNAP):
                continue
            t = _level_top(g, mesh, o, x, z)
            if t is not None and abs(t - h) > CLIMB_OFF:
                out[(lx, lz)] = t
            continue
        b = g.base + o
        landed = False
        for dx, dz in ((1, 0), (-1, 0), (0, 1), (0, -1), (1, 1), (1, -1), (-1, 1), (-1, -1)):
            if not g.inside(lx + dx, lz + dz):
                continue
            no = (lz + dz) * g.width + lx + dx
            if not g.walk[no] or abs(g.h[no] - h) <= C.STEP:
                continue
            ax, az = _centre(g, lx + dx, lz + dz)
            try:
                e = C.edge(nav, ax, g.h[no], az, x, z)
            except Exception:
                e = None
            if e is not None and e[1] == b:
                landed = True
                break
        if not landed:
            continue
        s = _surfaces(mesh, x, z, h - TOL, h + TOL)
        if not s:
            t = _level_top(g, mesh, o, x, z, diag=True)   # FTB318: no floor within TOL: one level with the neighbours
            if t is not None and abs(t - h) > LAND_OFF:
                out[(lx, lz)] = t
            continue
        best = min(s, key=lambda t: abs(t - h))
        if abs(best - h) > LAND_OFF:
            out[(lx, lz)] = best
    return out


SETTLE_OFF = 3.0     # FTB319: a cell stored more than this over the floor at its centre ...
SETTLE_GAP = 1.5     # ... and more than this over every floor in its footprint goes onto the centre's floor
SETTLE_FOOT = ((-3, 0), (3, 0), (0, -3), (0, 3), (-4, -4), (4, -4), (-4, 4), (4, 4))


def _settle(nav, g, mesh, right, heights, air):
    """FTB319. {(lx, lz): y} for plain cells the height test calls right (floor within TOL under
    them) stored more than SETTLE_OFF over the floor at their centre and more than SETTLE_GAP over
    every floor in the footprint: no part of the cell is at its height, a body on it stands up to
    TOL in the air (Siege: (833, 1418) at 42.2 on a slope whose floor there is 37.5 to 39.9; a
    sniper held there stood 3.7 over the ground). A ramp's foot keeps its height (the ramp
    crosses the footprint within SETTLE_GAP), and air cells stay out: put on the floor beside a
    ramp they make a pocket a body steps into and cannot leave (Frosty: (403, 1378) by the ramp
    to the platform at 22, three Demolition routes lost)."""
    out = {}
    taken = set(air)
    for o in range(g.size):
        if not g.walk[o] or not right[o] or g.kind[o] in CLIMB_KINDS:
            continue
        lx, lz = o % g.width, o // g.width
        if (lx, lz) in heights or (lx, lz) in taken:
            continue
        x, z = _centre(g, lx, lz)
        h = g.h[o]
        y = mesh.ground_y(x, z, h, reach=0.0, depth=TOL)
        if y is None or h - y <= SETTLE_OFF:
            continue
        if any(t is not None and t >= h - SETTLE_GAP
               for t in (mesh.ground_y(x + a, z + b, h, reach=UP_TOL, depth=UP_TOL + TOL) for a, b in SETTLE_FOOT)):
            continue
        if _standable(nav, mesh, x, y, z):
            out[(lx, lz)] = y
    return out


def _void(g, mesh, right, heights, air):
    """FTB316: walkable cells (not climb or floor-change kinds, not put right, not air) with no
    floor near their height in the footprint (as _air) and no collision floor at all within
    AIR_DEPTH under the centre, not in water: a body there stands on nothing, and a drop or climb
    onto one lands on nothing (Tripwire: a hatch of cells at -13 in the deck at 8 at (1543 to 1573,
    868 to 878), nothing under it; Silent Canyon: cells at -23.3 under the hillside at (147, -711),
    the ground 40 to 80 over them). [(lx, lz)]"""
    out = []
    taken = set(air)
    for o in range(g.size):
        if not g.walk[o] or g.kind[o] in CLIMB_KINDS:
            continue
        lx, lz = o % g.width, o // g.width
        if (lx, lz) in heights or (lx, lz) in taken:
            continue
        x, z, h = _centre(g, lx, lz) + (g.h[o],)
        if any(mesh.ground_y(px, pz, h, reach=TOL, depth=TOL + AIR_NEAR) is not None
               for px, pz in ((x, z), (x + FOOT, z), (x - FOOT, z), (x, z + FOOT), (x, z - FOOT))):
            continue
        if mesh.ground_y(x, z, h, reach=0.0, depth=AIR_DEPTH) is not None:
            continue
        if hasattr(mesh, "in_water") and mesh.in_water(x, h, z):
            continue
        out.append((lx, lz))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("maps", nargs="*")
    ap.add_argument("--write", action="store_true", help="write work/nav/data/fill.json")
    a = ap.parse_args()
    switches.on("decks")
    data = {"format": 1, "maps": {}}
    if a.write and os.path.exists(OUT):
        with open(OUT) as f:
            data = json.load(f)
    for m in a.maps or [x["map_id"] for x in list_maps()]:
        found = find(m)
        data["maps"][m] = dict(found, use=True)
        print("%-20s %4d cells, %3d joins cut, %3d air cells, %3d climb cells, %3d void cells, %3d landing cells, %3d settled cells (%d joins cut)" % (
            m, len(found["cells"]), len(found["cuts"]), len(found["air"]), len(found["climb"]), len(found["void"]),
            len(found["land"]), len(found["settle"]), len(found["settle_cuts"])))
        sys.stdout.flush()
    if a.write:
        with open(OUT, "w") as f:
            json.dump(data, f, separators=(",", ":"), sort_keys=True)
            f.write("\n")


if __name__ == "__main__":
    main()
