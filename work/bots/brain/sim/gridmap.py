"""A small tile map that answers the brain's MapQuery questions.

Stands in for the real nav data in the simulator and the tests. Maps are drawn
as text, one character per tile:

    #  wall            .  floor
    S  SEAL spawn      T  Mercenary spawn
    A  SEAL base       B  Mercenary base
    O  bomb / pickup   P  point of interest (overlook, chokepoint)
    1-9  control points
"""
import heapq
import math
from typing import Dict, List, Optional

from ..interface import Team, Vec3

_SQRT2 = math.sqrt(2.0)


class GridMap:
    def __init__(self, rows: List[str], cell: float = 2.0):
        width = max(len(r) for r in rows)
        self.rows = [r.ljust(width, '#') for r in rows]
        self.h = len(self.rows)
        self.w = width
        self.cell = cell
        self.wall = [[ch == '#' for ch in row] for row in self.rows]
        self.marks: Dict[str, List[Vec3]] = {}
        for gy, row in enumerate(self.rows):
            for gx, ch in enumerate(row):
                if ch not in '#.':
                    self.marks.setdefault(ch, []).append(self.center(gx, gy))
        self.open_cells = [(gx, gy) for gy in range(self.h) for gx in range(self.w) if not self.wall[gy][gx]]

    # ---------------------------------------------------------------- helpers
    def center(self, gx, gy) -> Vec3:
        # Row 0 of the text is the north edge, so y runs down the page in reverse.
        return Vec3((gx + 0.5) * self.cell, (self.h - gy - 0.5) * self.cell, 0.0)

    def cell_of(self, p):
        return int(math.floor(p[0] / self.cell)), self.h - 1 - int(math.floor(p[1] / self.cell))

    def is_wall(self, gx, gy) -> bool:
        return gx < 0 or gy < 0 or gx >= self.w or gy >= self.h or self.wall[gy][gx]

    def walkable(self, p, radius: float = 0.0) -> bool:
        if radius <= 0.0:
            return not self.is_wall(*self.cell_of(p))
        for dx in (-radius, radius):
            for dy in (-radius, radius):
                if self.is_wall(*self.cell_of((p[0] + dx, p[1] + dy))):
                    return False
        return True

    def ray(self, a, yaw: float, max_dist: float) -> float:
        """Distance from `a` along `yaw` to the first wall (capped at max_dist)."""
        step = self.cell * 0.2
        dx, dy = math.cos(yaw) * step, math.sin(yaw) * step
        x, y, d = a[0], a[1], 0.0
        while d < max_dist:
            x += dx
            y += dy
            d += step
            if self.is_wall(*self.cell_of((x, y))):
                return d
        return max_dist

    # --------------------------------------------------------------- MapQuery
    def line_of_sight(self, a: Vec3, b: Vec3) -> bool:
        dist = math.hypot(b[0] - a[0], b[1] - a[1])
        steps = max(1, int(dist / (self.cell * 0.25)))
        for i in range(1, steps):
            t = i / steps
            if self.is_wall(*self.cell_of((a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t))):
                return False
        return True

    def nearest_walkable(self, p: Vec3) -> Vec3:
        gx, gy = self.cell_of(p)
        if not self.is_wall(gx, gy):
            return Vec3(p[0], p[1], 0.0)
        best, best_d = None, 1e18
        for r in range(1, max(self.w, self.h)):
            for x in range(gx - r, gx + r + 1):
                for y in range(gy - r, gy + r + 1):
                    if not self.is_wall(x, y):
                        c = self.center(x, y)
                        d = c.dist2d(p)
                        if d < best_d:
                            best, best_d = c, d
            if best is not None:
                return best
        return Vec3(p[0], p[1], 0.0)

    def random_point(self, rng, near: Optional[Vec3] = None, radius: Optional[float] = None) -> Vec3:
        if near is not None and radius is not None:
            for _ in range(24):
                ang = rng.uniform(0.0, 2.0 * math.pi)
                r = radius * math.sqrt(rng.random())
                p = Vec3(near[0] + math.cos(ang) * r, near[1] + math.sin(ang) * r, 0.0)
                if self.walkable(p, 0.4):
                    return p
            return self.nearest_walkable(near)
        gx, gy = rng.choice(self.open_cells)
        return self.center(gx, gy)

    def spawn_points(self, team: Team) -> List[Vec3]:
        if team == Team.SEAL:
            return list(self.marks.get('S', []))
        if team == Team.MERC:
            return list(self.marks.get('T', []))
        return list(self.marks.get('S', [])) + list(self.marks.get('T', []))

    def points_of_interest(self) -> List[Vec3]:
        out = list(self.marks.get('P', []))
        for ch in '123456789':
            out.extend(self.marks.get(ch, []))
        return out

    def find_path(self, start: Vec3, goal: Vec3) -> Optional[List[Vec3]]:
        s = self.cell_of(self.nearest_walkable(start))
        g = self.cell_of(self.nearest_walkable(goal))
        if s == g:
            return [Vec3(goal[0], goal[1], 0.0)]
        open_heap = [(0.0, s)]
        came = {s: None}
        cost = {s: 0.0}
        while open_heap:
            _, cur = heapq.heappop(open_heap)
            if cur == g:
                break
            cx, cy = cur
            for dx in (-1, 0, 1):
                for dy in (-1, 0, 1):
                    if dx == 0 and dy == 0:
                        continue
                    nx, ny = cx + dx, cy + dy
                    if self.is_wall(nx, ny):
                        continue
                    if dx and dy and (self.is_wall(cx + dx, cy) or self.is_wall(cx, cy + dy)):
                        continue      # no squeezing diagonally past a corner
                    nc = cost[cur] + (_SQRT2 if dx and dy else 1.0)
                    if nc < cost.get((nx, ny), 1e18):
                        cost[(nx, ny)] = nc
                        came[(nx, ny)] = cur
                        hx, hy = abs(nx - g[0]), abs(ny - g[1])
                        heapq.heappush(open_heap, (nc + max(hx, hy) + (_SQRT2 - 1.0) * min(hx, hy), (nx, ny)))
        if g not in came:
            return None
        cells = []
        cur = g
        while cur is not None:
            cells.append(cur)
            cur = came[cur]
        cells.reverse()
        pts = [self.center(x, y) for x, y in cells[1:]]
        if pts:
            end = Vec3(goal[0], goal[1], 0.0)
            pts[-1] = end if self.walkable(end, 0.3) else pts[-1]
        return self._pull(Vec3(start[0], start[1], 0.0), pts)

    def _clear_walk(self, a, b) -> bool:
        """Can a body (not just a sightline) go straight from a to b?"""
        dx, dy = b[0] - a[0], b[1] - a[1]
        n = math.hypot(dx, dy)
        if n < 1e-6:
            return True
        ox, oy = -dy / n * 0.45, dx / n * 0.45
        return self.line_of_sight(Vec3(a[0] + ox, a[1] + oy), Vec3(b[0] + ox, b[1] + oy)) and \
            self.line_of_sight(Vec3(a[0] - ox, a[1] - oy), Vec3(b[0] - ox, b[1] - oy))

    def _pull(self, start, pts):
        """Drop waypoints that can be skipped by walking straight."""
        if len(pts) < 2:
            return pts
        out = []
        anchor = start
        i = 0
        while i < len(pts):
            j = min(len(pts) - 1, i + 12)
            while j > i and not self._clear_walk(anchor, pts[j]):
                j -= 1
            out.append(pts[j])
            anchor = pts[j]
            i = j + 1
        return out
