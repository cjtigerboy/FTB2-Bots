"""FTB397 (switch wall_cost): cells by a wall cost more to plan through and smoothing lines do not
rub walls (3D layout, work/nav/data3d); nothing leaves the nav, so every plan still exists."""
import os
import sys
import unittest

from runner import wall_cost as WC
from brain import switches

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..', '..', '..', 'nav')))
from navmap import NavMap  # noqa: E402
from nav3d import Nav3D  # noqa: E402

MAP = 'villa'


@unittest.skipUnless(Nav3D.available(MAP), 'no 3D layout data')
class WallCostTests(unittest.TestCase):
    def setUp(self):
        switches._values = dict(switches.DEFAULTS, wall_cost=True)

    def tearDown(self):
        switches._values = None

    def test_weights_by_walls_only(self):
        nav = NavMap.load(MAP)
        w = WC.weights(nav, Nav3D.load(MAP))
        self.assertTrue(w)
        self.assertTrue(all(1.0 < v <= WC.MAX_W + 1e-9 for v in w.values()))
        walk = sum(sum(g.walk) for g in nav.grids)
        self.assertLess(len(w), walk * 0.6)          # the open stays at cost 1

    def test_plans_kept_and_costs_up(self):
        nav0, nav1 = NavMap.load(MAP), NavMap.load(MAP)
        WC.apply(nav1)
        self.assertTrue(nav1._wc_on)
        sp = nav0.spawns('DEM', side=0, group=0)[0], nav0.spawns('DEM', side=1, group=0)[0]
        a, b = (sp[0]['x'], sp[0]['y'], sp[0]['z']), (sp[1]['x'], sp[1]['y'], sp[1]['z'])
        p0, p1 = nav0.find_path(a, b), nav1.find_path(a, b)
        self.assertIsNotNone(p0)
        self.assertIsNotNone(p1)
        n = next(iter(nav1._wc_nodes))
        base = dict(nav0.neighbors(n))
        for m, c in nav1.neighbors(n):
            self.assertGreaterEqual(c + 1e-9, base[m])

    def test_switch_off(self):
        switches._values['wall_cost'] = False
        nav = NavMap.load(MAP)
        WC.apply(nav)
        self.assertFalse(getattr(nav, '_wc_on', False))


if __name__ == '__main__':
    unittest.main()
