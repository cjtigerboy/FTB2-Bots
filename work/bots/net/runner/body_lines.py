"""The path smoothing's straight lines are walked by the body's own step rule (switch body_lines, FTB298).

navmap.smooth joins two path cells by a straight line when navmap._walk_line finds every cell
it crosses walkable and the heights between them within a grid step. That is the grid's view:
a post, a rail, a crate side or a wall corner thinner than a cell is not in it, and the body
(levels.step_height against the collision mesh) stops there. Route check on d0b032a, Frosty's
Revenge: 301 of 848 straight lines the smoothing asked for are refused by the body.

walk_line(a, b): the grid's test, then the body walked from one cell centre to the other in
1.9-unit steps of levels.step_height, arriving at the far cell's height. A step the rule refuses
is slid along the wall as the body does (levels.slide_step, switch slide_lines) while the body
keeps within SLACK (4 units) of the line and gets nearer the far cell: a line that grazes a post
or a slanted wall is walked, one into a wall or round a wall's end is not. Each (a, b) is walked
once per nav and the answer kept. A line the body does not walk leaves the path at its cells, as
the planner found them. The planner's own steps are left as they are (up_edges and wall_cuts
see to those).

apply() wraps nav._walk_line once per nav. One call from levels.mask_mesh_blocked, at its end.
"""
import math

STEP = 6.5            # the game's step (sweep.STEP)
STRIDE = 1.9          # units per step of the walk (a body's step at a run, one tick)
MAX_STEPS = 400       # 760 units: longer than any line the smoothing tries (40 cells)
SLACK = 4.0           # a slid step keeps within this of the line (a thin wall's end, a post's side)


def _on():
    try:
        from brain import switches
        return switches.on("body_lines")
    except ImportError:
        return True


def walks(nav, mesh, pa, pb):
    """The step rule takes a body from pa to pb, arriving within a step of pb's height. A step
    the rule refuses is slid along the wall (levels.slide_step), as the body does, while the
    body keeps within SLACK of the line."""
    from . import levels as L
    x, y, z = pa
    lx, lz = pb[0] - pa[0], pb[2] - pa[2]
    ll = math.hypot(lx, lz) or 1.0
    for _ in range(MAX_STEPS):
        dx, dz = pb[0] - x, pb[2] - z
        d = math.hypot(dx, dz)
        if d < 1.0:
            return abs(y - pb[1]) < STEP
        k = min(STRIDE, d) / d
        h = L.step_height(nav, x, y, z, x + dx * k, z + dz * k, mesh)
        if h is not None and h - y > STEP and _rise_on():
            return False                         # FTB309: a stride up more than a step is a climb, not a line
        if h is not None:
            x, y, z = x + dx * k, h, z + dz * k
            continue
        s = L.slide_step(nav, x, y, z, dx * k, dz * k, mesh) if _slide_on() else None
        if s is None:
            return False
        nx, ny, nz = s
        if abs((nx - pa[0]) * lz - (nz - pa[2]) * lx) / ll > SLACK or math.hypot(pb[0] - nx, pb[2] - nz) >= d:
            return False                         # off the line, or no way made
        x, y, z = nx, ny, nz
    return False


def _rise_on():
    try:
        from brain import switches
        return switches.on("line_rise")
    except ImportError:
        return True


def _slide_on():
    try:
        from brain import switches
        return switches.on("slide_lines")
    except ImportError:
        return True


def apply(nav, mesh):
    """Wraps the nav's straight-line test once. Never raises."""
    if nav is None or mesh is None or not _on() or getattr(nav, "_body_lines", None) is not None:
        return
    base = nav._walk_line
    kept = {}

    def walk_line(a, b):
        if not base(a, b):
            return False
        v = kept.get((a, b))
        if v is None:
            try:
                v = walks(nav, mesh, nav.pos(a), nav.pos(b))
            except Exception:
                v = True                         # no answer: the grid's
            kept[(a, b)] = v
        return v

    nav._walk_line = walk_line
    nav._body_lines = kept
