"""FTB230 guards: a nav link that is a ledge onto another grid is climbed (link_climbs).

Thin Ice, the house (x 1104 to 1294, z 872 to 1152). On its SEAL side a sloped roof starts 1.1 m
over the ground at z 1152 and rises to the second-story window at (1174 to 1184, 1052 to 1062);
inside, a right-angle staircase leads from the second-story room down to the main floor and the
door at (1294, 872). Player report: players climb onto the roof and get in by the window. The game's
data has all of it: the roof is a floor-change strip of the house's own grid, the window is two
pairs of climb cells, and two links join the ground to the roof's edge at (1174, 1152) and
(1244, 1152). The planner used the links; the body, at the ground's height, kept the ground
that carries on under the roof and walked in under it (route check: stopped at (1152, 18, 1097)).

* a link that is not a ladder, more than a step and no more than a climb apart, is a ledge when
  the step rule would not carry the body onto its far end; a stair's first tread is not one;
* on the link's cell (anywhere on it, looked at on every pass), or on at its own level to where
  the far cell is, with a path that goes on to the far level, the bot climbs onto the far cell;
  with a path that stays on its level, or the switch off, it does not;
* Thin Ice: both roof links are ledges, the dock stair's link is not; the climb ends on the
  roof's edge; from there the step rule's floor follows the roof up to the window, on the
  collision mesh all the way; the SEAL spawn's path to the room goes by the roof and the
  window, and the room's path to the door goes down the inside stair.

The window itself is a hand-made link (runner/links.py, nav/data/links.json). The grid's climb
cells let a path cross the wall anywhere in a 2 m band, the west half of it through the jamb.
The collision mesh has the opening at x 1176 to 1190, sill 93, lintel 117. One link at x 1184,
the four grid steps across the wall closed:

* links.py: the listed link is added both ways and the listed steps are closed both ways, for
  the planner and for straight lines; once per nav; nothing with the switch off, a missing
  file, a broken file or a position with no cell;
* the move goes up to the sill, through the opening and down, and the mesh is clear along it
  for a body's height; no plan crosses the wall line but by the link; out by the window too.
"""
import json
import math
import os
import tempfile
import sys
import types
import unittest

from runner import bot_runner as R  # noqa: F401  (puts work/bots on the path)
from runner import climb as C
from runner import floors as F
from runner import levels as L
from runner import links as LK
from runner import slides as SL
from runner.sight import load_mesh
from brain import switches
from brain.interface import Vec3

NAV_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..', '..', '..', 'nav'))
if NAV_DIR not in sys.path:
    sys.path.insert(0, NAV_DIR)
try:
    from navmap import NavMap
except Exception:
    NavMap = None

ICE = 'poland-winter'
GROUND = (1174.4, 18.9, 1151.6)      # the ground cell under the roof's edge, west link
EDGE_Y = 29.7                        # the roof's edge over it
ROOM = (1184.0, 86.0, 1002.0)        # the second-story room behind the window
OUTSIDE = (1184.4, 83.4, 1061.6)     # the roof cell in front of the opening
INSIDE = (1184.4, 86.0, 1041.6)      # the room cell behind it
SILL, LINTEL = 93.0, 117.0
WALL_Z = (1053.0, 1057.0)
DOOR = (1294.0, 27.0, 862.0)         # outside the main floor's door
SEAL_SPAWN = (924.0, 38.0, 1622.0)


def setUpModule():
    setUpModule.was = {}
    for name in ('link_climbs', 'climb_moves', 'mesh_floors', 'slide_ledges'):
        switches.on(name)
        setUpModule.was[name] = switches._values.get(name, False)
        switches._values[name] = True


def tearDownModule():
    switches._values.update(setUpModule.was)


def bot(nav, pos, path):
    """The parts of a runner bot a move touches. path: brain points (x, y, height) in metres."""
    b = types.SimpleNamespace(nav=nav, pos=pos, alive=True, stick=(40, 0), speed=5.0, wants_fire=True,
                              raised=True, stuck_mark=(1, 2), move=Vec3(1.0, 0.0, 0.0), notes=[], stats={})
    b.link = types.SimpleNamespace(note=b.notes.append)
    b.stat = lambda k, n=1: b.stats.__setitem__(k, b.stats.get(k, 0) + n)
    b.brain = types.SimpleNamespace(nav=types.SimpleNamespace(path=[Vec3(*p) for p in path], index=0))
    return b


