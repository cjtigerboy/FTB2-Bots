"""FTB236 guards: Market Day's closed tents are out of the nav (switch closed_stalls).

The SEAL tent (a covered stall over the crates, the Mercenaries' plant target) is closed by the
collision mesh from knee height to its roof; sight and shots pass between its posts, a body does
not (player report, 2026-11-16). Bots got in from the solid cells at its north-west corner: from
a cell no body can be in, any step was allowed, and the wall slide took the body along the north
wall and inside. Sweep cards on 1eb79aa and 1e363a9: 17.6 and 26.5 s a run in the box.
"""
import json
import math
import os
import shutil
import sys
import tempfile
import types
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

NAMES = ('closed_stalls', 'sweep_steps', 'wall_cuts', 'mesh_steps', 'mesh_floors',
         'mesh_runs', 'slide_ledges', 'link_climbs')
MARKET = 'morocco-market'
STALL = dict(x=(668.0, 729.0), y=(40.0, 52.0), z=(1371.0, 1397.0))   # stalls.json's first box: the SEAL tent
TENTS = ('seal_tent', 'terrorist_tent')
CORNER_X = range(664, 678, 2)          # the solid cells at the stall's north-west corner
CORNER_Z = (1362, 1364, 1366, 1367)
FLOOR = 45.8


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


class DataTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        ST._lists.clear()

    def tearDown(self):
        shutil.rmtree(self.dir)
        ST._lists.clear()

    def write(self, text):
        with open(os.path.join(self.dir, 'stalls.json'), 'w') as f:
            f.write(text)

    def test_the_cells_inside_a_box_come_out_once(self):
        self.write(json.dumps({'format': 1, 'maps': {'m': {'boxes': [
            {'name': 'b', 'x': [0, 20], 'y': [0, 10], 'z': [0, 20]}]}}}))
        nav = FakeNav('m', [(5.0, 5.0, 5.0), (15.0, 5.0, 5.0), (15.0, 30.0, 5.0), (40.0, 5.0, 5.0)])
        self.assertEqual(ST.apply(nav, self.dir), 2)
        self.assertEqual(list(nav.grids[0].walk), [0, 0, 1, 1])     # over the box's roof and outside: kept
        self.assertEqual(nav._stall_cells, frozenset((0, 1)))
        self.assertIsNone(nav._comp)
        self.assertEqual(ST.apply(nav, self.dir), 2)
        self.assertTrue(ST.closed(nav, 5.0, 5.0, 5.0, self.dir))
        self.assertFalse(ST.closed(nav, 40.0, 5.0, 5.0, self.dir))

    def test_missing_or_broken_data_or_another_map_takes_nothing(self):
        cells = [(5.0, 5.0, 5.0)]
        self.assertEqual(ST.apply(FakeNav('m', cells), self.dir), 0)          # no file
        for text in ('{', json.dumps({'format': 2, 'maps': {}}),
                     json.dumps({'format': 1, 'maps': {'m': {'boxes': [{'x': [0]}]}}}),
                     json.dumps({'format': 1, 'maps': {'other': {'boxes': []}}})):
            ST._lists.clear()
            self.write(text)
            nav = FakeNav('m', cells)
            self.assertEqual(ST.apply(nav, self.dir), 0, text)
            self.assertEqual(list(nav.grids[0].walk), [1])

    def test_switch_off_takes_nothing(self):
        self.write(json.dumps({'format': 1, 'maps': {'m': {'boxes': [
            {'x': [0, 20], 'y': [0, 10], 'z': [0, 20]}]}}}))
        switches._values['closed_stalls'] = False
        try:
            nav = FakeNav('m', [(5.0, 5.0, 5.0)])
            self.assertEqual(ST.apply(nav, self.dir), 0)
            self.assertEqual(list(nav.grids[0].walk), [1])
            self.assertFalse(ST.closed(nav, 5.0, 5.0, 5.0, self.dir))
        finally:
            switches._values['closed_stalls'] = True

    def test_the_bot_hook_never_raises(self):
        bot = types.SimpleNamespace(nav=object(), world=None, notes=[])
        bot.link = types.SimpleNamespace(note=bot.notes.append)
        ST.apply_bot(bot)
        ST.apply_bot(types.SimpleNamespace())

    def test_the_shipped_data_lists_both_market_tents(self):
        boxes = ST._entry(MARKET)
        self.assertTrue(boxes)
        self.assertTrue(any(ST.inside(b, 700.0, 46.0, 1385.0) for b in boxes))     # seal_tent
        self.assertTrue(any(ST.inside(b, 1241.0, 32.0, 127.0) for b in boxes))     # terrorist_tent


_NAV = {}


def market(on=True):
    """(nav, mesh) of Market Day as build_rooms.runner_nav has it (the mesh mask, no closed boxes
    taken out), with closed_stalls on or off while it is built; once each."""
    if BR is None:
        return None
    if on not in _NAV:
        switches.on('closed_stalls')                 # loads the switch values
        was = switches._values.get('closed_stalls')
        switches._values['closed_stalls'] = on
        try:
            _NAV[on] = BR.runner_nav(MARKET)[:2]
        except Exception:
            _NAV[on] = None
        finally:
            switches._values['closed_stalls'] = was
    return _NAV[on]


