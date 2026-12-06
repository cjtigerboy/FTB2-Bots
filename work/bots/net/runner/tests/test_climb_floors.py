"""FTB314 guards: climbs and drops land on the floor the mesh has there (switch climb_floors).

Bad Habit's west terrace: the climb cells at the ledge's top are stored at -8.7, between the yard
at -21.5 and the floor at 0; the mesh has nothing at -8.7, so a climb from the yard landed the body
0.9 m inside the ledge, and it climbed again from there.
"""
import unittest

from runner import bot_runner as R  # noqa: F401  (puts work/bots on the path)
from runner import climb as CL
from runner import climb_floors as CF
from runner import tents as TN
from runner.tests import test_up_edges as TU
from brain import switches

BAD_HABIT = 'heroin-complex'
YARD = (-586.5, -21.5, 597.9)
TOP = (-576.5, -8.7, 607.9)


def setUpModule():
    TU.setUpModule()
    setUpModule.was = switches._values.get('climb_floors', True)
    switches._values['climb_floors'] = True


def tearDownModule():
    switches._values['climb_floors'] = setUpModule.was
    TU.tearDownModule()


class Mesh(object):
    """Flat faces: surf(x, z) gives the heights of the faces under (x, z)."""
    def __init__(self, surf):
        self.surf = surf

    def first_hit(self, a, b):
        lo, hi = min(a[1], b[1]), max(a[1], b[1])
        hits = [y for y in self.surf(a[0], a[2]) if lo <= y <= hi]
        if not hits:
            return None
        y = max(hits) if a[1] > b[1] else min(hits)
        return (abs(y - a[1]) / max(1e-6, hi - lo), (a[0], y, a[2]), 0)


class RuleTests(unittest.TestCase):
    def test_a_stored_height_with_floor_is_kept(self):
        self.assertEqual(CF.floor_for(Mesh(lambda x, z: [1.0]), 0.0, 0.0, 0.0), ("ok", 0.0))

    def test_a_height_between_two_floors_takes_the_floor_nearest(self):
        mesh = Mesh(lambda x, z: [0.0] if x > -2.0 else [-21.5])     # the ledge 2 west of the centre
        self.assertEqual(CF.floor_for(mesh, 0.0, -8.7, 0.0), ("floor", 0.0))

    def test_a_floor_the_body_does_not_fit_on_is_not_taken(self):
        mesh = Mesh(lambda x, z: [0.0, 6.0])                         # a shelf 6 over the floor
        self.assertEqual(CF.floor_for(mesh, 0.0, -8.7, 0.0)[0], "keep")

    def test_a_cell_with_no_floor_at_all_is_void(self):
        self.assertEqual(CF.floor_for(Mesh(lambda x, z: [-80.0]), 0.0, 0.0, 0.0), ("void", None))

    def test_with_the_switch_off_or_no_mesh_nothing_changes(self):
        self.assertEqual(CF.apply(object(), None), (0, 0))
        switches._values['climb_floors'] = False
        try:
            self.assertEqual(CF.apply(object(), Mesh(lambda x, z: [])), (0, 0))
        finally:
            switches._values['climb_floors'] = True


@unittest.skipIf(TU.BT is None, 'nav tools not present')
class TerraceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        TN._lists.clear()
        cls.nav, cls.mesh, cls.main = TU.BT.runner_nav(BAD_HABIT, TN.load(BAD_HABIT))

    def test_the_ledge_top_is_at_the_floor(self):
        b = self.nav.node_at(TOP[0], 0.0, TOP[2])
        self.assertIsNotNone(b)
        self.assertIn(b, self.nav._climb_floor_cells)
        self.assertAlmostEqual(self.nav.pos(b)[1], 0.0, delta=1.0)

    def test_the_climb_from_the_yard_lands_on_the_floor(self):
        e = CL.edge(self.nav, YARD[0], YARD[1], YARD[2], TOP[0], TOP[2])
        self.assertIsNotNone(e)
        self.assertEqual(e[0], "climb")
        self.assertAlmostEqual(e[2][1], 0.0, delta=1.0)


if __name__ == '__main__':
    unittest.main()
