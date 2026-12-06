"""Walking under decks on multi-level maps.

The nav grids keep one ground height per cell. Where an upper deck overhangs a walkway, the
walkway's cells carry the deck's height (Tripwire, water-rig: node 18120 next to the SEAL spawn
is at 68.6 while the walkway is at 8.2). The runner's step rule (the next spot must be walkable
within 12 units of the current height) saw those cells as a wall, and on Tripwire the bots could
not leave their spawn decks (run-20261116-103430: 0 rounds fired in 16 minutes).

step_height() is the runner's step rule plus one exception: a cell whose only walkable node is on
another level (more than STEP_UP away) is an overhang, not a wall, when the floor at our own
height carries on beyond it within LOOK units along the way we are going. Then we pass under it
at our own height. A cell with no walkable node at all (a wall, a rail, a crate side) is never
passed, and a real step up or down stays limited to STEP_UP.
"""
import math

from . import links as LINKS
from . import sweep as SWEEP
from . import corner_steps as CORNERS
from . import low_tops as LOWTOPS
from . import air_steps as AIR
from . import edge_air as EDGEAIR
from . import edge_solid as EDGESOLID
from . import probe_cells as PROBE
from . import plan_start as PLANSTART
from . import up_edges as UPEDGES
from . import drop_edges as DROPS
from . import climb_floors as CLIMBFLOORS
from . import pocket_joins as POCKETS
from . import body_lines as BODYLINES
from . import clutter_exit as CLUTTEREXIT

STEP_UP = 12.0       # the runner's limit for one step up or down (units)
LOOK = 80.0          # how far beyond an overhang cell the floor must carry on (units)
LOOK_STEP = 4.0


def _on(name):
    try:
        from brain import switches
        return switches.on(name)
    except ImportError:
        return True


def floor_at(nav, x, y, z):
    """Ground height at our level under x, z, or None (no walkable cell within STEP_UP)."""
    if not nav.is_walkable(x, y, z):
        return None
    h = nav.height_at(x, z, y)
    if h is None or abs(h - y) >= STEP_UP:
        return None
    if _on("smooth_height"):
        return blended_floor(nav, x, z, h)
    return h


def blended_floor(nav, x, z, h):
    """FTB165 (switch smooth_height; the navigation thread's mesh floors, FTB147, replace this one
    function): the floor height blended between the cell centres around x, z (bilinear), so a bot
    on a slope is not up to half a cell's rise (0.42 m at 40 degrees) under the surface. Only
    neighbour cells on the same surface (within SLOPE_MAX of this cell) take part; on flat ground
    and at edges it is the cell's own height."""
    try:
        n = nav.node_at(x, h, z)
        if n is None:
            return h
        cx, ch, cz = nav.pos(n)
        fx, fz = (x - cx) / CELL, (z - cz) / CELL
        sx = CELL if fx >= 0 else -CELL
        sz = CELL if fz >= 0 else -CELL
        ax, az = abs(fx), abs(fz)

        k0 = nav.kind(n) in STAIR_KINDS

        def hh(dx, dz):
            # only across a walkable step: never over a ledge, a climb or stair edge, or a cell
            # the mesh mask took out (node_at gives None for those)
            m = nav.node_at(cx + dx, ch, cz + dz)
            if m is None or k0 or nav.kind(m) in STAIR_KINDS:
                return ch
            v = nav.pos(m)[1]
            return v if abs(v - ch) <= SLOPE_MAX else ch

        h10, h01, h11 = hh(sx, 0.0), hh(0.0, sz), hh(sx, sz)
        return (ch * (1 - ax) * (1 - az) + h10 * ax * (1 - az) + h01 * (1 - ax) * az + h11 * ax * az)
    except Exception:
        return h


def other_level(nav, x, y, z):
    """True when the cell under x, z is walkable but only on another level (an overhang)."""
    n = nav.node_at(x, y, z)
    return n is not None and abs(nav.pos(n)[1] - y) >= STEP_UP


SLIDE_ANGLES = (0.35, -0.35, 0.7, -0.7, 1.05, -1.05, 1.4, -1.4)   # radians off the wanted step


def slide_step(nav, x, y, z, dx, dz, mesh=None):
    """A blocked step (dx, dz) turned along the wall: the first of SLIDE_ANGLES that is free,
    shortened by the cosine of the turn (a player pushing into a wall slides along it at a
    fraction of his speed). Returns (nx, ny, nz) or None when every way is closed.
    FTB172: when both turns of one angle are free, the side from which the wanted way opens
    within a cell wins (the wall's near end), not always the left one: a bot pushing west past
    the end of Silent Canyon's x 283 wall slid south along it and turned back."""
    def turned(a):
        c, s = math.cos(a), math.sin(a)
        sx, sz = (dx * c - dz * s) * c, (dx * s + dz * c) * c
        h = step_height(nav, x, y, z, x + sx, z + sz, mesh)
        return None if h is None else (x + sx, h, z + sz)

    n = math.hypot(dx, dz)
    for a in SLIDE_ANGLES[::2]:
        left, right = turned(a), turned(-a)
        if left is None or right is None or not _on("slide_ends") or n < 1e-6:
            if left is not None or right is not None:
                return left if left is not None else right
            continue
        dl, dr = _opens_after(nav, x, y, z, dx / n, dz / n, a, mesh), _opens_after(nav, x, y, z, dx / n, dz / n, -a, mesh)
        return right if dr < dl else left
    return None


SLIDE_LOOK = 4       # FTB172: half cells along the wall a slide looks for the wanted way to open


def _opens_after(nav, x, y, z, ux, uz, a, mesh):
    """Half cells along the wall (turned a off the wanted unit way (ux, uz), at the wall's own
    direction) until a cell's step along the wanted way is free; SLIDE_LOOK + 1 when it never
    opens within SLIDE_LOOK. Only the step rule is asked, nothing moves."""
    c, s = math.cos(a), math.sin(a)
    wx, wz = ux * c - uz * s, ux * s + uz * c          # along the wall, on this side
    k = math.hypot(wx, wz) or 1.0
    wx, wz = wx / k, wz / k
    for i in range(1, SLIDE_LOOK + 1):
        px, pz = x + wx * CELL * 0.5 * i, z + wz * CELL * 0.5 * i
        py = floor_at(nav, px, y, pz)
        if py is None:
            return SLIDE_LOOK + 1                   # the wall side itself ends: no way on here
        if step_height(nav, px, py, pz, px + ux * CELL, pz + uz * CELL, mesh) is not None:
            return i
    return SLIDE_LOOK + 1


