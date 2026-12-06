"""FTB146 guards: ground a soldier comes down and cannot go up (slide_ledges).

Rockslide, the rock arch. From the SEAL side a rock walkway (x 1389, z 969 to 859) leads up to a
little wall (marked climb cells at 1379 to 1389, 849 to 859; 1.65 m) with a platform at 11 above
it. West of the platform the ground falls under the arch to -27, toward the Mercenary side, at
41 to 64 degrees: a slide. SEALs climb the wall and slide down; nobody walks up the slide
(Clayton). The nav walked up it both from the Mercenary side and from the middle (the grid's
steps there are 0.6 to 1.2 m), and for a time this list held the little wall instead.

* from the platform a path goes straight down the slide; from its foot no step leads up it and
  the path to the platform goes round by the SEAL side, up the walkway and over the wall;
* with the switch off the nav walks up the slide (the fault);
* the little wall keeps its climb cells and the runner has a climb there, up and down;
* from the SEAL spawn the platform is reached by the walkway and the wall; from the Mercenary
  spawn only that way too;
* every listed cell lies on ground steeper than the game's 40 degrees;
* a marked ledge taller than the game's high climb (Bad Habit, two of 3.2 m) is a drop for the
  runner and a step down only for the planner; the upper floor is still reached another way;
* once per nav object, nothing with the switch off, no list or a broken one changes nothing,
  other maps are untouched, a listed ledge (the other kind of entry) becomes a drop;
* the spawn and objective points of the map keep their paths to the platform and to the foot.
"""
import json
import math
import os
import sys
import tempfile
import unittest

from runner import bot_runner as R  # noqa: F401  (puts work/bots on the path)
from runner import climb as C
from runner import floors as F
from runner import slides as SL
from runner.sight import load_mesh
from brain import switches

NAV_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..', '..', '..', 'nav'))
if NAV_DIR not in sys.path:
    sys.path.insert(0, NAV_DIR)
try:
    from navmap import NavMap
except Exception:
    NavMap = None

ROCK = 'morocco-rockslide'
BAD = 'heroin-complex'
TOP = (1349.0, 11.0, 839.0)          # on the platform in the arch
FOOT = (1269.0, -27.0, 839.0)        # at the foot of the slide
WALL = (1379.0, 1389.0, 849.0, 859.0)  # x and z of the little wall's cells
WALKWAY = (1389.0, -30.0, 909.0)     # on the rock walkway below the wall
SEAL_SPAWN = (1409.0, -105.0, 1289.0)
MERC_SPAWN = (919.0, -111.0, 99.0)
WALL_CELLS = (20031, 20032, 20207, 20208)


def setUpModule():
    setUpModule.was = {}
    for name in ('slide_ledges', 'mesh_floors'):
        switches.on(name)
        setUpModule.was[name] = switches._values.get(name, False)
        switches._values[name] = True


def tearDownModule():
    switches._values.update(setUpModule.was)


def nav_of(map_id):
    try:
        return NavMap.load(map_id)
    except Exception:
        return None


def ready(map_id=ROCK):
    """The map's nav as the runner has it before the mask: floors, then slides."""
    nav = nav_of(map_id)
    F.apply(nav)
    SL.apply(nav)
    return nav


def near_wall(p, d=6.0):
    return WALL[0] - d <= p[0] <= WALL[1] + d and WALL[2] - d <= p[2] <= WALL[3] + d


def cells_of(nav, a, b):
    """The cells of the unsmoothed path between two places."""
    return nav.find_path_nodes(nav.nearest_node(*a), nav.nearest_node(*b), True, True)


