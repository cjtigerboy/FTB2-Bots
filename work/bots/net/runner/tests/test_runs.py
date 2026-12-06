"""FTB231 guards: steep runs of the nav grid the collision mesh does not carry (mesh_runs).

The nav marks a cell as part of a steep run when the grid rises 0.8 m or more on both sides of
it along an axis, and the planner steps up to 8 m between two cells of a run. In the grids that
is the edge of every deck and container stack. Tripwire, cloud card on 4aff321: up to 8 bots
within 6 m of (-200, 1250), at the foot of the container stack by the Mercenary spawn the
planner sent them up, and within 6 m of (1550, 400), at the east stair.

* runs.py takes the listed marks off, along the listed axis only, once per nav; nothing with the
  switch off, a missing or broken list, another map;
* run_steps lists the steps only a mark opens; carried() follows the mesh's ground: a stair
  passes, a wall does not; a cell keeps its mark when a carried step uses it;
* Tripwire: with the marks in, a ground cell has a neighbour 4 m up and the top of the stack is
  planned to from the spawn; with them off neither; a step down of up to 3 m stays, one way;
  the three steps the mesh carries stay both ways;
* the list in nav/data/runs.json is what the tool makes today, and after it a run step the
  mesh does not carry is left only where it shares a cell with one the mesh does carry;
* the ways the marks stood in for are in the floors: both spawns of Tripwire plan to each other
  and to every objective point, and the east stair's landing is walked both ways;
* Siege, the round building with the bomb (x 543 to 613, z 978 to 1048): the grid stores every
  cell at 61 and the mesh floor is a ramp from the door up to 75.3. Cards of every build: 0
  carries, bots standing 25 to 30 units from the bomb. With the floors the cells are on the
  mesh, the mask keeps the ramp's cells, and the body walks from the door to the bomb's cell.
"""
import math
import json
import os
import sys
import tempfile
import types
import unittest

from runner import bot_runner as R  # noqa: F401  (puts work/bots on the path)
from runner import climb as C
from runner import floors as F
from runner import levels as L
from runner import runs as RN
from runner.sight import load_mesh
from brain import switches

NAV_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..', '..', '..', 'nav'))
for p in (NAV_DIR, os.path.join(NAV_DIR, 'tools')):
    if p not in sys.path:
        sys.path.insert(0, p)
try:
    import navmap as NM
    from navmap import NavMap
except Exception:
    NM = NavMap = None

RIG = 'water-rig'
MERC_SPAWN = (-237.0, 10.0, 1278.0)
SEAL_SPAWN = (1603.0, 8.0, 998.0)
STACK_FOOT = (-147.0, 10.0, 1238.0)      # ground beside the container stack by the Mercenary spawn
STACK_TOP = (-177.0, 85.0, 1258.0)
STAIR_TOP = ((-217.0, 57.0, 1568.0), (-207.0, 70.0, 1568.0))   # a run step the mesh carries


def setUpModule():
    setUpModule.was = {}
    for name in ('mesh_runs', 'mesh_floors', 'climb_moves', 'slide_ledges'):
        switches.on(name)
        setUpModule.was[name] = switches._values.get(name, False)
        switches._values[name] = True


def tearDownModule():
    switches._values.update(setUpModule.was)


class Row(object):
    """One grid, one row of cells along x with the given heights; marks along x on `marked`."""

    map_id = 'row'

    def __init__(self, heights, marked=(), kinds=None):
        n = len(heights)
        self.g = types.SimpleNamespace(width=n, rows=1, size=n, base=100, walk=bytes([1] * n), h=list(heights),
                                       kind=bytes(kinds or [1] * n),
                                       run_x=bytes(1 if i in marked else 0 for i in range(n)),
                                       run_z=bytes(1 if i in marked else 0 for i in range(n)))
        self.grids = [self.g]
        self._comp = 'set'

    def _split(self, node):
        return self.g, node - 100, 0

    def pos(self, node):
        return (5.0 + 10.0 * (node - 100), self.g.h[node - 100], 5.0)


