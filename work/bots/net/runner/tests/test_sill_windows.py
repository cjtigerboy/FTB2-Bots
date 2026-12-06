"""FTB232 guards: a window that is climb cells of the grid is crossed by the move (sill_windows).

Silent Canyon, the building by the SEAL side (walls x -40 to -38 on the east, z 581.7 to 583.7 on
the north). Its three windows are climb cells of the game's grid, (-43, 469) and (-43, 479),
(-43, 549) and (-43, 559), (-83 to -63, 579), stored 0.4 m over the ground outside: a plain step
for the planner and for the body's floor rule. The cells reach to the wall's outer face, the
body's clutter test is not made for a climb cell, and so a body walked in through the wall
anywhere along such a cell; the way back out was refused at the sill, which the centre line
between the two cells meets at knee height. Cloud run of 2026-11-17: a bot stood in the wall
slab at (-39, -14, 464) for 232 s, and every route out of the building by that window failed.

* links.py: a link may join two neighbour cells and close their own step; the planner keeps
  the step, the straight lines leave it out; an entry with a switch of its own is left out
  with that switch off; "through" is kept per link, both ways;
* links.step_closed: the body's step over a closed step is refused both ways, not a step inside
  one cell, not with the switch off; levels.step_height asks it;
* climb.py: a link with "through" is crossed on the line through that place along the cells'
  axis: in front of the opening while rising, straight through, landing on the line;
* Silent Canyon: the three openings are where the links cross and the wall stands beside them;
  with the switch off the body walks in through the wall and is refused on the way out (the
  fault); with it on no step crosses the wall line, in or out, and from the place in the wall
  the move takes the body out; the moves stay in the openings, over the sill, clear of the
  mesh; plans from the building's floor to the map's far side go by a link and no straight
  line crosses a wall.
"""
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

CANYON = 'poppy-field'
SILL, LINTEL = -7.1, 7.8
GROUND, FLOOR = -18.2, -16.2
# (inside cell, outside cell, the opening's middle, the opening along the wall, the wall across)
SOUTH_A = ((-43.3, -14.5, 468.9), (-33.3, -18.2, 468.9))
SOUTH_B = ((-43.3, -14.5, 478.9), (-33.3, -18.2, 478.9))
NORTH = ((-43.3, -12.6, 558.9), (-33.3, -18.2, 558.9))
TOP = ((-73.3, -12.6, 578.9), (-73.3, -18.2, 588.9))
EAST_WALL = (-40.3, -37.5)           # with the sill's two lips
NORTH_WALL = (581.1, 583.7)
OPEN_SOUTH = (468.1, 479.7)          # along z
OPEN_NORTH = (550.8, 564.0)
OPEN_TOP = (-79.4, -64.4)            # along x
IN_THE_WALL = (-39.0, -14.5, 464.0)  # where the bot of the cloud run stood
FAR = ((327.0, -1.0, 0.0), (237.0, -21.0, 0.0), (287.0, 199.0, 0.0))
INSIDE_FLOOR = (-63.3, -16.2, 498.9)
NAMES = ('link_climbs', 'sill_windows', 'climb_moves', 'mesh_floors', 'slide_ledges', 'mesh_steps')


def setUpModule():
    setUpModule.was = {}
    for name in NAMES:
        switches.on(name)
        setUpModule.was[name] = switches._values.get(name, False)
        switches._values[name] = True


def tearDownModule():
    switches._values.update(setUpModule.was)
    LK._lists.clear()


def bot(nav, pos, path):
    """The parts of a runner bot a move touches. path: brain points (x, y, height) in metres."""
    b = types.SimpleNamespace(nav=nav, pos=pos, alive=True, stick=(40, 0), speed=5.0, wants_fire=True,
                              raised=True, stuck_mark=(1, 2), move=Vec3(1.0, 0.0, 0.0), notes=[], stats={})
    b.link = types.SimpleNamespace(note=b.notes.append)
    b.stat = lambda k, n=1: b.stats.__setitem__(k, b.stats.get(k, 0) + n)
    b.brain = types.SimpleNamespace(nav=types.SimpleNamespace(path=[Vec3(*p) for p in path], index=0))
    return b