def runner_market():
    """(nav, mesh, main two-way part) of Market Day as the runner has it now: the closed boxes
    out before the mesh mask (bot_runner.mask_paths)."""
    nav = BR.NavMap.load(MARKET)
    mesh = BR.BrainMap(nav, mode='DEM', vec3=BR.Vec3).mesh
    for m in (BR.FLOORS, BR.RUNS, BR.SLIDES, BR.SEAMS, BR.LINKS, BR.WALLS, ST):
        m.apply(nav)
    for cache in ('_blocked', '_pocket', '_masked'):
        getattr(L, cache, {}).clear()
    L.mask_mesh_blocked(nav, mesh)
    return nav, mesh, L._main_scc(L._adjacency(nav))


def corner_walks(nav, mesh):
    """Walks of the runner's step rule and wall slide from the solid cells at the stall's
    north-west corner, every 15 degrees: [(start, end)] of the walks that end inside the tent.
    (A walk along its west wall with the body's centre under a unit from it is the step rule's
    own way and not this fault: push_out moves a body that stops there.) Switches as set."""
    bad = []
    for sx in CORNER_X:
        for sz in CORNER_Z:
            for a in range(0, 360, 15):
                r = math.radians(a)
                dx, dz = 0.6 * math.cos(r), 0.6 * math.sin(r)
                x, y, z = float(sx), FLOOR, float(sz)
                for _ in range(80):
                    ny = L.step_height(nav, x, y, z, x + dx, z + dz, mesh)
                    if ny is not None:
                        x, y, z = x + dx, ny, z + dz
                        continue
                    s = L.slide_step(nav, x, y, z, dx, dz, mesh)
                    if s is None:
                        break
                    x, y, z = s
                if ST.inside(STALL, x, y, z):
                    bad.append(((sx, sz, a), (round(x, 1), round(y, 1), round(z, 1))))
    return bad


@unittest.skipIf(BR is None, 'nav tools not present')
class MarketTests(unittest.TestCase):
    def test_the_fault_a_body_slid_into_the_seal_tent_from_its_corner(self):
        nav, mesh = market(False)                          # the nav as it was: the tent node kept its cell
        self.assertGreater(len(corner_walks(nav, mesh)), 50)

    def test_no_body_slides_into_the_seal_tent(self):
        nav, mesh, main = runner_market()
        self.assertEqual(corner_walks(nav, mesh), [])

    def test_the_tent_cells_are_out_of_the_nav(self):
        nav = BR.NavMap.load(MARKET)                       # its own nav: apply changes it
        boxes = ST._entry(MARKET)
        inside = [n for g in nav.grids for n in range(g.base, g.base + g.size)
                  if g.walk[n - g.base] and any(ST.inside(b, *nav.pos(n)) for b in boxes)]
        self.assertTrue(any(ST.inside(dict(STALL), *nav.pos(n)) for n in inside))   # the grid had cells in the stall
        self.assertEqual(ST.apply(nav), len(inside))
        for n in inside:
            g = next(g for g in nav.grids if g.base <= n < g.base + g.size)
            self.assertFalse(g.walk[n - g.base], nav.pos(n))

    def test_a_plan_to_a_tent_goes_to_a_cell_outside_it(self):
        nav, mesh, main = runner_market()
        self.assertFalse(any(ST.closed(nav, *nav.pos(n)) for n in main))
        tents = [p for p in nav.points('DEM') if p['name'] in TENTS]
        self.assertEqual(len(tents), 2)
        for p in tents:
            self.assertTrue(ST.closed(nav, p['x'], p['y'], p['z']), p)       # the node is in the box
            n = nav.nearest_node(p['x'], p['y'], p['z'])
            self.assertIn(n, main, p)
            self.assertFalse(ST.closed(nav, *nav.pos(n)), p)
            self.assertLess(math.hypot(nav.pos(n)[0] - p['x'], nav.pos(n)[2] - p['z']), 30.0, p)

    def test_the_plant_stand_points_stay_outside_and_reachable(self):
        from runner import objectives as O
        nav, mesh, main = runner_market()
        sites = O.Sites.from_nav(nav)
        for side in (0, 1):
            self.assertTrue(sites.spots.get(side), side)
            for p in sites.spots[side]:
                self.assertFalse(ST.closed(nav, *p), (side, p))
                self.assertIn(nav.nearest_node(*p), main, (side, p))

    def test_no_spawn_is_in_a_closed_box(self):
        nav, mesh = market()
        for mode in ('DEM',):
            for side in (0, 1):
                for g in (0, 1, 2):
                    for s in nav.spawns(mode, side=side, group=g):
                        self.assertFalse(ST.closed(nav, s['x'], s['y'], s['z']), s)


if __name__ == '__main__':
    unittest.main()
