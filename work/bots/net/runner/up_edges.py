"""No plan up a ledge the body can never step up (switch up_edges, FTB295).

Frosty's Revenge, route check on e0e296d: routes stopped at (374, 3, 1199) and (234, 1198).
The nav grid joins two neighbour cells over a rise of 12 (12.8 here), and the planner takes such a
step up as a plain one; the step rule (levels.step_height, the game's step of 6.5 and the
runner's 12 at most) never takes it, and no climb starts there (the cells carry no climb mark,
the mesh shows no ledge a soldier climbs). The plan from (373, 3, 1198) went up to (363, 15,
1208) beside the fence at (372 to 391, 1185 to 1204); the body stood at the foot of it, and the
plan sent it the same way again. The ways up the planner should take are east of the fence, at
(383 to 413, 1198 to 1218).

cuts(): every plain step up between two plain cells (cell kind 1), more than a step (6.5) and
at most 20 high, not a hand-made link, that the body does not make: walked from one cell centre
to the other in 1.9-unit steps by the step rule, and where the step rule refuses, a climb or a
window the climb moves find there (climb.over). Only the way up is left out: a body steps down
it. A step whose leaving out would part two parts of the nav that reached each other stays in
(one per pair of parts, worked out again until none is): a way the body may still make some
other way is not taken from the planner.

apply() leaves the steps out of the planner's neighbours and of the path smoothing's straight
lines (a line that leaves the foot of a cut step for a cell more than a step higher by any but a
kept step), on the nav object. One call from
levels.mask_mesh_blocked, at its end, before the nav's parts are worked out.
"""
import math

from . import walls as WALLS

STEP = 6.5            # the game's step (sweep.STEP)
TALL = 20.0           # a rise over this the grid does not join anyway
NEAR = 15.0           # neighbour cells only
STRIDE = 1.9          # units per step of the walk test (a body's step at a run, one tick)
PLAIN = 1             # the grid's plain cell kind (a climb mark is 6)


def _on():
    try:
        from brain import switches
        return switches.on("up_edges")
    except ImportError:
        return True


class _Body(object):
    pass


def _passes(nav, mesh, pa, pb):
    """The body gets from cell centre pa to cell centre pb: by the step rule, or by a climb
    where the step rule refuses."""
    from . import levels as L
    from . import climb as CL
    x, y, z = pa
    for _ in range(40):
        dx, dz = pb[0] - x, pb[2] - z
        d = math.hypot(dx, dz)
        if d < 1.0:
            return abs(y - pb[1]) < STEP
        k = min(STRIDE, d) / d
        nx, nz = x + dx * k, z + dz * k
        h = L.step_height(nav, x, y, z, nx, nz, mesh)
        if h is None:
            b = _Body()
            b.pos, b.nav, b.world = (x, y, z), nav, _Body()
            b.world.mesh = mesh
            try:
                return CL.over(b, pb[0], pb[2]) is not None
            except Exception:
                return True                      # no answer: leave the step to the planner
        x, y, z = nx, h, nz
    return False


def _keep(adj0, cut):
    """cut less the steps that part two parts of the nav that reached each other."""
    lab0 = WALLS._labels(adj0)
    cut = set(cut)
    back = []
    while True:
        adj = {n: [m for m in ms if (n, m) not in cut] for n, ms in adj0.items()}
        lab = WALLS._labels(adj)
        pairs = {}
        for a, b in sorted(cut):
            if a in lab0 and lab0.get(a) == lab0.get(b) and lab.get(a) != lab.get(b):
                pairs.setdefault(frozenset((lab.get(a), lab.get(b))), (a, b))
        if not pairs:
            return cut, back
        for s in pairs.values():
            cut.discard(s)
            back.append(s)


def cuts(nav, mesh):
    """(the one-way steps (a, b) to leave out, the steps given back)."""
    moves = getattr(nav, "_link_moves", None) or {}
    found, adj0 = set(), {}
    for g in nav.grids:
        for o in range(g.size):
            if not g.walk[o]:
                continue
            a = g.base + o
            pa = nav.pos(a)
            nb = nav.neighbors(a)
            adj0[a] = [m for m, _ in nb]
            if nav.kind(a) != PLAIN:
                continue
            for b, _ in nb:
                pb = nav.pos(b)
                if not (STEP < pb[1] - pa[1] <= TALL) or (a, b) in moves:
                    continue
                if abs(pb[0] - pa[0]) > NEAR or abs(pb[2] - pa[2]) > NEAR or nav.kind(b) != PLAIN:
                    continue
                if not _passes(nav, mesh, pa, pb):
                    found.add((a, b))
    return _keep(adj0, found)


def _line_goes_up(nav, a, b, feet, base_nb):
    """A straight line from a to b (the cells navmap._walk_line steps through) leaves a cell at
    the foot of a cut step for a cell more than a step higher by anything but a step the planner
    keeps: the smoothing would put back the way up the planner left out, or one past its corner."""
    if not feet:
        return False
    g, ax, az = nav._split(a)
    gb, bx, bz = nav._split(b)
    if gb is not g:
        return False
    n = max(abs(bx - ax), abs(bz - az)) * 2
    px, pz = ax, az
    for i in range(1, n + 1):
        t = i / float(n)
        cx = int(math.floor(ax + 0.5 + (bx - ax) * t))
        cz = int(math.floor(az + 0.5 + (bz - az) * t))
        if cx == px and cz == pz:
            continue
        p, c = g.base + pz * g.width + px, g.base + cz * g.width + cx
        if p in feet and nav.pos(c)[1] - nav.pos(p)[1] > STEP:
            if c in feet[p] or not any(m == c for m, _ in base_nb(p)):
                return True
        px, pz = cx, cz
    return False


def close(nav, cut):
    """The planner's neighbours and the smoothing's straight lines leave out the one-way steps
    in cut, on this nav object."""
    base_nb, base_wl = nav.neighbors, nav._walk_line

    def neighbors(node, use_ladders=True, allow_drops=True):
        return [(m, c) for m, c in base_nb(node, use_ladders, allow_drops) if (node, m) not in cut]

    feet = {}
    for a, b in cut:
        feet.setdefault(a, set()).add(b)

    def walk_line(a, b):
        return base_wl(a, b) and not _line_goes_up(nav, a, b, feet, base_nb)

    nav.neighbors, nav._walk_line, nav._up_cuts = neighbors, walk_line, cut
    nav._comp = None


def apply(nav, mesh):
    """Leaves the steps out once per nav; returns how many. Never raises: map data must not
    stop a bot."""
    if nav is None or mesh is None or not _on():
        return 0
    done = getattr(nav, "_up_applied", None)
    if done is not None:
        return done
    n = 0
    try:
        cut, _ = cuts(nav, mesh)
        if cut:
            close(nav, frozenset(cut))
            n = len(cut)
    except Exception:
        n = 0
    try:
        nav._up_applied = n
    except AttributeError:
        pass
    return n