def run(b, now=0.0):
    """Advances a started move to its end; returns the places the body was at and the time."""
    at = [b.pos]
    while b.climb is not None:
        now += 0.02
        C.advance(b, now, 0.02)
        at.append(b.pos)
    return at, now


def beyond(a, b, far=30.0):
    """A brain path that goes on from a through b: b itself and a point far beyond it."""
    ux, uz = b[0] - a[0], b[2] - a[2]
    n = (ux * ux + uz * uz) ** 0.5
    return [(b[0] / 10.0, b[2] / 10.0, b[1] / 10.0),
            ((b[0] + ux / n * far) / 10.0, (b[2] + uz / n * far) / 10.0, b[1] / 10.0)]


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


def listed(folder, entry, map_id='row'):
    with open(os.path.join(folder, 'links.json'), 'w') as f:
        json.dump({'format': 1, 'maps': {map_id: {'links': [entry]}}}, f)
    return folder


# cells 2 and 3 are the two sides of a wall at x 30: a link between them, their own step closed
ENTRY = {'from': [25.0, 0.0, 5.0], 'to': [35.0, 0.0, 5.0], 'kind': 'window', 'top': 9.0,
         'switch': 'sill_windows', 'through': [30.0, 8.0],
         'closed': [[25.0, 0.0, 5.0, 35.0, 0.0, 5.0]]}


class ListTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        LK._lists.clear()

    def tearDown(self):
        LK._lists.clear()
        switches._values['sill_windows'] = True
        for f in os.listdir(self.dir):
            os.remove(os.path.join(self.dir, f))
        os.rmdir(self.dir)

    def test_a_link_between_neighbours_stays_a_planned_step_and_no_straight_line(self):
        nav = Grid()
        self.assertEqual(LK.apply(nav, listed(self.dir, ENTRY)), 1)
        self.assertEqual([m for m, _ in nav.neighbors(2)], [1, 3])
        self.assertEqual([m for m, _ in nav.neighbors(3)], [2, 4])
        self.assertEqual(nav._link_moves, {(2, 3): ('window', 9.0), (3, 2): ('window', 9.0)})
        self.assertEqual(nav._link_through, {(2, 3): (30.0, 8.0), (3, 2): (30.0, 8.0)})
        self.assertFalse(nav._walk_line(1, 4))
        self.assertFalse(nav._walk_line(4, 0))
        self.assertTrue(nav._walk_line(0, 2))
        self.assertTrue(nav._walk_line(3, 5))

    def test_a_closed_step_that_is_not_the_link_is_still_left_out_of_the_plan(self):
        nav = Grid()
        entry = dict(ENTRY, closed=ENTRY['closed'] + [[35.0, 0.0, 5.0, 45.0, 0.0, 5.0]])
        LK.apply(nav, listed(self.dir, entry))
        self.assertEqual([m for m, _ in nav.neighbors(3)], [2])
        self.assertEqual([m for m, _ in nav.neighbors(4)], [5])

    def test_the_body_does_not_step_over_a_closed_step(self):
        nav = Grid()
        LK.apply(nav, listed(self.dir, ENTRY))
        self.assertTrue(LK.step_closed(nav, 29.0, 0.0, 5.0, 31.0, 5.0))
        self.assertTrue(LK.step_closed(nav, 31.0, 0.0, 5.0, 29.0, 5.0))
        self.assertFalse(LK.step_closed(nav, 26.0, 0.0, 5.0, 29.0, 5.0), 'inside one cell')
        self.assertFalse(LK.step_closed(nav, 19.0, 0.0, 5.0, 21.0, 5.0), 'a step nothing closes')
        self.assertFalse(LK.step_closed(nav, 29.0, 0.0, 5.0, 31.0, 95.0), 'off the cells')
        self.assertFalse(LK.step_closed(Grid(), 29.0, 0.0, 5.0, 31.0, 5.0), 'a nav without links')

    def test_an_entry_with_its_own_switch_off_is_left_out(self):
        switches._values['sill_windows'] = False
        nav = Grid()
        self.assertEqual(LK.apply(nav, listed(self.dir, ENTRY)), 0)
        self.assertEqual(nav.links, {})
        self.assertFalse(nav._walk_line(1, 4) is False)
        self.assertFalse(LK.step_closed(nav, 29.0, 0.0, 5.0, 31.0, 5.0))

    def test_the_bodys_rule_is_off_with_the_switch(self):
        nav = Grid()
        LK.apply(nav, listed(self.dir, ENTRY))
        switches._values['sill_windows'] = False
        self.assertFalse(LK.step_closed(nav, 29.0, 0.0, 5.0, 31.0, 5.0))

    def test_an_entry_without_a_switch_or_a_place_reads_as_before(self):
        nav = Grid()
        entry = {k: v for k, v in ENTRY.items() if k not in ('switch', 'through')}
        self.assertEqual(LK.apply(nav, listed(self.dir, entry)), 1)
        self.assertEqual(nav._link_through, {})
        b = bot(nav, (24.0, 0.0, 3.0), [(3.5, 0.5, 0.0), (5.5, 0.5, 0.0)])
        self.assertTrue(C.advance(b, 0.0, 0.02))
        self.assertNotIn('via', b.climb)
        run(b)
        self.assertEqual(b.pos, (35.0, 0.0, 5.0))

    def test_the_move_goes_in_front_of_the_opening_then_straight_through(self):
        nav = Grid()
        LK.apply(nav, listed(self.dir, ENTRY))
        for start, end in (((22.0, 0.0, 2.0), (35.0, 0.0, 8.0)), ((38.0, 0.0, 9.0), (25.0, 0.0, 8.0))):
            b = bot(nav, start, [(end[0] / 10.0, 0.5, 0.0), ((end[0] + (end[0] - 30.0) * 4) / 10.0, 0.5, 0.0)])
            self.assertTrue(C.advance(b, 0.0, 0.02), start)
            self.assertEqual(b.climb['via'], (start[0], 8.0))
            at, _ = run(b)
            self.assertEqual(b.pos, end, 'lands on the line through the place')
            self.assertAlmostEqual(max(p[1] for p in at), 9.0, places=6)
            for p in at:
                if abs(p[0] - start[0]) > 0.01:
                    self.assertAlmostEqual(p[2], 8.0, places=6, msg='on the line once it goes across')
                if 27.0 < p[0] < 33.0:
                    self.assertGreater(p[1], 8.9, 'at the sill over the wall')

    def test_step_height_asks_it(self):
        nav = Grid()
        LK.apply(nav, listed(self.dir, ENTRY))
        nav.grids = ()
        was = L.floor_at
        L.floor_at = lambda nav, x, y, z: 0.0
        try:
            self.assertIsNone(L.step_height(nav, 29.0, 0.0, 5.0, 31.0, 5.0))
            self.assertEqual(L.step_height(nav, 19.0, 0.0, 5.0, 21.0, 5.0), 0.0)
            switches._values['sill_windows'] = False
            self.assertEqual(L.step_height(nav, 29.0, 0.0, 5.0, 31.0, 5.0), 0.0)
        finally:
            L.floor_at = was


def canyon(windows=True):
    if NavMap is None:
        return None
    was = switches._values.get('sill_windows')
    switches._values['sill_windows'] = bool(windows)
    LK._lists.clear()
    try:
        nav = NavMap.load(CANYON)
        F.apply(nav)
        SL.apply(nav)
        LK.apply(nav)
    except Exception:
        nav = None
    finally:
        switches._values['sill_windows'] = was
    return nav


