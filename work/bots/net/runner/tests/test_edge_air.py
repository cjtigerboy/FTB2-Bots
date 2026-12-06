"""FTB320 guards: no walking out over a ledge's edge inside a cell that straddles it (switch edge_air).

Surge's terrace: a 2 m edge runs on a diagonal from (-958, 703) to (-898, 686) between the top at
120 and the floor at 100; the cell at (-938, 695) is stored at 120 with half its footprint over
the floor, and bodies walked out over the drop at 120 (B2 sweep card run-20261118-063907).
"""
import unittest

from runner import bot_runner as R  # noqa: F401  (puts work/bots on the path)
from runner import edge_air as EA
from runner import levels as L
from runner import tents as TN
from runner.tests import test_up_edges as TU
from brain import switches

SURGE = 'dam'
TOP = (-938.0, 120.0, 690.0)
OVER = (-938.0, 698.0)        # the cell at (-938, 695) is stored at 120; the mesh has 100 here


def setUpModule():
    TU.setUpModule()
    setUpModule.was = switches._values.get('edge_air', True)
    switches._values['edge_air'] = True


def tearDownModule():
    switches._values['edge_air'] = setUpModule.was
    TU.tearDownModule()


class Mesh(object):
    """A top at 20 for z < 0, a floor at 0 for z >= 0 (or the ramp's side 8 under the top)."""
    def __init__(self, low=0.0):
        self.low = low

    def ground_y(self, x, z, near_y, reach=20.0, depth=200.0):
        y = 20.0 if z < 0 else self.low
        return y if near_y + reach - depth <= y <= near_y + reach else None


class RuleTests(unittest.TestCase):
    def setUp(self):
        EA._cache.clear()

    def test_a_step_out_over_the_drop_is_refused(self):
        self.assertTrue(EA.refuses(None, Mesh(), 0.0, 20.0, -2.0, 0.0, 20.0, 2.0))

    def test_a_step_on_the_top_is_not(self):
        self.assertFalse(EA.refuses(None, Mesh(), 0.0, 20.0, -4.0, 0.0, 20.0, -2.0))

    def test_a_body_already_over_the_drop_steps_on(self):
        self.assertFalse(EA.refuses(None, Mesh(), 0.0, 20.0, 2.0, 0.0, 20.0, 4.0))

    def test_a_ramp_side_less_than_a_step_up_over_the_floor_is_walked(self):
        self.assertFalse(EA.refuses(None, Mesh(low=10.0), 0.0, 20.0, -2.0, 0.0, 20.0, 2.0))

    def test_with_the_switch_off_or_no_mesh_nothing_changes(self):
        self.assertFalse(EA.refuses(None, None, 0.0, 20.0, -2.0, 0.0, 20.0, 2.0))
        switches._values['edge_air'] = False
        try:
            self.assertFalse(EA.refuses(None, Mesh(), 0.0, 20.0, -2.0, 0.0, 20.0, 2.0))
        finally:
            switches._values['edge_air'] = True


@unittest.skipIf(TU.BT is None, 'nav tools not present')
class TerraceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from runner import fill_cells as FILL, sealed_rooms as SEALED
        TN._lists.clear()
        for cache in ("_blocked", "_pocket", "_masked"):
            getattr(L, cache, {}).clear()
        nav = TU.BT.NavMap.load(SURGE)
        mesh = TU.BT.BrainMap(nav, mode="DEM", vec3=TU.BT.Vec3).mesh
        for m in (TU.BT.FLOORS, TU.BT.RUNS, TU.BT.SLIDES, TU.BT.SEAMS, TU.BT.LINKS, TU.BT.WALLS,
                  TU.BT.STALLS, TU.BT.TENTS, FILL):
            m.apply(nav)
        SEALED.apply(nav, "DEM")
        L.mask_mesh_blocked(nav, mesh)                   # the nav as the runner has it (mask_paths)
        cls.nav, cls.mesh = nav, mesh

    def setUp(self):
        EA._cache.clear()

    def test_the_cell_straddles_the_edge(self):
        n = self.nav.node_at(OVER[0], 120.0, OVER[1])
        self.assertIsNotNone(n)
        self.assertAlmostEqual(self.nav.pos(n)[1], 120.0, delta=1.0)

    def test_the_step_out_over_the_floor_is_refused(self):
        self.assertIsNone(L.step_height(self.nav, TOP[0], TOP[1], TOP[2], OVER[0], OVER[1], self.mesh))
        switches._values['edge_air'] = False
        try:
            self.assertIsNotNone(L.step_height(self.nav, TOP[0], TOP[1], TOP[2], OVER[0], OVER[1], self.mesh))
        finally:
            switches._values['edge_air'] = True


if __name__ == '__main__':
    unittest.main()
