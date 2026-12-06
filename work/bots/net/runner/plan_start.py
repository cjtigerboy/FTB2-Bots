"""A plan starts on the nav's main part, not in a pocket the body is not in (switch plan_start, FTB294).

Tripwire, sweep cards run-20261117-155446 (bot 11, 178 s) and run-20261117-180850 (bot 12, 114
s, from 18:11:27): a SEAL hunter stood most of the round within 3 m of (1651, 967), north of the
SEAL spawn, its plans failing (bot 12: plan_fail 13, 26, 48, 62 in its first two minutes). There
a roof at 109 is over the ground at 8 (x 1613 to 1673, z 918 to 978); the nav has the roof, so
the ground under it has no cells, and bodies walk in under it by the deck rule. A plan starts
from the nearest cell (navmap.find_path), and from the ground at x 1655 to 1683, z 915 to 967
that is a two-cell pocket at (1673, 8, 938 to 948) with no way to the rest of the nav: every
plan failed, and the bot stood with goals it could never plan to.

find_path(): when the nearest cell to the start is not on the nav's main part (the largest
piece of the walkable graph, ladders and drops included, as levels' component table has it)
and the body is not standing on that cell, the plan starts from the nearest cell of the main
part within the same reach. A body standing in a pocket (on its cell, at its height) plans from
there as before, when the goal is in the pocket too.

FTB296 (switch pocket_exit): a body standing on the pocket cell with the goal out of the pocket
plans from the main part as well. Tripwire, sweep card run-20261117-201059: bot 05 (SEAL) stood
180 s from 20:15:45 at (1670, 8, 933), on the pocket's cell (1673, 8, 938) by node_at, its
plan_skip rising 9 to 153 (each plan from the pocket to a goal in another piece), though the
ground there runs on under the roof. The pocket is a piece of its own in levels' component
table (taken as undirected, so drops count as joins): a plan from it to a goal outside can
never be found, and a plan from the main part at least walks the body on.
"""
import math

STEP_UP = 12.0        # the runner's step up or down (levels.STEP_UP)


def _on():
    try:
        from brain import switches
        return switches.on("plan_start")
    except ImportError:
        return True


def _pocket_on():
    try:
        from brain import switches
        return switches.on("pocket_exit")
    except ImportError:
        return True


def _main(nav):
    """(component table, main root) for the nav, or (None, None)."""
    comp = getattr(nav, "_comp", None)
    if comp is None:
        from . import levels as LEVELS
        comp = nav._comp = LEVELS._roots(nav)
    kept = getattr(nav, "_main_root", None)
    if kept is not None and kept[0] is comp:
        return comp, kept[1]
    sizes = {}
    for r in comp.values():
        sizes[r] = sizes.get(r, 0) + 1
    root = max(sizes, key=sizes.get) if sizes else None
    nav._main_root = (comp, root)
    return comp, root


def nearest_on(nav, x, y, z, ok, max_radius=40):
    """navmap.nearest_node with a test: the closest walkable node with ok(node) true, or None."""
    best, bd = None, 1e18
    for g in nav.grids:
        cx, cz = g.local(x, z)
        fx = (x - g.x_min) / g.cell - g.ix0
        fz = (z - g.z_min) / g.cell - g.iz0
        for r in range(0, max_radius + 1):
            if best is not None and (r - 1) * g.cell > bd:
                break
            for lz in range(cz - r, cz + r + 1):
                if not 0 <= lz < g.rows:
                    continue
                edge = lz == cz - r or lz == cz + r
                xs = range(cx - r, cx + r + 1) if edge else (cx - r, cx + r)
                for lx in xs:
                    if 0 <= lx < g.width:
                        o = lz * g.width + lx
                        if g.walk[o] and ok(g.base + o):
                            dx = (lx + 0.5 - fx) * g.cell
                            dz = (lz + 0.5 - fz) * g.cell
                            dy = g.h[o] - y
                            d = math.sqrt(dx * dx + dz * dz + dy * dy)
                            if d < bd:
                                best, bd = g.base + o, d
    return best


def start_node(nav, x, y, z, max_snap=40, goal=None):
    """The node a plan from (x, y, z) to the node goal (None: not known) starts at."""
    a = nav.nearest_node(x, y, z, max_snap)
    if a is None or not _on():
        return a
    try:
        comp, root = _main(nav)
        if root is None or comp.get(a) == root:
            return a
        if nav.node_at(x, y, z) == a and abs(nav.pos(a)[1] - y) < STEP_UP and _pocket_on() \
                and goal is not None and comp.get(goal) != comp.get(a):
            pass                             # FTB296: in the pocket, the goal out of it: no plan from there
        elif nav.node_at(x, y, z) == a and abs(nav.pos(a)[1] - y) < STEP_UP:
            return a                         # standing in the pocket: plan from there
        b = nearest_on(nav, x, y, z, lambda n: comp.get(n) == root, max_snap)
        return a if b is None else b
    except Exception:
        return a


def apply(nav):
    """Wrap nav.find_path once (navmap.find_path with the start from start_node)."""
    if getattr(nav, "_plan_start", False):
        return
    nav._plan_start = True

    def find_path(start, goal, smooth=True, use_ladders=True, allow_drops=True, max_snap=40):
        b = nav.nearest_node(goal[0], goal[1], goal[2], max_snap)
        a = start_node(nav, start[0], start[1], start[2], max_snap, b)
        nodes = nav.find_path_nodes(a, b, use_ladders, allow_drops)
        if nodes is None:
            return None
        if smooth:
            nodes = nav.smooth(nodes)
        return [nav.pos(n) for n in nodes]

    nav.find_path = find_path