class Two(object):
    """Two cells at one place, 10 units apart in height, joined by a link (and a far third)."""

    def __init__(self, dy=10.0, vert=False):
        self.cells = {1: (15.0, 0.0, 5.0), 7: (15.0, dy, 5.0), 9: (95.0, 0.0, 5.0)}
        self.links = {1: [(7, dy, vert)], 7: [(1, -dy, vert)]}

    def node_at(self, x, y, z):
        best = None
        for n, p in self.cells.items():
            if abs(p[0] - x) <= 5.0 and abs(p[2] - z) <= 5.0 and (best is None or abs(p[1] - y) < abs(self.cells[best][1] - y)):
                best = n
        return best

    def pos(self, n):
        return self.cells[n]

    def kind(self, n):
        return 1


UP = [(1.5, 0.5, 4.0), (1.5, 2.5, 4.0)]      # on to a level 4 m up
LEVEL = [(9.5, 0.5, 0.0)]


class LinkTests(unittest.TestCase):
    def test_climbs_onto_the_far_cell_when_the_path_goes_on_to_its_level(self):
        b = bot(Two(), (14.0, 0.0, 5.0), UP)
        self.assertTrue(C.advance(b, 1.0, 0.05))
        self.assertEqual(b.climb['kind'], 'climb')
        self.assertAlmostEqual(b.climb['t1'] - 1.0, C.wire_plan('climb', 0.0, 10.0)['seconds'], places=6)
        now = 1.0
        while b.climb is not None:
            now += 0.05
            C.advance(b, now, 0.05)
        self.assertEqual(b.pos, (15.0, 10.0, 5.0))

    def test_down_the_same_link(self):
        b = bot(Two(), (15.0, 10.0, 5.0), LEVEL)
        self.assertTrue(C.advance(b, 1.0, 0.05))
        self.assertEqual(b.climb['to'], (15.0, 0.0, 5.0))

    def test_not_when_the_path_stays_on_its_level(self):
        b = bot(Two(), (14.0, 0.0, 5.0), LEVEL)
        self.assertFalse(C.advance(b, 1.0, 0.05))

    def test_from_anywhere_on_the_links_cell_and_on_any_pass(self):
        b = bot(Two(), (19.0, 0.0, 1.5), UP)                 # a corner of the cell
        b.ladder_check = 99.0                                # the ladders' own clock does not hold it
        self.assertTrue(C.advance(b, 1.0, 0.05))
        self.assertEqual(b.climb['to'], (15.0, 10.0, 5.0))

    def test_not_away_from_the_links_cell(self):
        b = bot(Two(), (94.0, 0.0, 5.0), UP)
        self.assertFalse(C.advance(b, 1.0, 0.05))

    def test_a_step_or_a_ladder_is_not_a_ledge(self):
        self.assertEqual(C.ledge_links(Two(dy=5.0), 14.0, 0.0, 5.0), [])
        self.assertEqual(C.ledge_links(Two(dy=40.0), 14.0, 0.0, 5.0), [])
        self.assertEqual(C.ledge_links(Two(dy=20.0, vert=True), 14.0, 0.0, 5.0), [])
        self.assertEqual(len(C.ledge_links(Two(dy=20.0), 14.0, 0.0, 5.0)), 1)

    def test_switch_off(self):
        switches._values['link_climbs'] = False
        try:
            b = bot(Two(), (14.0, 0.0, 5.0), UP)
            self.assertFalse(C.advance(b, 1.0, 0.05))
            self.assertEqual(b.pos, (14.0, 0.0, 5.0))
        finally:
            switches._values['link_climbs'] = True


def ice(links=True):
    if NavMap is None:
        return None
    try:
        nav = NavMap.load(ICE)
    except Exception:
        return None
    F.apply(nav)
    SL.apply(nav)
    if links:
        LK.apply(nav)
    return nav


def run(b, now=0.0):
    """Advances a started move to its end; returns the places the body was at and the time."""
    at = [b.pos]
    while b.climb is not None:
        now += 0.05
        C.advance(b, now, 0.05)
        at.append(b.pos)
    return at, now


