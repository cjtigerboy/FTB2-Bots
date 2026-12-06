"""FTB313 guards: no plan down a drop the body never makes (switch drop_edges).

Frosty's Revenge: the grid drops from the ramp cell (293, 27.6, 388) to the floor cell under the
ramp (303, 0.2, 388); the ramp goes on up over it, so the body walked onto the ramp right over the
drop's end and went to and fro there (the stop (300, 30, 390)).
"""
import unittest

from runner import bot_runner as R  # noqa: F401  (puts work/bots on the path)
from runner import drop_edges as DE
from runner import tents as TN
from runner.tests import test_up_edges as TU
from brain import switches

FROSTY = 'soviet-base'
RAMP = (293.5, 27.6, 387.9)
UNDER = (303.5, 0.2, 387.9)


def setUpModule():
    TU.setUpModule()
    setUpModule.was = switches._values.get('drop_edges', True)
    switches._values['drop_edges'] = True


def tearDownModule():
    switches._values['drop_edges'] = setUpModule.was
    TU.tearDownModule()


class Grid(object):
    def __init__(self, n):
        self.base, self.size = 0, n
        self.walk = bytearray([1] * n)


class Nav(object):
    """Cell 0 at 20, cells 1 to 3 at 0. 0 drops to 1 and to 3; 1 <-> 2 <-> 3 on the floor;
    0 is reached back from 2 (a ramp)."""
    def __init__(self):
        self.grids = [Grid(4)]
        self.h = [20.0, 0.0, 0.0, 0.0]
        self.adj = {0: [1, 3], 1: [2], 2: [1, 3, 0], 3: [2]}

    def pos(self, n):
        return (n * 10.0, self.h[n], 0.0)

    def neighbors(self, n, use_ladders=True, allow_drops=True):
        return [(m, 1.0) for m in self.adj[n]]


class RuleTests(unittest.TestCase):
    def setUp(self):
        self.was = DE._makes
        DE._makes = lambda nav, mesh, pa, pb: not (pa[1] == 20.0 and pb[0] == 10.0)

    def tearDown(self):
        DE._makes = self.was

    def test_a_drop_the_body_never_makes_is_cut(self):
        cut, back = DE.cuts(Nav(), mesh=object())
        self.assertEqual(cut, {(0, 1)})
        nav = Nav()
        DE.close(nav, frozenset(cut))
        self.assertNotIn(1, [m for m, _ in nav.neighbors(0)])
        self.assertIn(3, [m for m, _ in nav.neighbors(0)])

    def test_a_step_or_a_rise_is_not_a_drop(self):
        nav = Nav()
        nav.h[0] = 10.0                                   # a step of 10: the step rule's own
        self.assertEqual(DE.cuts(nav, mesh=object())[0], set())

    def test_with_the_switch_off_or_no_mesh_nothing_changes(self):
        self.assertEqual(DE.apply(Nav(), None), 0)
        switches._values['drop_edges'] = False
        try:
            nav = Nav()
            self.assertEqual(DE.apply(nav, object()), 0)
            self.assertIn(1, [m for m, _ in nav.neighbors(0)])
        finally:
            switches._values['drop_edges'] = True


@unittest.skipIf(TU.BT is None, 'nav tools not present')
class FrostyRampTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        TN._lists.clear()
        cls.nav, cls.mesh, cls.main = TU.BT.runner_nav(FROSTY, TN.load(FROSTY))

    def test_the_drop_under_the_ramp_is_cut(self):
        nav = self.nav
        a, b = nav.node_at(*RAMP), nav.node_at(*UNDER)
        self.assertIsNotNone(a)
        self.assertIsNotNone(b)
        self.assertIn((a, b), nav._drop_cuts)
        self.assertNotIn(b, [m for m, _ in nav.neighbors(a)])

    def test_the_floor_under_the_ramp_is_still_planned_to(self):
        path = self.nav.find_path(RAMP, UNDER)
        self.assertIsNotNone(path)
        self.assertGreater(len(path), 2)


if __name__ == '__main__':
    unittest.main()
