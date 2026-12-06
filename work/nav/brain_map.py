"""FTB2-Bots — Created by Clayton Collins (@cjtigerboy), MIT License.

Adapter that answers the brain's map questions from a NavMap.

The brain works in metres with x east, y north, z up. The game (and NavMap) uses world
units (10 = 1 m) with y up. This adapter converts both ways:

    brain.x = game.x * 0.1      brain.y = game.z * 0.1      brain.z = game.y * 0.1

    from navmap import NavMap
    from brain_map import BrainMap
    world = BrainMap(NavMap.load("fort"), mode="DEM", vec3=Vec3)   # Vec3 from the brain's interface

It has the methods of the brain's MapQuery protocol (line_of_sight, find_path, nearest_walkable,
random_point, spawn_points, points_of_interest) and does not import any brain code.

line_of_sight uses the map's collision mesh (los/losmesh.py, built from the game's own collision
polygons) when its data file is present, and falls back to the grid estimate in NavMap otherwise.
`los_source` says which one is in use ("mesh" or "grid").
"""
import os
import random
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))

SIDE_BY_TEAM = {"seal": 0, "terr": 1, "merc": 1}


def _load_mesh(map_id):
    """The collision mesh for a map, or None when los/ or its data file is missing."""
    try:
        here = os.path.join(_HERE, "los")
        if here not in sys.path:
            sys.path.insert(0, here)
        from losmesh import LosMesh
        if LosMesh.available(map_id):
            return LosMesh.load(map_id)
    except Exception:
        pass
    return None


class BrainMap(object):
    def __init__(self, nav, mode="FFA", vec3=None, scale=None, mesh=True):
        """mesh=True loads the collision mesh for sight tests when present; False forces the grid."""
        self.nav = nav
        self.mode = mode
        self.k = scale or nav.meters_per_unit
        self.vec3 = vec3 or (lambda x, y, z: (x, y, z))
        self.mesh = _load_mesh(nav.map_id) if mesh is True else (mesh or None)
        self.los_source = "mesh" if self.mesh is not None else "grid"

    # ---- conversions ---------------------------------------------------
    def to_game(self, p):
        return (p[0] / self.k, p[2] / self.k, p[1] / self.k)

    def from_game(self, g):
        return self.vec3(g[0] * self.k, g[2] * self.k, g[1] * self.k)

    # ---- MapQuery ------------------------------------------------------
    def line_of_sight(self, a, b):
        """a and b are points in the air (eye or chest height), as the brain passes them."""
        if self.mesh is not None:
            return self.mesh.visible(self.to_game(a), self.to_game(b))
        return self.nav.line_of_sight(self.to_game(a), self.to_game(b), None, None)

    def find_path(self, start, goal):
        path = self.nav.find_path(self.to_game(start), self.to_game(goal))
        if path is None:
            return None
        return [self.from_game(p) for p in path]

    def nearest_walkable(self, p):
        g = self.to_game(p)
        n = self.nav.nearest_node(g[0], g[1], g[2])
        return p if n is None else self.from_game(self.nav.pos(n))

    def random_point(self, rng, near=None, radius=None):
        rng = rng or random
        if near is not None and radius is not None:
            g = self.to_game(near)
            n = self.nav.random_node_near(g[0], g[1], g[2], radius / self.k, rng)
        else:
            n = self.nav.random_node(rng, min_clearance=1)
        return self.from_game(self.nav.pos(n))

    def spawn_points(self, team):
        """Round start spawns for a team ('seal' / 'terr'); every spawn of the mode for anything else."""
        key = getattr(team, "value", team)
        side = SIDE_BY_TEAM.get(str(key).lower())
        if side is None:
            recs = self.nav.spawns(self.mode)
        else:
            recs = self.nav.spawns(self.mode, side=side, group=0) or self.nav.spawns(self.mode, side=side)
        return [self.from_game((s["x"], s["y"], s["z"])) for s in recs]

    def points_of_interest(self):
        """Objective points of the mode, then the doorways / stair heads between floors."""
        pts = [(p["x"], p["y"], p["z"]) for p in self.nav.points(self.mode)]
        pts += self.nav.link_points()
        return [self.from_game(p) for p in pts]