class Ground(object):
    """A mesh that is one height profile along x: ground_y and visible as the sweep asks them."""

    def __init__(self, profile):
        self.profile = profile

    def ground_y(self, x, z, near_y, reach=20.0, depth=200.0):
        g = self.profile(x)
        return g if near_y + reach - depth <= g <= near_y + reach else None

    def visible(self, a, b, fences_block=False):
        steps = 8
        for i in range(steps + 1):
            x = a[0] + (b[0] - a[0]) * i / steps
            y = a[1] + (b[1] - a[1]) * i / steps
            if self.profile(x) > y:
                return False
        return True


def listed(folder, entry, map_id='row', fmt=1):
    with open(os.path.join(folder, 'runs.json'), 'w') as f:
        json.dump({'format': fmt, 'maps': {map_id: entry}}, f)
    return folder


class ListTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        RN._lists.clear()

    def tearDown(self):
        RN._lists.clear()
        for f in os.listdir(self.dir):
            os.remove(os.path.join(self.dir, f))
        os.rmdir(self.dir)

    def test_the_listed_marks_go_along_the_listed_axis_only(self):
        nav = Row([0, 0, 60, 100], marked=(1, 2, 3))
        self.assertEqual(RN.apply(nav, listed(self.dir, {'x': [101, 102], 'z': [103]})), 3)
        self.assertEqual(list(nav.g.run_x), [0, 0, 0, 1])
        self.assertEqual(list(nav.g.run_z), [0, 1, 1, 0])
        self.assertIsNone(nav._comp, 'reach is worked out again')

    def test_once_per_nav(self):
        nav = Row([0, 0, 60, 100], marked=(1, 2, 3))
        folder = listed(self.dir, {'x': [101], 'z': []})
        self.assertEqual(RN.apply(nav, folder), 1)
        nav.g.run_x[1] = 1
        self.assertEqual(RN.apply(nav, folder), 1)
        self.assertEqual(nav.g.run_x[1], 1, 'a second call touches nothing')

    def test_switch_off(self):
        switches._values['mesh_runs'] = False
        try:
            nav = Row([0, 0, 60, 100], marked=(1, 2, 3))
            self.assertEqual(RN.apply(nav, listed(self.dir, {'x': [101, 102], 'z': [103]})), 0)
            self.assertEqual(list(nav.g.run_x), [0, 1, 1, 1])
            self.assertEqual(nav._comp, 'set')
        finally:
            switches._values['mesh_runs'] = True

    def test_a_missing_or_a_broken_list_or_another_map_changes_nothing(self):
        nav = Row([0, 0, 60, 100], marked=(1, 2, 3))
        self.assertEqual(RN.apply(nav, self.dir), 0)                    # no file
        RN._lists.clear()
        with open(os.path.join(self.dir, 'runs.json'), 'w') as f:
            f.write('{"format": 1, "maps": {"row": {"x": [101')
        nav = Row([0, 0, 60, 100], marked=(1, 2, 3))
        self.assertEqual(RN.apply(nav, self.dir), 0)
        RN._lists.clear()
        nav = Row([0, 0, 60, 100], marked=(1, 2, 3))
        self.assertEqual(RN.apply(nav, listed(self.dir, {'x': [101], 'z': []}, fmt=2)), 0)
        RN._lists.clear()
        nav = Row([0, 0, 60, 100], marked=(1, 2, 3))
        self.assertEqual(RN.apply(nav, listed(self.dir, {'x': [101], 'z': []}, map_id='other')), 0)
        self.assertEqual(list(nav.g.run_x), [0, 1, 1, 1])

    def test_a_node_the_nav_does_not_have_is_passed_over(self):
        nav = Row([0, 0, 60, 100], marked=(1, 2, 3))
        nav._split = lambda node: (_ for _ in ()).throw(IndexError()) if node > 103 else (nav.g, node - 100, 0)
        self.assertEqual(RN.apply(nav, listed(self.dir, {'x': [999, 102], 'z': []})), 1)


