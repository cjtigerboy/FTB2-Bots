"""A pocket of the nav that the body walks out of is joined to the main part (switch pocket_joins, FTB297).

Tripwire, sweep card run-20261117-201139 on e0e296d: bot 04 (Mercenary) stood 160 s at
(58, 1496), hunting, about 5 m from the oil-rig room's way out. The room's floor at 10 (x 20 to
60, z 1400 to 1530) is 46 cells of their own: at its way out (x 60 to 80, z 1410 to 1450) the
game's grid stores the deck at 110 over the doorway, so no cell at the floor joins the room to
the ground outside, and the planner finds no way out of it. The body walks out there (the step
rule's deck rule keeps it on the floor under the deck).

joins(): for every piece of the nav that is not the main part and has no more than POCKET
cells, each of its cells at the piece's edge is tried against the main cells within REACH (in
order of distance, TRIES of them at most): the step rule (levels.step_height, in 1.9-unit
steps) walks the body from one cell centre to the other and back, at the cells' heights at
both ends. The shortest such join of each pocket and then any others at least SPREAD from the
joins taken (JOINS a pocket at most) become links of the nav both ways (navmap's links, not
vertical): the planner goes through them, and the path's waypoints keep both ends, since the
smoothing's straight lines do not cross cells that are not walkable.

apply() adds the links once per nav. One call from levels.mask_mesh_blocked, at its end, after
up_edges and before the nav's parts are worked out.
"""
import math

STEP = 6.5            # the game's step (sweep.STEP)
POCKET = 400          # a piece of the nav with more cells than this is left as it is
REACH = 60.0          # a join is no longer than this (units)
TRIES = 12            # main cells tried per edge cell
JOINS = 3             # joins per pocket at most
SPREAD = 30.0         # between two joins of one pocket
STRIDE = 1.9          # units per step of the walk test


def _on():
    try:
        from brain import switches
        return switches.on("pocket_joins")
    except ImportError:
        return True


def walks(nav, mesh, pa, pb):
    """The step rule takes a body from pa to pb, arriving at pb's height."""
    from . import levels as L
    x, y, z = pa
    for _ in range(int(REACH * 2 / STRIDE) + 4):
        dx, dz = pb[0] - x, pb[2] - z
        d = math.hypot(dx, dz)
        if d < 1.0:
            return abs(y - pb[1]) < STEP
        k = min(STRIDE, d) / d
        h = L.step_height(nav, x, y, z, x + dx * k, z + dz * k, mesh)
        if h is None:
            return False
        x, y, z = x + dx * k, h, z + dz * k
    return False


def _pieces(comp):
    out = {}
    for n, r in comp.items():
        out.setdefault(r, []).append(n)
    return out


def _edge(nav, cells, inside):
    """The cells of a piece with a neighbour cell that is not of the piece."""
    out = []
    for n in cells:
        g, lx, lz = nav._split(n)
        for dx, dz in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            nx, nz = lx + dx, lz + dz
            if not (0 <= nx < g.width and 0 <= nz < g.rows) or g.base + nz * g.width + nx not in inside:
                out.append(n)
                break
    return out


def _main_near(nav, main, p):
    """[(distance, node)] of main cells within REACH of p (3D), nearest first."""
    out = []
    for g in nav.grids:
        cx, cz = g.local(p[0], p[2])
        r = int(REACH / g.cell) + 1
        for lz in range(max(0, cz - r), min(g.rows, cz + r + 1)):
            for lx in range(max(0, cx - r), min(g.width, cx + r + 1)):
                o = lz * g.width + lx
                n = g.base + o
                if not g.walk[o] or n not in main:
                    continue
                q = nav.pos(n)
                d = math.sqrt((q[0] - p[0]) ** 2 + (q[1] - p[1]) ** 2 + (q[2] - p[2]) ** 2)
                if d <= REACH:
                    out.append((d, n))
    out.sort()
    return out


def joins(nav, mesh, comp=None):
    """[(pocket node, main node)] to link both ways."""
    from . import levels as L
    comp = comp if comp is not None else L._roots(nav)
    pieces = _pieces(comp)
    if not pieces:
        return []
    main_root = max(pieces, key=lambda r: len(pieces[r]))
    main = set(pieces[main_root])
    out = []
    for r, cells in sorted(pieces.items(), key=lambda kv: min(kv[1])):
        if r == main_root or len(cells) > POCKET:
            continue
        found = []
        for a in _edge(nav, cells, set(cells)):
            pa = nav.pos(a)
            for d, b in _main_near(nav, main, pa)[:TRIES]:
                pb = nav.pos(b)
                if walks(nav, mesh, pa, pb) and walks(nav, mesh, pb, pa):
                    found.append((d, a, b))
                    break
        found.sort()
        taken = []
        for d, a, b in found:
            pa = nav.pos(a)
            if all(math.hypot(pa[0] - q[0], pa[2] - q[2]) >= SPREAD for q in taken):
                out.append((a, b))
                taken.append(pa)
                if len(taken) >= JOINS:
                    break
    return out


def apply(nav, mesh):
    """Adds the joins as links once per nav; returns how many. Never raises."""
    if nav is None or mesh is None or not _on():
        return 0
    done = getattr(nav, "_pocket_joins", None)
    if done is not None:
        return len(done)
    out = []
    try:
        for a, b in joins(nav, mesh):
            dy = nav.pos(b)[1] - nav.pos(a)[1]
            nav.links.setdefault(a, []).append((b, dy, False))
            nav.links.setdefault(b, []).append((a, -dy, False))
            out.append((a, b))
        if out:
            nav._comp = None
    except Exception:
        pass
    try:
        nav._pocket_joins = out
    except AttributeError:
        pass
    return len(out)
