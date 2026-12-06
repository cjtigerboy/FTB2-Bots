"""Line of sight for the runner, behind the brain's MapQuery interface.

First choice: the collision-mesh LOS from work/nav/los (LosMesh, FTB018): the same surfaces
the game collides bullets with; bushes and fences are see-through, as in the game.
Fallback when a map has no mesh: the nav grid, relaxed so that short runs of non-walkable
cells (rocks, bushes) do not block (the grid treats every such cell as an infinite wall).
Brain points are metres (x, y horizontal, z up); the mesh works in game units.
"""

import math
import os
import sys

MAX_GAP = 2.5      # metres of non-walkable cells that still count as see-through (fallback)
STEP = 0.5         # metres between samples (fallback)


_meshes = {}


def load_mesh(map_id):
    """The map's collision mesh (one copy per process), or None."""
    if map_id in _meshes:
        return _meshes[map_id]
    _meshes[map_id] = _load_mesh(map_id)
    open_stalls(_meshes[map_id], map_id)
    fast_cast(_meshes[map_id])
    return _meshes[map_id]


def open_stalls(mesh, map_id):
    """open_stalls (FTB217): the boxes of nav\\los\\open.json do not block eyes or bullets (the
    market stalls on Market Day: a player shoots between their posts). Returns the count."""
    if mesh is None or not hasattr(mesh, "open_volumes"):
        return 0
    try:
        bots = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
        if bots not in sys.path:
            sys.path.insert(0, bots)             # the card tool loads the mesh without the runner (FTB217b)
        from brain import switches
        from losmesh import open_boxes
        return mesh.open_volumes(open_boxes(map_id) if switches.on("open_stalls") else [])
    except Exception:
        return 0


def fast_cast(mesh):
    """fast_cast (FTB220): the mesh tests a triangle's height span before the arithmetic.
    Same answers; off is the cast as it was."""
    if mesh is None or not hasattr(mesh, "height_test"):
        return None
    try:
        from brain import switches
        return mesh.height_test(switches.on("fast_cast"))
    except Exception:
        return None


def _load_mesh(map_id):
    here = os.path.dirname(os.path.abspath(__file__))
    los_dir = os.path.normpath(os.path.join(here, '..', '..', '..', 'nav', 'los'))
    if los_dir not in sys.path:
        sys.path.insert(0, los_dir)
    try:
        from losmesh import LosMesh
        if LosMesh.available(map_id):
            return LosMesh.load(map_id)
    except Exception:
        pass
    return None


class RelaxedSight:
    def __init__(self, world, nav, map_id=None):
        self.world = world
        self.nav = nav
        self.mesh = load_mesh(map_id) if map_id else None

    def __getattr__(self, name):
        return getattr(self.world, name)

    def random_point(self, rng, near=None, radius=None, **kw):
        """The world's random point, but not one the collision mesh fills at knee height (crates
        on a site the nav grid does not know): holds, guard posts and goals stay out of clutter.
        FTB252 (switch dry_points): nor in water (a Getaway defender held a guard post in the sea
        by site 0 for 55 s, rig card 2026-11-17); a wet point only when no dry one turns up."""
        from runner import levels
        from brain import switches
        dry_only = switches.on("dry_points") and hasattr(self.mesh, "in_water")
        p = None
        lax = None
        dry = None
        for _ in range(8 if not dry_only else 16):
            p = self.world.random_point(rng, near=near, radius=radius, **kw) if near is not None else \
                self.world.random_point(rng, **kw)
            if self.mesh is None:
                return p
            x, y, z = p.x * 10, p.z * 10, p.y * 10
            if dry_only and self.mesh.in_water(x, y, z):
                continue                         # FTB252: no hold, guard post or goal in water
            if dry is None:
                dry = p
            if not levels.cluttered(self.mesh, x, y, z):
                return p                         # 4 units of room: not shoulder to a wall (FTB169)
            if lax is None and not levels.cluttered(self.mesh, x, y, z, self.nav):
                lax = p                          # a body fits: taken if nothing roomier turns up
        return lax or dry or p

    def line_of_sight(self, a, b):
        if self.mesh is not None:
            see = getattr(self.mesh, "sight", self.mesh.visible)       # FTB217: open boxes pass
            return see((a.x * 10, a.z * 10, a.y * 10), (b.x * 10, b.z * 10, b.y * 10))
        if self.world.line_of_sight(a, b):
            return True
        d = math.hypot(b.x - a.x, b.y - a.y)
        n = max(1, int(d / STEP))
        gap = 0.0
        guess = a.z * 10
        for i in range(1, n):
            t = i / n
            gx, gz = (a.x + (b.x - a.x) * t) * 10, (a.y + (b.y - a.y) * t) * 10
            eye = (a.z + (b.z - a.z) * t) * 10
            h = self.nav.height_at(gx, gz, guess)
            if h is None:
                gap += d / n
                if gap > MAX_GAP:
                    return False
                continue
            gap = 0.0
            guess = h
            if h > eye - 1.0:
                return False
        return True