@unittest.skipIf(NM is None, 'no nav module')
class RuleTests(unittest.TestCase):
    def test_run_steps_are_the_steps_only_a_mark_opens(self):
        #          0  1   2   3    4    5    6
        nav = Row([0, 10, 30, 90, 185, 205, 205], marked=(1, 2, 3, 4), kinds=[1, 1, 1, 1, 1, 6, 1])
        got = sorted((lo, hi) for _g, lo, hi, axis in RN.run_steps(nav) if axis == 'x')
        # 0-1 is a plain step; 3-4 is 95, past the run limit; 4-5 is 20 beside a climb cell
        self.assertEqual(got, [(1, 2), (2, 3)])
        nav = Row([0, 10, 30, 90], marked=())
        self.assertEqual(RN.run_steps(nav), [], 'no mark, no run')
        down = Row([90, 30, 10], marked=(1,))
        self.assertEqual([(lo, hi) for _g, lo, hi, axis in RN.run_steps(down) if axis == 'x'], [(1, 0), (2, 1)],
                         'the lower cell first')

    def test_the_mesh_carries_a_stair_and_not_a_wall(self):
        stair = Ground(lambda x: max(0.0, min(15.0, (x - 14.0) * 1.3)))       # 15 up over 1.15 m of run
        self.assertTrue(RN.carried(stair, (15.0, 0.0, 5.0), (25.0, 15.0, 5.0)))
        wall = Ground(lambda x: 0.0 if x < 20.0 else 60.0)
        self.assertFalse(RN.carried(wall, (15.0, 0.0, 5.0), (25.0, 60.0, 5.0)))
        under = Ground(lambda x: 0.0)                                         # the deck's cell, the ground under it
        self.assertFalse(RN.carried(under, (15.0, 0.0, 5.0), (25.0, 60.0, 5.0)), 'ends on the ground, not on the deck')
        air = Ground(lambda x: -40.0)
        self.assertFalse(RN.carried(air, (15.0, 0.0, 5.0), (25.0, 15.0, 5.0)), 'no floor under the lower cell')

    def test_a_cell_keeps_its_mark_when_a_carried_step_uses_it(self):
        #          0  1   2   3
        nav = Row([0, 15, 30, 90], marked=(1, 2))
        mesh = Ground(lambda x: max(0.0, min(30.0, (x - 5.0) * 1.5)) if x < 30.0 else 90.0)
        marks, real, false = RN.false_marks(nav, mesh)
        self.assertEqual((real, false), (2, 1))
        self.assertEqual(marks['x'], [], 'cell 2 is on the stair: its mark stays, and 3 has none')
        wall = Ground(lambda x: 0.0 if x < 10.0 else 90.0)
        marks, real, false = RN.false_marks(Row([0, 15, 30, 90], marked=(1, 2)), wall)
        self.assertEqual((real, false), (0, 3))
        self.assertEqual(marks['x'], [101, 102])


def rig(runs=True, floors=True):
    if NavMap is None:
        return None
    try:
        nav = NavMap.load(RIG)
    except Exception:
        return None
    if floors:
        F.apply(nav)
    if runs:
        RN.apply(nav)
    return nav


def rises(nav, node):
    y = nav.pos(node)[1]
    return [nav.pos(m)[1] - y for m, _ in nav.neighbors(node)]


