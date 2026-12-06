"""FTB237 guards: the inside of each base's tent is out of the nav (switch closed_tents).

On 22 of 24 tents the nav kept walkable cells inside the crates, joined to the floor only through
a corridor the mesh mask gave back to the tent node's own cell. Rockslide, sweep card
run-20261117-112128: a SEAL defender stood 34 s at (1581, 1400), just inside its own tent's crate
wall, on such a cell. work/nav/tools/build_tents.py lists the cells per map with a judge.
"""
import json
import os
import shutil
import sys
import tempfile
import types
import unittest

from runner import bot_runner as R  # noqa: F401  (puts work/bots on the path)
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

NAMES = ('closed_tents', 'closed_stalls', 'sweep_steps', 'wall_cuts', 'mesh_steps', 'mesh_floors',
         'mesh_runs', 'slide_ledges', 'link_climbs')
ROCKSLIDE = 'morocco-rockslide'
DEFENDER = (1581.0, -97.2, 1400.0)       # the card's defender, inside the SEAL tent's crate wall
CORRIDOR = (1578.9, -97.2, 1398.7)       # the filled cell the mask gave back to reach the tent node


def setUpModule():
    setUpModule.was = {}
    for name in NAMES:
        switches.on(name)
        setUpModule.was[name] = switches._values.get(name, False)
        switches._values[name] = True


def tearDownModule():
    switches._values.update(setUpModule.was)


class Grid(object):
    def __init__(self, cells):
        self.base, self.size = 0, len(cells)
        self.walk = bytes([1] * len(cells))


class FakeNav(object):
    def __init__(self, map_id, cells):
        self.map_id, self.cells = map_id, cells
        self.grids = [Grid(cells)]
        self._comp = 'built'

    def pos(self, n):
        return self.cells[n]

    def node_at(self, x, y, z):
        best = min(range(len(self.cells)), key=lambda n: abs(self.cells[n][0] - x) + abs(self.cells[n][2] - z) + abs(self.cells[n][1] - y))
        c = self.cells[best]
        return best if abs(c[0] - x) <= 5 and abs(c[2] - z) <= 5 and abs(c[1] - y) <= 12 else None


class DataTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        TN._lists.clear()

    def tearDown(self):
        shutil.rmtree(self.dir)
        TN._lists.clear()

    def write(self, text):
        with open(os.path.join(self.dir, 'tents.json'), 'w') as f:
            f.write(text)

    def test_listed_cells_come_out_once_and_points_on_them_are_closed(self):
        self.write(json.dumps({'format': 1, 'maps': {'m': {'use': True, 'cells': [[5.0, 1.0, 5.0], [15.0, 1.0, 5.0], [99.0, 1.0, 99.0]]}}}))
        nav = FakeNav('m', [(5.0, 1.0, 5.0), (15.0, 1.0, 5.0), (25.0, 1.0, 5.0)])
        self.assertEqual(TN.apply(nav, self.dir), 2)              # a listed cell the grid has not got: skipped
        self.assertEqual(list(nav.grids[0].walk), [0, 0, 1])
        self.assertEqual(nav._tent_cells, frozenset((0, 1)))
        self.assertIsNone(nav._comp)
        self.assertEqual(TN.apply(nav, self.dir), 2)
        self.assertTrue(TN.closed(nav, 7.0, 3.0, 2.0, self.dir))
        self.assertFalse(TN.closed(nav, 25.0, 1.0, 5.0, self.dir))
        self.assertFalse(TN.closed(nav, 5.0, 30.0, 5.0, self.dir))  # another floor

    def test_a_list_the_judge_left_out_or_broken_data_takes_nothing(self):
        cells = [(5.0, 1.0, 5.0)]
        self.assertEqual(TN.apply(FakeNav('m', cells), self.dir), 0)          # no file
        for text in ('{', json.dumps({'format': 2, 'maps': {'m': {'use': True, 'cells': [[5, 1, 5]]}}}),
                     json.dumps({'format': 1, 'maps': {'m': {'use': False, 'cells': [[5, 1, 5]]}}}),
                     json.dumps({'format': 1, 'maps': {'m': {'use': True, 'cells': [[5]]}}}),
                     json.dumps({'format': 1, 'maps': {'other': {'use': True, 'cells': [[5, 1, 5]]}}})):
            TN._lists.clear()
            self.write(text)
            nav = FakeNav('m', cells)
            self.assertEqual(TN.apply(nav, self.dir), 0, text)
            self.assertEqual(list(nav.grids[0].walk), [1])
            self.assertFalse(TN.closed(nav, 5.0, 1.0, 5.0, self.dir))

    def test_switch_off_takes_nothing(self):
        self.write(json.dumps({'format': 1, 'maps': {'m': {'use': True, 'cells': [[5.0, 1.0, 5.0]]}}}))
        switches._values['closed_tents'] = False
        try:
            nav = FakeNav('m', [(5.0, 1.0, 5.0)])
            self.assertEqual(TN.apply(nav, self.dir), 0)
            self.assertFalse(TN.closed(nav, 5.0, 1.0, 5.0, self.dir))
        finally:
            switches._values['closed_tents'] = True

    def test_the_bot_hook_never_raises(self):
        bot = types.SimpleNamespace(nav=object(), world=None, notes=[])
        bot.link = types.SimpleNamespace(note=bot.notes.append)
        TN.apply_bot(bot)
        TN.apply_bot(types.SimpleNamespace())

    def test_every_used_list_passed_its_judge(self):
        with open(os.path.join(NAV_DIR, 'data', 'tents.json')) as f:
            d = json.load(f)
        self.assertEqual(d['format'], 1)
        used = [k for k, e in d['maps'].items() if e['use']]
        self.assertIn(ROCKSLIDE, used)
        for k in used:
            j = d['maps'][k]['judge']
            self.assertTrue(j['plant_spots_same'], k)
            self.assertEqual(j['spots_worse'], [], k)
            self.assertEqual(j['spawns_on_cells'], [], k)
            self.assertGreaterEqual(j['routes_after'], j['routes_before'], k)
            self.assertEqual(j['cells'], len(d['maps'][k]['cells']), k)


@unittest.skipIf(BT is None, 'nav tools not present')
class RockslideTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        TN._lists.clear()
        cls.cells = TN.load(ROCKSLIDE)
        cls.off = BT.runner_nav(ROCKSLIDE, None)
        cls.on = BT.runner_nav(ROCKSLIDE, cls.cells)
        TN._lists.clear()

    def test_the_fault_the_defender_stood_on_a_corridor_cell_in_the_crates(self):
        nav, mesh, main = self.off
        n = nav.node_at(*CORRIDOR)
        self.assertIn(n, main)
        self.assertTrue(L.cell_solid(nav, mesh, n))
        self.assertIn(nav.node_at(*DEFENDER), main)

    def test_no_cell_inside_the_tents_is_left(self):
        nav, mesh, main = self.on
        self.assertNotIn(nav.node_at(*DEFENDER), main)
        for c in self.cells:
            n = nav.node_at(*c)
            self.assertTrue(n is None or n not in main, c)

    def test_plant_spots_tent_nodes_and_cover_stay_on_clear_cells(self):
        BT._set_list(ROCKSLIDE, None)
        plant0, looks0 = BT._spots(self.off[0])
        BT._set_list(ROCKSLIDE, self.cells)
        try:
            plant1, looks1 = BT._spots(self.on[0])
        finally:
            TN._lists.clear()
        self.assertEqual(plant0, plant1)
        nav, mesh, main = self.on
        for what, p in looks1:
            self.assertTrue(BT._fine(nav, mesh, main, p), (what, p))


if __name__ == '__main__':
    unittest.main()
