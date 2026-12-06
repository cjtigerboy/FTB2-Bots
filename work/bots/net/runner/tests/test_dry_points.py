"""FTB252 guards: no hold, guard post or goal is drawn in water (switch dry_points).

Rig card, Getaway, 2026-11-17 (run-20261117-093537): a defender took a guard post in the sea by
site 0 and stood in it, feet in the water, for 55 s. Wading through water is allowed (player
report, 2026-11-16); standing on a post in it is not what a player does.
* around Getaway's site 0 by the sea, no point drawn is in water, and the points still spread;
* on a map with no water the points are the same draws as before;
* switch off: points in the sea come back.
"""
import random
import unittest

from runner import bot_runner  # noqa: F401  (puts brain on the path)
from runner import maps as M
from runner import sight
from brain import switches
from brain.interface import Vec3

SHORE = Vec3(-29.5, 97.7, -4.8)        # the guard post the card's defender held, brain metres


def relaxed(map_id):
    world, nav = M.load_world(M.MissionTable.load().find(map_id, 'DEMOLITION'))
    return sight.RelaxedSight(world, nav, getattr(nav, 'map_id', map_id))


class DryPointTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.villa = relaxed('villa')

    def setUp(self):
        self.old = switches._values
        switches._values = dict(switches.DEFAULTS)

    def tearDown(self):
        switches._values = self.old

    def wet(self, ps):
        m = self.villa.mesh
        return [p for p in ps if m.in_water(p.x * 10, p.z * 10, p.y * 10)]

    def draw(self, n=300, seed=3):
        rng = random.Random(seed)
        return [self.villa.random_point(rng, near=SHORE, radius=12.0) for _ in range(n)]

    def test_no_guard_post_in_the_sea(self):
        ps = self.draw()
        self.assertEqual(self.wet(ps), [])
        self.assertGreater(len({(round(p.x), round(p.y)) for p in ps}), 60, 'the posts still spread')

    def test_a_dry_map_draws_as_before(self):
        market = relaxed('morocco-market')
        near = market.random_point(random.Random(1))
        rng = random.Random(9)
        on = [market.random_point(rng, near=near, radius=15.0) for _ in range(100)]
        switches._values['dry_points'] = False
        rng = random.Random(9)
        off = [market.random_point(rng, near=near, radius=15.0) for _ in range(100)]
        self.assertEqual([(p.x, p.y, p.z) for p in on], [(p.x, p.y, p.z) for p in off])

    def test_switch_off_the_sea_comes_back(self):
        switches._values['dry_points'] = False
        self.assertTrue(self.wet(self.draw()), 'the card spot draws sea points with the switch off')


if __name__ == '__main__':
    unittest.main()