@unittest.skipIf(rig() is None, 'no Tripwire nav')
class TripwireStack(unittest.TestCase):
    def test_with_the_marks_in_the_planner_went_up_the_stack(self):
        # the grid as the game stores it: the floors of FTB231 re-height the stack's cells too
        RN._lists.clear()
        switches._values['mesh_runs'] = False
        try:
            nav = rig(runs=False, floors=False)
            self.assertEqual(RN.apply(nav), 0)
            steps = [(g.base + lo, g.base + hi) for g, lo, hi, _ in RN.run_steps(nav)]
            near = [(a, b) for a, b in steps
                    if -190.0 <= nav.pos(b)[0] <= -140.0 and 1240.0 <= nav.pos(b)[2] <= 1285.0]
            self.assertTrue(near, 'the fault this guards: run steps at the stack by the Mercenary spawn')
            a, b = max(near, key=lambda s: nav.pos(s[1])[1] - nav.pos(s[0])[1])
            self.assertGreater(nav.pos(b)[1] - nav.pos(a)[1], 26.5)
            self.assertIn(b, [m for m, _ in nav.neighbors(a)], 'a neighbour, for the planner')
        finally:
            switches._values['mesh_runs'] = True

    def test_no_plan_up_the_stack_and_no_step_up_it(self):
        nav = rig()
        self.assertGreater(nav._runs_applied, 0)
        for g in nav.grids:
            for o in range(g.size):
                if g.walk[o]:
                    x, y, z = nav.pos(g.base + o)
                    if -200.0 <= x <= -130.0 and 1230.0 <= z <= 1295.0 and y < 15.0:
                        self.assertLessEqual(max(rises(nav, g.base + o) or [0.0]), C.CLIMB_MAX, (x, y, z))
        top = nav.node_at(*STACK_TOP)
        if top is not None and abs(nav.pos(top)[1] - STACK_TOP[1]) < 6.0:
            self.assertIsNone(nav.find_path_nodes(nav.nearest_node(*MERC_SPAWN), top, True, True))

    def test_the_steps_the_mesh_carries_stay(self):
        nav = rig()
        a, b = nav.node_at(*STAIR_TOP[0]), nav.node_at(*STAIR_TOP[1])
        self.assertGreater(nav.pos(b)[1] - nav.pos(a)[1], NM.MAX_STEP)
        self.assertIn(b, [m for m, _ in nav.neighbors(a)])
        self.assertIn(a, [m for m, _ in nav.neighbors(b)])

    def test_a_step_down_of_up_to_three_metres_stays_one_way(self):
        nav = rig()
        found = 0
        for g in nav.grids:
            for o in range(g.size):
                if not g.walk[o]:
                    continue
                n = g.base + o
                y = nav.pos(n)[1]
                for m, _ in nav.neighbors(n):
                    if nav._split(m)[0] is g and NM.MAX_STEP_STEEP < y - nav.pos(m)[1] <= NM.MAX_DROP \
                            and n not in nav.links.get(m, ()) and m not in [b for b, _d, _v in nav.links.get(n, ())]:
                        self.assertNotIn(n, [b for b, _ in nav.neighbors(m)], 'no way back up')
                        found += 1
        self.assertGreater(found, 0)


@unittest.skipIf(rig() is None, 'no Tripwire nav')
class TripwireWays(unittest.TestCase):
    def test_both_spawns_plan_to_each_other_and_to_every_point(self):
        nav = rig()
        merc, seal = nav.nearest_node(*MERC_SPAWN), nav.nearest_node(*SEAL_SPAWN)
        self.assertIsNotNone(nav.find_path_nodes(merc, seal, True, True))
        self.assertIsNotNone(nav.find_path_nodes(seal, merc, True, True))
        for mode in nav.modes():
            for p in nav.points(mode):
                goal = nav.nearest_node(p['x'], p['y'], p['z'])
                for start in (merc, seal):
                    self.assertIsNotNone(nav.find_path_nodes(start, goal, True, True), (mode, p.get('name')))

    def test_no_plan_step_rises_more_than_a_climb(self):
        nav = rig()
        merc, seal = nav.nearest_node(*MERC_SPAWN), nav.nearest_node(*SEAL_SPAWN)
        for a, b in ((merc, seal), (seal, merc)):
            plan = nav.find_path_nodes(a, b, True, True)
            for p, q in zip(plan, plan[1:]):
                if nav._split(p)[0] is nav._split(q)[0] and q not in [m for m, _d, _v in nav.links.get(p, ())]:
                    self.assertLessEqual(nav.pos(q)[1] - nav.pos(p)[1], C.CLIMB_MAX, (nav.pos(p), nav.pos(q)))

    def test_the_east_stairs_landing_is_on_the_mesh(self):
        """The cells under the deck at x 1583 to 1613, z 388 to 408 held the deck's 70 and the
        cell at the ramp's foot was stored 0.6 m under the ramp: the knee ray into it hit the
        ramp and the step from the ramp was refused (the pile at (1550, 400))."""
        nav, mesh = rig(), load_mesh(RIG)
        if mesh is None:
            self.skipTest('no collision mesh')
        for x, z in ((1573.0, 398.0), (1583.0, 398.0), (1603.0, 408.0), (1603.0, 418.0)):
            n = nav.node_at(x, 36.0, z)
            self.assertIsNotNone(n)
            g = mesh.ground_y(x, z, 40.0, reach=3.0, depth=20.0)
            self.assertAlmostEqual(nav.pos(n)[1], g, delta=2.0, msg=(x, z))
        top, foot = nav.node_at(1533.0, 51.0, 398.0), nav.node_at(1603.0, 26.0, 448.0)
        for a, b in ((top, foot), (foot, top)):
            plan = nav.find_path_nodes(a, b, True, True)
            self.assertIsNotNone(plan)
            self.assertLess(nav.path_length([nav.pos(n) for n in plan]), 250.0, 'by the landing, not round the rig')
            for p, q in zip(plan, plan[1:]):
                self.assertLessEqual(abs(nav.pos(q)[1] - nav.pos(p)[1]), 12.5, (nav.pos(p), nav.pos(q)))
        y = 40.5
        x = 1566.0
        while x < 1590.0:                        # the runner's step rule off the ramp and across the landing
            h = L.step_height(nav, x, y, 398.0, x + 2.0, 398.0, mesh)
            self.assertIsNotNone(h, 'a step refused at x %.0f' % x)
            x, y = x + 2.0, h
        self.assertAlmostEqual(y, 35.0, delta=2.0)

    def test_the_deck_join_is_at_the_decks_height(self):
        """Two deck grids meet at x 193 to 213, z 508 to 528; the cells between were stored at
        31 under the deck's 70 and nothing crossed (12 of the 27 failed routes stopped here)."""
        nav, mesh = rig(), load_mesh(RIG)
        if mesh is None:
            self.skipTest('no collision mesh')
        for z in (508.0, 518.0, 528.0):
            n = nav.node_at(203.0, 70.0, z)
            self.assertAlmostEqual(nav.pos(n)[1], 70.0, delta=2.0)
        for x0, step in ((186.0, 2.0), (220.0, -2.0)):
            x, y = x0, 70.0
            for _ in range(12):
                h = L.step_height(nav, x, y, 518.0, x + step, 518.0, mesh)
                self.assertIsNotNone(h, 'a step refused at x %.0f going %+.0f' % (x, step))
                x, y = x + step, h


