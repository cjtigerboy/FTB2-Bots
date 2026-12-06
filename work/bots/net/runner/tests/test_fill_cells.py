"""FTB306 guards: floor the body walks that the nav grid has wrong or not at all (switch fill_cells).

Thin Ice: the ramp from the floor at 28 up to the rooms at 34 (x 700 to 744, z 1240 to 1252) is
stored at 53, the height of nothing the mesh has there. Plans went up over it and back down; the
route from the SEAL side's spawn to its tent stopped at (724, 27, 1246).
"""
import json
import os
import shutil
import sys
import tempfile
import unittest

from runner import bot_runner as R  # noqa: F401  (puts work/bots on the path)
from runner import fill_cells as FC
from brain import switches

NAV_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..', '..', '..', 'nav'))
for p in (NAV_DIR, os.path.join(NAV_DIR, 'tools')):
    if p not in sys.path:
        sys.path.insert(0, p)
from navmap import NavMap   # noqa: E402

THIN_ICE = 'poland-winter'
RAMP = (724.0, 1242.0)          # a ramp cell, stored at 53.3


def _cell(nav, x, z):
    g = nav.grids[0]
    lx, lz = g.local(x, z)
    return g, lx, lz, lz * g.width + lx


class Data(unittest.TestCase):
    def setUp(self):
        switches.on('fill_cells')
        self.was = switches._values.get('fill_cells')
        switches._values['fill_cells'] = True

    def tearDown(self):
        if self.was is None:
            switches._values.pop('fill_cells', None)
        else:
            switches._values['fill_cells'] = self.was

    def test_thin_ice_ramp_is_on_the_mesh_floor(self):
        nav = NavMap.load(THIN_ICE)
        g, lx, lz, o = _cell(nav, *RAMP)
        self.assertGreater(g.h[o], 50.0)
        self.assertGreater(FC.apply(nav), 0)
        self.assertTrue(g.walk[o])
        self.assertLess(abs(g.h[o] - 28.5), 3.0)

    def test_ramp_joins_both_floors(self):
        nav = NavMap.load(THIN_ICE)
        FC.apply(nav)
        g, lx, lz, o = _cell(nav, *RAMP)
        lower = g.base + (lz - 1) * g.width + lx      # the floor at 27
        upper = g.base + (lz + 1) * g.width + lx      # the rooms at 33
        node = g.base + o
        self.assertIn(lower, [n for n, _ in nav.neighbors(node)])
        self.assertIn(upper, [n for n, _ in nav.neighbors(node)])

    def test_plan_from_spawn_side_stays_off_the_top(self):
        nav = NavMap.load(THIN_ICE)
        FC.apply(nav)
        path = nav.find_path((744.0, 30.0, 1232.0), (724.0, 33.0, 1252.0))
        self.assertIsNotNone(path)
        self.assertLess(max(p[1] for p in path), 40.0)

    def test_once_per_nav(self):
        nav = NavMap.load(THIN_ICE)
        n = FC.apply(nav)
        self.assertEqual(FC.apply(nav), n)

    def test_switch_off_leaves_the_nav(self):
        switches._values['fill_cells'] = False
        nav = NavMap.load(THIN_ICE)
        g, lx, lz, o = _cell(nav, *RAMP)
        before = g.h[o]
        self.assertEqual(FC.apply(nav), 0)
        self.assertEqual(g.h[o], before)


class Write(unittest.TestCase):
    """write() on a small list: a hole made walkable, a height changed, a cut closed."""

    def test_hole_cut_and_height(self):
        nav = NavMap.load(THIN_ICE)
        g = nav.grids[0]
        hole = next(o for o in range(g.size) if not g.walk[o] and 0 < o % g.width < g.width - 1)
        lx, lz = hole % g.width, hole // g.width
        n = FC.write(nav, {"cells": [[0, lx, lz, 12.5]], "cuts": [[0, lx, lz, lx + 1, lz]]})
        self.assertEqual(n, 1)
        self.assertTrue(g.walk[hole])
        self.assertEqual(g.h[hole], 12.5)
        self.assertEqual(g.clear[hole], 1)
        a, b = g.base + hole, g.base + hole + 1
        self.assertIn((a, b), nav._wall_steps)
        self.assertNotIn(b, [m for m, _ in nav.neighbors(a)])

    def test_bad_records_are_skipped(self):
        nav = NavMap.load(THIN_ICE)
        self.assertEqual(FC.write(nav, {"cells": [["x"], [99, 0, 0, 1.0], [0, -5, 0, 1.0]], "cuts": [[0]]}), 0)

    def test_unused_map_entry(self):
        d = tempfile.mkdtemp()
        try:
            with open(os.path.join(d, 'fill.json'), 'w') as f:
                json.dump({"format": 1, "maps": {THIN_ICE: {"use": False, "cells": [[0, 1, 1, 0.0]]}}}, f)
            self.assertIsNone(FC.load(THIN_ICE, d))
            self.assertIsNone(FC.load('no-such-map', d))
        finally:
            shutil.rmtree(d)