KNEE = 6.0           # units above the floor: crates, barrels and low walls the nav grid misses
CELL = 10.0          # nav cells are 1 m (10 units)
_blocked = {}        # (id(mesh), ix, iz, level) -> True when the mesh fills the cell at knee height


def mesh_blocked(mesh, x, y, z):
    """The collision mesh has something at knee height in the 1 m cell under x, z (two crossing
    rays through the cell centre). The nav grid has no crates or barrels on several sites (Market
    Day's SEAL tent: walkable, 5 m of clearance, crates on the mesh), so bots walked and stood
    inside them (Clayton, 2026-11-16: Goon-96 wedged in the crates; bots snap over crates).
    Cached per cell, so the mesh is asked once per cell per process."""
    if mesh is None:
        return False
    ix, iz, lv = int(x // CELL), int(z // CELL), int(y // 20.0)
    key = (id(mesh), ix, iz, lv)
    v = _blocked.get(key)
    if v is None:
        cx, cz, h = (ix + 0.5) * CELL, (iz + 0.5) * CELL, y + KNEE
        r = CELL * 0.45
        try:
            v = not (mesh.visible((cx - r, h, cz), (cx + r, h, cz)) and mesh.visible((cx, h, cz - r), (cx, h, cz + r)))
        except Exception:
            v = False
        _blocked[key] = v
    return v


POCKET_CELLS = 12      # an open area this small, closed in by clutter on every side, is a pocket
_pocket = {}


MOVE_HEIGHTS = (KNEE, 11.0)   # units above each floor: knee and hip
MOVE_SIDE = 2.5               # units either side of the centre line (the visible half width of a body)
CROSS = 2.5                   # half-length of the centre cross


def move_free(mesh, a, b):
    """FTB169: a body can move from the floor point a to the floor point b (game units): six mesh
    rays, at knee height and at 11 units, on the centre line and MOVE_SIDE to either side."""
    ax, ay, az = a
    bx, by, bz = b
    dx, dz = bx - ax, bz - az
    d = math.hypot(dx, dz)
    if d < 1e-6:
        return True
    px, pz = -dz / d * MOVE_SIDE, dx / d * MOVE_SIDE
    try:
        for h in MOVE_HEIGHTS:
            for s in (0.0, 1.0, -1.0):
                if not mesh.visible((ax + px * s, ay + h, az + pz * s), (bx + px * s, by + h, bz + pz * s)):
                    return False
    except Exception:
        return True
    return True


def _cache(nav, name):
    c = getattr(nav, name, None)
    if c is None:
        c = {}
        setattr(nav, name, c)
    return c


def move_free_cells(nav, mesh, a, b):
    """move_free between two nav cell centres, cached per directed pair on the nav object."""
    c = _cache(nav, "_move_free")
    k = (a, b)
    v = c.get(k)
    if v is None:
        v = c[k] = move_free(mesh, nav.pos(a), nav.pos(b))
    return v


def centre_free_cells(nav, mesh, a, b):
    """FTB172: the line between two nav cell centres at knee height is clear (cached per directed
    pair on the nav object)."""
    c = _cache(nav, "_centre_free")
    k = (a, b)
    v = c.get(k)
    if v is None:
        ax, ay, az = nav.pos(a)
        bx, by, bz = nav.pos(b)
        try:
            v = mesh.visible((ax, ay + KNEE, az), (bx, by + KNEE, bz))
        except Exception:
            v = True
        c[k] = v
    return v


def cell_solid(nav, mesh, n):
    """FTB169: a nav cell no body can be in: its centre cross (CROSS units each way at knee height)
    is blocked, or no walkable neighbour within 8 units of height can move into it. The old cell
    test (two 9-unit rays) called the last walkable row beside a wall filled; this one does not.
    Cached per node on the nav object."""
    c = _cache(nav, "_solid")
    v = c.get(n)
    if v is not None:
        return v
    x, y, z = nav.pos(n)
    v = False
    try:
        if not mesh_blocked(mesh, x, y, z):
            v = False                            # the 9-unit cross is clear: nothing to look at
        elif not (mesh.visible((x - CROSS, y + KNEE, z), (x + CROSS, y + KNEE, z)) and
                  mesh.visible((x, y + KNEE, z - CROSS), (x, y + KNEE, z + CROSS))):
            v = True
        else:
            v = True
            for m, _ in nav.neighbors(n):
                mx, my, mz = nav.pos(m)
                if abs(my - y) <= 8.0 and move_free_cells(nav, mesh, m, n):
                    v = False
                    break
    except Exception:
        v = False
    c[n] = v
    return v


def solid_at(nav, mesh, x, y, z):
    """cell_solid for the nav cell under x, z (False off the nav)."""
    try:
        n = nav.node_at(x, y, z)
    except Exception:
        n = None
    return n is not None and cell_solid(nav, mesh, n)


def enclosed(mesh, x, y, z):
    """A pocket: the open cells reachable from here without crossing clutter number fewer than
    POCKET_CELLS (the open strip inside the ring of crates at Market Day's SEAL tent, where
    Goon-96 sat). Flood fill on the cached cells, cached per cell."""
    if mesh is None or mesh_blocked(mesh, x, y, z):
        return False
    ix, iz, lv = int(x // CELL), int(z // CELL), int(y // 20.0)
    key = (id(mesh), ix, iz, lv)
    v = _pocket.get(key)
    if v is None:
        seen, todo = {(ix, iz)}, [(ix, iz)]
        while todo and len(seen) <= POCKET_CELLS:
            cx, cz = todo.pop()
            for nx, nz in ((cx + 1, cz), (cx - 1, cz), (cx, cz + 1), (cx, cz - 1)):
                if (nx, nz) in seen:
                    continue
                if mesh_blocked(mesh, (nx + 0.5) * CELL, y, (nz + 0.5) * CELL):
                    continue
                seen.add((nx, nz))
                todo.append((nx, nz))
        v = len(seen) <= POCKET_CELLS
        for c in seen if v else ():
            _pocket[(id(mesh), c[0], c[1], lv)] = True
        _pocket[key] = v
    return v


STAIR_KINDS = (6, 7)   # nav cell kinds for stairs and steep ground: a knee-height ray hits the next steps


def on_stairs(nav, x, y, z):
    """The cell is a stair or steep cell: the knee-height clutter test does not apply there
    (on Tripwire 39 of 50 stair cells and on Surge 69 of 200 looked filled)."""
    try:
        n = nav.node_at(x, y, z)
        return n is not None and nav.kind(n) in STAIR_KINDS
    except Exception:
        return False


SLOPE_MIN = 2.0      # units of height change to a neighbour cell that make a cell part of a slope
SLOPE_MAX = 8.4      # ... at most this per 1 m cell (the game walks slopes up to 40 degrees)


def on_slope(nav, x, y, z):
    """The cell is part of a slope or ramp the game walks (FTB161): its neighbours rise or fall by
    SLOPE_MIN to SLOPE_MAX units per cell. A knee-height ray across such a cell hits the slope
    itself, so the clutter test does not apply (Tripwire's descending strip at x = 1613 sealed a
    side's spawns off; Silent Canyon's rise at x = -170 pinned bots)."""
    try:
        n = nav.node_at(x, y, z)
        if n is None:
            return False
        h0 = nav.pos(n)[1]
        steps = []
        for dx, dz in ((CELL, 0.0), (-CELL, 0.0), (0.0, CELL), (0.0, -CELL)):
            m = nav.node_at(x + dx, h0, z + dz)
            if m is not None:
                steps.append(abs(nav.pos(m)[1] - h0))
        return bool(steps) and max(steps) >= SLOPE_MIN and max(steps) <= SLOPE_MAX
    except Exception:
        return False


def cluttered(mesh, x, y, z, nav=None):
    """Not a place to stand, hold or plant: solid (FTB169's cell test when the nav is given, the
    knee-height cell test otherwise), or a pocket inside clutter."""
    if nav is not None:
        return solid_at(nav, mesh, x, y, z) or enclosed(mesh, x, y, z)
    return mesh_blocked(mesh, x, y, z) or enclosed(mesh, x, y, z)




def mask_mesh_blocked(nav, mesh, keep_m=3.0):
    """mesh_paths: take the nav cells the collision mesh fills at knee height out of the
    in-memory grid, so paths no longer run into crates and walls the grid does not know.
    Stairs and slopes stay. FTB169: every filled cell goes, the spawn and objective points of every
    mode included (a point on a filled cell is represented by its nearest clear walkable cell);
    where that cuts a point off, only a corridor is given back: the fewest taken cells joining
    it to the main body of its old component (0-1 search over the graph before the mask), marked
    RESTORED. A whole-map restore is the last resort. Once per nav object; returns the count."""
    if nav is None or mesh is None:
        return 0
    # the mark lives on the nav object itself: an id() key could be reused by the next map's
    # nav after a map switch (FTB164) and skip its mask, or hand a test a stale count
    done = getattr(nav, "_mesh_masked", None)
    if done is not None:
        return done
    CLIMBFLOORS.apply(nav, mesh)             # FTB314: climb and drop landings on the mesh's floor
    mid = getattr(nav, "map_id", id(nav))
    keep = []
    for mode in list(getattr(nav, "_modes", {}) or {}):
        try:
            keep += [(p["x"], p["y"], p["z"]) for p in nav.points(mode)]
            keep += [(s["x"], s["y"], s["z"]) for s in nav.spawns(mode)]
        except Exception:
            continue
    from . import stalls, tents                  # closed_stalls (FTB236), closed_tents (FTB237): a point in a closed box or tent keeps no cell of its own
    keep = [p for p in keep if not stalls.closed(nav, *p) and not tents.closed(nav, *p)]
    for g in nav.grids:
        if not isinstance(g.walk, bytearray):
            g.walk = bytearray(g.walk)           # the grid is read-only bytes as loaded
    # FTB172: the main two-way body as the planner takes the links (directed: drops are one way)
    body0 = _main_scc(_adjacency(nav)) if _on("two_way_body") else None
    filled = set()
    for g in nav.grids:
        for o in range(g.size):
            if not g.walk[o]:
                continue
            x, y, z = nav.pos(g.base + o)
            # slopes are judged by the body test itself now (FTB169): no exemption
            if on_stairs(nav, x, y, z) or not cell_solid(nav, mesh, g.base + o):
                continue
            filled.add(g.base + o)
    filled |= PROBE.cells(nav)                    # FTB359: cells the live game puts a body over or under
    keys = sorted(_key_nodes(nav, keep))          # once, before the mask moves nearest_node
    filled -= set(keys)                           # a spawn or an objective keeps its own cell
    roots0 = _roots(nav)
    for n in filled:
        _set_walk(nav, n, 0)
    roots1 = _roots(nav)
    cut0 = _cut_pairs(keys, roots0, roots1)
    given = set()
    if cut0:
        given = _corridors(nav, keys, filled, roots0, roots1)
        for n in given:
            _set_walk(nav, n, 1)
        roots1 = _roots(nav)
    cut = _cut_pairs(keys, roots0, roots1) if cut0 else 0
    if cut:
        # still cut: put every cell back (the old FTB161 rule)
        for n in filled:
            _set_walk(nav, n, 1)
        given = set(filled)
    RESTORED.setdefault(mid, set()).update(given)
    masked = len(filled) - len(given)
    MASK_REPORT[mid] = dict(masked=masked, restored=len(given), cut_pairs=cut0, cut_after=cut)
    KEY_NODES[mid] = set(keys)
    nav._mesh_masked = masked
    # FTB172: the cells taken, per nav object, for the step rule at the bot's own level (where
    # grids overlap, node_at after the mask finds another level's node)
    nav._mask_took = set(filled) - set(given)
    # FTB172: grid edges a body cannot cross (a wall between two walkable columns, Silent Canyon
    # x 283 at z -521..-493: the old build walked through it, FTB169's step rule refuses it, and
    # paths still ran across it, so bots slid and turned back) leave the planner and the path
    # smoothing too, unless that would cut a spawn or objective off
    _guard_paths(nav)
    PLANSTART.apply(nav)                     # FTB294: a plan starts on the main part, not in a pocket
    cut = _cut_mesh_edges(nav, mesh, RESTORED.get(mid, set())) if _on("mesh_edges") else set()
    if cut:
        found = len(cut) // 2
        _apply_cuts(nav, cut)
        bridged = _bridge_cuts(nav, cut)          # nothing the cuts split stays split
        roots2 = _roots(nav)
        if _cut_pairs(keys, roots1, roots2):
            _drop_cuts(nav)
            MASK_REPORT[mid].update(edges_cut=0, edges_given=found)
        else:
            MASK_REPORT[mid].update(edges_cut=len(cut) // 2, edges_given=bridged)
    if body0 is not None:
        MASK_REPORT[mid].update(_two_way_repair(nav, body0, set(keys), mid))
    UPEDGES.apply(nav, mesh)                 # FTB295: no plan up a ledge the body never steps up
    DROPS.apply(nav, mesh)                   # FTB313: no plan down a drop the body never makes
    POCKETS.apply(nav, mesh)                 # FTB297: a pocket the body walks out of is joined to the main part
    BODYLINES.apply(nav, mesh)               # FTB298: the smoothing's straight lines are walked by the body
    nav._comp = _roots(nav)                      # built here, not by a bot's first failed plan
    from . import learned_cost
    learned_cost.apply(nav)                      # FTB284: doubtful spots cost more (last: over every cut and line)
    from . import wall_cost
    wall_cost.apply(nav)                         # FTB397: cells by a wall cost more; lines do not rub walls
    return masked


def _cut_mesh_edges(nav, mesh, restored=()):
    """FTB172: the joined pairs of walkable cells (8 neighbours, within 8 units of height) a body
    cannot move between (move_free fails), both ways. Only cells whose 9-unit cross meets the mesh
    are looked at; stairs and given-back cells keep their edges, as in the step rule."""
    cut = set()
    for g in nav.grids:
        for o in range(g.size):
            if not g.walk[o]:
                continue
            n = g.base + o
            x, y, z = nav.pos(n)
            if n in restored or on_stairs(nav, x, y, z) or not mesh_blocked(mesh, x, y, z):
                continue
            for m, _ in nav.neighbors(n):
                if (n, m) in cut or m in restored:
                    continue
                mx, my, mz = nav.pos(m)
                if abs(my - y) > 8.0 or abs(mx - x) > CELL * 1.5 or abs(mz - z) > CELL * 1.5:
                    continue                     # ladders and drops keep their links
                if on_stairs(nav, mx, my, mz):
                    continue
                if not move_free_cells(nav, mesh, n, m):
                    cut.add((n, m))
                    cut.add((m, n))
    return cut


def _apply_cuts(nav, cut):
    """The planner's neighbours and the smoothing's straight lines leave out the cut edges (on
    this nav object only)."""
    base_nb, base_wl = nav.neighbors, nav._walk_line

    def neighbors(node, use_ladders=True, allow_drops=True):
        return [(m, c) for m, c in base_nb(node, use_ladders, allow_drops) if (node, m) not in cut]

    def walk_line(a, b):
        return base_wl(a, b) and not _line_crosses(nav, a, b, cut)

    nav._uncut = (base_nb, base_wl)
    nav.neighbors, nav._walk_line, nav._cut_edges = neighbors, walk_line, cut
    nav._comp = None


TWO_WAY_PIECE = 30   # FTB172: a lost piece this big (or holding a key point) is joined back both ways


def _adjacency(nav):
    """{walkable node: [nodes one step away]} as the planner takes the links (directed)."""
    adj = {}
    for g in nav.grids:
        for o in range(g.size):
            if g.walk[o]:
                n = g.base + o
                adj[n] = [m for m, _ in nav.neighbors(n)]
    return adj


def _main_scc(adj):
    """The largest strongly connected set of a directed graph (Kosaraju, iterative)."""
    order, seen = [], set()
    for s in adj:
        if s in seen:
            continue
        seen.add(s)
        stack = [(s, iter(adj[s]))]
        while stack:
            v, it = stack[-1]
            for w in it:
                if w not in seen and w in adj:
                    seen.add(w)
                    stack.append((w, iter(adj[w])))
                    break
            else:
                stack.pop()
                order.append(v)
    rev = {}
    for v, ws in adj.items():
        for w in ws:
            if w in adj:
                rev.setdefault(w, []).append(v)
    best, done = set(), set()
    for s in reversed(order):
        if s in done:
            continue
        comp, st = {s}, [s]
        done.add(s)
        while st:
            v = st.pop()
            for w in rev.get(v, ()):
                if w not in done:
                    done.add(w)
                    comp.add(w)
                    st.append(w)
        if len(comp) > len(best):
            best = comp
    return best


def _pieces(cells, adj):
    """The cells split into pieces joined by links either way."""
    left, out = set(cells), []
    both = {}
    for v in left:
        for w in adj.get(v, ()):
            if w in left:
                both.setdefault(v, set()).add(w)
                both.setdefault(w, set()).add(v)
    while left:
        s = left.pop()
        piece, st = {s}, [s]
        while st:
            v = st.pop()
            for w in both.get(v, ()):
                if w in left:
                    left.discard(w)
                    piece.add(w)
                    st.append(w)
        out.append(piece)
    return out


def _cheapest(nav, base_nb, sources, targets, took, cut):
    """0-1 search over the graph before the mask (a taken cell or a cut edge costs 1) from any
    source to any target: (taken cells, cut edges) on the cheapest way, or None."""
    import collections
    dist, prev = {}, {}
    dq = collections.deque()
    for s in sources:
        dist[s] = 0
        dq.append(s)
    end = None
    while dq:
        a = dq.popleft()
        if a in targets:
            end = a
            break
        for b, _ in base_nb(a):
            corners = [c for c in _corners(nav, a, b) if c in took]
            w = (1 if b in took else 0) + (1 if (a, b) in cut else 0) + len(corners)
            nd = dist[a] + w
            if nd < dist.get(b, 1 << 30):
                dist[b], prev[b] = nd, a
                (dq.append if w else dq.appendleft)(b)
    if end is None:
        return None
    cells, edges = set(), set()
    while end in prev:
        a = prev[end]
        if end in took:
            cells.add(end)
        cells.update(c for c in _corners(nav, a, end) if c in took)   # a diagonal needs its corners
        if (a, end) in cut:
            edges.add((a, end))
        end = a
    return cells, edges


def _two_way_repair(nav, body0, keys, mid):
    """FTB172: every cell of the main two-way body before the mask that is still walkable is in
    it after. A lost piece of TWO_WAY_PIECE cells or more, or one holding a key point, gets back
    the fewest taken cells (and cut edges) joining it both ways; a smaller one leaves the
    walkable set. The whole-map restore stays the last resort. Returns report fields."""
    took = getattr(nav, "_mask_took", set())
    cut = getattr(nav, "_cut_edges", set())
    base_nb = getattr(nav, "_uncut", (nav.neighbors, None))[0]
    given, given_edges, removed, rule = set(), 0, 0, "cells"
    for _ in range(3):
        adj = _adjacency(nav)
        body1 = _main_scc(adj)
        lost = [n for n in body0 if n in adj and n not in body1]
        if not lost:
            break
        big = [p for p in _pieces(lost, adj) if len(p) >= TWO_WAY_PIECE or p & keys]
        for p in _pieces(lost, adj):
            if not (len(p) >= TWO_WAY_PIECE or p & keys):
                for n in p:
                    _set_walk(nav, n, 0)
                    took.add(n)
                removed += len(p)
        if not big:
            continue
        for n in took:                           # search the graph as it was
            _set_walk(nav, n, 1)
        joins = []
        try:
            for p in big:
                out = _cheapest(nav, base_nb, p, body1, took, cut)
                back = _cheapest(nav, base_nb, body1, p, took, cut)
                joins.append((out, back))
        finally:
            for n in took:
                _set_walk(nav, n, 0)
        for out, back in joins:
            for j in (out, back):
                if j is None:
                    continue
                cells, edges = j
                for n in cells:
                    _set_walk(nav, n, 1)
                    took.discard(n)
                    given.add(n)
                for a, b in edges:
                    if (a, b) in cut:
                        cut.discard((a, b))
                        cut.discard((b, a))
                        given_edges += 1
        rule = "two-way corridors"
    else:
        adj = _adjacency(nav)
        body1 = _main_scc(adj)
        if any(n in adj and n not in body1 for n in body0):
            for n in list(took):                 # still split: put every cell back
                _set_walk(nav, n, 1)
                given.add(n)
            took.clear()
            _drop_cuts(nav)
            rule = "whole map"
    RESTORED.setdefault(mid, set()).update(given)
    nav._comp = None
    return dict(two_way_given=len(given), two_way_edges=given_edges, pieces_removed=removed, two_way_rule=rule)


NB_KEEP = 24000      # neighbour lists kept per nav object (about 1 kB each); past it the table starts again


def _keep_neighbors(nav):
    """fast_paths (FTB213): the planner asks for a cell's neighbours again and again (Thin Ice:
    3,400 cells a search, the list rebuilt from the grid each time, nearly half of a search's
    110 to 170 ms). The lists are kept on the nav object, which the whole fleet shares, until
    the next walk, height or edge change: every such change clears nav._comp, and the table
    lives only as long as the component table it was filled under. Same lists, same paths.
    Put on top of whatever wraps nav.neighbors now (cuts, slides); a wrapper added later goes
    over it, and one put back under it is covered again at the next search."""
    if not _on("fast_paths"):
        return
    inner = nav.neighbors
    if getattr(inner, "_kept", None) is not None:
        return
    for old in getattr(nav, "_nb_kept", ()):
        old["on"] = False                            # one table per nav: an older one under a new wrapper rests
        old["lists"].clear()
    state = {"on": True, "lists": {}, "comp": None}
    lists = state["lists"]

    def neighbors(node, use_ladders=True, allow_drops=True):
        comp = getattr(nav, "_comp", None)
        if comp is None or not state["on"]:
            if lists:
                lists.clear()
            state["comp"] = None
            return inner(node, use_ladders, allow_drops)
        if comp is not state["comp"] or len(lists) > NB_KEEP:
            lists.clear()
            state["comp"] = comp
        key = (node, use_ladders, allow_drops)
        got = lists.get(key)
        if got is None:
            got = lists[key] = inner(node, use_ladders, allow_drops)
        return got

    neighbors._kept = state
    nav.neighbors = neighbors
    nav.__dict__.setdefault("_nb_kept", []).append(state)


def _guard_paths(nav):
    """FTB172: a plan that cannot succeed returns at once. Before the search the start and goal
    components (walkable graph taken undirected, ladders and drops included) are compared, from
    a table rebuilt after any walk or edge change; different components mean no path. A failed
    search used to expand the whole map (Bad Habit: 147-190 ms each, against 18 ms for one that
    succeeds: the 108-174 ms loop passes on run-20261116-162457). Once per nav object."""
    if getattr(nav, "_paths_guarded", False):
        return
    base = nav.find_path_nodes

    def find_path_nodes(start, goal, *a, **k):
        if start is not None and goal is not None and start != goal:
            comp = getattr(nav, "_comp", None)
            if comp is None:
                comp = nav._comp = _roots(nav)
            _keep_neighbors(nav)
            if comp.get(start) is not None and comp.get(goal) is not None and comp[start] != comp[goal]:
                nav._plan_skip = getattr(nav, "_plan_skip", 0) + 1
                nav._plan_fail = getattr(nav, "_plan_fail", 0) + 1
                return None
        got = base(start, goal, *a, **k)
        if got is None:
            nav._plan_fail = getattr(nav, "_plan_fail", 0) + 1
        return got

    nav.find_path_nodes = find_path_nodes
    nav._paths_guarded = True
    nav._comp = None


def _bridge_cuts(nav, cut):
    """Give back the cut edges that join parts the cuts split (each one joins two components of
    the graph without the cuts; at most one per join), so the cuts never cut anything off. The
    set is changed in place; returns how many edges went back."""
    roots = _roots(nav)
    parent = dict(roots)

    def find(a):
        while parent.get(a, a) != a:
            parent[a] = parent.get(parent[a], parent[a])
            a = parent[a]
        return a

    back = 0
    for n, m in sorted(cut):
        if (n, m) not in cut:
            continue
        rn, rm = find(n), find(m)
        if rn != rm:
            parent[rn] = rm
            cut.discard((n, m))
            cut.discard((m, n))
            back += 1
    nav._comp = None
    return back


def _drop_cuts(nav):
    base = getattr(nav, "_uncut", None)
    if base is not None:
        nav.neighbors, nav._walk_line = base
        nav._cut_edges = set()
        nav._comp = None
        del nav._uncut


def _line_crosses(nav, a, b, cut):
    """The cells the smoothing's straight line from a to b steps through (as navmap._walk_line
    walks them) cross a cut edge."""
    g, ax, az = nav._split(a)
    _, bx, bz = nav._split(b)
    n = max(abs(bx - ax), abs(bz - az)) * 2
    px, pz = ax, az
    for i in range(1, n + 1):
        t = i / float(n)
        cx = int(math.floor(ax + 0.5 + (bx - ax) * t))
        cz = int(math.floor(az + 0.5 + (bz - az) * t))
        if cx == px and cz == pz:
            continue
        if (g.base + pz * g.width + px, g.base + cz * g.width + cx) in cut:
            return True
        px, pz = cx, cz
    return False


MASK_LEVEL = 8.0     # units of height within which a taken cell is the bot's own level (FTB172)


def masked_at(nav, x, y, z, reach=MASK_LEVEL):
    """FTB172: the cell under x, z at our own level (within reach of y) is one the mesh mask took
    out, and no walkable cell there is as close in height. Where 2 or 3 grids overlap (decks,
    floors), node_at then gives another level's node, so the step rule tested that node and the
    decks rule let the bot walk through the taken cell at its own height (cloud sweep on 95abeaf:
    Thin Ice 14, Tripwire 13, Getaway 6, Cutoff 1, Bad Habit 1)."""
    took = getattr(nav, "_mask_took", None)
    if not took:
        return False
    best_taken, best_free = None, None
    for g in nav.grids:
        lx, lz = g.local(x, z)
        if not g.inside(lx, lz):
            continue
        o = lz * g.width + lx
        d = abs(g.h[o] - y)
        if d > reach:
            continue
        if g.base + o in took:
            best_taken = d if best_taken is None else min(best_taken, d)
        elif g.walk[o]:
            best_free = d if best_free is None else min(best_free, d)
    return best_taken is not None and (best_free is None or best_taken < best_free)


def _set_walk(nav, n, v):
    g, lx, lz = nav._split(n)
    g.walk[lz * g.width + lx] = v
    nav._comp = None                             # FTB172: the component table is stale now


def _key_reps(nav, keep, filled):
    """One walkable node per spawn and objective point: its own cell, or the nearest clear walkable
    cell within 2 cells when its own cell is filled."""
    out = set()
    for kx, ky, kz in keep:
        try:
            n = nav.nearest_node(kx, ky, kz)
        except Exception:
            n = None
        if n is None:
            continue
        if n in filled:
            best = None
            cx, cy, cz = nav.pos(n)
            for dx in (-2, -1, 0, 1, 2):
                for dz in (-2, -1, 0, 1, 2):
                    m = nav.node_at(cx + dx * CELL, cy, cz + dz * CELL)
                    if m is not None and m not in filled:
                        d = dx * dx + dz * dz
                        if best is None or d < best[0]:
                            best = (d, m)
            if best is not None:
                n = best[1]
        out.add(n)
    return sorted(out)


def _roots(nav):
    """{walkable node: component root} with the walkable graph taken as undirected."""
    parent = {}

    def find(a):
        r = a
        while parent.get(r, r) != r:
            r = parent[r]
        while parent.get(a, a) != r:
            parent[a], a = r, parent[a]
        return r

    for g in nav.grids:
        for o in range(g.size):
            if not g.walk[o]:
                continue
            a = g.base + o
            parent.setdefault(a, a)
            for b, _ in nav.neighbors(a):
                ra, rb = find(a), find(b)
                if ra != rb:
                    parent[ra] = rb
    return {n: find(n) for n in list(parent)}


def _cut_pairs(keys, roots0, roots1):
    """Key pairs joined before the mask and not after."""
    cut = 0
    for i, a in enumerate(keys):
        for b in keys[i + 1:]:
            if roots0.get(a) is not None and roots0.get(a) == roots0.get(b) and roots1.get(a) != roots1.get(b):
                cut += 1
    return cut


def _both_ways(nav, a):
    """Neighbours of a with an edge either way (drops are one-way; the components are not)."""
    out = {b for b, _ in nav.neighbors(a)}
    try:
        x, y, z = nav.pos(a)
        for dx in (-CELL, 0.0, CELL):
            for dz in (-CELL, 0.0, CELL):
                if dx or dz:
                    for yy in (y, y - 30.0, y + 30.0):
                        c = nav.node_at(x + dx, yy, z + dz)
                        if c is not None and c not in out and any(m == a for m, _ in nav.neighbors(c)):
                            out.add(c)
    except Exception:
        pass
    return out


def _corners(nav, a, b):
    """The two corner cells of a diagonal step a -> b (none for a straight step)."""
    ax, ay, az = nav.pos(a)
    bx, by, bz = nav.pos(b)
    if abs(ax - bx) < 1.0 or abs(az - bz) < 1.0:
        return []
    out = []
    for cx, cz in ((bx, az), (ax, bz)):
        c = nav.node_at(cx, ay, cz)
        if c is not None:
            out.append(c)
    return out


def _corridors(nav, keys, filled, roots0, roots1):
    """The taken cells to give back so every key rejoins the main body of its old component:
    for each cut-off key, a 0-1 breadth-first search over the pre-mask graph (a taken cell costs
    1, any other 0) to the nearest node of the main body."""
    import collections
    # main body of each old component: the new component holding most of its keys
    votes = collections.defaultdict(collections.Counter)
    for k in keys:
        if roots0.get(k) is not None and roots1.get(k) is not None:
            votes[roots0[k]][roots1[k]] += 1
    main = {r0: c.most_common(1)[0][0] for r0, c in votes.items()}
    given = set()
    for n in filled:                             # the search walks the graph as it was
        _set_walk(nav, n, 1)
    try:
        for k in keys:
            r0 = roots0.get(k)
            if r0 is None or main.get(r0) is None or roots1.get(k) == main[r0]:
                continue
            target = main[r0]
            dist, prev, via = {k: 0}, {}, {}
            dq = collections.deque([k])
            end = None
            while dq:
                a = dq.popleft()
                if a not in filled and a not in given and roots1.get(a) == target:
                    end = a
                    break
                for b in _both_ways(nav, a):
                    need = [b] if (b in filled and b not in given) else []
                    need += [c for c in _corners(nav, a, b) if c in filled and c not in given]
                    w = len(need)                # a diagonal needs both corner cells open
                    nd = dist[a] + w
                    if nd < dist.get(b, 1 << 30):
                        dist[b], prev[b], via[b] = nd, a, need
                        if w:
                            dq.append(b)
                        else:
                            dq.appendleft(b)
            while end is not None and end != k:
                given.update(via.get(end, ()))
                end = prev.get(end)
    finally:
        for n in filled:
            _set_walk(nav, n, 0)
    return given


RESTORED = {}        # map id -> nav nodes the mask had to give back (mesh_steps allows them too)
MASK_REPORT = {}     # map id -> {masked, restored, cut_pairs (before any give-back), cut_after}


def _key_nodes(nav, keep):
    out = set()
    for kx, ky, kz in keep:
        try:
            n = nav.nearest_node(kx, ky, kz)
        except Exception:
            n = None
        if n is not None:
            out.add(n)
    return out


def _key_components(nav, keep):
    """{key node: component} over the walkable graph taken as undirected (tests)."""
    roots = _roots(nav)
    return {k: roots.get(k) for k in _key_nodes(nav, keep)}


def _split_pairs(before, after):
    """Key pairs connected before and not after."""
    keys = sorted(before)
    cut = 0
    for i, a in enumerate(keys):
        for b in keys[i + 1:]:
            if before[a] == before[b] and after.get(a) != after.get(b):
                cut += 1
    return cut


def _restored(nav, x, y, z):
    got = RESTORED.get(getattr(nav, "map_id", None))
    if not got:
        return False
    try:
        return nav.node_at(x, y, z) in got
    except Exception:
        return False


def _step_blocked(nav, mesh, x, y, z, nx, ny, nz):
    """FTB169: a step is refused when it goes from a free cell into a solid one, or when a body
    cannot move between the two cells (move_free; this covers the diagonal past a filled
    corner). Out of a solid cell stays allowed."""
    try:
        nt = nav.node_at(nx, ny, nz)
        ns = nav.node_at(x, y, z)
    except Exception:
        return False
    if nt is None:
        return False
    src_solid = ns is None or cell_solid(nav, mesh, ns) or enclosed(mesh, x, y, z)
    if src_solid:
        return False
    if cell_solid(nav, mesh, nt):
        return True
    # FTB172: between two free cells only the centre line at knee height counts (the side rays
    # refused diagonals past filled corners and cost steering: SP-nav's route check walked 687 of
    # 942 routes against 780 of 960 before FTB169); the planner keeps the full body test
    return ns != nt and not centre_free_cells(nav, mesh, ns, nt)


def _sweep_refuses(nav, mesh, x, y, z, nx, nz):
    """sweep_steps: the sweep found something taller than a step along the step. Refused from
    open ground. Out of clutter is allowed (FTB169): from a place that is enclosed, off the
    nav or in a cell no body can be in. FTB233: from a cell the knee-high cross only touches (a
    crate face or a wall through its edge), refused when the thing is right ahead (CLOSE past
    the step) and the way back is free, so a body beside a crate does not step into it.
    Otherwise None: the cell test decides, as with the switch off (nothing right ahead; or
    clutter on both sides, a gap between two stacks, where a step into a solid cell is refused
    and the way along the gap is not)."""
    if enclosed(mesh, x, y, z):
        return False
    if not mesh_blocked(mesh, x, y, z):
        return True
    if _out_of_solid(nav, mesh, x, y, z):
        return False
    if not SWEEP.blocked(mesh, x, y, z, nx, nz, SWEEP.CLOSE):
        return CORNERS.refuses(nav, mesh, x, y, z, nx, nz) or None    # FTB239: unless the step crosses a wall
    if SWEEP.blocked(mesh, x, y, z, 2.0 * x - nx, 2.0 * z - nz, SWEEP.CLOSE):
        return CORNERS.refuses(nav, mesh, x, y, z, nx, nz) or None    # FTB239: a corner
    return True


def _out_of_solid(nav, mesh, x, y, z):
    """FTB233: the body stands where FTB169's step rule lets it out of: off the nav, or in a
    cell no body can be in. A cell the knee-high cross merely touches (a wall or a crate face
    through its edge) is not one."""
    try:
        n = nav.node_at(x, y, z)
    except Exception:
        return True
    return n is None or cell_solid(nav, mesh, n)


def _cell_blocked(nav, mesh, x, y, z):
    """FTB166: the clutter test for the nav cell under x, z, made at that cell's centre, the very
    test the mask makes. The step rule used the 1 m world cell under the step point instead; nav
    cells sit offset from those, so a cell the mask kept could still refuse steps into part of it
    (Silent Canyon's SEAL spawn exit: a ring of seven refused steps into (137-147, 619), bots
    stepping back and planning the same path for 50 s)."""
    try:
        n = nav.node_at(x, y, z)
        if n is not None:
            cx, cy, cz = nav.pos(n)
            return mesh_blocked(mesh, cx, cy, cz)
    except Exception:
        pass
    return mesh_blocked(mesh, x, y, z)


REFUSED = {}         # map id -> {nav node: refusals by any bot of the fleet} (this match)
REFUSE_TO_MASK = 2   # refusals of one cell (fleet-wide) that take it out of every nav of its map
LEARNED = {}         # map id -> nav nodes learned bad this match (applied to every nav registered)
NAVS = {}            # map id -> nav objects registered by the bots (held weakly)


def reset_learned():
    """A new match (or a test): the fleet forgets the refusals it learned (FTB167: the counts
    leaked from one test to the next, and would have from one match to the next)."""
    REFUSED.clear()
    LEARNED.clear()


def _mask_node(nav, n):
    try:
        g, lx, lz = nav._split(n)
        if not isinstance(g.walk, bytearray):
            g.walk = bytearray(g.walk)
        g.walk[lz * g.width + lx] = 0
        nav._comp = None
    except Exception:
        pass


def register_nav(nav):
    """The navs of a map the fleet's bots plan on; a cell learned bad comes out of all of them,
    including a nav loaded later in the match (a map switch back, a rebuilt brain)."""
    import weakref
    mid = getattr(nav, "map_id", None)
    if mid is None:
        return
    ws = NAVS.setdefault(mid, weakref.WeakSet())
    if nav not in ws:
        ws.add(nav)
        for n in LEARNED.get(mid, ()):
            _mask_node(nav, n)


def _note_solid_refusal(nav, mesh, x, y, z):
    """FTB172: a refusal is counted against a cell only when the cell itself is solid; a move_free
    refusal (a diagonal past a filled corner) says nothing about its free target cell, which
    FTB166's learning then took out of every nav (Rockslide: 29 free cells, 256 of 1,190
    spawn/objective pairs without a path)."""
    try:
        n = nav.node_at(x, y, z)
        if n is not None and cell_solid(nav, mesh, n):
            _note_refused(nav, x, y, z)
    except Exception:
        pass


def _note_refused(nav, x, y, z):
    """FTB166: a refusal one bot met is learned for the whole fleet: after REFUSE_TO_MASK the cell
    leaves every nav of the map, so 15 bots do not each learn the same crate. FTB172: only with
    the learned_mask switch (off); otherwise refusals are counted in REFUSED and nothing leaves
    the nav, since a removal had no connectivity check and FTB169's mask leaves few to learn."""
    try:
        n = nav.node_at(x, y, z)
        mid = getattr(nav, "map_id", None)
        if n is None or mid is None:
            return
        got = REFUSED.setdefault(mid, {})
        got[n] = got.get(n, 0) + 1
        if not _on("learned_mask"):
            return                               # FTB172: counted only (a removal had no corridor guard)
        if got[n] >= REFUSE_TO_MASK and n not in KEY_NODES.get(mid, ()) and n not in LEARNED.get(mid, set()):
            LEARNED.setdefault(mid, set()).add(n)
            for nv in list(NAVS.get(mid, ())) or [nav]:
                _mask_node(nv, n)
            _mask_node(nav, n)
    except Exception:
        pass


KEY_NODES = {}       # map id -> spawn and objective nodes (never masked)


def step_height(nav, x, y, z, nx, nz, mesh=None):
    """Height for a step from (x, y, z) to (nx, nz), or None when the step is blocked."""
    h = floor_at(nav, nx, y, nz)
    if getattr(nav, "_link_closed", None) and LINKS.step_closed(nav, x, y, z, nx, nz):
        return None                          # sill_windows (FTB232): a wall crossed only by a link's move
    if mesh is not None and _on("mesh_steps") and masked_at(nav, nx, y, nz) and not masked_at(nav, x, y, z):
        return None                          # FTB172: into a taken cell at our own level (out of one is allowed)
    leaving = False                          # FTB302: a step out of clutter or out of a taken cell
    low = LOWTOPS.judge(nav, mesh, x, y, z, nx, nz, h) if mesh is not None and _on("mesh_steps") else None
    swept = SWEEP.blocked(mesh, x, y, z, nx, nz) if mesh is not None and _on("mesh_steps") and _on("sweep_steps") else None
    if low is False:
        swept = False                        # FTB291: out from under a low top (the sweep reads it as ground)
    if swept is False and CORNERS.refuses(nav, mesh, x, y, z, nx, nz, sweep=False):
        swept = True                         # FTB239: the sweep's line ran over a wall the step crosses
    if swept:
        refused = _sweep_refuses(nav, mesh, x, y, z, nx, nz)
        if refused:
            return None                      # sweep_steps: something taller than a step on the way
        if refused is None:
            swept = None                     # FTB233: the cell test decides (below)
        elif refused is False:
            leaving = True                   # FTB169: out of clutter
    # the clutter test at the target cell's own floor height (FTB151: tested at the bot's height,
    # rising ground read as clutter: bots pinned at x = -170 on Silent Canyon, a 0.5 m rise)
    if swept is None and mesh is not None and _on("mesh_steps") and not on_stairs(nav, nx, y, nz)             and not _restored(nav, nx, y, nz)             and _step_blocked(nav, mesh, x, y, z, nx, h if h is not None else y, nz):
        _note_solid_refusal(nav, mesh, nx, h if h is not None else y, nz)
        return None                          # into clutter the nav does not know (out of it is allowed)
    if h is not None:
        if mesh is not None and (leaving or (_on("mesh_steps") and masked_at(nav, x, y, z))) \
                and CLUTTEREXIT.traps(nav, mesh, x, y, z, nx, h, nz, step_height):
            return None                      # FTB302: out of clutter or a taken cell, into a place with no way on
        if mesh is not None and EDGEAIR.refuses(nav, mesh, x, y, z, nx, h, nz):
            return None                      # FTB320: out over a ledge's edge inside a cell that straddles it
        if mesh is not None and EDGESOLID.refuses(nav, mesh, x, y, z, nx, h, nz):
            return None                      # FTB344: into a block's corner inside a cell that straddles its edge
        return h
    if not _on("decks") or not other_level(nav, nx, y, nz):
        return None                          # a wall or the edge: blocked as before
    if AIR.refuses(nav, mesh, nx, y, nz):
        return None                          # FTB293: off a ledge into the air over a lower cell
    dx, dz = nx - x, nz - z
    n = math.hypot(dx, dz)
    if n < 1e-6:
        return None
    dx, dz = dx / n, dz / n
    d = LOOK_STEP
    while d <= LOOK:
        px, pz = nx + dx * d, nz + dz * d
        if floor_at(nav, px, y, pz) is not None:
            return y                         # the walkway carries on under the deck
        if not other_level(nav, px, y, pz):
            return None                      # a wall under the deck: blocked
        d += LOOK_STEP
    return None
