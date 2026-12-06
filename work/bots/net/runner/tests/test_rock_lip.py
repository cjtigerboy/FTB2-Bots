"""FTB238 guard: Rockslide's cell on a rock lip is out of the nav (switch closed_stalls).

Sweep cards on b2984f9: bots wedged 56 s and 119 s at (826, 892); the cell is the top inside-solid
cell on three Rockslide cards. The nav grid stores the cell (829, 13.1, 889) at the height of the
rock that crosses its east half; the floor at its west side is at 7. Its only links are two steps
of 7 units down to the north. A body planned onto it stood at 13 against the rock and was refused
the steps on (FTB266 moves such a body to a neighbouring cell; the cell itself now goes).
"""
import os
import sys
import unittest

from runner import bot_runner as R  # noqa: F401  (puts work/bots on the path)
from runner import levels as L
from runner import stalls as ST
from brain import switches

NAV_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..', '..', '..', 'nav'))
for p in (NAV_DIR, os.path.join(NAV_DIR, 'tools')):
    if p not in sys.path:
        sys.path.insert(0, p)
try:
    import build_rooms as BR
except Exception:
    BR = None

ROCKSLIDE = 'morocco-rockslide'
LIP = (828.9, 13.1, 888.7)             # the cell's centre as the grid stores it
NAMES = ('closed_stalls', 'sweep_steps', 'wall_cuts', 'mesh_steps', 'mesh_floors', 'mesh_runs',
         'slide_ledges', 'link_climbs')


def setUpModule():
    setUpModule.was = {}
    for name in NAMES:
        switches.on(name)
        setUpModule.was[name] = switches._values.get(name, False)
        switches._values[name] = True


def tearDownModule():
    switches._values.update(setUpModule.was)


def runner_nav(on):
    """(nav, mesh, main two-way part) of Rockslide in the runner's order, closed_stalls on or off."""
    switches._values['closed_stalls'] = on
    try:
        for cache in ('_blocked', '_pocket', '_masked'):
            getattr(L, cache, {}).clear()
        nav = BR.NavMap.load(ROCKSLIDE)
        mesh = BR.BrainMap(nav, mode='DEM', vec3=BR.Vec3).mesh
        for m in (BR.FLOORS, BR.RUNS, BR.SLIDES, BR.SEAMS, BR.LINKS, BR.WALLS, ST):
            m.apply(nav)
        L.mask_mesh_blocked(nav, mesh)
        return nav, mesh, set(L._main_scc(L._adjacency(nav)))
    finally:
        switches._values['closed_stalls'] = True


@unittest.skipIf(BR is None, 'nav tools not present')
class RockLipTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.off = runner_nav(False)
        cls.on = runner_nav(True)

    def test_the_fault_the_cell_sits_on_the_rock_lip_over_a_lower_floor(self):
        nav, mesh, main = self.off
        n = nav.node_at(*LIP)
        self.assertIsNotNone(n)
        self.assertIn(n, main)
        x, y, z = nav.pos(n)
        self.assertAlmostEqual(y, 13.1, places=0)
        self.assertLess(mesh.ground_y(x - 3.0, z, y, 1.0, 20.0), y - 5.0)      # the floor at its west side
        self.assertTrue(all(y - nav.pos(m)[1] > 6.5 for m, _ in nav.neighbors(n)))   # only steps down off it

    def test_the_lip_cell_is_out_and_nothing_else(self):
        nav, mesh, main = self.on
        n = self.off[0].node_at(*LIP)
        g = next(g for g in nav.grids if g.base <= n < g.base + g.size)
        self.assertFalse(g.walk[n - g.base])
        lost = {tuple(round(v, 1) for v in self.off[0].pos(m)) for m in self.off[2] - main}
        self.assertEqual(lost, {LIP})


if __name__ == '__main__':
    unittest.main()
