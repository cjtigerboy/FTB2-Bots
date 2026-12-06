"""FTB297 guards: a pocket of the nav that the body walks out of is joined to the main part (switch pocket_joins).

Tripwire, sweep card run-20261117-201139: bot 04 stood 160 s at (58, 1496) in the oil-rig room,
a 46-cell piece of the nav of its own: over its way out (x 60 to 80, z 1410 to 1450) the grid
stores the deck at 110, so no cell at the floor joins the room to the ground outside.
"""
import os
import sys
import unittest

from runner import bot_runner as R  # noqa: F401  (puts work/bots on the path)
from runner import pocket_joins as PJ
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

NAMES = ('pocket_joins', 'pocket_exit', 'up_edges', 'plan_start', 'closed_tents', 'closed_stalls',
         'sweep_steps', 'wall_cuts', 'mesh_steps', 'mesh_floors', 'mesh_runs', 'slide_ledges',
         'link_climbs', 'mesh_paths')
TRIPWIRE = 'water-rig'
ROOM = (53.5, 10.1, 1497.9)               # a cell of the oil-rig room's floor, by bot 04's spot
GOAL = (773.0, 0.0, 1398.0)               # a hunt goal out on the rig


def setUpModule():
    setUpModule.was = {}
    for name in NAMES:
        switches.on(name)
        setUpModule.was[name] = switches._values.get(name, False)
        switches._values[name] = True


def tearDownModule():
    switches._values.update(setUpModule.was)


class Grid(object):
    """One row of ten cells (x 0 to 100, cell 10) at height 0: 0 to 2 a pocket, 3 and 4 not
    walkable (a deck over a doorway), 5 to 9 the main part."""
    x_min, z_min, cell, ix0, iz0, rows, width, base, size = 0.0, 0.0, 10.0, 0, 0, 1, 10, 0, 10

    def __init__(self):
        self.walk = bytearray([1, 1, 1, 0, 0, 1, 1, 1, 1, 1])

    def local(self, x, z):
        return int(x // 10), int(z // 10)


class Nav(object):
    def __init__(self):
        self.grids = [Grid()]
        self.links = {}

    def _split(self, n):
        return self.grids[0], n, 0

    def pos(self, n):
        return (n * 10.0 + 5.0, 0.0, 5.0)


COMP = {0: 0, 1: 0, 2: 0, 5: 5, 6: 5, 7: 5, 8: 5, 9: 5}


class RuleTests(unittest.TestCase):
    def setUp(self):
        self.was = PJ.walks
        PJ.walks = lambda nav, mesh, pa, pb: abs(pa[0] - pb[0]) <= 30.0      # across the doorway

    def tearDown(self):
        PJ.walks = self.was

    def test_the_pocket_is_joined_at_its_nearest_walked_way(self):
        self.assertEqual(PJ.joins(Nav(), object(), dict(COMP)), [(2, 5)])

    def test_no_walked_way_no_join(self):
        PJ.walks = lambda nav, mesh, pa, pb: False
        self.assertEqual(PJ.joins(Nav(), object(), dict(COMP)), [])

    def test_the_join_is_a_link_both_ways_and_the_switch_turns_it_off(self):
        from runner import levels as L
        was = L._roots
        L._roots = lambda nav: dict(COMP)
        try:
            nav = Nav()
            self.assertEqual(PJ.apply(nav, object()), 1)
            self.assertEqual([m for m, _, _ in nav.links[2]], [5])
            self.assertEqual([m for m, _, _ in nav.links[5]], [2])
            switches._values['pocket_joins'] = False
            nav = Nav()
            self.assertEqual(PJ.apply(nav, object()), 0)
            self.assertEqual(nav.links, {})
        finally:
            switches._values['pocket_joins'] = True
            L._roots = was


def _build(on):
    switches._values['pocket_joins'] = on
    try:
        TN._lists.clear()
        return BT.runner_nav(TRIPWIRE, TN.load(TRIPWIRE))
    finally:
        switches._values['pocket_joins'] = True


@unittest.skipIf(BT is None, 'nav tools not present')
class TripwireRoomTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.nav, cls.mesh, cls.main = _build(True)

    def test_the_fault_the_room_is_a_pocket(self):
        nav, mesh, main = _build(False)
        self.assertNotIn(nav.node_at(*ROOM), main)

    def test_the_room_is_on_the_main_part(self):
        self.assertIn(self.nav.node_at(*ROOM), self.main)

    def test_a_plan_from_the_room_goes_out_by_its_way_out(self):
        path = self.nav.find_path(ROOM, GOAL)
        self.assertIsNotNone(path)
        self.assertTrue(any(75.0 <= p[0] <= 95.0 and 1400.0 <= p[2] <= 1440.0 and abs(p[1] - 10.0) < 3.0
                            for p in path[:4]), path[:4])

    def test_each_join_is_walked_both_ways(self):
        nav = self.nav
        self.assertTrue(nav._pocket_joins)
        for a, b in nav._pocket_joins:
            self.assertTrue(PJ.walks(nav, self.mesh, nav.pos(a), nav.pos(b)), (a, b))
            self.assertTrue(PJ.walks(nav, self.mesh, nav.pos(b), nav.pos(a)), (a, b))


if __name__ == '__main__':
    unittest.main()