class Grid(object):
    """A row of cells 10 apart along x at z 5, all at height 0; neighbours left and right."""

    map_id = 'row'

    def __init__(self, n=6):
        self.cells = dict((i, (5.0 + 10.0 * i, 0.0, 5.0)) for i in range(n))
        self.links = {}
        self._comp = 'set'

    def node_at(self, x, y, z):
        for n, p in self.cells.items():
            if abs(p[0] - x) <= 5.0 and abs(p[2] - z) <= 5.0:
                return n
        return None

    def pos(self, n):
        return self.cells[n]

    def kind(self, n):
        return 1

    def neighbors(self, node, use_ladders=True, allow_drops=True):
        return [(m, 10.0) for m in (node - 1, node + 1) if m in self.cells]

    def _walk_line(self, a, b):
        return True

    def _split(self, n):
        return types.SimpleNamespace(base=0, width=len(self.cells)), n, 0


def listed(folder, entry, map_id='row', fmt=1):
    with open(os.path.join(folder, 'links.json'), 'w') as f:
        json.dump({'format': fmt, 'maps': {map_id: {'links': [entry]}}}, f)
    return folder


ENTRY = {'from': [5.0, 0.0, 5.0], 'to': [45.0, 0.0, 5.0], 'kind': 'window', 'top': 9.0,
         'closed': [[15.0, 0.0, 5.0, 25.0, 0.0, 5.0]]}


class ListTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        LK._lists.clear()

    def tearDown(self):
        LK._lists.clear()
        for f in os.listdir(self.dir):
            os.remove(os.path.join(self.dir, f))
        os.rmdir(self.dir)

    def test_the_link_is_added_both_ways_and_the_steps_closed_both_ways(self):
        nav = Grid()
        self.assertEqual(LK.apply(nav, listed(self.dir, ENTRY)), 1)
        self.assertEqual(nav.links[0], [(4, 0.0, False)])
        self.assertEqual(nav.links[4], [(0, 0.0, False)])
        self.assertEqual(nav._link_moves, {(0, 4): ('window', 9.0), (4, 0): ('window', 9.0)})
        self.assertEqual([m for m, _ in nav.neighbors(1)], [0])
        self.assertEqual([m for m, _ in nav.neighbors(2)], [3])
        self.assertEqual([m for m, _ in nav.neighbors(3)], [2, 4])
        self.assertIsNone(nav._comp, 'reachability is worked out again')

    def test_no_straight_line_over_a_closed_step(self):
        nav = Grid()
        LK.apply(nav, listed(self.dir, ENTRY))
        self.assertFalse(nav._walk_line(0, 3))
        self.assertFalse(nav._walk_line(3, 0))
        self.assertTrue(nav._walk_line(2, 5))
        self.assertTrue(nav._walk_line(0, 1))

    def test_once_per_nav(self):
        nav = Grid()
        folder = listed(self.dir, ENTRY)
        self.assertEqual(LK.apply(nav, folder), 1)
        wrapped = nav.neighbors
        self.assertEqual(LK.apply(nav, folder), 1)
        self.assertIs(nav.neighbors, wrapped)
        self.assertEqual(len(nav.links[0]), 1)

    def test_the_move_goes_up_to_the_sill_across_and_down(self):
        nav = Grid()
        LK.apply(nav, listed(self.dir, ENTRY))
        self.assertEqual(C.made_links(nav, 6.0, 0.0, 5.0), [(4, (45.0, 0.0, 5.0), 'window', 9.0)])
        self.assertEqual(C.made_links(nav, 16.0, 0.0, 5.0), [])
        b = bot(nav, (6.0, 0.0, 5.0), [(4.5, 0.5, 0.0), (5.5, 0.5, 0.0)])
        self.assertTrue(C.advance(b, 1.0, 0.05))
        self.assertEqual(b.climb['kind'], 'window')
        at, _ = run(b, 1.0)
        self.assertEqual(b.pos, (45.0, 0.0, 5.0))
        self.assertAlmostEqual(max(p[1] for p in at), 9.0, places=6)
        for p in at:
            if 10.0 < p[0] < 40.0:
                self.assertGreater(p[1], 8.0, 'at the sill all the way across')

    def test_not_through_it_when_the_path_does_not_go_on_beyond_it(self):
        nav = Grid()
        LK.apply(nav, listed(self.dir, ENTRY))
        b = bot(nav, (6.0, 0.0, 5.0), [(0.5, 2.5, 0.0)])
        self.assertFalse(C.advance(b, 1.0, 0.05))

    def test_switch_off(self):
        switches._values['link_climbs'] = False
        try:
            nav = Grid()
            self.assertEqual(LK.apply(nav, listed(self.dir, ENTRY)), 0)
            self.assertEqual(nav.links, {})
            self.assertEqual([m for m, _ in nav.neighbors(1)], [0, 2])
        finally:
            switches._values['link_climbs'] = True

    def test_a_missing_or_a_broken_list_changes_nothing(self):
        nav = Grid()
        self.assertEqual(LK.apply(nav, self.dir), 0)                    # no file
        LK._lists.clear()
        with open(os.path.join(self.dir, 'links.json'), 'w') as f:
            f.write('{"format": 1, "maps": {"row": {"links": [{"from": [1, 2]')
        nav = Grid()
        self.assertEqual(LK.apply(nav, self.dir), 0)
        LK._lists.clear()
        nav = Grid()
        self.assertEqual(LK.apply(nav, listed(self.dir, ENTRY, fmt=2)), 0)
        LK._lists.clear()
        nav = Grid()
        self.assertEqual(LK.apply(nav, listed(self.dir, ENTRY, map_id='other')), 0)
        self.assertEqual(nav.links, {})
        self.assertEqual([m for m, _ in nav.neighbors(1)], [0, 2])

    def test_an_entry_with_a_place_that_has_no_cell_is_left_out_whole(self):
        nav = Grid()
        bad = dict(ENTRY, closed=[[15.0, 0.0, 5.0, 525.0, 0.0, 5.0]])
        self.assertEqual(LK.apply(nav, listed(self.dir, bad)), 0)
        self.assertEqual(nav.links, {})
        LK._lists.clear()
        nav = Grid()
        high = dict(ENTRY, to=[45.0, 30.0, 5.0])
        self.assertEqual(LK.apply(nav, listed(self.dir, high)), 0, 'no cell at that height')