SIEGE = 'fort'
BOMB = (583.5, 61.0, 1007.9)             # StartBomb, as the game's data has it
BOMB_DOOR = (613.0, 60.0, 958.0)         # the ground outside the building's door


def siege(floors=True):
    """(nav, mesh) as the runner has them before its first path, with or without the floors."""
    if NavMap is None:
        return None, None
    for cache in ('_blocked', '_pocket', '_masked'):
        getattr(L, cache, {}).clear()
    F._lists.clear()
    switches._values['mesh_floors'] = bool(floors)
    try:
        nav, mesh = NavMap.load(SIEGE), load_mesh(SIEGE)
        if mesh is None:
            return None, None
        F.apply(nav)
        RN.apply(nav)
        L.mask_mesh_blocked(nav, mesh)
    except Exception:
        nav = mesh = None
    finally:
        switches._values['mesh_floors'] = True
        F._lists.clear()
    return nav, mesh


def body_walk(nav, mesh, start, goal):
    """The body's step rule along the planner's cells from start to goal, 2.5 units a step:
    (the place it ends at, True when no step was refused)."""
    plan = nav.find_path_nodes(start, goal, True, True)
    if not plan:
        return None, False
    x, y, z = nav.pos(start)
    for n in plan[1:]:
        tx, _, tz = nav.pos(n)
        while math.hypot(tx - x, tz - z) > 0.01:
            d = math.hypot(tx - x, tz - z)
            s = min(2.5, d)
            nx, nz = x + (tx - x) / d * s, z + (tz - z) / d * s
            h = L.step_height(nav, x, y, z, nx, nz, mesh)
            if h is None:
                return (x, y, z), False
            x, y, z = nx, h, nz
    return (x, y, z), True


