"""Floors the nav grid has at the wrong height (FTB147, switch mesh_floors).

Dev tool. A nav grid stores one height for a cell. Where the ground passes under a rock arch or
a deck, the game's grid holds the height of the top, with a rim of in-between heights round it;
the game's own path search never looks at heights (its soldiers are carried by the collision
mesh), ours does, so our paths either climb a cliff that is not there or find no way through.
This tool walks out from the spawn and objective points over the cells whose grid height the
mesh agrees with, then carries on over the mesh itself: a neighbouring walkable cell is entered
on the mesh floor within a step of where the walk stands, with room to stand and no wall on the
way (runner/sweep.py). Cells entered that way at a height the grid does not have are written to
data/<map>.floors.json as (node, height), a patch at a time, and only patches that are a way
through: the walk passes under what the grid stores, the patch joins two places that had no walk
between them or one more than twice as long, and the route walker of route_check.py gets through
it both ways (a gap one cell wide with a turn in it is left as it was). A map's list is used
only when its 80 routes of the route check gain by it (--judge).

Usage: python build_floors.py [--write] [--judge] [map_id ...]
  --write   writes data/<map>.floors.json
  --judge   also runs route_check.py on the map with and without the list (80 routes each) and
            marks the list "use": true only where more routes are walked with it
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
NAV = os.path.abspath(os.path.join(HERE, ".."))
BOTS = os.path.abspath(os.path.join(HERE, "..", "..", "bots"))
for p in (NAV, BOTS, os.path.join(BOTS, "net")):
    if p not in sys.path:
        sys.path.insert(0, p)

import navmap as NM                              # noqa: E402
from navmap import NavMap, list_maps            # noqa: E402
from brain_map import BrainMap                  # noqa: E402
from brain.interface import Vec3                # noqa: E402
from runner import runs as RUNS                 # noqa: E402
from runner import sweep as SWEEP               # noqa: E402

DATA = os.path.join(NAV, "data")
TOL = 6.0          # the grid height is right when a floor of the mesh is this close (units)
NEAR = 14.0        # a rim cell stands on the mesh floor this close to its grid height
HEAD = 18.0        # room over a floor for a standing soldier
STEP = 12.0        # the nav's own step between two cells
RIM = 2            # cells round a patch looked at for rim heights
RIM_TOL = 3.0      # a rim cell goes onto its mesh floor when that is this far from its grid height
SHORTER = 2.0      # a patch is kept when the old walk between its two ends is this many times longer
RAISE_MAX = 30.0   # a floor-change cell's walking surface is at most this far over its stored height
RAISE_FAR = 120.0  # ... and this far where the mesh has no floor at or under the stored height
RAISE_ON = 60.0    # ... and this far where the surface carries on from a neighbour's (a stair to the next floor)
FLOOR_CHANGE = 7   # the game's cell kind for stairs and floor-change zones
SUNK_MIN = 12      # cells in a patch of plain cells stored under their floor
SUNK_WIDE = 3      # ... and cells across it both ways (a row is a kerb or a wall's top under the cell centres)
_NEIGH = NM._NEIGH
_SQRT2 = NM._SQRT2


def route_nodes(nav):
    out = []
    for mode in nav.modes():
        for s in nav.spawns(mode):
            out.append(nav.nearest_node(s["x"], s["y"], s["z"]))
        for p in nav.points(mode):
            out.append(nav.nearest_node(p["x"], p["y"], p["z"]))
    return sorted({n for n in out if n is not None})


class Floors:
    """Mesh floors under cell centres, kept per node."""

    def __init__(self, nav, mesh):
        self.nav, self.mesh = nav, mesh
        ys = [y for g in nav.grids for y in g.h]
        self.top, self.bottom = max(ys) + 60.0, min(ys) - 60.0
        self._s = {}

    def all(self, node):
        """Floors under the cell centre, highest first: faces that look up, with room to stand."""
        s = self._s.get(node)
        if s is None:
            x, _, z = self.nav.pos(node)
            mesh, tri = self.mesh, self.mesh.tri
            raw, y = [], self.top
            while y > self.bottom and len(raw) < 16:
                r = mesh._cast((x, y, z), (x, self.bottom, z), False, None)
                if r is None:
                    break
                j = 9 * r[1]
                y += (self.bottom - y) * r[0]
                # a triangle is v0, edge 1, edge 2: the y part of edge 1 x edge 2 says which way it faces
                raw.append((y, tri[j + 5] * tri[j + 6] - tri[j + 3] * tri[j + 8] > 0.0))
                y -= 0.5
            # a face that looks down is a ceiling when the face over it looks up (the two sides of
            # a rock or a slab); with nothing or another such face over it the winding is not to
            # be trusted (single sheets, decks) and it counts as a floor
            s = [v for i, (v, up) in enumerate(raw)
                 if (up or i == 0 or not raw[i - 1][1]) and (i == 0 or raw[i - 1][0] - v >= HEAD)]
            self._s[node] = s
        return s

    def near(self, node, y, within):
        best = None
        for v in self.all(node):
            if abs(v - y) <= within and (best is None or abs(v - y) < abs(best - y)):
                best = v
        return best


def true_walk(nav, floors, starts):
    """Cells reached from the starts by the nav's own steps; steps past the plain step limit
    (steep runs, drops) count only between two cells whose grid height the mesh agrees with."""
    seen, todo = set(starts), list(starts)
    ok = {}

    def agrees(n):
        v = ok.get(n)
        if v is None:
            v = ok[n] = floors.near(n, nav.pos(n)[1], TOL) is not None
        return v

    while todo:
        a = todo.pop()
        ga, ax, az = nav._split(a)
        ya = nav.pos(a)[1]
        for b, _ in nav.neighbors(a, True, True):
            if b in seen:
                continue
            gb, bx, bz = nav._split(b)
            if ga is gb and abs(bx - ax) <= 1 and abs(bz - az) <= 1:
                lim = NM.MAX_STEP_STEEP if (ga.kind[az * ga.width + ax] in NM.STEEP_KINDS
                                            or ga.kind[bz * ga.width + bx] in NM.STEEP_KINDS) else NM.MAX_STEP
                if bx != ax and bz != az:
                    lim *= _SQRT2
                if abs(nav.pos(b)[1] - ya) > lim and not (agrees(a) and agrees(b)):
                    continue
            seen.add(b)
            todo.append(b)
    return seen


def mesh_walk(nav, floors, mesh, walked):
    """{node: height} for cells outside `walked` entered over the mesh; {node: height} for the rim."""
    found, rim = {}, {}
    todo = list(walked)

    def stand(n):
        if n in found:
            return found[n]
        y = nav.pos(n)[1]
        v = floors.near(n, y, NEAR)
        return y if v is None else v

    while todo:
        a = todo.pop()
        g, ax, az = nav._split(a)
        w = g.width
        xa, _, za = nav.pos(a)
        ya = stand(a)
        for dx, dz in _NEIGH:
            bx, bz = ax + dx, az + dz
            if not (0 <= bx < w and 0 <= bz < g.rows) or not g.walk[bz * w + bx]:
                continue
            b = g.base + bz * w + bx
            if b in walked or b in found:
                continue
            if dx and dz and not (g.walk[az * w + bx] and g.walk[bz * w + ax]):
                continue
            v = floors.near(b, ya, STEP * (_SQRT2 if dx and dz else 1.0))
            if v is None:
                continue
            xb, _, zb = nav.pos(b)
            if SWEEP.blocked(mesh, xa, ya, za, xb, zb) is not False:
                continue
            if SWEEP.blocked(mesh, xb, v, zb, xa, za) is not False:
                continue
            found[b] = v
            todo.append(b)
            if a in walked and abs(ya - nav.pos(a)[1]) > TOL:
                rim[a] = ya
    return found, rim


def known_elsewhere(nav, node, y):
    """True when another grid of the map already has a walkable cell at this place and height."""
    x, _, z = nav.pos(node)
    home = nav._split(node)[0]
    for g in nav.grids:
        if g is home:
            continue
        lx, lz = g.local(x, z)
        if g.inside(lx, lz) and g.walk[lz * g.width + lx] and abs(g.h[lz * g.width + lx] - y) <= STEP:
            return True
    return False


def walk_length(nav, walked, a, b, limit):
    """Length of the nav's walk a -> b over the walked cells, or None when it is over the limit."""
    import heapq
    best = {a: 0.0}
    todo = [(0.0, a)]
    while todo:
        d, n = heapq.heappop(todo)
        if n == b:
            return d
        if d > best.get(n, 1e18) or d > limit:
            continue
        for m, c in nav.neighbors(n, True, True):
            if m in walked and d + c < best.get(m, 1e18):
                best[m] = d + c
                heapq.heappush(todo, (d + c, m))
    return None


