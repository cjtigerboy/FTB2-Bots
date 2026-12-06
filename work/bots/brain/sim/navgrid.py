"""The real game maps for the headless sim: wraps the nav thread's BrainMap (work/nav,
collision mesh sight) with the two grid calls SimWorld uses besides the MapQuery ones.

    world = SimWorld(NavGrid(load_map('poppy-field', 'SUPPRESSION')), bots, ...)

walkable(p, r): a walkable nav cell lies under p, or within REACH cells of it.
height(p): the floor height of that cell, so bodies follow the map's floors.
ray(a, yaw, max): how far a line of sight reaches from a along yaw (bisection on the mesh).

SimWorld asks walkable() and height() with z = 0. Both look straight down the column: where
floors lie above each other the first grid (the ground) counts, and only cells of the map's
main connected area count (Market Day has a roof over a SEAL spawn point that nobody can
leave). Before, both answered from the nav node nearest in 3D to (x, y, 0): on a ridge or a
ramp that is the low ground beside it, so the step was refused and the body stood there for
the rest of the round (Silent Canyon's east trail, 6 m up).
"""
import math

from ..interface import Vec3

EYE = 1.5


class NavGrid:
    REACH = 2             # cells around the column that still count as "under" a point

    def __init__(self, brain_map, marks=None):
        """marks: {'O': [bomb start], 'A': [SEAL base site], 'B': [Mercenary base site]} in
        brain points, for the sim's Demolition (the grid maps carry them as letters)."""
        self.map = brain_map
        self.marks = marks or {}
        nav = brain_map.nav
        comp = nav._components()
        size = {}
        for c in comp.values():
            size[c] = size.get(c, 0) + 1
        main = max(size, key=size.get) if size else None
        self._floor = [[comp.get(g.base + o) == main for o in range(g.size)] for g in nav.grids]

    def __getattr__(self, name):
        return getattr(self.map, name)

    def _under(self, p):
        """(grid, cell offset) of the floor under p, or None: the cell in p's column, else the
        nearest floor cell within REACH cells."""
        x, z = p.x * 10.0, p.y * 10.0
        cells = []
        for g, floor in zip(self.map.nav.grids, self._floor):
            lx, lz = g.local(x, z)
            if g.inside(lx, lz) and floor[lz * g.width + lx]:
                return g, lz * g.width + lx
            cells.append((g, floor, lx, lz))
        best = None
        for g, floor, lx, lz in cells:
            for dz in range(-self.REACH, self.REACH + 1):
                for dx in range(-self.REACH, self.REACH + 1):
                    cx, cz = lx + dx, lz + dz
                    if g.inside(cx, cz) and floor[cz * g.width + cx]:
                        d = dx * dx + dz * dz
                        if best is None or d < best[0]:
                            best = (d, g, cz * g.width + cx)
        return None if best is None else best[1:]

    def walkable(self, p, radius=0.35):
        return self._under(p) is not None

    def height(self, p):
        """Floor height under p (the sim keeps bodies on the floor)."""
        hit = self._under(p)
        return p.z if hit is None else hit[0].h[hit[1]] * 0.1

    def ray(self, a, yaw, max_dist):
        dx, dy = math.cos(yaw), math.sin(yaw)
        eye = Vec3(a.x, a.y, a.z + EYE)

        def clear(d):
            return self.map.line_of_sight(eye, Vec3(a.x + dx * d, a.y + dy * d, a.z + EYE))
        if clear(max_dist):
            return max_dist
        lo, hi = 0.0, max_dist
        for _ in range(7):
            mid = (lo + hi) / 2.0
            if clear(mid):
                lo = mid
            else:
                hi = mid
        return lo
