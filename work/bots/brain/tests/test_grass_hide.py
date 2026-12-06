"""A prone body in tall grass is seen only from close by (FTB506, switch grass_hide)."""
import math
import random
import unittest

from brain import grass_hide, switches
from brain.difficulty import Skill
from brain.interface import PlayerView, Stance, Team, Vec3
from brain.perception import Perception
from brain.worldmap import OpenField
from brain.tests.test_brain import me_at


class _Nav:
    """Grass where game x > 0, bare ground elsewhere."""

    def nearest_node(self, x, y, z):
        return (x, z)

    def kind(self, n):
        return grass_hide.GRASS if n[0] > 0 else 0


class _Inner:
    nav = _Nav()

    def to_game(self, p):
        return (p.x, 0.0, p.y)


class GrassField(OpenField):
    def __init__(self):
        super().__init__(400.0, 400.0)
        self._m = _Inner()


def _seen(d, stance=Stance.PRONE, firing=False, x0=100.0, field=None):
    sk = Skill.from_level(0.9)
    per = Perception(sk, random.Random(1), field or GrassField())
    me = me_at(Vec3(x0, 200.0, 0.0), yaw=0.0)
    p = PlayerView(2, Team.MERC, True, Vec3(x0 + d, 200.0, 0.0), stance=stance, firing=firing)
    seen, _ = per._can_see(me, me.pos, p, math.radians(60.0), False)
    return seen


class GrassHideTest(unittest.TestCase):
    def setUp(self):
        grass_hide._cache.clear()
        switches._values = dict(switches.DEFAULTS)

    def tearDown(self):
        switches._values = None
        grass_hide._cache.clear()

    def test_prone_in_grass_seen_only_close(self):
        self.assertFalse(_seen(20.0))
        self.assertTrue(_seen(10.0))

    def test_prone_on_bare_ground_unchanged(self):
        self.assertTrue(_seen(20.0, x0=-150.0))

    def test_standing_or_firing_unchanged(self):
        self.assertTrue(_seen(20.0, stance=Stance.STAND))
        self.assertTrue(_seen(20.0, stance=Stance.CROUCH))
        self.assertTrue(_seen(20.0, firing=True))

    def test_switch_off_restores(self):
        switches._values = dict(switches.DEFAULTS, grass_hide=False)
        self.assertTrue(_seen(20.0))

    def test_map_without_nav(self):
        self.assertTrue(_seen(20.0, field=OpenField(400.0, 400.0)))

    def test_switch_listed(self):
        self.assertIn("grass_hide", switches.DEFAULTS)

    def test_siege_has_grass(self):
        try:
            from brain import worldmap as WM
            m = WM.load_map("fort", "DEM")
        except Exception:
            self.skipTest("map data not present")
        inner = getattr(m, "_m", None)
        if inner is None or getattr(inner, "nav", None) is None:
            self.skipTest("no nav")
        nav = inner.nav
        node = None
        for g in nav.grids:
            for o in range(g.size):
                if g.walk[o] and g.kind[o] == grass_hide.GRASS:
                    node = g.base + o
                    break
            if node is not None:
                break
        self.assertIsNotNone(node)
        g = nav.pos(node)
        self.assertTrue(grass_hide.in_grass(m, inner.from_game(g)))


if __name__ == "__main__":
    unittest.main()