def wall_steps():
    """Steps of 2.5 units across the three walls at every 2 units along a window's cells:
    [(outside point, inside point)] at the ground's and the floor's height."""
    out = []
    for z in range(465, 484, 2):
        out.append(((-37.0, GROUND, float(z)), (-40.5, -14.5, float(z))))
    for z in range(545, 564, 2):
        out.append(((-37.0, GROUND, float(z)), (-40.5, -14.5, float(z))))
    for x in range(-87, -58, 2):
        out.append(((float(x), GROUND, 585.0), (float(x), -14.5, 581.0)))
    return out


class SilentCanyon(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.nav = canyon()
        cls.old = canyon(windows=False)
        cls.mesh = load_mesh(CANYON) if cls.nav is not None else None

    def setUp(self):
        if self.nav is None or self.mesh is None:
            self.skipTest('no map data')

    def test_the_four_links_are_in(self):
        self.assertEqual(self.nav._links_applied, 4)
        self.assertEqual(self.old._links_applied, 0)
        for a, b_ in (SOUTH_A, SOUTH_B, NORTH, TOP):
            got = C.made_links(self.nav, *a)
            self.assertEqual([(g[1], g[2]) for g in got], [(self.nav.pos(self.nav.node_at(*b_)), 'window')], a)
            self.assertAlmostEqual(got[0][3], SILL, delta=0.11)
            self.assertEqual(self.nav.kind(self.nav.node_at(*a)), 6, 'a climb cell of the game')

    def test_the_openings_are_where_the_links_cross(self):
        m = self.mesh
        for z, lo, hi in ((474.0,) + OPEN_SOUTH, (557.4,) + OPEN_NORTH):
            for y in (SILL + 1.0, SILL + 7.0, LINTEL - 1.0):
                self.assertIsNone(m.first_hit((-46.0, y, z), (-32.0, y, z)), ('open', z, y))
                self.assertIsNotNone(m.first_hit((-46.0, y, lo - 3.0), (-32.0, y, lo - 3.0)), ('the jamb', lo, y))
                self.assertIsNotNone(m.first_hit((-46.0, y, hi + 3.0), (-32.0, y, hi + 3.0)), ('the jamb', hi, y))
            for y in (SILL - 1.5, LINTEL + 1.5):
                hit = m.first_hit((-46.0, y, z), (-32.0, y, z))
                self.assertIsNotNone(hit, ('the sill and the lintel', z, y))
                self.assertTrue(EAST_WALL[0] - 0.2 <= hit[1][0] <= EAST_WALL[1] + 0.2, hit)
        x = -71.9
        for y in (SILL + 1.0, SILL + 7.0, LINTEL - 1.0):
            self.assertIsNone(m.first_hit((x, y, 576.0), (x, y, 590.0)), ('open', y))
            self.assertIsNotNone(m.first_hit((OPEN_TOP[0] - 3.0, y, 576.0), (OPEN_TOP[0] - 3.0, y, 590.0)))
            self.assertIsNotNone(m.first_hit((OPEN_TOP[1] + 3.0, y, 576.0), (OPEN_TOP[1] + 3.0, y, 590.0)))
        for y in (SILL - 1.5, LINTEL + 1.5):
            self.assertIsNotNone(m.first_hit((x, y, 576.0), (x, y, 590.0)), ('the sill and the lintel', y))

    def test_the_fault_the_old_body_walked_in_through_the_wall_and_not_back_out(self):
        nav, m = self.old, self.mesh
        was = switches._values.get('sweep_steps')
        switches._values['sweep_steps'] = False      # as the fault was seen (FTB233 turned the step test along the move on)
        try:
            self.assertIsNotNone(L.step_height(nav, -37.5, GROUND, 464.0, -40.0, 464.0, m), 'in through the wall')
            self.assertIsNotNone(m.first_hit((-37.5, GROUND + 6.0, 464.0), (-41.0, GROUND + 6.0, 464.0)), 'a wall there')
            self.assertIsNone(L.step_height(nav, -40.0, -14.5, 464.0, -37.5, 464.0, m), 'and refused on the way out')
            self.assertIsNone(L.step_height(nav, -40.0, -14.5, 469.0, -37.5, 469.0, m), 'at the opening too')
        finally:
            switches._values['sweep_steps'] = was

    def test_no_step_crosses_a_window_wall(self):
        nav, m = self.nav, self.mesh
        for out, ins in wall_steps():
            self.assertIsNone(L.step_height(nav, out[0], out[1], out[2], ins[0], ins[2], m), ('in', out))
            self.assertIsNone(L.step_height(nav, ins[0], ins[1], ins[2], out[0], out[2], m), ('out', ins))
        # the corners, where a step goes from a window's cell to the cell diagonally outside
        for a, b_ in (((-38.5, -14.5, 464.5), (-38.0, GROUND, 463.5)), ((-38.5, -14.5, 483.5), (-38.0, GROUND, 484.2)),
                      ((-38.5, -14.5, 544.2), (-38.0, GROUND, 543.5)), ((-38.5, -14.5, 563.5), (-38.0, GROUND, 564.2))):
            self.assertIsNone(L.step_height(nav, a[0], a[1], a[2], b_[0], b_[2], m), a)
            self.assertIsNone(L.step_height(nav, b_[0], b_[1], b_[2], a[0], a[2], m), b_)

    def test_the_door_and_the_floor_are_walked_as_before(self):
        nav, old, m = self.nav, self.old, self.mesh
        for a, b_ in (((-46.0, FLOOR, 529.0), (-43.5, 529.0)), ((-43.5, FLOOR, 529.0), (-41.0, 529.0)),
                      ((-36.0, GROUND, 529.0), (-38.5, 529.0)), ((-50.0, FLOOR, 469.0), (-47.5, 469.0)),
                      ((-45.0, -14.5, 469.0), (-45.0, 472.5)), ((-30.0, GROUND, 469.0), (-32.5, 469.0))):
            self.assertEqual(L.step_height(nav, a[0], a[1], a[2], b_[0], b_[1], m),
                             L.step_height(old, a[0], a[1], a[2], b_[0], b_[1], m), (a, b_))

    def test_out_of_the_wall_by_the_move(self):
        nav = self.nav
        b = bot(nav, IN_THE_WALL, beyond(SOUTH_A[0], SOUTH_A[1]))
        self.assertTrue(C.advance(b, 0.0, 0.02), 'the place is on the link\'s cell')
        self.assertEqual(b.climb['kind'], 'window')
        run(b)
        self.assertAlmostEqual(b.pos[0], -33.3, delta=0.05)
        self.assertAlmostEqual(b.pos[1], GROUND, delta=0.05)
        self.assertAlmostEqual(b.pos[2], 474.0, delta=0.05)

    def test_the_moves_stay_in_the_openings_over_the_sill_and_clear_of_the_mesh(self):
        nav, m = self.nav, self.mesh
        east = ((SOUTH_A, OPEN_SOUTH, 474.0), (SOUTH_B, OPEN_SOUTH, 474.0), (NORTH, OPEN_NORTH, 557.4))
        for (ins, out), (lo, hi), mid in east:
            for a, b_ in ((ins, out), (out, ins)):
                for off in ((0.0, 0.0), (-4.0, 4.0), (-4.0, -4.0), (0.0, 4.5), (1.5, -4.0)):
                    sx = a[0] + (off[0] if a is ins else -off[0])
                    start = (sx, a[1], a[2] + off[1])
                    b = bot(nav, start, beyond(a, b_))
                    self.assertTrue(C.advance(b, 0.0, 0.02), (start, b_))
                    at, now = run(b)
                    self.assertLess(now, 2.5)
                    self.assertAlmostEqual(b.pos[0], b_[0], delta=0.05)
                    self.assertAlmostEqual(b.pos[2], mid, delta=0.05)
                    self.assertAlmostEqual(b.pos[1], b_[1], delta=0.05)
                    for p, q in zip(at, at[1:]):
                        if max(p[0], q[0]) >= EAST_WALL[0] - 1.0 and min(p[0], q[0]) <= EAST_WALL[1] + 1.0:
                            self.assertGreaterEqual(min(p[1], q[1]), SILL - 0.11, ('over the sill', p, q))
                        if max(p[0], q[0]) >= EAST_WALL[0] and min(p[0], q[0]) <= EAST_WALL[1]:
                            for v in (p, q):
                                self.assertTrue(lo + 2.5 <= v[2] <= hi - 2.5, ('a body\'s half width in the opening', v))
                        if p != q and min(p[1], q[1]) >= SILL - 0.11:
                            for up in (1.0, 12.0):
                                self.assertIsNone(m.first_hit((p[0], p[1] + up, p[2]), (q[0], q[1] + up, q[2])),
                                                  ('clear of the mesh', p, q, up))
        ins, out = TOP
        for a, b_ in ((ins, out), (out, ins)):
            for off in (0.0, -4.0, 4.0):
                start = (a[0] + off, a[1], a[2])
                b = bot(nav, start, beyond(a, b_))
                self.assertTrue(C.advance(b, 0.0, 0.02), (start, b_))
                at, _ = run(b)
                self.assertAlmostEqual(b.pos[0], -71.9, delta=0.05)
                self.assertAlmostEqual(b.pos[2], b_[2], delta=0.05)
                for p, q in zip(at, at[1:]):
                    if max(p[2], q[2]) >= NORTH_WALL[0] - 1.0 and min(p[2], q[2]) <= NORTH_WALL[1] + 1.0:
                        self.assertGreaterEqual(min(p[1], q[1]), SILL - 0.11, ('over the sill', p, q))
                    if max(p[2], q[2]) >= NORTH_WALL[0] and min(p[2], q[2]) <= NORTH_WALL[1]:
                        for v in (p, q):
                            self.assertTrue(OPEN_TOP[0] + 2.5 <= v[0] <= OPEN_TOP[1] - 2.5, v)
                    if p != q and min(p[1], q[1]) >= SILL - 0.11:
                        for up in (1.0, 12.0):
                            self.assertIsNone(m.first_hit((p[0], p[1] + up, p[2]), (q[0], q[1] + up, q[2])),
                                              ('clear of the mesh', p, q, up))

    def test_not_through_a_window_when_the_path_stays_inside(self):
        b = bot(self.nav, SOUTH_A[0], [(-6.3, 46.9, -1.6), (-6.3, 49.9, -1.6)])
        self.assertFalse(C.advance(b, 0.0, 0.02))

    def test_plans_out_of_the_building_go_by_a_link_and_no_line_crosses_a_wall(self):
        nav = self.nav
        pairs = set()
        for e in ((SOUTH_A, SOUTH_B, NORTH, TOP)):
            a, b_ = nav.node_at(*e[0]), nav.node_at(*e[1])
            pairs.update(((a, b_), (b_, a)))
        closed = nav._link_closed
        start = nav.nearest_node(*INSIDE_FLOOR)
        for far in FAR:
            goal = nav.nearest_node(*far)
            for a, b_ in ((start, goal), (goal, start)):
                plan = nav.find_path_nodes(a, b_, True, True)
                self.assertIsNotNone(plan, far)
                over = [(p, q) for p, q in zip(plan, plan[1:]) if (p, q) in closed]
                self.assertEqual(len(over), 1, 'the south window is the short way')
                self.assertIn(over[0], pairs)
                corners = nav.smooth(plan)
                self.assertTrue(any((p, q) in pairs for p, q in zip(corners, corners[1:])),
                                'both ends of the link are corners of the path')
                for p, q in zip(corners, corners[1:]):
                    if (p, q) not in pairs:
                        self.assertFalse(SL._line_enters(nav, p, q, closed), (nav.pos(p), nav.pos(q)))


if __name__ == '__main__':
    unittest.main()
