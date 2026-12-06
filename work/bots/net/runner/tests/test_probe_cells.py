"""FTB359 guards: nav cells the live floor probe finds inside an object or over no floor leave with
the mesh mask (switch probe_cells).

Market Day, floor probe on run-20261118-134606 (FTB358): the game pushed the dropped host soldier
2.2 m up out of an object at (861, 5, 837) and onto a top 1.1 m over (1281, 32, 147); our mesh
holds nothing over either cell, and the nav called both walkable.
"""
import json
import os
import shutil
import sys
import tempfile
import types
import unittest

from runner import bot_runner as R  # noqa: F401  (puts work/bots on the path)
from runner import probe_cells as PC
from brain import switches

TOOLS = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..', '..', '..', 'nav', 'tools'))
if TOOLS not in sys.path:
    sys.path.insert(0, TOOLS)


class Grid(object):
    width, rows, base = 4, 1, 100

    def __init__(self):
        self.walk = bytearray([1, 1, 0, 1])

    def inside(self, lx, lz):
        return 0 <= lx < self.width and 0 <= lz < self.rows


class _Switch(unittest.TestCase):
    def setUp(self):
        switches.on('probe_cells')
        self.was = switches._values.get('probe_cells', True)
        switches._values['probe_cells'] = True

    def tearDown(self):
        switches._values['probe_cells'] = self.was


class Rule(_Switch):
    def setUp(self):
        super(Rule, self).setUp()
        self.dir = tempfile.mkdtemp()
        with open(os.path.join(self.dir, 'probe.json'), 'w') as f:
            json.dump({'format': 1, 'maps': {
                'm': {'use': True, 'solid': [[0, 1, 0], [0, 2, 0], [0, 9, 0]], 'void': [[0, 3, 0]]},
                'off': {'use': False, 'solid': [[0, 1, 0]]}}}, f)
        self.nav = types.SimpleNamespace(map_id='m', grids=[Grid()])

    def tearDown(self):
        shutil.rmtree(self.dir)
        super(Rule, self).tearDown()

    def test_listed_walkable_cells_only(self):
        self.assertEqual(PC.cells(self.nav, self.dir), {101, 103})     # (2, 0) not walkable, (9, 0) outside

    def test_unused_or_missing_map_and_switch_off(self):
        self.assertEqual(PC.cells(types.SimpleNamespace(map_id='off', grids=[Grid()]), self.dir), set())
        self.assertEqual(PC.cells(types.SimpleNamespace(map_id='x', grids=[Grid()]), self.dir), set())
        switches._values['probe_cells'] = False
        self.assertEqual(PC.cells(self.nav, self.dir), set())


class Judge(unittest.TestCase):
    class Mesh(object):
        def __init__(self, top=None):
            self.top = top

        def ground_y(self, x, z, y, reach=0.0, depth=0.0):
            return self.top if self.top is not None and y - depth <= self.top <= y + reach else None

    def test_rules(self):
        import build_probe as BP
        m = self.Mesh()
        self.assertEqual(BP.judge([(0, 0, 5.0, 27.4, 0.0, 'higher')], m), 'solid')       # pushed up
        self.assertEqual(BP.judge([(0, 0, 5.0, 16.0, 0.0, 'higher')], m), 'solid')       # a top we lack
        self.assertIsNone(BP.judge([(0, 0, 5.0, 16.0, 0.0, 'higher')], self.Mesh(16.0)))  # an overhang we have
        self.assertIsNone(BP.judge([(0, 0, 87.0, 93.5, 0.0, 'higher')], m))             # a step-high floor
        self.assertIsNone(BP.judge([(0, 0, 13.9, 33.6, 0.0, 'higher')], m))             # at the drop height
        self.assertEqual(BP.judge([(0, 0, 69.0, 16.0, 0.0, 'lower')], m), 'void')
        self.assertIsNone(BP.judge([(0, 0, 5.0, 27.4, 0.0, 'higher'), (0, 0, 5.0, 5.0, 0.0, 'ok')], m))
        self.assertIsNone(BP.judge([(0, 0, 87.0, 101.1, 0.0, 'higher'), (0, 0, 87.0, 93.6, 0.0, 'higher')], m))
        self.assertIsNone(BP.judge([(0, 0, 5.0, 27.4, 300.0, 'higher'), (0, 0, 5.0, 9.0, 0.0, 'lost')], m))


class MarketDay(_Switch):
    @classmethod
    def setUpClass(cls):
        import dem_check as D
        switches.on('decks')
        cls.D = D

    def _nav(self):
        from runner import levels as L
        for cache in ('_blocked', '_pocket', '_masked'):
            getattr(L, cache, {}).clear()
        nav, world = self.D.prepare('morocco-market')
        return nav

    def test_the_cells_inside_objects_are_taken_out(self):
        nav = self._nav()
        self.assertIsNone(nav.node_at(861, 5, 837))
        self.assertIsNone(nav.node_at(1281, 32, 147))

    def test_with_the_switch_off_they_stay(self):
        switches._values['probe_cells'] = False
        nav = self._nav()
        self.assertIsNotNone(nav.node_at(861, 5, 837))
        self.assertIsNotNone(nav.node_at(1281, 32, 147))


if __name__ == '__main__':
    unittest.main()
