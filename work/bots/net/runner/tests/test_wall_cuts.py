"""FTB233 guards: the step test along the move is on (sweep_steps), and no plan goes through a wall
(wall_cuts).

sweep_steps (FTB146) tests a step along the move: the ground is followed in pieces and something
taller than a step on the line closes it. It was off. Two faults kept it off (audit, Market Day,
cloud run-20261117-031407: a bot stood 13 s at (726, 46, 1369), 1 unit inside the south face of
the crate structure at z 1368.3):

* from a cell the knee-high cross touches (a crate face or a wall through its edge) the sweep's
  refusal was dropped, as out of a solid cell, and nothing else was asked: the body walked into
  the crate. Now: refused when the thing is within 2.5 units ahead and the way back is free;
  with clutter on both sides the cell test decides; out of a solid cell, off the nav or out of
  a pocket stays allowed;
* a top between a step (6.5) and the ray (7.0) passed under the ray: the ground look along the
  move now reaches the ray's height and a rise past a step closes the step.

With the step tested along the move the body stops at walls the planner steps through: a wall
thinner than a cell has walkable cells on both sides. Frosty's Revenge, the building at (1196
to 1240, 624 to 660): the plan out crossed its south wall (z 621.3 to 624.2, floor to roof),
and before this the body walked through it. runner/walls.py with nav/data/walls.json closes
such neighbour steps for the planner and the straight lines, keeping open every step that is
the only way between two parts of the nav, before and after the mesh mask.
"""
import json
import os
import sys
import tempfile
import types
import unittest

from runner import bot_runner as R  # noqa: F401  (puts work/bots on the path)
from runner import floors as F
from runner import levels as L
from runner import links as LK
from runner import runs as RN
from runner import seams as SE
from runner import slides as SL
from runner import sweep as SW
from runner import walls as W
from runner.sight import load_mesh
from brain import switches

NAV_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..', '..', '..', 'nav'))
for p in (NAV_DIR, os.path.join(NAV_DIR, 'tools')):
    if p not in sys.path:
        sys.path.insert(0, p)
try:
    from navmap import NavMap
except Exception:
    NavMap = None

NAMES = ('sweep_steps', 'wall_cuts', 'mesh_steps', 'mesh_floors', 'mesh_runs', 'slide_ledges', 'link_climbs')
FROSTY = 'soviet-base'
ROOM = (1233.45, 22.4, 627.93)           # inside the building, an objective point of the map
OUT = (303.45, -0.07, 967.93)            # a spawn across the map
SOUTH_WALL = (621.3, 624.2)              # z, from floor to roof, x 1196 to 1240
MARKET = 'morocco-market'
CRATE_FACE = 1368.2                      # z of the crate structure's south face, x 700 to 734


def setUpModule():
    setUpModule.was = {}
    for name in NAMES:
        switches.on(name)
        setUpModule.was[name] = switches._values.get(name, False)
        switches._values[name] = True


def tearDownModule():
    switches._values.update(setUpModule.was)
    W._lists.clear()


class Row(object):
    """A row of cells 10 apart along x at z 5; neighbours left and right."""

    map_id = 'row'

    def __init__(self, n=6):
        self.cells = dict((i, (5.0 + 10.0 * i, 0.0, 5.0)) for i in range(n))
        self._comp = 'set'
        self.g = types.SimpleNamespace(base=0, width=n)

    def neighbors(self, node, use_ladders=True, allow_drops=True):
        return [(m, 10.0) for m in (node - 1, node + 1) if m in self.cells]

    def _walk_line(self, a, b):
        return True

    def _split(self, n):
        return self.g, n, 0


def listed(folder, steps, map_id='row', fmt=1):
    with open(os.path.join(folder, 'walls.json'), 'w') as f:
        json.dump({'format': fmt, 'maps': {map_id: {'steps': steps}}}, f)
    return folder


class ListTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        W._lists.clear()

    def tearDown(self):
        W._lists.clear()
        switches._values['wall_cuts'] = True
        for f in os.listdir(self.dir):
            os.remove(os.path.join(self.dir, f))
        os.rmdir(self.dir)

    def test_the_listed_steps_are_closed_both_ways_for_the_planner_and_the_lines(self):
        nav = Row()
        self.assertEqual(W.apply(nav, listed(self.dir, [2, 3])), 2)
        self.assertEqual([m for m, _ in nav.neighbors(2)], [1])
        self.assertEqual([m for m, _ in nav.neighbors(3)], [4])
        self.assertFalse(nav._walk_line(0, 5))
        self.assertFalse(nav._walk_line(5, 1))
        self.assertTrue(nav._walk_line(0, 2))
        self.assertTrue(nav._walk_line(3, 5))
        self.assertIsNone(nav._comp, 'reach is worked out again')

    def test_once_per_nav_and_off_with_the_switch(self):
        nav = Row()
        W.apply(nav, listed(self.dir, [2, 3]))
        W.apply(nav, self.dir)
        self.assertEqual([m for m, _ in nav.neighbors(1)], [0, 2])
        switches._values['wall_cuts'] = False
        other = Row()
        self.assertEqual(W.apply(other, self.dir), 0)
        self.assertEqual([m for m, _ in other.neighbors(2)], [1, 3])

    def test_a_missing_or_broken_list_or_another_map_changes_nothing(self):
        for folder in (self.dir, listed(self.dir, [2, 3], fmt=2), listed(self.dir, [2, 3], map_id='other')):
            W._lists.clear()
            nav = Row()
            self.assertEqual(W.apply(nav, folder), 0)
            self.assertEqual([m for m, _ in nav.neighbors(2)], [1, 3])
        with open(os.path.join(self.dir, 'walls.json'), 'w') as f:
            f.write('{broken')
        W._lists.clear()
        self.assertEqual(W.apply(Row(), self.dir), 0)

    def test_a_hand_made_link_is_not_closed(self):
        nav = Row()
        nav._link_moves = {(2, 3): ('window', 9.0), (3, 2): ('window', 9.0)}
        self.assertEqual(W.apply(nav, listed(self.dir, [2, 3, 4, 5])), 2)
        self.assertEqual([m for m, _ in nav.neighbors(2)], [1, 3])
        self.assertEqual([m for m, _ in nav.neighbors(4)], [3])

    def test_the_only_way_between_two_parts_stays_open(self):
        class Grid(object):
            grids = [types.SimpleNamespace(size=6, base=0, walk=bytearray([1] * 6))]

            def neighbors(self, n):
                # two rooms 0-1-2 and 3-4-5, joined by 2-3 and by 0-5 (a second door)
                ways = {0: [1, 5], 1: [0, 2], 2: [1, 3], 3: [2, 4], 4: [3, 5], 5: [4, 0]}
                return [(m, 10.0) for m in ways[n]]
        closed, back = W.keep_ways(Grid(), [(2, 3), (0, 5)])
        self.assertEqual(len(closed), 1, 'one of the two doors is a wall; the other stays a way')
        self.assertEqual(len(back), 1)
        closed, back = W.keep_ways(Grid(), [(2, 3)])
        self.assertEqual(closed, [(2, 3)], 'with the second door there is a way round')


class Ground(object):
    """A mesh that is one height profile along x; open air over it."""

    def __init__(self, profile):
        self.profile = profile

    def ground_y(self, x, z, near_y, reach=20.0, depth=200.0):
        g = self.profile(x)
        return g if near_y + reach - depth <= g <= near_y + reach else None

    def visible(self, a, b, fences_block=False):
        for i in range(9):
            x = a[0] + (b[0] - a[0]) * i / 8.0
            y = a[1] + (b[1] - a[1]) * i / 8.0
            if y < self.profile(x):
                return False
        return True


class SweepRuleTests(unittest.TestCase):
    def test_a_top_between_a_step_and_the_ray_closes_the_step(self):
        for top, closed in ((6.0, False), (6.6, True), (6.9, True), (7.5, True)):
            mesh = Ground(lambda x, h=top: h if 20.0 <= x <= 30.0 else 0.0)
            self.assertEqual(bool(SW.blocked(mesh, 10.0, 0.0, 5.0, 17.5, 5.0)), closed, top)

    def test_a_ramp_still_passes(self):
        mesh = Ground(lambda x: max(0.0, min(30.0, (x - 15.0) * 0.8)))
        self.assertFalse(SW.blocked(mesh, 10.0, 0.0, 5.0, 17.5, 5.0))

    def test_no_reach_past_the_step_with_margin_naught(self):
        mesh = Ground(lambda x: 10.0 if x >= 14.0 else 0.0)
        self.assertTrue(SW.blocked(mesh, 10.0, 0.0, 5.0, 12.0, 5.0))
        self.assertFalse(SW.blocked(mesh, 10.0, 0.0, 5.0, 12.0, 5.0, 0.0))