class AirAndUnder(unittest.TestCase):
    """FTB307: Bad Habit's sunken yard (x 308 to 344, z 1192 to 1214, floor 40 behind a rail) is
    stored at the roof's 45 and bot 08 stood over it in the air (sweep card run-20261117-230011);
    Getaway's cells at (-295 to -275, 447 to 457) sit 3 to 5 under their floor."""

    def setUp(self):
        switches.on('fill_cells')
        self.was = {k: switches._values.get(k) for k in ('fill_cells', 'air_cells')}
        switches._values['fill_cells'] = True
        switches._values['air_cells'] = True

    def tearDown(self):
        for k, v in self.was.items():
            if v is None:
                switches._values.pop(k, None)
            else:
                switches._values[k] = v

    def _pit(self, nav):
        g = nav.grids[1]
        lx, lz = g.local(323.0, 1198.0)
        return g, lz * g.width + lx

    def test_bad_habit_yard_cell_taken_out(self):
        nav = NavMap.load('heroin-complex')
        g, o = self._pit(nav)
        self.assertTrue(g.walk[o])
        FC.apply(nav)
        self.assertFalse(g.walk[o])
        self.assertTrue(all(l[0] != g.base + o for ls in nav.links.values() for l in ls))

    def test_air_switch_off_keeps_the_cell(self):
        switches._values['air_cells'] = False
        nav = NavMap.load('heroin-complex')
        g, o = self._pit(nav)
        FC.apply(nav)
        self.assertTrue(g.walk[o])

    def test_roof_round_the_yard_kept(self):
        nav = NavMap.load('heroin-complex')
        FC.apply(nav)
        n = nav.node_at(323.0, 45.0, 1185.0)
        self.assertIsNotNone(n)
        self.assertLess(abs(nav.pos(n)[1] - 45.1), 1.0)

    def test_getaway_cell_under_its_floor_raised(self):
        nav = NavMap.load('villa')
        g = nav.grids[1]
        lx, lz = g.local(-285.0, 457.0)
        o = lz * g.width + lx
        self.assertLess(g.h[o], 8.0)
        FC.apply(nav)
        self.assertGreater(g.h[o], 10.0)



class ClimbHeights(unittest.TestCase):
    """FTB308: Frosty's parapet over the deck at 22.5 (x 384 to 398, z 1240 to 1310, wall top 30 at
    x 396 to 398) is stored in climb cells at 24 to 25.3, between the deck and the ground at 15
    outside: a body on them stood in the air over the deck."""

    def setUp(self):
        switches.on('fill_cells')
        self.was = {k: switches._values.get(k) for k in ('fill_cells', 'climb_heights')}
        switches._values['fill_cells'] = True
        switches._values['climb_heights'] = True

    def tearDown(self):
        for k, v in self.was.items():
            if v is None:
                switches._values.pop(k, None)
            else:
                switches._values[k] = v

    def _parapet(self, nav):
        g, lx, lz, o = _cell(nav, 389.0, 1265.0)
        return g, o

    def test_parapet_cell_on_the_deck(self):
        nav = NavMap.load('soviet-base')
        g, o = self._parapet(nav)
        self.assertEqual(g.kind[o], 6)
        self.assertGreater(g.h[o], 24.5)
        FC.apply(nav)
        self.assertLess(abs(g.h[o] - 22.5), 0.5)
        self.assertEqual(g.kind[o], 6)

    def test_switch_off_keeps_the_grid_height(self):
        switches._values['climb_heights'] = False
        nav = NavMap.load('soviet-base')
        g, o = self._parapet(nav)
        before = g.h[o]
        FC.apply(nav)
        self.assertEqual(g.h[o], before)



class Void(unittest.TestCase):
    """FTB316: Tripwire's deck at 8 has a hatch of cells at -13 (x 1543 to 1573, z 868 to 878) with
    no collision floor under them; drops off the deck landed on nothing."""

    def setUp(self):
        switches.on('fill_cells')
        self.was = {k: switches._values.get(k) for k in ('fill_cells', 'void_cells')}
        switches._values['fill_cells'] = True
        switches._values['void_cells'] = True

    def tearDown(self):
        for k, v in self.was.items():
            if v is None:
                switches._values.pop(k, None)
            else:
                switches._values[k] = v

    def _hatch(self, nav):
        g, lx, lz, o = _cell(nav, 1563.0, 878.0)
        return g, o

    def test_hatch_cell_taken_out(self):
        nav = NavMap.load('water-rig')
        g, o = self._hatch(nav)
        self.assertTrue(g.walk[o])
        self.assertLess(g.h[o], -10.0)
        FC.apply(nav)
        self.assertFalse(g.walk[o])
        deck = nav.node_at(1593.0, 8.0, 878.0)
        self.assertIsNotNone(deck)
        self.assertNotIn(g.base + o, [n for n, _ in nav.neighbors(deck)])

    def test_switch_off_keeps_the_cell(self):
        switches._values['void_cells'] = False
        nav = NavMap.load('water-rig')
        g, o = self._hatch(nav)
        FC.apply(nav)
        self.assertTrue(g.walk[o])