@unittest.skipIf(ice() is None, 'no Thin Ice nav')
class ThinIceRoof(unittest.TestCase):
    def test_the_roof_links_are_ledges_and_the_dock_stair_is_not(self):
        nav = ice()
        west = C.ledge_links(nav, *GROUND)
        self.assertEqual(len(west), 1)
        self.assertAlmostEqual(west[0][1][1], EDGE_Y, delta=1.0)
        self.assertAlmostEqual(west[0][1][0], GROUND[0], delta=1.0)
        east = nav.pos(nav.node_at(1234.0, 18.0, 1162.0))
        got = C.ledge_links(nav, *east)
        self.assertEqual(len(got), 1)
        self.assertAlmostEqual(got[0][1][1], EDGE_Y, delta=1.0)
        dock = nav.pos(nav.node_at(924.0, 4.0, 32.0))
        self.assertTrue(any(not vert and abs(dy) > C.STEP for _, dy, vert in nav.links[nav.node_at(*dock)]))
        self.assertEqual(C.ledge_links(nav, *dock), [], 'the first tread of the dock stair is walked')

    def test_the_old_body_stayed_on_the_ground_under_the_roof(self):
        nav = ice()
        h = L.floor_at(nav, GROUND[0], GROUND[1], GROUND[2] - 20.0)
        self.assertIsNotNone(h, 'the ground carries on under the roof')
        self.assertLess(h, 22.0)
        switches._values['link_climbs'] = False
        try:
            b = bot(nav, GROUND, [(117.4, 107.2, 7.8), (118.4, 100.2, 8.6)])
            self.assertFalse(C.advance(b, 0.0, 0.05), 'the fault this guards')
        finally:
            switches._values['link_climbs'] = True

    def test_the_east_link_from_under_the_roofs_edge(self):
        """Its two cells are diagonal neighbours: the body passes the ground cell's corner and
        is under the roof's edge, at the ground's height, when the path turns up the roof
        (route check before this: stopped at (1241, 17, 1151))."""
        nav = ice()
        b = bot(nav, (1241.0, 17.5, 1151.0), [(124.4, 113.2, 5.4), (124.4, 110.2, 6.6)])
        self.assertTrue(C.advance(b, 0.0, 0.05))
        self.assertEqual(b.climb['kind'], 'climb')
        run(b)
        self.assertAlmostEqual(b.pos[0], 1244.4, delta=0.5)
        self.assertAlmostEqual(b.pos[1], EDGE_Y, delta=1.0)
        self.assertAlmostEqual(b.pos[2], 1151.6, delta=0.5)
        level = bot(nav, (1241.0, 17.5, 1151.0), [(124.4, 109.2, 1.8), (124.4, 105.2, 1.8)])
        self.assertFalse(C.advance(level, 0.0, 0.05), 'on under the roof when the path stays on the ground')

    def test_onto_the_roof_and_up_it_to_the_window(self):
        nav, mesh = ice(), load_mesh(ICE)
        if mesh is None:
            self.skipTest('no collision mesh')
        b = bot(nav, GROUND, [(117.4, 107.2, 7.8), (118.4, 100.2, 8.6)])
        self.assertTrue(C.advance(b, 0.0, 0.05))
        self.assertEqual(b.climb['kind'], 'climb')
        _, now = run(b)
        self.assertLess(now, 1.6)
        x, y, z = b.pos
        self.assertAlmostEqual(y, EDGE_Y, delta=1.0)
        # the step rule's floor from the roof's edge: up the roof, then across to the opening
        legs = [(x, 1071.6), (OUTSIDE[0], OUTSIDE[2])]
        for tx, tz in legs:
            far = math.hypot(tx - x, tz - z)
            for i in range(1, int(far / 2.0) + 2):
                k = min(1.0, i * 2.0 / far)
                px, pz = x + (tx - x) * k, z + (tz - z) * k
                h = L.floor_at(nav, px, y, pz)
                self.assertIsNotNone(h, 'a floor within a step at (%.0f, %.0f) from height %.1f' % (px, pz, y))
                self.assertGreaterEqual(h, y - 3.0, 'never back down to the ground under the roof')
                g = mesh.ground_y(px, pz, h + 10.0, reach=3.0, depth=30.0)
                self.assertTrue(g is not None and abs(g - h) <= 6.5, ('on the mesh', (px, h, pz), g))
                y = h
            x, z = tx, tz
        self.assertAlmostEqual(y, OUTSIDE[1], delta=3.0)

    def test_the_opening_is_where_the_link_is_and_not_where_the_grid_crossed(self):
        mesh = load_mesh(ICE)
        if mesh is None:
            self.skipTest('no collision mesh')
        z0, z1 = OUTSIDE[2], INSIDE[2]
        for y in (SILL + 2.0, SILL + 10.0, SILL + 20.0):
            self.assertIsNone(mesh.first_hit((OUTSIDE[0], y, z0), (INSIDE[0], y, z1)), 'open at %.0f' % y)
        hit = mesh.first_hit((OUTSIDE[0], SILL - 3.0, z0), (INSIDE[0], SILL - 3.0, z1))
        self.assertIsNotNone(hit, 'the wall under the sill')
        self.assertTrue(WALL_Z[0] - 1.0 <= hit[1][2] <= WALL_Z[1] + 1.0, hit)
        self.assertIsNotNone(mesh.first_hit((OUTSIDE[0], LINTEL + 3.0, z0), (INSIDE[0], LINTEL + 3.0, z1)),
                             'the wall over the lintel')
        for y in (SILL + 2.0, SILL + 10.0, SILL + 20.0):
            self.assertIsNotNone(mesh.first_hit((1174.4, y, z0), (1174.4, y, z1)),
                                 'the jamb, where the grid has its other pair of climb cells')

    def test_in_by_the_window_and_out_by_it(self):
        nav, mesh = ice(), load_mesh(ICE)
        if mesh is None:
            self.skipTest('no collision mesh')
        self.assertEqual(nav._links_applied, 1)
        got = C.made_links(nav, *OUTSIDE)
        self.assertEqual(len(got), 1)
        self.assertEqual(got[0][2:], ('window', SILL))
        for a, b_, path in ((OUTSIDE, INSIDE, [(118.4, 104.2, 8.6), (118.4, 100.2, 8.6)]),
                            (INSIDE, OUTSIDE, [(118.4, 106.2, 8.3), (118.4, 109.2, 6.5)])):
            b = bot(nav, a, path)
            self.assertTrue(C.advance(b, 0.0, 0.05), (a, b_))
            self.assertEqual(b.climb['kind'], 'window')
            at, now = run(b)
            self.assertLess(now, 2.5)
            self.assertAlmostEqual(b.pos[0], b_[0], delta=0.5)
            self.assertAlmostEqual(b.pos[1], b_[1], delta=1.0)
            self.assertAlmostEqual(b.pos[2], b_[2], delta=0.5)
            for p, q in zip(at, at[1:]):
                if WALL_Z[0] - 2.0 <= min(p[2], q[2]) and max(p[2], q[2]) <= WALL_Z[1] + 2.0:
                    self.assertGreaterEqual(min(p[1], q[1]), SILL - 0.01, 'over the sill at the wall')
                for up in (1.0, 12.0):
                    if p != q and min(p[1], q[1]) >= SILL - 0.01:
                        self.assertIsNone(mesh.first_hit((p[0], p[1] + up, p[2]), (q[0], q[1] + up, q[2])),
                                          ('clear of the mesh', p, q, up))

    def test_no_plan_crosses_the_wall_but_by_the_link(self):
        nav = ice()
        seal, room = nav.nearest_node(*SEAL_SPAWN), nav.nearest_node(*ROOM)
        out, ins = nav.node_at(*OUTSIDE), nav.node_at(*INSIDE)
        mid = (WALL_Z[0] + WALL_Z[1]) / 2.0
        for a, b_ in ((seal, room), (room, seal)):
            plan = nav.find_path_nodes(a, b_, True, True)
            self.assertIsNotNone(plan)
            cross = [(p, q) for p, q in zip(plan, plan[1:])
                     if nav.pos(p)[1] > 70.0 and nav.pos(q)[1] > 70.0 and 1100.0 < nav.pos(p)[0] < 1300.0
                     and (nav.pos(p)[2] - mid) * (nav.pos(q)[2] - mid) < 0.0]
            self.assertEqual([set(c) for c in cross], [{out, ins}], [(nav.pos(p), nav.pos(q)) for p, q in cross])
            corners = nav.smooth(plan)
            for p, q in zip(corners, corners[1:]):
                pp, pq = nav.pos(p), nav.pos(q)
                if pp[1] > 70.0 and pq[1] > 70.0 and (pp[2] - mid) * (pq[2] - mid) < 0.0:
                    self.assertEqual({p, q}, {out, ins}, ('a straight line through the wall', pp, pq))

    def test_without_the_link_the_grid_crossed_the_wall_at_the_jamb_too(self):
        nav = ice(links=False)
        west = nav.node_at(1174.4, 83.4, 1061.6)
        self.assertTrue(any(nav.pos(m)[2] < WALL_Z[0] for m, _ in nav.neighbors(west)), 'the fault this guards')
        self.assertFalse(any(nav.pos(m)[2] < WALL_Z[0] for m, _ in ice().neighbors(west)))

    def test_paths_by_the_roof_and_down_the_inside_stair(self):
        nav = ice()
        seal, room, door = nav.nearest_node(*SEAL_SPAWN), nav.nearest_node(*ROOM), nav.nearest_node(*DOOR)
        edge = nav.node_at(GROUND[0], EDGE_Y, GROUND[2])
        up = nav.find_path_nodes(seal, room, True, True)
        self.assertIsNotNone(up)
        self.assertLess(nav.path_length([nav.pos(n) for n in up]), 900.0)
        self.assertTrue(nav.node_at(*GROUND) in up or nav.node_at(1234.0, 18.0, 1162.0) in up, 'by a roof link')
        self.assertTrue(edge in up or nav.node_at(1244.0, EDGE_Y, 1152.0) in up)
        self.assertIn(nav.node_at(*OUTSIDE), up)
        self.assertIn(nav.node_at(*INSIDE), up)
        down = nav.find_path_nodes(room, door, True, True)
        self.assertIsNotNone(down)
        self.assertLess(nav.path_length([nav.pos(n) for n in down]), 400.0)
        stair = [nav.pos(n) for n in down if nav.kind(n) == 7]
        self.assertGreaterEqual(len(stair), 8)
        self.assertGreater(max(p[0] for p in stair) - min(p[0] for p in stair), 40.0, 'one leg along x')
        self.assertGreater(max(p[2] for p in stair) - min(p[2] for p in stair), 30.0, 'one leg along z')
        for p, q in zip(down, down[1:]):
            self.assertLessEqual(abs(nav.pos(q)[1] - nav.pos(p)[1]), 12.5, (nav.pos(p), nav.pos(q)))


if __name__ == '__main__':
    unittest.main()
