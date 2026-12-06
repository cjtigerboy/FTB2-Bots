"""FTB293 guards: no walking off a ledge into the air (switch air_steps).

Siege, sweep card run-20261117-173022: bot 09 stood 34 s at (610 to 616, 82, 959 to 979), in the
air over the floor at 60, after walking off the end of the walkway at 82 at (606, 952). The deck
rule kept it at its height because the walkway's floor carries on further ahead.
"""
import collections
import math
import os
import sys
import unittest

from runner import bot_runner as R  # noqa: F401  (puts work/bots on the path)
from runner import air_steps as AS
from runner import levels as L
from runner import tents as TN
from brain import switches

NAV_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..', '..', '..', 'nav'))
for p in (NAV_DIR, os.path.join(NAV_DIR, 'tools')):
    if p not in sys.path:
        sys.path.insert(0, p)
try:
    import build_tents as BT
except Exception:
    BT = None

NAMES = ('air_steps', 'decks', 'corner_steps', 'closed_tents', 'closed_stalls', 'sweep_steps', 'wall_cuts',
         'mesh_steps', 'mesh_floors', 'mesh_runs', 'slide_ledges', 'link_climbs')
SIEGE = 'fort'
WALKWAY = (600.0, 82.0, 948.0)            # on the walkway at 82, near its end at (606, 952)
CARD = (612.0, 977.0)                     # where bot 09 stood in the air


def setUpModule():
    setUpModule.was = {}
    for name in NAMES:
        switches.on(name)
        setUpModule.was[name] = switches._values.get(name, False)
        switches._values[name] = True


def tearDownModule():
    switches._values.update(setUpModule.was)


class Nav(object):
    def __init__(self, cell_y):
        self.cell_y = cell_y

    def node_at(self, x, y, z):
        return None if self.cell_y is None else 1

    def pos(self, n):
        return (0.0, self.cell_y, 0.0)


class Mesh(object):
    def __init__(self, floor):
        self.floor = floor

    def ground_y(self, x, z, near_y, reach=1.0, depth=30.0):
        f = self.floor
        return f if f is not None and near_y - depth <= f <= near_y + reach else None


class Boom(Mesh):
    def ground_y(self, *a, **k):
        raise ValueError('mesh')


class RuleTests(unittest.TestCase):
    def test_over_a_lower_cell_with_no_floor_is_refused(self):
        self.assertTrue(AS.refuses(Nav(60.0), Mesh(60.0), 0.0, 82.0, 0.0))
        self.assertTrue(AS.refuses(Nav(60.0), Mesh(None), 0.0, 82.0, 0.0))

    def test_a_floor_the_mesh_has_at_the_body_a_deck_over_it_or_no_cell_are_not(self):
        self.assertFalse(AS.refuses(Nav(60.0), Mesh(81.0), 0.0, 82.0, 0.0))     # a bridge the nav has not
        self.assertFalse(AS.refuses(Nav(100.0), Mesh(None), 0.0, 82.0, 0.0))    # a deck over the body
        self.assertFalse(AS.refuses(Nav(75.0), Mesh(None), 0.0, 82.0, 0.0))     # within a runner's step
        self.assertFalse(AS.refuses(Nav(None), Mesh(None), 0.0, 82.0, 0.0))

    def test_switch_off_no_mesh_or_a_mesh_error_refuse_nothing(self):
        self.assertFalse(AS.refuses(Nav(60.0), None, 0.0, 82.0, 0.0))
        self.assertFalse(AS.refuses(Nav(60.0), Boom(None), 0.0, 82.0, 0.0))
        switches._values['air_steps'] = False
        try:
            self.assertFalse(AS.refuses(Nav(60.0), Mesh(60.0), 0.0, 82.0, 0.0))
        finally:
            switches._values['air_steps'] = True


def _flood(nav, mesh, on, limit=3000):
    """Positions reached by 1.9-unit steps from the walkway, within x 585 to 640, z 930 to 1000:
    (count, positions in the air: no mesh floor within 12 under them)."""
    switches._values['air_steps'] = on
    try:
        seen = {(round(WALKWAY[0]), round(WALKWAY[2]))}
        q = collections.deque([WALKWAY])
        air = []
        while q and len(seen) < limit:
            x, y, z = q.popleft()
            for k in range(16):
                a = math.pi * k / 8
                nx, nz = x + math.cos(a) * 1.9, z + math.sin(a) * 1.9
                key = (round(nx), round(nz))
                if key in seen or not (585 < nx < 640 and 930 < nz < 1000):
                    continue
                h = L.step_height(nav, x, y, z, nx, nz, mesh)
                if h is None:
                    continue
                seen.add(key)
                q.append((nx, h, nz))
                if mesh.ground_y(nx, nz, h, reach=6.5, depth=12.0) is None:
                    air.append((nx, h, nz))
        return len(seen), air
    finally:
        switches._values['air_steps'] = True


@unittest.skipIf(BT is None, 'nav tools not present')
class SiegeWalkwayTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        TN._lists.clear()
        cls.nav, cls.mesh, cls.main = BT.runner_nav(SIEGE, TN.load(SIEGE))

    def test_the_fault_the_body_walks_on_in_the_air_to_the_card_spot(self):
        _, air = _flood(self.nav, self.mesh, False)
        self.assertGreater(len(air), 500)
        self.assertTrue(any(math.hypot(x - CARD[0], z - CARD[1]) < 2.0 and y > 75.0 for x, y, z in air))

    def test_off_the_walkway_end_the_body_stays_on_the_floor(self):
        _, air = _flood(self.nav, self.mesh, True)
        self.assertLess(len(air), 40)
        self.assertFalse(any(math.hypot(x - CARD[0], z - CARD[1]) < 6.0 for x, y, z in air))

    def test_the_walkway_end_is_still_walked_to(self):
        n, _ = _flood(self.nav, self.mesh, True)
        self.assertGreater(n, 300)
        self.assertIsNotNone(L.step_height(self.nav, 603.0, 82.0, 950.0, 604.6, 951.1, self.mesh))


if __name__ == '__main__':
    unittest.main()
