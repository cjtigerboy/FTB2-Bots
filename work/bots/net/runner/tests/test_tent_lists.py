"""FTB292 guards: the tent lists of Thin Ice and Rift are used (switch closed_tents).

FTB237's judge left both lists out. Thin Ice: one plant stand point moved 0.4 units with the list
on, and the judge asked for the same points exactly. Rift: a Demolition spawn at (2165, -44, 3135)
is on a listed cell, inside the tent wall's band, with a cell of the main part 10 units south;
the body walks there first (FTB172), so the spawn is no reason to leave the list out.
"""
import json
import os
import sys
import unittest

from runner import bot_runner as R  # noqa: F401  (puts work/bots on the path)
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

THIN_ICE, RIFT = 'poland-winter', 'chile-neighborhood'
RIFT_SPAWN = {"x": 2165.0, "y": -44.0, "z": 3135.0}
NAMES = ('closed_tents', 'closed_stalls', 'sweep_steps', 'wall_cuts', 'mesh_steps', 'mesh_floors',
         'mesh_runs', 'slide_ledges', 'link_climbs', 'mesh_paths')


def setUpModule():
    setUpModule.was = {}
    for name in NAMES:
        switches.on(name)
        setUpModule.was[name] = switches._values.get(name, False)
        switches._values[name] = True


def tearDownModule():
    switches._values.update(setUpModule.was)


class Nav(object):
    """One main cell at (5, 0, 15); node_at finds it within its 10-unit column."""
    def node_at(self, x, y, z):
        return 1 if 0 <= x < 10 and 10 <= z < 20 else None

    def pos(self, n):
        return (5.0, 0.0, 15.0)


@unittest.skipIf(BT is None, 'nav tools not present')
class RuleTests(unittest.TestCase):
    def test_plant_points_within_a_unit_are_the_same(self):
        a = {0: [(1.0, 0.0, 1.0), (5.0, 0.0, 5.0)], 1: [(9.0, 0.0, 9.0)]}
        self.assertTrue(BT._same_spots(a, {0: [(1.4, 0.0, 1.0), (5.0, 0.0, 5.0)], 1: [(9.0, 0.0, 9.0)]}))
        self.assertFalse(BT._same_spots(a, {0: [(2.5, 0.0, 1.0), (5.0, 0.0, 5.0)], 1: [(9.0, 0.0, 9.0)]}))
        self.assertFalse(BT._same_spots(a, {0: [(5.0, 0.0, 5.0)], 1: [(9.0, 0.0, 9.0)]}))
        self.assertFalse(BT._same_spots(a, {0: a[0]}))

    def test_a_spawn_with_a_main_cell_near_is_fine(self):
        self.assertTrue(BT._out_near(Nav(), {1}, {"x": 5.0, "y": 0.0, "z": 5.0}))      # 10 south
        self.assertFalse(BT._out_near(Nav(), {1}, {"x": 5.0, "y": 0.0, "z": -15.0}))   # too far
        self.assertFalse(BT._out_near(Nav(), set(), {"x": 5.0, "y": 0.0, "z": 5.0}))   # not main
        self.assertFalse(BT._out_near(Nav(), {1}, {"x": 5.0, "y": 40.0, "z": 5.0}))    # another level


@unittest.skipIf(BT is None, 'nav tools not present')
class DataTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with open(os.path.join(NAV_DIR, 'data', 'tents.json')) as f:
            cls.maps = json.load(f)['maps']

    def test_both_lists_are_used_and_walk_more_routes(self):
        for m in (THIN_ICE, RIFT):
            e = self.maps[m]
            self.assertTrue(e['use'], m)
            self.assertGreater(e['judge']['routes_after'], e['judge']['routes_before'], m)

    def test_no_listed_cell_is_left_on_the_main_part(self):
        for m in (THIN_ICE, RIFT):
            TN._lists.clear()
            cells = TN.load(m)
            nav, mesh, main = BT.runner_nav(m, cells)
            try:
                for c in cells:
                    n = nav.node_at(*c)
                    # node_at can give another grid's cell at another level (Thin Ice: 46 under)
                    self.assertTrue(n is None or n not in main or abs(nav.pos(n)[1] - c[1]) > 3.0, (m, c))
            finally:
                TN._lists.clear()

    def test_the_rift_spawn_on_a_listed_cell_has_the_main_part_beside_it(self):
        TN._lists.clear()
        cells = TN.load(RIFT)
        nav, mesh, main = BT.runner_nav(RIFT, cells)
        try:
            self.assertTrue(TN.closed(nav, RIFT_SPAWN["x"], RIFT_SPAWN["y"], RIFT_SPAWN["z"]))
            self.assertTrue(BT._out_near(nav, main, RIFT_SPAWN))
        finally:
            TN._lists.clear()


if __name__ == '__main__':
    unittest.main()