def ways_through(nav, floors, walked, found):
    """The patches worth keeping: [(cells, ends, old length or None, new length)]."""
    out = []
    for patch in patches(nav, found):
        under = [n for n in patch if found[n] <= nav.pos(n)[1] - HEAD]
        if len(under) < 2 or any(known_elsewhere(nav, n, found[n]) for n in under):
            continue
        ends = set()
        for n in patch:
            g, lx, lz = nav._split(n)
            for dx, dz in _NEIGH:
                bx, bz = lx + dx, lz + dz
                if 0 <= bx < g.width and 0 <= bz < g.rows:
                    b = g.base + bz * g.width + bx
                    if b in walked:
                        y = nav.pos(b)[1]
                        v = floors.near(b, y, NEAR)
                        if abs((y if v is None else v) - found[n]) <= STEP * _SQRT2:
                            ends.add(b)
        ends = sorted(ends)
        if len(ends) < 2:
            continue
        far, pair = -1.0, None
        for a in ends:
            xa, _, za = nav.pos(a)
            for b in ends:
                xb, _, zb = nav.pos(b)
                d = (xb - xa) ** 2 + (zb - za) ** 2
                if d > far:
                    far, pair = d, (a, b)
        new = far ** 0.5 * 1.3 + 2.0 * nav.grids[0].cell
        old = walk_length(nav, walked, pair[0], pair[1], new * SHORTER + 1.0)
        if old is None or old > new * SHORTER:
            out.append((patch, pair, old, new))
    return out