def runner_nav(map_id, walls=True):
    if NavMap is None:
        return None, None
    for cache in ('_blocked', '_pocket', '_masked'):
        getattr(L, cache, {}).clear()
    W._lists.clear()
    switches._values['wall_cuts'] = bool(walls)
    try:
        nav, mesh = NavMap.load(map_id), load_mesh(map_id)
        if mesh is None:
            return None, None
        for m in (F, RN, SL, SE, LK, W):
            m.apply(nav)
        L.mask_mesh_blocked(nav, mesh)
    except Exception:
        return None, None
    finally:
        switches._values['wall_cuts'] = True
        W._lists.clear()
    return nav, mesh


class MarketDayCrateFace(unittest.TestCase):
    def test_no_body_steps_into_the_crate_structure_from_the_floor_in_front_of_it(self):
        """Along the south face (x 700 to 734): from every place of the floor in front of it a
        step north is either refused or leaves the body outside the face: the whole radius (5)
        from open floor, the close reach (2.5) from a place the knee-high cross already touches."""
        nav, mesh = runner_nav(MARKET)
        if nav is None:
            self.skipTest('no map data')
        tried = 0
        for x in range(701, 734, 2):
            for z0 in (1355.0, 1357.0, 1359.0, 1361.0, 1362.5):
                if nav.node_at(float(x), 46.0, z0) is None:
                    continue
                tried += 1
                h = L.step_height(nav, float(x), 46.0, z0, float(x), z0 + 2.5, mesh)
                if h is not None:
                    reach = SW.CLOSE if L.mesh_blocked(mesh, float(x), 46.0, z0) else SW.SPHERE
                    self.assertLessEqual(z0 + 2.5 + reach, CRATE_FACE + 0.5, (x, z0))
        self.assertGreater(tried, 20)

    def test_the_ring_round_the_seal_tent_stays_closed_with_the_sweep_on(self):
        from runner.tests import test_mask_corridor as T
        self.assertTrue(switches.on('sweep_steps'))
        T.SolidCellTests('test_seal_tent_ring_stays_closed').test_seal_tent_ring_stays_closed()


class FrostyBuilding(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.nav, cls.mesh = runner_nav(FROSTY)
        cls.old, _ = runner_nav(FROSTY, walls=False)

    def setUp(self):
        if self.nav is None or self.old is None:
            self.skipTest('no map data')

    def crossings(self, nav):
        plan = nav.find_path_nodes(nav.nearest_node(*ROOM), nav.nearest_node(*OUT), True, True)
        self.assertIsNotNone(plan)
        mid = sum(SOUTH_WALL) / 2.0
        out = []
        for a, b in zip(plan, plan[1:]):
            pa, pb = nav.pos(a), nav.pos(b)
            if 1196.0 <= pa[0] <= 1240.0 and 1196.0 <= pb[0] <= 1240.0 and (pa[2] - mid) * (pb[2] - mid) < 0:
                out.append((pa, pb))
        return out

    def test_the_fault_the_plan_crossed_the_south_wall(self):
        self.assertTrue(self.crossings(self.old))
        self.assertIsNotNone(self.mesh.first_hit((1203.45, 30.0, 627.9), (1203.45, 30.0, 617.9)), 'a wall there')

    def test_no_plan_through_the_south_wall_and_no_step_through_it(self):
        self.assertEqual(self.crossings(self.nav), [])
        for x in (1199.0, 1203.0, 1215.0, 1230.0):
            self.assertIsNone(L.step_height(self.nav, x, 22.4, 626.0, x, 619.5, self.mesh), x)

    def test_the_two_way_body_keeps_every_cell(self):
        for nav, old in ((self.nav, self.old),):
            a = L._main_scc(L._adjacency(old))
            b = L._main_scc(L._adjacency(nav))
            self.assertGreaterEqual(len(b), len(a))
            self.assertFalse(a - b, 'no cell of the two-way body is lost')


class DataTests(unittest.TestCase):
    def test_the_list_is_what_the_tool_makes(self):
        if NavMap is None:
            self.skipTest('no nav module')
        try:
            import build_walls as BW
        except Exception:
            self.skipTest('no tool')
        with open(BW.PATH) as f:
            d = json.load(f)
        self.assertEqual(d['format'], 1)
        for map_id in (MARKET,):
            self.assertEqual(BW.build(map_id)['steps'], d['maps'][map_id]['steps'], map_id)
        self.assertEqual(len(d['maps']), 12)


if __name__ == '__main__':
    unittest.main()
