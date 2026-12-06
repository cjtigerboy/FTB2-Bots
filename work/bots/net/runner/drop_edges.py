"""No plan down a drop the body never makes (switch drop_edges, FTB313).

The game's grid joins two neighbour cells over a fall of more than a step (12 to 30 units) as a
one-way drop, and the planner takes it as a drop off a ledge. Where the upper cell's ground goes
on over the lower cell (a ramp or a deck over the floor under it, the grid's cell there being the
floor's), there is no ledge: the body walks on at the top and never comes down. Frosty's Revenge,
live runs (the audit's card stop, player report 2026-11-17) and route check: the ramp at x 283 to
323, z 378 to 398 rises east over the ground floor (24 to 38 high); at x 293 the plan drops from
the ramp cell (293, 27.6, 388) to the floor cell under the ramp (303, 0.2, 388). The body went on
up the ramp to (303, 31, 388), right over the drop's end, and went to and fro there until the
fail-safe gave up (both walker seeds, the stop (300, 30, 390)).

cuts(): every drop between two neighbour cells (more than a step, MAX_DROP at most, not a link)
the body does not make: walked from one cell centre to the other by the step rule, and where the
rule refuses, by the drop or climb the runner starts there (climb.edge: the grid's own drop off a
ledge) or else a move climb.over finds, as up_edges (FTB295) walks a step up; ending at the lower cell's place more than a step over its ground is not making it. A drop
whose leaving out parts two parts of the nav that reached each other stays (up_edges._keep).
apply() leaves them out of the planner's neighbours, on the nav object. One call from
levels.mask_mesh_blocked, after up_edges.
"""
import math

from . import up_edges as UPEDGES

STEP = UPEDGES.STEP
DROP = 30.0           # navmap.MAX_DROP: the grid's one-way drops
NEAR = UPEDGES.NEAR


def _on():
    try:
        from brain import switches
        return switches.on("drop_edges")
    except ImportError:
        return True


def _makes(nav, mesh, pa, pb):
    """The body gets from cell centre pa down to cell centre pb: by the step rule, and where the
    rule refuses, by the drop or climb climb.begin starts there (climb.edge: the grid's own drop
    off a ledge, to that cell's centre), else by a move climb.over finds (up_edges._passes)."""
    from . import levels as L
    from . import climb as CL
    x, y, z = pa
    for _ in range(40):
        dx, dz = pb[0] - x, pb[2] - z
        d = math.hypot(dx, dz)
        if d < 1.0:
            return abs(y - pb[1]) < STEP
        k = min(UPEDGES.STRIDE, d) / d
        nx, nz = x + dx * k, z + dz * k
        h = L.step_height(nav, x, y, z, nx, nz, mesh)
        if h is None:
            try:
                e = CL.edge(nav, x, y, z, nx, nz)
            except Exception:
                return True                      # no answer: leave the drop to the planner
            if e is not None:
                x, y, z = e[2]                   # the move lands on the other cell's centre
                continue
            return UPEDGES._passes(nav, mesh, (x, y, z), pb)
        x, y, z = nx, h, nz
    return False


def cuts(nav, mesh):
    """(the one-way drops (a, b) to leave out, the drops given back)."""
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
            for b, _ in nb:
                pb = nav.pos(b)
                if not (STEP * 2.0 - 1.0 < pa[1] - pb[1] <= DROP) or (a, b) in moves:
                    continue
                if abs(pb[0] - pa[0]) > NEAR or abs(pb[2] - pa[2]) > NEAR:
                    continue
                if not _makes(nav, mesh, pa, pb):
                    found.add((a, b))
    return UPEDGES._keep(adj0, found)


def close(nav, cut):
    """The planner's neighbours leave out the drops in cut, on this nav object."""
    base_nb = nav.neighbors

    def neighbors(node, use_ladders=True, allow_drops=True):
        return [(m, c) for m, c in base_nb(node, use_ladders, allow_drops) if (node, m) not in cut]

    nav.neighbors, nav._drop_cuts = neighbors, cut
    nav._comp = None


def apply(nav, mesh):
    """Leaves the drops out once per nav; returns how many. Never raises."""
    if nav is None or mesh is None or not _on():
        return 0
    done = getattr(nav, "_drop_applied", None)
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
        nav._drop_applied = n
    except AttributeError:
        pass
    return n