def nowhere(nav, floors, found, taken):
    """FTB231. Patches of cells whose stored height is no floor at all: the mesh has nothing to
    stand on within 1.4 m of it, and the mesh walk entered the cell on a floor that carries on
    from a neighbour's. In-between heights the grid has at the edge of a deck, of a container
    stack and where two grids meet (Tripwire, the join of two deck grids at x 203, z 508 to 528:
    three cells at 31 between deck cells at 70, the deck's own surface at 70 over them; the
    runner's knee ray from the deck down into such a cell hits the deck and the step is
    refused). Cells of the ways through (taken) and cells another grid has at that height are
    left out. [(patch cells)]"""
    out = []
    for patch in patches(nav, {n: v for n, v in found.items() if n not in taken}):
        cells = [n for n in patch
                 if floors.near(n, nav.pos(n)[1], NEAR) is None and not known_elsewhere(nav, n, found[n])]
        if cells:
            out.append(cells)
    return out


def raised(nav, floors):
    """{node: floor} for floor-change cells (kind 7) that the grid stores under the surface a
    soldier walks: the lower half of a ramp kept at the height of the ground it rises from
    (Thin Ice, the ramp at the Mercenary spawn: grid -1, ramp 6 to 23). A cell is taken when the
    mesh has no room to stand at its stored height and a floor up to 3 m over it, and from there
    its floor-change neighbours whose floor carries on within a step (the top of the ramp, where
    the room under it has grown to standing height; up to 6 m, a stair to the next floor:
    Getaway, the stair in the Mercenary base, grid 0 under it, stair 9 to 43)."""
    out = {}
    for g in nav.grids:
        for o in range(g.size):
            if g.walk[o] and g.kind[o] == FLOOR_CHANGE:
                n, y = g.base + o, g.h[o]
                if floors.near(n, y, TOL) is None:
                    ups = [f for f in floors.all(n) if TOL < f - y <= RAISE_MAX]
                    if not ups and not any(f <= y + TOL for f in floors.all(n)):
                        # the stored height is no floor at all (the grid's lowest value under a
                        # stair: Thin Ice, the stair down to the low floor at (1324 to 1334, 882 to 972))
                        ups = [f for f in floors.all(n) if TOL < f - y <= RAISE_FAR]
                    if ups:
                        out[n] = min(ups)
    todo = list(out)
    while todo:
        a = todo.pop()
        g, lx, lz = nav._split(a)
        for dx, dz in _NEIGH:
            bx, bz = lx + dx, lz + dz
            if 0 <= bx < g.width and 0 <= bz < g.rows:
                o = bz * g.width + bx
                b = g.base + o
                if b not in out and g.walk[o] and g.kind[o] == FLOOR_CHANGE:
                    ups = [f for f in floors.all(b) if TOL < f - g.h[o] <= RAISE_ON and abs(f - out[a]) <= STEP]
                    if ups:
                        out[b] = min(ups, key=lambda f: abs(f - out[a]))
                        todo.append(b)
    return out