@unittest.skipIf(nav_of(ROCK) is None, 'no Rockslide nav')
class RockslideArch(unittest.TestCase):
    def test_down_the_slide_and_never_up_it(self):
        nav = ready()
        slide = set(SL.down_cells(ROCK))
        self.assertEqual(len(slide), 13)
        down = cells_of(nav, TOP, FOOT)
        self.assertIsNotNone(down)
        self.assertLess(nav.path_length([nav.pos(n) for n in down]), 150.0, 'down the slide is the short way')
        self.assertTrue(slide.intersection(down))
        # no step of the nav enters a slide cell from below
        for g in nav.grids:
            for o in range(g.size):
                if g.walk[o]:
                    a = g.base + o
                    for b, _ in nav.neighbors(a):
                        self.assertFalse(b in slide and nav.pos(b)[1] - nav.pos(a)[1] > SL.RISE,
                                         'a step up the slide: %s to %s' % (nav.pos(a), nav.pos(b)))
        up = cells_of(nav, FOOT, TOP)
        self.assertIsNotNone(up, 'the platform is still reached, the long way')
        self.assertFalse(slide.intersection(up), 'the way up keeps off the slide')
        self.assertGreater(nav.path_length([nav.pos(n) for n in up]), 800.0)
        self.assertTrue(any(near_wall(nav.pos(n)) for n in up), 'and comes over the little wall')
        # the smoothed path too: no straight line of it rises through the slide
        pts = nav.find_path(nav.pos(nav.nearest_node(*FOOT)), nav.pos(nav.nearest_node(*TOP)))
        for a, b in zip(pts, pts[1:]):
            na, nb = nav.nearest_node(*a), nav.nearest_node(*b)
            ga, gb = nav._split(na)[0], nav._split(nb)[0]
            if ga is gb:
                self.assertFalse(SL._line_enters(nav, na, nb, nav._slide_steps))

    def test_the_old_nav_walked_up_it(self):
        switches._values['slide_ledges'] = False
        try:
            nav = ready()
        finally:
            switches._values['slide_ledges'] = True
        self.assertEqual(getattr(nav, '_slides_applied', 0), 0)
        up = cells_of(nav, FOOT, TOP)
        self.assertTrue(set(SL.down_cells(ROCK)).intersection(up), 'the fault this guards: straight up the slide')
        self.assertLess(nav.path_length([nav.pos(n) for n in up]), 150.0)

    def test_the_little_wall_is_a_climb(self):
        nav = ready()
        for n in WALL_CELLS:
            self.assertEqual(nav.kind(n), C.CLIMB_KIND)
        x, z = 1378.9, 848.7                      # the top cell of the wall
        for up in (C.edge(nav, x + 10.0, -6.7, z, x + 4.0, z), C.edge(nav, x, -9.3, z + 10.0, x, z + 4.0)):
            self.assertIsNotNone(up, 'a climb from the walkway')
            self.assertEqual(up[0], 'climb')
            self.assertGreater(up[2][1], 5.0)
        down = C.edge(nav, x + 4.0, 11.0, z, x + 7.0, z)
        self.assertIsNotNone(down)
        self.assertLess(down[2][1], 1.0)

    def test_both_spawns_reach_the_platform_over_the_wall(self):
        nav = ready()
        slide = set(SL.down_cells(ROCK))
        seal = cells_of(nav, SEAL_SPAWN, TOP)
        merc = cells_of(nav, MERC_SPAWN, TOP)
        walkway = nav.nearest_node(*WALKWAY)
        for name, path in (('SEAL', seal), ('Mercenary', merc)):
            self.assertIsNotNone(path, name)
            self.assertFalse(slide.intersection(path), '%s spawn: not up the slide' % name)
            self.assertTrue(any(math.hypot(nav.pos(n)[0] - nav.pos(walkway)[0], nav.pos(n)[2] - nav.pos(walkway)[2]) < 25.0
                                for n in path), '%s spawn: up the rock walkway' % name)
            self.assertTrue(set(WALL_CELLS).intersection(path), '%s spawn: over the little wall' % name)
        self.assertLess(nav.path_length([nav.pos(n) for n in seal]), 700.0, 'the SEAL side is the near side')
        self.assertGreater(len(merc), len(seal))
        # and from the platform the Mercenary side is reached down the slide
        back = cells_of(nav, TOP, MERC_SPAWN)
        self.assertTrue(slide.intersection(back))

    def test_listed_cells_are_steeper_than_the_walk_limit(self):
        nav = nav_of(ROCK)
        mesh = load_mesh(ROCK)
        if mesh is None:
            self.skipTest('no collision mesh')
        F.apply(nav)
        d = 4.0
        for n in SL.down_cells(ROCK):
            g, lx, lz = nav._split(n)
            self.assertTrue(g.walk[lz * g.width + lx])
            px, y, pz = nav.pos(n)
            ys = [mesh.ground_y(px + dx, pz + dz, y + 8.0, reach=14.0, depth=30.0)
                  for dx, dz in ((d, 0.0), (-d, 0.0), (0.0, d), (0.0, -d))]
            self.assertNotIn(None, ys, 'ground under %s' % (nav.pos(n),))
            slope = math.degrees(math.atan(math.hypot(ys[0] - ys[1], ys[2] - ys[3]) / (2.0 * d)))
            self.assertGreater(slope, 40.0, 'cell %d at %s' % (n, nav.pos(n)))

    def test_points_keep_their_paths(self):
        nav = ready()
        top, foot = nav.pos(nav.nearest_node(*TOP)), nav.pos(nav.nearest_node(*FOOT))
        pts = []
        for s in nav.spawns('DEM'):
            pts.append((s['x'], s['y'], s['z']))
        for p in nav.points('DEM'):
            pts.append((p['x'], p['y'], p['z']))
        self.assertGreater(len(pts), 5)
        for p in pts:
            q = nav.pos(nav.nearest_node(*p))
            self.assertIsNotNone(nav.find_path(q, top), 'no way to the platform from %s' % (p,))
            self.assertIsNotNone(nav.find_path(q, foot), 'no way to the foot from %s' % (p,))
            self.assertIsNotNone(nav.find_path(top, q), 'no way from the platform to %s' % (p,))
            self.assertIsNotNone(nav.find_path(foot, q), 'no way from the foot to %s' % (p,))


