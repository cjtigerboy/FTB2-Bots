"""FTB239 guards: a step never crosses a wall itself, even in a corner (switch corner_steps).

Market Day, sweep cards run-20261117-130724 and run-20261117-152418: four bots stood 19 to 31 s
inside the closed box at x 900 to 912, z 894 to 903 (its north wall at z 903.4), two of them
logging "goal unreachable". The box and the corner north of it, against the long wall at x 912,
are in one nav cell (901, 10, 907). In the corner something stands right ahead of a step and
right behind it, so FTB233 left the step to the cell test, and a step inside one cell passed.
Rockslide, run-20261117-151151: a hunter 3 s inside the Mercenary tent's west wall at (1054, 217);
beside the wall the sweep followed a top 12.8 over the feet and its line ran over the wall.
Siege: the cells inside the crate stack at the SEAL tent were joined only through its east wall;
they are out (nav/data/stalls.json), so no plan goes through the stack.
"""
import math
import os
import sys
import types
import unittest

from runner import bot_runner as R  # noqa: F401  (puts work/bots on the path)
from runner import corner_steps as CS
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

NAMES = ('corner_steps', 'closed_tents', 'closed_stalls', 'sweep_steps', 'wall_cuts', 'mesh_steps',
         'mesh_floors', 'mesh_runs', 'slide_ledges', 'link_climbs')
MARKET, ROCKSLIDE = 'morocco-market', 'morocco-rockslide'
BOX_NORTH = 903.4                         # the box's north wall (z), x 900 to 906
CORNER_STEP = (906.0, 903.5, 904.6, 902.1)     # from the corner, through the wall, into the box
TENT_STEP = (1046.5, 220.5, 1048.5, 220.5)     # Rockslide: through the tent's west wall


def setUpModule():
    setUpModule.was = {}
    for name in NAMES:
        switches.on(name)
        setUpModule.was[name] = switches._values.get(name, False)
        switches._values[name] = True


def tearDownModule():
    switches._values.update(setUpModule.was)


class Wall(object):
    """A mesh with one wall along z = 0 (x any), knee to roof."""
    def visible(self, a, b, **kw):
        return (a[2] > 0) == (b[2] > 0)

    def ground_y(self, x, z, near_y, reach=1.0, depth=30.0):
        return 0.0


class OneCell(object):
    def node_at(self, x, y, z):
        return 0 if abs(x) < 5 and abs(z) < 5 else 1


class Boom(Wall):
    def visible(self, a, b, **kw):
        raise ValueError('mesh')


class RuleTests(unittest.TestCase):
    def test_a_step_through_a_wall_is_refused_and_along_it_is_not(self):
        self.assertTrue(CS.refuses(OneCell(), Wall(), 0.0, 0.0, 1.0, 0.0, -1.0))
        self.assertFalse(CS.refuses(OneCell(), Wall(), 0.0, 0.0, 1.0, 2.0, 1.0))

    def test_between_two_cells_the_cell_test_decides(self):
        self.assertFalse(CS.refuses(OneCell(), Wall(), 0.0, 0.0, 1.0, 0.0, -9.0))

    def test_switch_off_no_mesh_or_a_mesh_error_refuses_nothing(self):
        self.assertFalse(CS.refuses(OneCell(), None, 0.0, 0.0, 1.0, 0.0, -1.0))
        self.assertFalse(CS.refuses(OneCell(), Boom(), 0.0, 0.0, 1.0, 0.0, -1.0))
        switches._values['corner_steps'] = False
        try:
            self.assertFalse(CS.refuses(OneCell(), Wall(), 0.0, 0.0, 1.0, 0.0, -1.0))
        finally:
            switches._values['corner_steps'] = True


def _nav(map_id):
    TN._lists.clear()
    nav, mesh, main = BT.runner_nav(map_id, TN.load(map_id))
    return nav, mesh, main


def _step(nav, mesh, s, on):
    x, z, nx, nz = s
    y = nav.height_at(x, z, nav.pos(nav.node_at(x, 10 if nav.map_id == MARKET else -101, z))[1])
    switches._values['corner_steps'] = on
    try:
        return L.step_height(nav, x, y, z, nx, nz, mesh)
    finally:
        switches._values['corner_steps'] = True


@unittest.skipIf(BT is None, 'nav tools not present')
class MarketBoxTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.nav, cls.mesh, cls.main = _nav(MARKET)
        cls.nav.map_id = MARKET

    def test_the_fault_a_step_from_the_corner_went_through_the_box_wall(self):
        nav = self.nav
        self.assertEqual(nav.node_at(906.0, 10.0, 903.5), nav.node_at(904.0, 10.0, 902.5))   # one cell: the corner and the box
        self.assertIsNotNone(_step(nav, self.mesh, CORNER_STEP, False))

    def test_no_step_goes_into_the_box(self):
        nav, mesh = self.nav, self.mesh
        let_in = []
        for i in range(0, 37):
            for j in range(0, 17):
                x, z = 894.0 + i * 0.5, 903.5 + j * 0.5
                if x < 900.5 and z < 903.5:
                    continue
                n = nav.node_at(x, 10.0, z)
                if n is None or n not in self.main:
                    continue
                y = nav.height_at(x, z, nav.pos(n)[1])
                for k in range(16):
                    a = math.pi * k / 8
                    for d in (1.0, 2.0):
                        nx, nz = x + math.cos(a) * d, z + math.sin(a) * d
                        if 900.5 < nx < 906.0 and nz < BOX_NORTH and L.step_height(nav, x, y, z, nx, nz, mesh) is not None:
                            let_in.append((x, z, round(nx, 1), round(nz, 1)))
        self.assertEqual(let_in, [])


@unittest.skipIf(BT is None, 'nav tools not present')
class RockslideTentTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.nav, cls.mesh, cls.main = _nav(ROCKSLIDE)
        cls.nav.map_id = ROCKSLIDE

    def test_the_fault_beside_the_tent_wall_the_sweep_ran_over_it(self):
        self.assertIsNotNone(_step(self.nav, self.mesh, TENT_STEP, False))

    def test_the_step_through_the_tent_wall_is_refused(self):
        self.assertIsNone(_step(self.nav, self.mesh, TENT_STEP, True))


@unittest.skipIf(BT is None, 'nav tools not present')
class SiegeCrateTests(unittest.TestCase):
    def test_the_cells_inside_the_crate_stack_are_out(self):
        nav, mesh, main = _nav('fort')
        for c in ((1403.45, -14.47, 2057.93), (1403.45, -14.47, 2067.93)):
            n = nav.node_at(*c)
            self.assertTrue(n is None or n not in main, c)
        self.assertIn(nav.node_at(1423.45, -14.47, 2067.93), main)      # the floor east of it stays


if __name__ == '__main__':
    unittest.main()