def sunk(nav, floors, skip):
    """FTB231. Patches of plain cells the grid stores under the only floor there is: the mesh
    has nothing to stand on at the stored height or under it, and a floor up to 3 m over it
    (Siege, the round building with the bomb at x 543 to 613, z 978 to 1048: every cell at 61,
    the mesh floor a ramp from the door at 61 up to 75.3 over most of the room; the runner's
    knee ray at 67 met the ramp along a band and read it as clutter, and nobody reached the
    bomb). Only patches of SUNK_MIN cells that are SUNK_WIDE across both ways: single rows are
    kerbs and wall tops under the cell centres. [{node: floor}]"""
    up = {}
    for g in nav.grids:
        for o in range(g.size):
            if g.walk[o] and g.kind[o] != FLOOR_CHANGE and g.base + o not in skip:
                n, y = g.base + o, g.h[o]
                fs = floors.all(n)
                if any(f <= y + TOL for f in fs):
                    continue
                ups = [f for f in fs if TOL < f - y <= RAISE_MAX]
                if ups:
                    up[n] = min(ups)
    out = []
    for group in patches(nav, up):
        if len(group) < SUNK_MIN:
            break
        at = [nav._split(n)[1:] for n in group]
        if min(max(c[i] for c in at) - min(c[i] for c in at) + 1 for i in (0, 1)) >= SUNK_WIDE:
            out.append({n: up[n] for n in group})
    return out


def sunk_ends(nav, floors, walked, group):
    """(a cell outside a sunk patch that a step joins to its low side, the patch's cell
    farthest from it), or None."""
    best = None
    for n in sorted(group, key=lambda n: group[n]):
        g, lx, lz = nav._split(n)
        for dx, dz in _NEIGH:
            bx, bz = lx + dx, lz + dz
            if 0 <= bx < g.width and 0 <= bz < g.rows and g.walk[bz * g.width + bx]:
                b = g.base + bz * g.width + bx
                if b not in group and b in walked and abs(nav.pos(b)[1] - group[n]) <= STEP \
                        and floors.near(b, nav.pos(b)[1], TOL) is not None:
                    best = b
                    break
        if best is not None:
            break
    if best is None:
        return None
    x, _, z = nav.pos(best)
    far = max(group, key=lambda n: (nav.pos(n)[0] - x) ** 2 + (nav.pos(n)[2] - z) ** 2)
    return best, far


def raised_ends(nav, floors, group, heights):
    """(low, high): a cell outside a raised patch at each of its ends that a step or a link
    joins to it once the heights are written, or None when an end has none."""
    def outside(n):
        y = heights[n]
        best = None
        g, lx, lz = nav._split(n)
        for dx, dz in _NEIGH:
            bx, bz = lx + dx, lz + dz
            if 0 <= bx < g.width and 0 <= bz < g.rows and g.walk[bz * g.width + bx]:
                b = g.base + bz * g.width + bx
                if b not in heights and abs(nav.pos(b)[1] - y) <= STEP \
                        and floors.near(b, nav.pos(b)[1], TOL) is not None:
                    best = b
        for b, _dy, _v in nav.links.get(n, ()):
            if b not in heights and abs(nav.pos(b)[1] - y) <= STEP:
                best = b
        if best is None:
            # another grid's cell beside it at the surface's height (Getaway, the stair in the
            # Mercenary base: the upper floor's grid has the stair too and carries on from its top)
            x, _, z = nav.pos(n)
            for dx, dz in _NEIGH:
                b = nav.node_at(x + dx * g.cell, y, z + dz * g.cell)
                if b is not None and b not in heights and nav._split(b)[0] is not g \
                        and abs(nav.pos(b)[1] - y) <= STEP and floors.near(b, nav.pos(b)[1], TOL) is not None:
                    best = b
        return best
    order = sorted(group, key=lambda n: heights[n])
    low = next((b for b in (outside(n) for n in order) if b is not None), None)
    high = next((b for b in (outside(n) for n in reversed(order)) if b is not None and b != low), None)
    if low is None or high is None or abs(nav.pos(high)[1] - nav.pos(low)[1]) <= TOL:
        return None
    return low, high