@unittest.skipIf(nav_of(BAD) is None, 'no Bad Habit nav')
class TallLedges(unittest.TestCase):
    """Bad Habit, cloud run-20261117-021612 on edc7408: bot 14 stood 2 min 16 s on the upper
    floor at about (339, 51, 313 to 370) with every goal on the ground west of it, and bots 14
    and 03 stalled at (509 to 564, 45, 409 to 423). Both places are marked ledges of 3.2 m from
    a 1.5 to 2 m stack up to the upper floor: taller than a climb, so the runner refused them
    both ways while the nav, which joins the two cells diagonally, planned over them both ways."""

    LOW, TOP = (533.0, 15.0, 428.0), (543.0, 47.0, 418.0)

    def test_down_only_for_the_planner_and_the_runner(self):
        nav = ready(BAD)
        low, top = nav.node_at(*self.LOW), nav.node_at(*self.TOP)
        self.assertGreater(nav.pos(top)[1] - nav.pos(low)[1], C.CLIMB_MAX)
        self.assertLessEqual(nav.pos(top)[1] - nav.pos(low)[1], C.TALL_DROP)
        self.assertIn(C.CLIMB_KIND, (nav.kind(low), nav.kind(top)))
        self.assertTrue(any(b == low for b, _ in nav.neighbors(top)), 'down is a step of the nav')
        self.assertFalse(any(b == top for b, _ in nav.neighbors(low)), 'up is not')
        x, y, z = nav.pos(top)
        down = C.edge(nav, x, y, z, x - 7.0, z + 7.0)
        self.assertIsNotNone(down, 'the runner drops down it')
        self.assertEqual((down[0], down[1]), ('drop', low))
        x, y, z = nav.pos(low)
        self.assertIsNone(C.edge(nav, x, y, z, x + 7.0, z - 7.0), 'and has no climb up it')
        # no step of the nav goes up a marked ledge taller than a climb, anywhere on the map
        for g in nav.grids:
            for o in range(g.size):
                if g.walk[o]:
                    a = g.base + o
                    for b, _ in nav.neighbors(a, False, False):
                        if nav._split(b)[0] is g and C.CLIMB_KIND in (nav.kind(a), nav.kind(b)):
                            self.assertLessEqual(nav.pos(b)[1] - nav.pos(a)[1], C.CLIMB_MAX, (nav.pos(a), nav.pos(b)))

    def test_the_old_nav_planned_up_it(self):
        switches._values['slide_ledges'] = False
        try:
            nav = ready(BAD)
        finally:
            switches._values['slide_ledges'] = True
        low, top = nav.node_at(*self.LOW), nav.node_at(*self.TOP)
        self.assertTrue(any(b == top for b, _ in nav.neighbors(low)), 'the fault this guards')

    def test_from_the_upper_floor_to_the_ground_and_back(self):
        nav = ready(BAD)
        ground = (140.0, 0.0, 300.0)
        for start in ((339.0, 51.0, 340.0), (540.0, 45.0, 415.0), (936.0, 45.0, 423.0)):
            down = cells_of(nav, start, ground)
            self.assertIsNotNone(down, 'down from %s' % (start,))
            up = cells_of(nav, ground, start)
            self.assertIsNotNone(up, 'the upper floor at %s is still reached' % (start,))
            for a, b in zip(up, up[1:]):
                if C.CLIMB_KIND in (nav.kind(a), nav.kind(b)) and nav._split(a)[0] is nav._split(b)[0]:
                    self.assertLessEqual(nav.pos(b)[1] - nav.pos(a)[1], C.CLIMB_MAX)

    def test_points_keep_their_paths(self):
        nav = ready(BAD)
        pts = [(s['x'], s['y'], s['z']) for s in nav.spawns('DEM')] + [(p['x'], p['y'], p['z']) for p in nav.points('DEM')]
        nodes = sorted({nav.nearest_node(*p) for p in pts})
        self.assertGreater(len(nodes), 5)
        a = nodes[0]
        for b in nodes[1:]:
            self.assertIsNotNone(nav.find_path_nodes(a, b, True, True), (nav.pos(a), nav.pos(b)))
            self.assertIsNotNone(nav.find_path_nodes(b, a, True, True), (nav.pos(b), nav.pos(a)))