class Landings(unittest.TestCase):
    """FTB317: Tripwire's climb cells at -5.3 at (163, 928) sit under a slab whose top at 9.4 is level
    with the cells either side; Surge's cell at (752, 655), a climb's landing, is stored at 83.8
    over its floor at 80."""

    def setUp(self):
        switches.on('fill_cells')
        self.was = {k: switches._values.get(k) for k in ('fill_cells', 'land_heights')}
        switches._values['fill_cells'] = True
        switches._values['land_heights'] = True

    def tearDown(self):
        for k, v in self.was.items():
            if v is None:
                switches._values.pop(k, None)
            else:
                switches._values[k] = v

    def test_tripwire_slab_cell_on_its_top(self):
        nav = NavMap.load('water-rig')
        g, lx, lz, o = _cell(nav, 163.0, 928.0)
        self.assertLess(g.h[o], -5.0)
        FC.apply(nav)
        self.assertLess(abs(g.h[o] - 9.4), 0.5)
        self.assertEqual(g.kind[o], 6)

    def test_surge_landing_on_its_floor(self):
        nav = NavMap.load('dam')
        g = nav.grids[1]
        lx, lz = g.local(751.7, 655.0)
        o = lz * g.width + lx
        self.assertGreater(g.h[o], 83.0)
        FC.apply(nav)
        self.assertLess(abs(g.h[o] - 80.0), 0.5)

    def test_siege_slope_landing_on_its_floor(self):
        """FTB318: Siege's slope cell at (1664, 1408), a drop's landing, stored at 13 under its floor
        at 16.6; the test read its neighbours before fill_cells had put them right."""
        nav = NavMap.load('fort')
        g, lx, lz, o = _cell(nav, 1663.5, 1407.9)
        self.assertLess(g.h[o], 13.5)
        FC.apply(nav)
        self.assertLess(abs(g.h[o] - 16.6), 0.5)

    def test_bad_habit_landing_level_with_the_ground(self):
        """FTB318: Bad Habit's cell at (-127, 358), the foot of a climb, stored at 7.4 over the ground
        at 0 with no floor within 6; three of its neighbours are on the ground."""
        nav = NavMap.load('heroin-complex')
        g, lx, lz, o = _cell(nav, -126.5, 357.9)
        self.assertGreater(g.h[o], 7.0)
        FC.apply(nav)
        self.assertLess(abs(g.h[o]), 0.5)

    def test_switch_off_keeps_the_heights(self):
        switches._values['land_heights'] = False
        nav = NavMap.load('water-rig')
        g, lx, lz, o = _cell(nav, 163.0, 928.0)
        before = g.h[o]
        FC.apply(nav)
        self.assertEqual(g.h[o], before)


class OverFloor(unittest.TestCase):
    """FTB319: Siege's cell at (833, 1418) is stored at 42.2 on a slope whose floor there is 37.5 to
    39.9 (38.9 at the centre); a sniper held beside it stood 3.7 over the ground (sweep card
    run-20261118-063929: 41 samples by (820, 1400))."""

    def setUp(self):
        switches.on('fill_cells')
        self.was = {k: switches._values.get(k) for k in ('fill_cells', 'air_cells', 'over_floor')}
        for k in self.was:
            switches._values[k] = True

    def tearDown(self):
        for k, v in self.was.items():
            if v is None:
                switches._values.pop(k, None)
            else:
                switches._values[k] = v

    def test_siege_cell_over_the_slope_settled(self):
        nav = NavMap.load('fort')
        g, lx, lz, o = _cell(nav, 833.5, 1417.9)
        self.assertGreater(g.h[o], 42.0)
        FC.apply(nav)
        self.assertTrue(g.walk[o])
        self.assertLess(abs(g.h[o] - 38.9), 0.5)

    def test_frosty_ramp_foot_keeps_its_height(self):
        """Frosty's cell at (393, 1388) on the ramp to the platform at 22 (11.4 to 16) is not settled."""
        nav = NavMap.load('soviet-base')
        g, lx, lz, o = _cell(nav, 393.5, 1387.9)
        before = g.h[o]
        FC.apply(nav)
        self.assertEqual(g.h[o], before)

    def test_switch_off_keeps_the_height(self):
        switches._values['over_floor'] = False
        nav = NavMap.load('fort')
        g, lx, lz, o = _cell(nav, 833.5, 1417.9)
        before = g.h[o]
        FC.apply(nav)
        self.assertEqual(g.h[o], before)


if __name__ == '__main__':
    unittest.main()