def beyond(nav, walked, start, patch, centre, steps=5):
    """A walked cell about `steps` cells out from an end of a patch, on the side away from it."""
    seen, ring = {start}, [start]
    for _ in range(steps):
        nxt = []
        for a in ring:
            for b, _c in nav.neighbors(a, False, False):
                if b not in seen and b in walked and b not in patch:
                    seen.add(b)
                    nxt.append(b)
        if not nxt:
            break
        ring = nxt
    return max(ring, key=lambda n: (nav.pos(n)[0] - centre[0]) ** 2 + (nav.pos(n)[2] - centre[1]) ** 2)


def patch_cells(nav, floors, walked, found, patch):
    """{node: height} for one patch and the rim round it."""
    cells = {n: found[n] for n in patch if abs(found[n] - nav.pos(n)[1]) > TOL}
    # walked cells of the rim round the patch (in-between grid heights): onto their mesh floor,
    # so that the step in passes and no "steep run" leads from them up to the top
    for n in patch:
        g, lx, lz = nav._split(n)
        for dz in range(-RIM, RIM + 1):
            for dx in range(-RIM, RIM + 1):
                bx, bz = lx + dx, lz + dz
                if 0 <= bx < g.width and 0 <= bz < g.rows:
                    b = g.base + bz * g.width + bx
                    if b in walked and b not in cells:
                        y = nav.pos(b)[1]
                        v = floors.near(b, y, NEAR)
                        # FTB231: from 0.3 m, was 0.6: the runner's knee ray into a cell stored
                        # under its floor hits the floor (Tripwire, the foot of the east ramp:
                        # grid 31.0, mesh 37.1, the step from the ramp refused)
                        if v is not None and abs(v - y) > RIM_TOL:
                            cells[b] = v
    return cells


def crossed(RC, nav, world, p, q, near=25.0):
    """True when route_check's walker, started at p, comes within 2.5 m of q."""
    import math
    plan = nav.find_path(p, q)
    limit = nav.path_length(plan) / RC.RUN_SPEED * 2.5 + 12.0
    w = RC.Walker(nav, world, p, 1)
    goal = Vec3(q[0] / RC.UNITS, q[2] / RC.UNITS, q[1] / RC.UNITS)
    now = 0.0
    while now < limit:
        now += RC.DT
        w.step(goal, now)
        if w.gave_up:
            return False
        if math.hypot(w.pos[0] - q[0], w.pos[2] - q[2]) <= near and abs(w.pos[1] - q[1]) <= STEP \
                and getattr(w, "climb", None) is None:
            return True
    return False


def walked_through(map_id, trials):
    """For each (cells, a, b): does the route walker of route_check get from a to b and back
    over the patch, on a nav with every patch written in? The walker is the brain's path
    follower with the runner's step rule, so a doorway it cannot thread is found here."""
    import route_check as RC
    from runner import floors as FLOORS
    from runner import levels as LEVELS
    from brain import switches
    for cache in ("_blocked", "_pocket", "_masked"):
        getattr(LEVELS, cache, {}).clear()
    nav = NavMap.load(map_id)
    world = BrainMap(nav, mode=nav.modes()[0], vec3=Vec3)
    for cells, _a, _b in trials:
        FLOORS.write(nav, cells.items())
    nav._floors_applied = 0                       # the walker must not load a list of its own
    if switches.on("mesh_paths") and hasattr(LEVELS, "mask_mesh_blocked"):
        LEVELS.mask_mesh_blocked(nav, world.mesh)
    out = []
    for cells, a, b in trials:
        ok = True
        a, b = nav.pos(nav.nearest_node(*a)), nav.pos(nav.nearest_node(*b))
        # the patch's surface, also where another grid's cells carry it (a stair two grids have)
        top = {(round(nav.pos(n)[0]), round(nav.pos(n)[2])): y for n, y in cells.items()}

        def on_patch(n):
            x, y, z = nav.pos(n)
            return n in cells or abs(top.get((round(x), round(z)), 1e9) - y) <= TOL

        for p, q in ((a, b), (b, a)):
            plan = nav.find_path_nodes(nav.nearest_node(*p), nav.nearest_node(*q))
            if not plan or not any(on_patch(n) for n in plan):
                ok = False                        # the planner does not take it: no gain to show
                break
            if not crossed(RC, nav, world, p, q):
                ok = False
                break
        out.append(ok)
    return out