@unittest.skipIf(nav_of(ROCK) is None, 'no Rockslide nav')
class ApplyTests(unittest.TestCase):
    def setUp(self):
        self.addCleanup(SL._lists.clear)
        SL._lists.clear()

    def test_once_per_nav(self):
        nav = nav_of(ROCK)
        F.apply(nav)
        self.assertEqual(SL.apply(nav), 13)
        steps = nav._slide_steps
        self.assertGreater(len(steps), 20)
        self.assertEqual(SL.apply(nav), 13)
        self.assertIs(nav._slide_steps, steps, 'a second call wraps nothing')

    def test_switch_off(self):
        nav = nav_of(ROCK)
        F.apply(nav)
        switches._values['slide_ledges'] = False
        try:
            self.assertEqual(SL.apply(nav), 0)
        finally:
            switches._values['slide_ledges'] = True
        self.assertFalse(hasattr(nav, '_slide_steps'))
        self.assertNotIn('neighbors', vars(nav))

    def test_no_list_or_a_broken_one_changes_nothing(self):
        with tempfile.TemporaryDirectory() as d:
            nav = nav_of(ROCK)
            self.assertEqual(SL.apply(nav, d), 0)                    # no file
            for text in ('{', json.dumps({'format': 2, 'maps': {ROCK: {'cells': [20031, 11.0], 'down': [19847]}}}),
                         json.dumps({'format': 1, 'maps': {}}),
                         json.dumps({'format': 1, 'maps': {ROCK: {'down': 'x'}}})):
                with open(os.path.join(d, 'slides.json'), 'w') as f:
                    f.write(text)
                SL._lists.clear()
                nav = nav_of(ROCK)
                self.assertEqual(SL.apply(nav, d), 0)
                self.assertEqual(nav.kind(20031), C.CLIMB_KIND)
                self.assertNotIn('neighbors', vars(nav))

    def test_a_listed_ledge_becomes_a_drop(self):
        # the other kind of entry, on the little wall as a stand-in for a marked ledge nobody climbs
        with tempfile.TemporaryDirectory() as d:
            with open(os.path.join(d, 'slides.json'), 'w') as f:
                json.dump({'format': 1, 'maps': {ROCK: {'cells': [20031, 11.0, 20032, -6.7, 20207, -9.3, 20208, -10.5]}}}, f)
            nav = nav_of(ROCK)
            self.assertEqual(SL.apply(nav, d), 4)
            for n in WALL_CELLS:
                self.assertNotEqual(nav.kind(n), C.CLIMB_KIND)
            x, z = 1378.9, 848.7
            down = C.edge(nav, x + 4.0, 11.0, z, x + 7.0, z)
            self.assertEqual(down[0], 'drop')
            self.assertIsNone(C.edge(nav, x + 10.0, -6.7, z, x + 4.0, z), 'no climb from the foot')
            self.assertFalse(any(b == 20031 for b, _ in nav.neighbors(20032)))
            self.assertTrue(any(b == 20032 for b, _ in nav.neighbors(20031)))

    def test_other_maps_are_untouched(self):
        nav = nav_of('morocco-market')
        if nav is None:
            self.skipTest('no Market Day nav')
        kinds = [bytes(g.kind) for g in nav.grids]
        self.assertEqual(SL.apply(nav), 0)
        self.assertEqual(kinds, [bytes(g.kind) for g in nav.grids])
        self.assertNotIn('neighbors', vars(nav))


if __name__ == '__main__':
    unittest.main()
