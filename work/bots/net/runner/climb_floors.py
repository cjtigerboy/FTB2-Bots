"""Climbs and drops land on the floor the mesh has there (switch climb_floors, FTB314).

The grid stores one height per cell. On a terrace, a sea wall or a crate stack the cell at the
foot or the top of a ledge is often stored between the two floors: Bad Habit's west terrace has a
row of cells at -8.7 between the yard at -21.5 and the floor at 0, where the mesh has nothing at
-8.7. climb.begin lands a climb or a drop on that cell's height, so the body went up into the
ledge (0.9 m inside the floor), stood there, and climbed again. Of 9,724 climb and drop edges on
the 12 maps (route check nav, FTB306), 1,667 landed with no floor within 3.5 of the landing; 238
of 8,532 with this file. On top of fill_cells' climb_heights (FTB308, which reaches 8): 953 of
8,979 before, 61 of 8,062 with this file.

apply(nav, mesh): for every climb cell (kind 6) a climb or a drop lands on (climb.edge from a neighbour) whose
height has no collision floor within FLOOR_OK of it at the centre, the floor of the mesh nearest
the stored height within REACH is the cell's height instead, when the body fits on it (nothing
for HEADROOM over it) and the same floor (within SAME) is under SAME_OF of the cell's four quarter points.
The links of changed cells take the new heights (floors._relink, as fill_cells does). A landing
cell with no floor at all within REACH, at the centre or its quarter points, keeps its height and
loses the climbs and drops into it (walls.close), unless that parts the nav or takes cells out of
its main two-way body (Cutoff: 36 cells reached only through such a cell, on the bare nav). Once per nav, from levels.mask_mesh_blocked
before any cell is masked.
"""
from . import floors as FLOORS
from . import walls as WALLS

FLOOR_OK = 3.5        # a landing with floor this close is right (ground_snap lifts the sent body up to 3.5)
REACH = 13.0          # the floor taken instead is at most this far from the stored height
HEADROOM = 15.0       # a body fits on a floor with nothing over it this high
SAME = 2.0            # the quarter points' floor is the same floor within this
QUARTER = 3.0
SAME_OF = 2           # of the four quarter points (a cell at a ledge's edge has the other floor on one side)
KINDS = (6,)          # climb cells (ledges, sills): a walk cell or a stair stored between floors is fill_cells' (FTB306, FTB307)


def _on():
    try:
        from brain import switches
        return switches.on("climb_floors")
    except ImportError:
        return True


def _surfaces(mesh, x, z, y0, y1):
    """Upward faces under (x, z) from y1 down to y0, highest first."""
    out = []
    top = y1
    for _ in range(8):
        r = mesh.first_hit((x, top, z), (x, y0, z))
        if r is None:
            break
        y = r[1][1]
        out.append(y)
        top = y - 0.25
        if top <= y0:
            break
    return out


def _fits(mesh, x, y, z):
    return mesh.first_hit((x, y + 0.5, z), (x, y + HEADROOM, z)) is None


def floor_for(mesh, x, h, z):
    """(kind, y): ('ok', h) when the stored height h has floor, ('floor', y) for the floor to use,
    ('void', None) when the cell has no floor within REACH, ('keep', h) otherwise."""
    near = _surfaces(mesh, x, z, h - FLOOR_OK, h + FLOOR_OK)
    if near:
        return "ok", h
    cands = sorted(_surfaces(mesh, x, z, h - REACH, h + REACH), key=lambda y: abs(y - h))
    for y in cands:
        if not _fits(mesh, x, y, z):
            continue
        same = 0
        for dx, dz in ((QUARTER, 0), (-QUARTER, 0), (0, QUARTER), (0, -QUARTER)):
            if any(abs(s - y) <= SAME for s in _surfaces(mesh, x + dx, z + dz, y - SAME - 0.5, y + SAME + 0.5)):
                same += 1
        if same >= SAME_OF:
            return "floor", y
    if cands:
        return "keep", h
    for dx, dz in ((QUARTER, 0), (-QUARTER, 0), (0, QUARTER), (0, -QUARTER)):
        if _surfaces(mesh, x + dx, z + dz, h - REACH, h + REACH):
            return "keep", h
    return "void", None


def _cell(nav, node):
    for gi, g in enumerate(nav.grids):
        if g.base <= node < g.base + g.size:
            return gi, g, node - g.base
    return None


def landings(nav):
    """{landing node: [from nodes]} of the climb and drop edges between neighbour cells."""
    from . import climb as CL
    out = {}
    for g in nav.grids:
        for o in range(g.size):
            if not g.walk[o]:
                continue
            a = g.base + o
            pa = nav.pos(a)
            for b, _c in nav.neighbors(a):
                pb = nav.pos(b)
                if abs(pb[1] - pa[1]) <= CL.STEP or abs(pa[0] - pb[0]) > 10.5 or abs(pa[2] - pb[2]) > 10.5:
                    continue
                try:
                    e = CL.edge(nav, pa[0], pa[1], pa[2], pb[0], pb[2])
                except (AttributeError, TypeError, IndexError):
                    e = None
                if e is not None and e[1] == b:
                    out.setdefault(b, []).append(a)
    return out


def _keep(nav, cut):
    """cut less the steps whose closing parts the nav (up_edges._keep) or takes cells out of its
    main two-way body (levels._main_scc, as the mesh mask keeps it: FTB172)."""
    from . import levels as LEVELS
    from . import up_edges as UPEDGES
    adj0 = LEVELS._adjacency(nav)
    cut = set(UPEDGES._keep(adj0, cut)[0])
    body0 = LEVELS._main_scc(adj0)
    while cut:
        adj = {n: [m for m in ms if (n, m) not in cut] for n, ms in adj0.items()}
        lost = body0 - LEVELS._main_scc(adj)
        if not lost:
            break
        back = {(a, b) for a, b in cut if a in lost or b in lost}
        if not back:
            return set()
        cut -= back
    return cut


def apply(nav, mesh):
    """Re-heights the landing cells and closes the climbs into void ones. Once per nav;
    returns (cells re-heighted, steps closed)."""
    if nav is None or mesh is None or not _on() or not hasattr(mesh, "first_hit"):
        return (0, 0)
    done = getattr(nav, "_climb_floors", None)
    if done is not None:
        return done
    changed, cut = set(), set()
    for b, froms in landings(nav).items():
        c = _cell(nav, b)
        if c is None:
            continue
        gi, g, o = c
        x, h, z = nav.pos(b)
        kind, y = floor_for(mesh, x, h, z)
        if kind == "floor" and nav.kind(b) in KINDS:
            g.h[o] = y
            changed.add(b)
        elif kind == "void":
            for a in froms:
                cut.add((a, b))
    if changed:
        FLOORS._relink(nav, changed)
        nav._comp = None
    if cut:
        cut = _keep(nav, cut)
    if cut:
        before = getattr(nav, "_wall_steps", None) or set()
        WALLS.close(nav, cut)
        nav._wall_steps = set(before) | cut
    r = (len(changed), len(cut))
    try:
        nav._climb_floors = r
        nav._climb_floor_cells = changed
    except AttributeError:
        pass
    return r