def build(map_id):
    nav = NavMap.load(map_id)
    mesh = BrainMap(nav, mode=nav.modes()[0], vec3=Vec3).mesh
    floors = Floors(nav, mesh)
    # FTB231: the walk does not go up a wall the grid marks as a steep run (the deck over a stair
    # landing was "walked" that way and the landing under it never looked for)
    RUNS.take_off(nav, RUNS.false_marks(nav, mesh)[0])
    starts = route_nodes(nav)
    # ... and does not start on a cell stored where there is no floor (Market Day: a spawn's cell
    # at 69 in a strip between the ground at 14 and a roof at 105; the strip is entered from the
    # ground like any other such cell)
    walked = true_walk(nav, floors, [n for n in starts if floors.near(n, nav.pos(n)[1], NEAR) is not None])
    found, rim = mesh_walk(nav, floors, mesh, walked)
    kept = ways_through(nav, floors, walked, found)
    trials = []
    for patch, pair, old, new in kept:
        ps = [nav.pos(n) for n in patch]
        centre = (sum(p[0] for p in ps) / len(ps), sum(p[2] for p in ps) / len(ps))
        group = set(patch)
        trials.append((patch_cells(nav, floors, walked, found, patch),
                       nav.pos(beyond(nav, walked, pair[0], group, centre)),
                       nav.pos(beyond(nav, walked, pair[1], group, centre))))
    # floor-change cells stored under the ramp they are part of
    up = raised(nav, floors)
    lifted = []
    for group in patches(nav, up):
        ends = raised_ends(nav, floors, group, up) if len(group) >= 4 else None
        if ends is None:
            continue
        lifted.append(group)
        kept.append((group, ends, None, 0.0))
        trials.append(({n: up[n] for n in group}, nav.pos(ends[0]), nav.pos(ends[1])))
        found.update({n: up[n] for n in group})
    # plain cells stored under the only floor there is (FTB231: Siege, the bomb's building)
    low = []
    for group in sunk(nav, floors, set(found) | set(up)):
        ends = sunk_ends(nav, floors, walked, group)
        if ends is None:
            continue
        patch = list(group)
        ps = [nav.pos(n) for n in patch]
        centre = (sum(p[0] for p in ps) / len(ps), sum(p[2] for p in ps) / len(ps))
        found.update(group)
        low.append(patch)
        kept.append((patch, ends, None, 0.0))
        trials.append((patch_cells(nav, floors, walked, found, patch),
                       nav.pos(beyond(nav, walked, ends[0], set(patch), centre)), nav.pos(ends[1])))
    passed = walked_through(map_id, trials) if trials else []
    # cells at a height that is no floor (FTB231): no walk to test, the map's routes judge them
    taken = set()
    for (patch, _pair, _old, _new), (pc, _a, _b), ok in zip(kept, trials, passed):
        if ok:
            taken.update(patch)
            taken.update(pc)
    loose = nowhere(nav, floors, found, taken)
    cells, notes, up_cells = {}, [], {}
    for (patch, pair, old, new), (pc, a, b), ok in zip(kept, trials, passed):
        ps = [nav.pos(n) for n in patch]
        notes.append({"cells": len(patch), "used": bool(ok),
                      "kind": "raised" if patch in lifted else "sunk" if patch in low else "under",
                      "x": [round(min(p[0] for p in ps)), round(max(p[0] for p in ps))],
                      "z": [round(min(p[2] for p in ps)), round(max(p[2] for p in ps))],
                      "grid_y": [round(min(p[1] for p in ps)), round(max(p[1] for p in ps))],
                      "floor_y": [round(min(found[n] for n in patch)), round(max(found[n] for n in patch))],
                      "walk_before": None if old is None else round(old), "walk_now": round(new),
                      "walked_between": [[round(v) for v in a], [round(v) for v in b]]})
        if ok:
            cells.update(pc)
            if patch in lifted or patch in low:
                up_cells.update(pc)
    for group in loose:
        ps = [nav.pos(n) for n in group]
        notes.append({"cells": len(group), "used": True, "kind": "nowhere",
                      "x": [round(min(p[0] for p in ps)), round(max(p[0] for p in ps))],
                      "z": [round(min(p[2] for p in ps)), round(max(p[2] for p in ps))],
                      "grid_y": [round(min(p[1] for p in ps)), round(max(p[1] for p in ps))],
                      "floor_y": [round(min(found[n] for n in group)), round(max(found[n] for n in group))],
                      "walk_before": None, "walk_now": 0, "walked_between": []})
        cells.update({n: found[n] for n in group})
    flat = []
    for n in sorted(cells):
        flat.extend((n, round(cells[n], 1)))
    return {"format": 1, "map_id": map_id, "route_points": len(starts),
            "route_points_walked": sum(1 for n in starts if n in walked),
            "patches": notes, "cells": flat,
            "raised": [v for n in sorted(up_cells) for v in (n, round(up_cells[n], 1))]}


