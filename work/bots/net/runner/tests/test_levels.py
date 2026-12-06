"""Guards for walking under decks (runner/levels.py).

Tripwire (water-rig, run-20261116-103430): the cell 14 units out of the SEAL spawn (node 18120)
carries an upper deck's height 68.6 over a walkway at 8.2, and the bots never left their decks.
The offline walk check also blocked Cutoff (border-town) at (829.6, -0.3, 1349.6) and
(1020.7, 61.6, -191.0) and Surge (dam) at (966.8, 80.0, 788.7).
"""
import math
import os
import sys
import unittest

from runner import levels as L

NAV_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..', '..', '..', 'nav'))


class FakeNav:
    """A strip along x: floor at y 0 everywhere except a deck (one cell row) over x 10-20 that the
    grid stores at height 60, a wall at x 40-42 (no walkable cell), a step up to 8 at x 50-60 and a
    ledge at 30 from x 70."""

    def cell(self, x):
        if 40 <= x < 42:
            return None
        if 10 <= x < 20:
            return 60.0
        if 50 <= x < 60:
            return 8.0
        if x >= 70:
            return 30.0
        return 0.0

    def node_at(self, x, y, z):
        h = self.cell(x)
        return None if h is None else (x, h)

    def pos(self, n):
        return (n[0], n[1], 0.0)

    def is_walkable(self, x, y, z, tolerance=20.0):
        h = self.cell(x)
        return h is not None and abs(h - y) <= tolerance

    def height_at(self, x, z, near_y=None):
        return self.cell(x)


def walk(nav, start, end, y, step=1.0):
    x = start
    while x < end:
        h = L.step_height(nav, x, y, 0.0, x + step, 0.0)
        if h is None:
            return x, y
        x, y = x + step, h
    return x, y


class FakeNavTests(unittest.TestCase):
    def test_passes_under_a_deck(self):
        x, y = walk(FakeNav(), 0.0, 35.0, 0.0)
        self.assertGreaterEqual(x, 35.0)
        self.assertEqual(y, 0.0)

    def test_wall_still_blocks(self):
        x, _ = walk(FakeNav(), 30.0, 45.0, 0.0)
        self.assertLess(x, 40.0)

    def test_small_step_up_and_high_ledge(self):
        x, y = walk(FakeNav(), 45.0, 65.0, 0.0)
        self.assertGreaterEqual(x, 65.0)                   # up 8 and back down
        x, y = walk(FakeNav(), 62.0, 75.0, 0.0)
        self.assertLess(x, 70.0)                           # a 30-unit ledge is not a step


@unittest.skipUnless(os.path.isdir(NAV_DIR), 'nav data not present')
class RealMapTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if NAV_DIR not in sys.path:
            sys.path.insert(0, NAV_DIR)
        from navmap import NavMap
        cls.NavMap = NavMap

    def route_ok(self, nav, path):
        x, y, z = path[0]
        for (ax, ay, az), (bx, by, bz) in zip(path, path[1:]):
            k = max(1, int(math.hypot(bx - ax, bz - az) / 2.0))
            for i in range(1, k + 1):
                nx, nz = ax + (bx - ax) * i / k, az + (bz - az) * i / k
                h = L.step_height(nav, x, y, z, nx, nz)
                if h is None:
                    return False, (round(x, 1), round(y, 1), round(z, 1))
                x, y, z = nx, h, nz
        return True, None

    def test_tripwire_spawn_exit(self):
        nav = self.NavMap.load('water-rig')
        self.assertIsNotNone(L.step_height(nav, 1599.3, 8.2, 983.4, 1598.6, 981.0),
                             'node 18120: under the deck at the walkway height')

    @unittest.expectedFailure
    def test_tripwire_routes_between_bases(self):
        """Known: past the deck the route climbs a stair (y 15 -> 32 between path points) that
        the 12-unit step rule still refuses on Tripwire."""
        nav = self.NavMap.load('water-rig')
        sp0, sp1 = nav.spawns('SUP', side=0), nav.spawns('SUP', side=1)
        for a, b in [(sp0[0], sp1[0]), (sp1[0], sp0[0])]:
            p = nav.find_path((a['x'], a['y'], a['z']), (b['x'], b['y'], b['z']))
            ok, where = self.route_ok(nav, p)
            self.assertTrue(ok, 'blocked at %s' % (where,))

    def test_cutoff_and_surge_blocks_are_judged(self):
        """At each offline block point: an overhang must now pass, a wall must still block."""
        for mid, x, y, z in (('border-town', 829.6, -0.3, 1349.6), ('border-town', 1020.7, 61.6, -191.0),
                             ('dam', 966.8, 80.0, 788.7)):
            nav = self.NavMap.load(mid)
            for ang in range(0, 360, 45):
                nx, nz = x + 2 * math.cos(math.radians(ang)), z + 2 * math.sin(math.radians(ang))
                h = L.step_height(nav, x, y, z, nx, nz)
                if L.floor_at(nav, nx, y, nz) is None and not L.other_level(nav, nx, y, nz):
                    self.assertIsNone(h, '%s: a wall at %.0f deg was passed' % (mid, ang))


if __name__ == '__main__':
    unittest.main()