class SiegeBombRoom(unittest.TestCase):
    def test_the_fault_the_room_was_stored_under_its_floor_and_the_body_stopped_short(self):
        nav, mesh = siege(floors=False)
        if nav is None:
            self.skipTest('no Siege data')
        cell = nav.node_at(BOMB[0], 61.0, BOMB[2])
        self.assertAlmostEqual(nav.pos(cell)[1], 61.0, delta=0.1)
        self.assertAlmostEqual(mesh.ground_y(BOMB[0], BOMB[2], 80.0, reach=10.0, depth=40.0), 73.7, delta=0.5)
        for x, z in ((593.0, 988.0), (603.0, 998.0)):
            n = nav.node_at(x, 61.0, z)
            self.assertTrue(n is None or abs(nav.pos(n)[1] - 61.0) > 6.0, 'the mask took the ramp\'s cells')
        was = switches._values.get('sweep_steps')
        switches._values['sweep_steps'] = False      # as the fault was seen (FTB233 turned the step test along the move on)
        try:
            at, ok = body_walk(nav, mesh, nav.nearest_node(*BOMB_DOOR), cell)
        finally:
            switches._values['sweep_steps'] = was
        self.assertFalse(ok)
        self.assertGreater(math.hypot(at[0] - BOMB[0], at[2] - BOMB[2]), 15.0, 'out of pickup range')

    def test_the_rooms_cells_are_on_the_mesh_floor(self):
        nav, mesh = siege()
        if nav is None:
            self.skipTest('no Siege data')
        seen = 0
        for g in nav.grids:
            for o in range(g.size):
                if g.walk[o]:
                    x, y, z = nav.pos(g.base + o)
                    if 543.0 <= x <= 614.0 and 977.0 <= z <= 1049.0 and 55.0 <= y <= 80.0:
                        floor = mesh.ground_y(x, z, y, reach=8.0, depth=16.0)
                        self.assertIsNotNone(floor, (x, z))
                        self.assertLessEqual(abs(floor - y), 3.1, (x, y, z, floor))
                        seen += 1
        self.assertGreaterEqual(seen, 50)

    def test_the_body_walks_from_the_door_to_the_bomb(self):
        nav, mesh = siege()
        if nav is None:
            self.skipTest('no Siege data')
        for x, z in ((593.0, 988.0), (603.0, 998.0), (583.0, 978.0)):
            self.assertIsNotNone(nav.node_at(x, 67.0, z), 'the mask keeps the ramp\'s cells')
        cell = nav.node_at(BOMB[0], 74.0, BOMB[2])
        self.assertAlmostEqual(nav.pos(cell)[1], 73.6, delta=0.5)
        door = nav.nearest_node(*BOMB_DOOR)
        at, ok = body_walk(nav, mesh, door, cell)
        self.assertTrue(ok, at)
        self.assertLess(math.hypot(at[0] - BOMB[0], at[2] - BOMB[2]), 5.0)
        self.assertAlmostEqual(at[1], mesh.ground_y(at[0], at[2], at[1] + 5.0, reach=10.0, depth=20.0), delta=1.0)
        back, ok = body_walk(nav, mesh, cell, door)
        self.assertTrue(ok, back)


@unittest.skipIf(NavMap is None, 'no nav module')
class DataTests(unittest.TestCase):
    def test_the_list_is_what_the_tool_makes(self):
        try:
            import build_runs as BR
        except Exception:
            self.skipTest('no tools')
        with open(os.path.join(NAV_DIR, 'data', 'runs.json')) as f:
            d = json.load(f)
        self.assertEqual(d['format'], 1)
        for needle in ('C:\\Users', '/Users/', '/home/'):
            self.assertNotIn(needle, json.dumps(d))
        for map_id in (RIG, 'morocco-market'):
            self.assertEqual(BR.build(map_id), d['maps'][map_id], map_id)

    def test_after_it_a_run_step_the_mesh_does_not_carry_is_left_only_beside_one_it_does(self):
        """A mark is a cell's, not a step's: a cell on a stair the mesh carries keeps its mark, and
        the step from it down the stair's steeper foot stays with it (3 on Tripwire at
        (-227 to -217, 1558 to 1578), 2 on Bad Habit; 1,068 before)."""
        left = {}
        for map_id in (RIG, 'heroin-complex', 'morocco-market', 'dam'):
            try:
                nav = NavMap.load(map_id)
            except Exception:
                continue
            mesh = load_mesh(map_id)
            if mesh is None:
                continue
            F.apply(nav)
            RN.apply(nav)
            good, bad = set(), []
            for g, lo, hi, axis in RN.run_steps(nav):
                if RN.carried(mesh, nav.pos(g.base + lo), nav.pos(g.base + hi)):
                    good.update(((g.base + lo, axis), (g.base + hi, axis)))
                else:
                    bad.append((g.base + lo, g.base + hi, axis))
            for a, b, axis in bad:
                self.assertTrue((a, axis) in good or (b, axis) in good, (map_id, nav.pos(a), nav.pos(b)))
            left[map_id] = len(bad)
        self.assertTrue(left)
        self.assertLessEqual(sum(left.values()), 5, left)


if __name__ == '__main__':
    unittest.main()