def routes_walked(map_id, with_floors):
    """(routes walked, routes without a plan) of 80 by route_check.py, in a process of its own
    (its caches are per process), or None."""
    import re
    import subprocess
    cmd = [sys.executable, os.path.join(HERE, "route_check.py")]
    if not with_floors:
        cmd += ["--off", "mesh_floors"]
    out = subprocess.run(cmd + [map_id], capture_output=True, text=True).stdout
    m = re.search(r"(\d+) of +(\d+) routes walked.*?(\d+) without a plan", out)
    return (int(m.group(1)), int(m.group(3))) if m else None


def gains(a, b):
    """The routes with the list (b) against without (a), each (walked, without a plan): more
    walked, or as many walked and fewer left without a plan (FTB231: with the false steep runs
    off, a spawn under a deck has no plan out until the ground under the deck is in)."""
    return a is not None and b is not None and (b[0] > a[0] or (b[0] == a[0] and b[1] < a[1]))


def main(argv):
    write, judge = "--write" in argv, "--judge" in argv
    ids = [a for a in argv if not a.startswith("--")] or [m["map_id"] for m in list_maps()]
    for map_id in ids:
        d = build(map_id)
        path = os.path.join(DATA, "%s.floors.json" % map_id)

        def save():
            with open(path, "w") as f:
                json.dump(d, f, separators=(",", ":"))
                f.write("\n")

        d["use"] = bool(d["cells"])
        if judge and d["cells"]:
            # the list is used only where the map's 80 routes gain by it
            save()
            d["routes_walked"] = {"without": routes_walked(map_id, False), "with": routes_walked(map_id, True)}
            a, b = d["routes_walked"]["without"], d["routes_walked"]["with"]
            d["use"] = gains(a, b)
            if not d["use"] and d["raised"] and a is not None:
                # no gain from the ways under things; the raised ramp cells and the sunk floors
                # are a fault of their own (bots inside the floor) and stay when the routes are
                # not worse with them
                d["cells"] = list(d["raised"])
                for p in d["patches"]:
                    p["used"] = p["used"] and p["kind"] in ("raised", "sunk")
                save()
                d["routes_walked"]["with"] = b = routes_walked(map_id, True)
                d["use"] = b is not None and b[0] >= a[0] and b[1] <= a[1]
        print("%-20s %2d ways through, %2d walked both ways, %3d cells re-heighted%s%s" % (
            map_id, len(d["patches"]), sum(1 for p in d["patches"] if p["used"]), len(d["cells"]) // 2,
            ", routes %s" % d["routes_walked"] if "routes_walked" in d else "",
            "" if d["use"] or not d["cells"] else ", NOT USED"))
        for p in d["patches"]:
            print("    %s %3d cells x %s z %s grid %s floor %s walk before %s now %s" % (
                "no floor" if p["kind"] == "nowhere" else "crossed" if p["used"] else "dropped", p["cells"], p["x"], p["z"], p["grid_y"], p["floor_y"],
                p["walk_before"], p["walk_now"]))
        if write or judge:
            save()


def patches(nav, found):
    """The found cells as groups of neighbours, largest first."""
    left, out = set(found), []
    while left:
        n = left.pop()
        group, todo = [n], [n]
        while todo:
            g, lx, lz = nav._split(todo.pop())
            for dx, dz in _NEIGH:
                bx, bz = lx + dx, lz + dz
                if 0 <= bx < g.width and 0 <= bz < g.rows:
                    b = g.base + bz * g.width + bx
                    if b in left:
                        left.discard(b)
                        group.append(b)
                        todo.append(b)
        out.append(group)
    return sorted(out, key=len, reverse=True)


if __name__ == "__main__":
    main(sys.argv[1:])
