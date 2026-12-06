"""Paths keep off walls: a cell by a wall costs more to plan through (switch wall_cost, FTB397).

Player report, 2026-11-19: bots walk into walls and dead ends. The nav grid's cells are 1 m and
a cell by a wall is as cheap as one in the open, so plans and the straight lines pulled through
them run along walls and round corners at the wall's face; the body (0.5 m radius) then rubs and
its steps get refused. The 3D layout (work/nav/data3d, FTB394/FTB396) has each floor's distance to
the nearest wall in 0.25 m steps. A step into a cell whose centre is closer than NEAR_M to a wall
on its own level costs up to MAX_W times as much (linear in how close), as learned_cost weighs
doubtful spots: weights >= 1, nothing leaves the nav, so no route is lost.

A straight smoothing line (nav._walk_line) that passes closer than LINE_M to a wall at any
sample, when both of its ends are further from walls than that, is refused, so string pulling
does not cut a corner the plan went round.
"""
import math
import os
import sys

NEAR_M = 0.9           # cells nearer a wall than this cost more
MAX_W = 1.6            # a cell right at a wall costs this times as much
LINE_M = 0.35          # a smoothing line passing nearer a wall than this is refused
SAMPLE_U = 2.5


def _on():
    try:
        from brain import switches
        return switches.on("wall_cost")
    except ImportError:
        return True


def _layout(mid):
    try:
        here = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "..", "nav"))
        if here not in sys.path:
            sys.path.insert(0, here)
        from nav3d import Nav3D
        if Nav3D.available(mid):
            return Nav3D.load(mid)
    except Exception:
        pass
    return None


def weights(nav, n3):
    """{node: weight} for every walkable node nearer a wall than NEAR_M."""
    out = {}
    for g in nav.grids:
        w = g.width
        for o in range(g.size):
            if not g.walk[o]:
                continue
            lx, lz = o % w, o // w
            x = g.x_min + (lx + g.ix0 + 0.5) * g.cell
            z = g.z_min + (lz + g.iz0 + 0.5) * g.cell
            s = n3.span(x, g.h[o], z)
            if s is None:
                continue                      # no 3D floor here (a prop, a water surface): leave it be
            m = n3.wall[s] * n3.cs / 10.0
            if m < NEAR_M:
                out[g.base + o] = 1.0 + (MAX_W - 1.0) * (NEAR_M - m) / NEAR_M
    return out


def apply(nav):
    """Wrap nav.neighbors and nav._walk_line once."""
    if not _on() or nav is None or getattr(nav, "_wc_on", False):
        return
    n3 = _layout(getattr(nav, "map_id", ""))
    if n3 is None:
        return
    nav._wc_on = True
    nw = weights(nav, n3)
    nav._wc_nodes = nw
    inner_nb, inner_wl = nav.neighbors, nav._walk_line

    def neighbors(node, use_ladders=True, allow_drops=True):
        out = inner_nb(node, use_ladders, allow_drops)
        return [(m, c * nw[m]) if m in nw else (m, c) for m, c in out]

    def walk_line(a, b):
        if not inner_wl(a, b):
            return False
        return not _line_rubs(nav, n3, a, b)

    nav.neighbors, nav._walk_line = neighbors, walk_line


def _line_rubs(nav, n3, a, b):
    pa, pb = nav.pos(a), nav.pos(b)
    if n3.wall_m(*pa) < LINE_M or n3.wall_m(*pb) < LINE_M:
        return False
    d = math.hypot(pb[0] - pa[0], pb[2] - pa[2])
    n = int(d / SAMPLE_U)
    for i in range(1, n):
        t = i / float(n)
        x, y, z = pa[0] + (pb[0] - pa[0]) * t, pa[1] + (pb[1] - pa[1]) * t, pa[2] + (pb[2] - pa[2]) * t
        s = n3.span(x, y, z, near=False)
        if s is None or n3.wall[s] * n3.cs / 10.0 < LINE_M:
            return True
    return False
