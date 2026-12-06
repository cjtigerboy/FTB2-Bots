"""FTB294 guards: a plan starts on the nav's main part, not in a pocket the body is not in (switch plan_start).
FTB296 guards: in the pocket with the goal out of it, the plan starts on the main part too (switch pocket_exit).

Tripwire, sweep cards run-20261117-155446 and run-20261117-180850: a SEAL hunter stood most of the
round within 3 m of (1651, 967), under the roof at 109 north of the SEAL spawn, every plan failing:
the nearest cell to the ground there is a two-cell pocket at (1673, 8, 938 to 948) with no way out.
"""
import os
import sys
import unittest

from runner import bot_runner as R  # noqa: F401  (puts work/bots on the path)
from runner import plan_start as PS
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

NAMES = ('pocket_exit', 'plan_start', 'closed_tents', 'closed_stalls', 'sweep_steps', 'wall_cuts', 'mesh_steps',
         'mesh_floors', 'mesh_runs', 'slide_ledges', 'link_climbs', 'mesh_paths')
TRIPWIRE = 'water-rig'
CARD = (1658.0, 8.3, 959.0)               # bot 12's spot under the roof
ON_POCKET = (1670.0, 8.3, 933.0)          # FTB296: card 201059 bot 05, on the pocket's cell
GOAL = (773.0, 0.0, 1398.0)               # one of its hunt goals


def setUpModule():
    setUpModule.was = {}
    for name in NAMES:
        switches.on(name)
        setUpModule.was[name] = switches._values.get(name, False)
        switches._values[name] = True


def tearDownModule():
    switches._values.update(setUpModule.was)


class Grid(object):
    """One row of five cells (x 0 to 50, cell 10) at height 0."""
    x_min, z_min, cell, ix0, iz0, rows, width, base = 0.0, 0.0, 10.0, 0, 0, 1, 5, 0

    def __init__(self):
        self.walk = bytearray([1, 1, 0, 1, 1])
        self.h = [0.0] * 5

    def local(self, x, z):
        return int(x // 10), int(z // 10)


class Nav(object):
    """Cells 0 and 1 are the main part, 3 and 4 a pocket (a gap at 2)."""
    def __init__(self):
        self.grids = [Grid()]
        self._comp = {0: 0, 1: 0, 3: 3, 4: 3}
        self._comp.update((n, 0) for n in range(10, 20))     # main cells elsewhere too

    def nearest_node(self, x, y, z, max_radius=40):
        return PS.nearest_on(self, x, y, z, lambda n: True, max_radius)

    def node_at(self, x, y, z):
        lx = int(x // 10)
        return lx if 0 <= lx < 5 and self.grids[0].walk[lx] else None

    def pos(self, n):
        return (n * 10.0 + 5.0, 0.0, 5.0)


class RuleTests(unittest.TestCase):
    def test_off_a_cell_near_a_pocket_the_plan_starts_on_the_main_part(self):
        self.assertEqual(PS.start_node(Nav(), 28.0, 0.0, 5.0), 1)

    def test_a_body_standing_in_the_pocket_plans_from_it(self):
        self.assertEqual(PS.start_node(Nav(), 36.0, 0.0, 5.0), 3)

    def test_on_the_main_part_and_with_the_switch_off_nothing_changes(self):
        self.assertEqual(PS.start_node(Nav(), 12.0, 0.0, 5.0), 1)
        switches._values['plan_start'] = False
        try:
            self.assertEqual(PS.start_node(Nav(), 28.0, 0.0, 5.0), 3)
        finally:
            switches._values['plan_start'] = True


class PocketExitTests(unittest.TestCase):
    """FTB296 (switch pocket_exit)."""
    def test_in_the_pocket_with_the_goal_out_of_it_the_plan_starts_on_the_main_part(self):
        self.assertEqual(PS.start_node(Nav(), 36.0, 0.0, 5.0, goal=0), 1)

    def test_in_the_pocket_with_the_goal_in_it_the_plan_starts_there(self):
        self.assertEqual(PS.start_node(Nav(), 36.0, 0.0, 5.0, goal=4), 3)
        self.assertEqual(PS.start_node(Nav(), 36.0, 0.0, 5.0), 3)          # goal not known

    def test_with_the_switch_off_the_pocket_keeps_the_body(self):
        switches._values['pocket_exit'] = False
        try:
            self.assertEqual(PS.start_node(Nav(), 36.0, 0.0, 5.0, goal=0), 3)
        finally:
            switches._values['pocket_exit'] = True


def _with(on, fn):
    switches._values['plan_start'] = on
    try:
        return fn()
    finally:
        switches._values['plan_start'] = True


def _with_pocket(on, fn):
    switches._values['pocket_exit'] = on
    try:
        return fn()
    finally:
        switches._values['pocket_exit'] = True


@unittest.skipIf(BT is None, 'nav tools not present')
class TripwireRoofTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        TN._lists.clear()
        was = switches._values.get('pocket_joins')
        switches._values['pocket_joins'] = False        # FTB297 joins this pocket; these guard the plan start
        try:
            cls.nav, cls.mesh, cls.main = BT.runner_nav(TRIPWIRE, TN.load(TRIPWIRE))
        finally:
            switches._values['pocket_joins'] = was

    def test_the_fault_the_nearest_cell_is_the_pocket_and_no_plan(self):
        nav = self.nav
        self.assertNotIn(nav.nearest_node(*CARD), self.main)
        self.assertIsNone(_with(False, lambda: nav.find_path(CARD, GOAL)))

    def test_from_the_card_spot_the_plan_starts_on_the_main_part(self):
        self.assertIn(PS.start_node(self.nav, *CARD), self.main)
        self.assertIsNotNone(self.nav.find_path(CARD, GOAL))

    def test_on_the_pocket_cell_the_plan_starts_on_the_main_part(self):
        nav = self.nav
        self.assertNotIn(nav.node_at(*ON_POCKET), self.main)
        self.assertIsNone(_with_pocket(False, lambda: nav.find_path(ON_POCKET, GOAL)))
        path = nav.find_path(ON_POCKET, GOAL)
        self.assertIsNotNone(path)
        self.assertIn(nav.nearest_node(*path[0]), self.main)

    def test_from_the_ground_under_the_roof_plans_are_found(self):
        nav = self.nav
        pts = [(1603.0 + i * 8, 8.3, 915.0 + j * 8) for i in range(11) for j in range(9)]
        off = sum(_with(False, lambda: nav.find_path(p, GOAL)) is not None for p in pts)
        on = sum(nav.find_path(p, GOAL) is not None for p in pts)
        self.assertLess(off, len(pts) - 20)
        self.assertGreaterEqual(on, len(pts) - 2)


if __name__ == '__main__':
    unittest.main()
