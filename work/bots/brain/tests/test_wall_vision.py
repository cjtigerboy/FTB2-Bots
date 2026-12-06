"""FTB394 3D layout (work/nav/nav3d.py) and FTB395 wall_vision on real map data (Getaway)."""
import os
import random
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
NAV = os.path.abspath(os.path.join(HERE, "..", "..", "..", "nav"))
if NAV not in sys.path:
    sys.path.insert(0, NAV)

from brain import switches                      # noqa: E402
from brain import wall_vision as WV             # noqa: E402
from brain.interface import Vec3                # noqa: E402
from brain.navigation import PathFollower       # noqa: E402
from nav3d import Nav3D, WALL, OPEN             # noqa: E402
from navmap import NavMap                       # noqa: E402
from brain_map import BrainMap                  # noqa: E402

MAP = "villa"


def _wall_spot(n3):
    """A span 0.25-0.5 m short of a wall straight ahead (+x) with open floor 45 degrees to one side."""
    for c, (a, b) in sorted(n3.first.items()):
        for s in range(a, b):
            if n3.wall[s] < 1:
                continue
            x = n3.x0 + (c % n3.nx + 0.5) * n3.cs
            z = n3.z0 + (c // n3.nx + 0.5) * n3.cs
            y = n3.y[s]
            d, why = n3.free_ahead(x, y, z, 1.0, 0.0, 25.0)
            if why != WALL or not 2.5 <= d <= 5.0:
                continue
            for side in (1.0, -1.0):
                d2, _ = n3.free_ahead(x, y, z, 0.7071, 0.7071 * side, 25.0)
                if d2 >= 20.0:
                    return x, y, z, side
    return None


@unittest.skipUnless(Nav3D.available(MAP), "no 3D layout data")
class Nav3DTests(unittest.TestCase):
    def setUp(self):
        self.n3 = Nav3D.load(MAP)
        self.nav = NavMap.load(MAP)

    def test_spawns_stand_on_a_floor(self):
        # a few game spawns sit on props the collision has no floor for (a 2 x 2 m bump to 59
        # in the 44 floor of the villa's upper storey); the mesh is the truth there
        sp = self.nav.spawns("DEM")
        ok = sum(1 for s in sp if self.n3.floor_y(s["x"], s["y"], s["z"]) is not None)
        self.assertGreaterEqual(ok, 0.95 * len(sp))

    def test_several_levels_somewhere(self):
        self.assertGreater(self.n3.report["multi_level_m2"], 500)

    def test_free_ahead_stops_at_a_wall(self):
        spot = _wall_spot(self.n3)
        self.assertIsNotNone(spot)
        x, y, z, _ = spot
        d, why = self.n3.free_ahead(x, y, z, 1.0, 0.0, 25.0)
        self.assertEqual(why, WALL)
        self.assertLess(d, 25.0)

    def test_out_of_play_is_solid(self):
        self.assertEqual(self.n3.wall_m(self.n3.x0 + 1, 0.0, self.n3.z0 + 1), 0.0)


@unittest.skipUnless(Nav3D.available(MAP), "no 3D layout data")
class WallVisionTests(unittest.TestCase):
    def setUp(self):
        switches._values = dict(switches.DEFAULTS, steady_steer=True, wall_vision=True)
        self.world = BrainMap(NavMap.load(MAP), mode="DEM", vec3=Vec3)
        self.f = PathFollower(self.world, random.Random(1))
        self.n3 = Nav3D.load(MAP)

    def tearDown(self):
        switches._values = None

    def _at(self, spot):
        x, y, z, side = spot
        return self.world.from_game((x, y, z)), side

    def test_turns_off_a_wall_ahead(self):
        pos, side = self._at(_wall_spot(self.n3))
        self.f.path = [Vec3(pos.x + 10.0, pos.y, pos.z)]
        self.f.index = 0
        out = WV.adjust(self.f, pos, Vec3(1.0, 0.0, 0.0), 0.0)
        self.assertIsNot(out, Vec3(1.0, 0.0, 0.0))
        self.assertNotAlmostEqual(out.y, 0.0, places=2)   # along the wall, not into it
        self.assertGreater(out.x, -0.5)

    def test_keeps_a_clear_way(self):
        n3 = self.n3
        spot = None
        for c, (a, b) in sorted(n3.first.items()):
            if any(n3.wall[t] >= 12 for t in range(a, b)):
                t = next(t for t in range(a, b) if n3.wall[t] >= 12)
                spot = (n3.x0 + (c % n3.nx + 0.5) * n3.cs, n3.y[t], n3.z0 + (c // n3.nx + 0.5) * n3.cs)
                break
        pos = self.world.from_game(spot)
        d = Vec3(0.7071, 0.7071, 0.0)
        self.f.path = [Vec3(pos.x + 10.0, pos.y + 10.0, pos.z)]
        self.f.index = 0
        self.assertIs(WV.adjust(self.f, pos, d, 0.0), d)

    def test_aim_closer_than_the_wall_keeps_the_way(self):
        pos, side = self._at(_wall_spot(self.n3))
        self.f.path = [Vec3(pos.x + 0.6, pos.y, pos.z)]
        d = Vec3(1.0, 0.0, 0.0)
        self.assertIs(WV.adjust(self.f, pos, d, 0.0), d)

    def test_switch_off(self):
        switches._values["wall_vision"] = False
        pos, side = self._at(_wall_spot(self.n3))
        self.f.path = [Vec3(pos.x + 10.0, pos.y, pos.z)]
        d = Vec3(1.0, 0.0, 0.0)
        self.assertIs(WV.adjust(self.f, pos, d, 0.0), d)


if __name__ == "__main__":
    unittest.main()
