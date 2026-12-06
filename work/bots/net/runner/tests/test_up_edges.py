"""FTB295 guards: no plan up a ledge the body can never step up (switch up_edges).

Frosty's Revenge, route check on e0e296d: routes stopped at (374, 3, 1199), where the plan's next
step went up 12 onto (363, 15, 1208) beside the fence at (372 to 391, 1185 to 1204). The step
rule never takes that rise and no climb starts there. Ways up are east of the fence.
"""
import os
import sys
import unittest

from runner import bot_runner as R  # noqa: F401  (puts work/bots on the path)
from runner import up_edges as UE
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

NAMES = ('up_edges', 'plan_start', 'closed_tents', 'closed_stalls', 'sweep_steps', 'wall_cuts',
         'mesh_steps', 'mesh_floors', 'mesh_runs', 'slide_ledges', 'link_climbs', 'mesh_paths')
FROSTY = 'soviet-base'
FOOT = (373.0, 3.0, 1198.0)               # the foot of the ledge, where routes stopped
TOP = (363.0, 15.0, 1208.0)               # the raised ground the plan stepped up onto


def setUpModule():
    setUpModule.was = {}
    for name in NAMES:
        switches.on(name)
        setUpModule.was[name] = switches._values.get(name, False)
        switches._values[name] = True


def tearDownModule():
    switches._values.update(setUpModule.was)


class Grid(object):
    def __init__(self, n):
        self.base, self.size = 0, n
        self.walk = bytearray([1] * n)


class Nav(object):
    """Cells 0 to 3: 0 at height 0, 1 at 12 (0 <-> 1), 2 at 12 (0 <-> 2 <-> 1 only if `ramp`),
    3 at 12 reached only from 0 (and back)."""
    def __init__(self, ramp=True):
        self.grids = [Grid(4)]
        self.h = [0.0, 12.0, 12.0, 12.0]
        self.adj = {0: [1, 3], 1: [0], 2: [], 3: [0]}
        if ramp:
            self.adj[0].append(2)
            self.adj[2] = [0, 1]
            self.adj[1].append(2)

    def pos(self, n):
        return (n * 10.0, self.h[n], 0.0) if n != 3 else (0.0, 12.0, 10.0)

    def kind(self, n):
        return 1

    def neighbors(self, n, use_ladders=True, allow_drops=True):
        return [(m, 1.0) for m in self.adj[n]]

    def _walk_line(self, a, b):
        return True


class RuleTests(unittest.TestCase):
    def setUp(self):
        self.was = UE._passes
        UE._passes = lambda nav, mesh, pa, pb: not (pa[1] == 0.0 and pb[1] == 12.0 and pb[0] == 10.0 or
                                                   pa[1] == 0.0 and pb[2] == 10.0)

    def tearDown(self):
        UE._passes = self.was

    def test_a_step_up_the_body_never_makes_is_cut_one_way(self):
        cut, back = UE.cuts(Nav(), mesh=object())
        self.assertEqual(cut, {(0, 1)})                 # the way up by the ramp stays
        self.assertEqual(back, [(0, 3)])                # 3 has no other way up: kept
        nav = Nav()
        UE.close(nav, frozenset(cut))
        self.assertNotIn(1, [m for m, _ in nav.neighbors(0)])
        self.assertIn(0, [m for m, _ in nav.neighbors(1)])     # the way down stays

    def test_the_only_way_up_is_kept(self):
        cut, back = UE.cuts(Nav(ramp=False), mesh=object())
        self.assertEqual(cut, set())
        self.assertEqual(sorted(back), [(0, 1), (0, 3)])

    def test_with_the_switch_off_or_no_mesh_nothing_changes(self):
        nav = Nav()
        self.assertEqual(UE.apply(nav, None), 0)
        switches._values['up_edges'] = False
        try:
            nav = Nav()
            self.assertEqual(UE.apply(nav, object()), 0)
            self.assertIn(1, [m for m, _ in nav.neighbors(0)])
        finally:
            switches._values['up_edges'] = True


@unittest.skipIf(BT is None, 'nav tools not present')
class FrostyFenceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        TN._lists.clear()
        cls.nav, cls.mesh, cls.main = BT.runner_nav(FROSTY, TN.load(FROSTY))

    def test_the_step_up_at_the_fence_is_cut_and_its_way_down_kept(self):
        nav = self.nav
        a, b = nav.node_at(*FOOT), nav.node_at(*TOP)
        self.assertIsNotNone(a)
        self.assertIsNotNone(b)
        self.assertIn((a, b), nav._up_cuts)
        self.assertNotIn((b, a), nav._up_cuts)
        self.assertIn(a, [m for m, _ in nav.neighbors(b)])
        self.assertNotIn(b, [m for m, _ in nav.neighbors(a)])
        self.assertFalse(nav._walk_line(a, b))         # nor does the smoothing put it back

    def test_the_raised_ground_is_still_planned_to_from_the_foot(self):
        path = self.nav.find_path(FOOT, TOP)
        self.assertIsNotNone(path)
        self.assertGreater(len(path), 2)                # round by a way up, not the one step

    def test_the_main_part_keeps_both_cells(self):
        nav = self.nav
        self.assertIn(nav.node_at(*FOOT), self.main)
        self.assertIn(nav.node_at(*TOP), self.main)


if __name__ == '__main__':
    unittest.main()
