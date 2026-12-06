"""FTB146 guards: climb ledges, ladders and drops (climb_moves) and the step test along the move
(sweep_steps).

The game marks every ledge of 1.2 to 2.65 m with cell kind 6 and joins floors with ladder links.
The nav plans over them, the runner's step rule refused them, so a bot walked into the ledge and
stayed there (Cutoff: the ledge at x = 1115 to 1125, z = -495, 2.2 m; Tripwire: the ladder at
(1673, 1428), 6 m; Siege: the ledge at (743, 778 to 768), 1.75 m).

* a marked ledge on the bot's path is climbed over a timed move, up or down;
* the same ledge is left alone when the path stays on the bot's own level;
* an unmarked step down the nav allows is a drop; a ladder link is taken from its cell;
* nothing else moves or fires the bot during a move; dying or a respawn ends it;
* with the switch off nothing changes;
* the step test along the move refuses a crate on the way and passes open floor;
* with the step test on, the mesh is read for what the grid cannot show: the parapet on the edge
  of the platform on Frosty's Revenge (343, 1208: ground 15, parapet 30, platform 22.5) is climbed
  over, the windows on Cutoff (x = 685 to 695, z = -331 and -365, sill 1.5 m) are climbed
  through at the middle of the opening, and the crates at Market Day's SEAL tent never are.
"""
import math
import os
import sys
import types
import unittest

from runner import bot_runner as R  # noqa: F401  (puts work/bots on the path)
from runner import climb as C
from runner import levels as L
from runner import sweep as S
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


class Grid(object):
    """A strip of 1 m cells along x at z = 5: {column: (height, kind)}; links as the nav has them."""

    def __init__(self, cells, one_way=(), links=None):
        self.cells = dict(cells)
        self.one_way = set(one_way)          # (from column, to column) the nav allows as a step down
        self.links = links or {}

    def node_at(self, x, y, z):
        i = int(x // 10.0)
        return i if i in self.cells and 0.0 <= z < 10.0 else None

    def pos(self, n):
        return (n * 10.0 + 5.0, self.cells[n][0], 5.0)

    def kind(self, n):
        return self.cells[n][1]

    def neighbors(self, n):
        out = []
        for m in (n - 1, n + 1):
            if m in self.cells and (abs(self.cells[m][0] - self.cells[n][0]) <= 6.5 or (n, m) in self.one_way):
                out.append((m, 1.0))
        return out


def bot(nav, pos, path):
    """The parts of a runner bot a move touches. path: brain points (x, y, height) in metres."""
    b = types.SimpleNamespace(nav=nav, pos=pos, alive=True, stick=(40, 0), speed=5.0, wants_fire=True,
                              raised=True, stuck_mark=(1, 2), move=Vec3(1.0, 0.0, 0.0), notes=[], stats={})
    b.link = types.SimpleNamespace(note=b.notes.append)
    b.stat = lambda k, n=1: b.stats.__setitem__(k, b.stats.get(k, 0) + n)
    b.brain = types.SimpleNamespace(nav=types.SimpleNamespace(path=[Vec3(*p) for p in path], index=0))
    return b


LEDGE = Grid({0: (0.0, 1), 1: (0.0, 6), 2: (20.0, 6), 3: (20.0, 1)})
UP = [(2.5, 0.5, 2.0), (3.5, 0.5, 2.0)]
FLAT = [(0.5, 0.5, 0.0)]


class EdgeTests(unittest.TestCase):
    def test_marked_ledge_both_ways(self):
        self.assertEqual(C.edge(LEDGE, 18.0, 0.0, 5.0, 21.0, 5.0)[0], 'climb')
        self.assertEqual(C.edge(LEDGE, 22.0, 20.0, 5.0, 19.0, 5.0)[0], 'climb')

    def test_heights_outside_a_climb(self):
        low = Grid({0: (0.0, 6), 1: (6.0, 6)})               # a step: the step rule walks it
        high = Grid({0: (0.0, 6), 1: (30.0, 6)})             # over the game's high climb
        plain = Grid({0: (0.0, 1), 1: (20.0, 1)})            # a wall: no climb cell
        for g in (low, high, plain):
            self.assertIsNone(C.edge(g, 8.0, 0.0, 5.0, 11.0, 5.0))

    def test_not_from_another_floor(self):
        self.assertIsNone(C.edge(LEDGE, 18.0, 40.0, 5.0, 21.0, 5.0))

    def test_drop_only_where_the_nav_allows_it(self):
        g = Grid({0: (25.0, 1), 1: (0.0, 1)}, one_way=[(0, 1)])
        self.assertEqual(C.edge(g, 8.0, 25.0, 5.0, 11.0, 5.0)[0], 'drop')
        self.assertIsNone(C.edge(g, 12.0, 0.0, 5.0, 9.0, 5.0), 'never up an unmarked wall')
        self.assertIsNone(C.edge(Grid({0: (25.0, 1), 1: (0.0, 1)}), 8.0, 25.0, 5.0, 11.0, 5.0))


class MoveTests(unittest.TestCase):
    """The timed move of FTB146 (climb_states off); with it on: test_climb_states."""

    def setUp(self):
        switches.on('climb_states')
        self.states = switches._values.get('climb_states')
        switches._values['climb_states'] = False

    def tearDown(self):
        switches._values['climb_states'] = self.states

    def test_climb_on_the_path(self):
        b = bot(LEDGE, (18.0, 0.0, 5.0), UP)
        self.assertTrue(C.begin(b, 10.0, 21.0, 5.0))
        self.assertEqual(b.climb['kind'], 'climb')
        self.assertEqual(b.climb['to'], (25.0, 20.0, 5.0))
        self.assertAlmostEqual(b.climb['t1'] - 10.0, C.climb_seconds(20.0), places=6)
        self.assertEqual(b.stats, {'climb_climb': 1})
        self.assertEqual(len(b.notes), 1, 'one log line for the move')

    def test_ledge_off_the_path_is_left_alone(self):
        b = bot(LEDGE, (18.0, 0.0, 5.0), FLAT)
        self.assertFalse(C.begin(b, 10.0, 21.0, 5.0))
        self.assertIsNone(getattr(b, 'climb', None))
        b = bot(LEDGE, (18.0, 0.0, 5.0), [])
        self.assertFalse(C.begin(b, 10.0, 21.0, 5.0), 'no path, no climb')

    def test_the_move_owns_the_bot(self):
        b = bot(LEDGE, (18.0, 0.0, 5.0), UP)
        C.begin(b, 0.0, 21.0, 5.0)
        t1, now, seen = b.climb['t1'], 0.0, []
        while getattr(b, 'climb', None) is not None:
            now += 0.05
            self.assertTrue(C.advance(b, now, 0.05))
            seen.append(b.pos)
            self.assertEqual((b.stick, b.speed, b.wants_fire, b.raised, b.stuck_mark),
                             ((0, 0), 0.0, False, False, None))
            self.assertEqual((b.move.x, b.move.y), (0.0, 0.0))
            self.assertLess(now, t1 + 0.2)
        self.assertEqual(b.pos, (25.0, 20.0, 5.0))
        self.assertFalse(C.advance(b, now + 0.05, 0.05), 'the move is over')
        # up: the height first, then the step onto the ledge; never a jump
        half = seen[len(seen) // 2]
        self.assertEqual(half[0], 18.0)
        self.assertGreater(half[1], 8.0)
        for p, q in zip(seen, seen[1:]):
            self.assertLess(abs(q[1] - p[1]), 2.5)
            self.assertLess(abs(q[0] - p[0]), 2.5)
            self.assertGreaterEqual(q[1], p[1] - 1e-9)

    def test_down_steps_off_first(self):
        b = bot(LEDGE, (22.0, 20.0, 5.0), [(1.5, 0.5, 0.0), (0.5, 0.5, 0.0)])
        self.assertTrue(C.begin(b, 0.0, 19.0, 5.0))
        self.assertAlmostEqual(b.climb['t1'], C.climb_seconds(20.0, up=False), places=6)
        c = b.climb
        early = C.place(c, c['t1'] * 0.3)
        self.assertAlmostEqual(early[0], 15.0, places=3)
        self.assertGreater(early[1], 18.0)
        self.assertEqual(C.place(c, c['t1']), (15.0, 0.0, 5.0))

    def test_drop_takes_a_fall(self):
        g = Grid({0: (25.0, 1), 1: (0.0, 1)}, one_way=[(0, 1)])
        b = bot(g, (8.0, 25.0, 5.0), [(1.5, 0.5, 0.0)])
        self.assertTrue(C.begin(b, 0.0, 11.0, 5.0))
        self.assertEqual(b.climb['kind'], 'drop')
        self.assertAlmostEqual(b.climb['t1'], 0.15 + math.sqrt(50.0 / 235.0), places=6)

    def test_death_or_respawn_ends_the_move(self):
        b = bot(LEDGE, (18.0, 0.0, 5.0), UP)
        C.begin(b, 0.0, 21.0, 5.0)
        C.advance(b, 0.3, 0.05)
        b.alive = False
        self.assertFalse(C.advance(b, 0.35, 0.05))
        self.assertIsNone(b.climb)
        b = bot(LEDGE, (18.0, 0.0, 5.0), UP)
        C.begin(b, 0.0, 21.0, 5.0)
        C.advance(b, 0.3, 0.05)
        b.pos = (400.0, 0.0, 300.0)                          # placed at a spawn
        self.assertFalse(C.advance(b, 0.35, 0.05))
        self.assertEqual(b.pos, (400.0, 0.0, 300.0))

    def test_one_move_at_a_time(self):
        b = bot(LEDGE, (18.0, 0.0, 5.0), UP)
        self.assertTrue(C.begin(b, 0.0, 21.0, 5.0))
        self.assertFalse(C.begin(b, 0.1, 21.0, 5.0))

    def test_times(self):
        self.assertAlmostEqual(C.climb_seconds(13.0), 1.35)
        self.assertAlmostEqual(C.climb_seconds(26.5), 2.025)
        self.assertAlmostEqual(C.ladder_seconds(60.0), 4.6)
        self.assertLess(C.climb_seconds(20.0, up=False), C.climb_seconds(20.0))


class LadderTests(unittest.TestCase):
    def nav(self):
        g = Grid({0: (0.0, 1), 1: (0.0, 1), 7: (60.0, 1)})
        g.pos = lambda n: (15.0, 60.0, 5.0) if n == 7 else Grid.pos(g, n)
        g.links = {1: [(7, 60.0, True)], 7: [(1, -60.0, True)]}
        return g

    def test_ladder_from_its_cell(self):
        b = bot(self.nav(), (14.0, 0.0, 5.0), [(1.5, 0.5, 6.0), (2.5, 0.5, 6.0)])
        self.assertTrue(C.advance(b, 1.0, 0.05))
        self.assertEqual(b.climb['kind'], 'ladder')
        self.assertAlmostEqual(b.climb['t1'] - 1.0, 4.6, places=6)
        now = 1.0
        while b.climb is not None:
            now += 0.05
            C.advance(b, now, 0.05)
        self.assertEqual(b.pos, (15.0, 60.0, 5.0))

    def test_no_ladder_when_the_path_stays_down(self):
        b = bot(self.nav(), (14.0, 0.0, 5.0), [(0.5, 0.5, 0.0)])
        self.assertFalse(C.advance(b, 1.0, 0.05))

    def test_no_ladder_away_from_its_cell(self):
        b = bot(self.nav(), (4.0, 0.0, 5.0), [(1.5, 0.5, 6.0)])
        self.assertFalse(C.advance(b, 1.0, 0.05))

    def test_a_nav_without_links_is_fine(self):
        b = bot(types.SimpleNamespace(), (14.0, 0.0, 5.0), [(1.5, 0.5, 6.0)])
        self.assertFalse(C.advance(b, 1.0, 0.05))
        self.assertFalse(C.begin(b, 1.0, 16.0, 5.0))


class SwitchTests(unittest.TestCase):
    def setUp(self):
        self.was = switches._values.get('climb_moves', True)
        switches.on('climb_moves')
        switches._values['climb_moves'] = False

    def tearDown(self):
        switches._values['climb_moves'] = self.was

    def test_off_is_the_old_behaviour(self):
        b = bot(LEDGE, (18.0, 0.0, 5.0), UP)
        self.assertFalse(C.begin(b, 0.0, 21.0, 5.0))
        self.assertFalse(C.advance(b, 0.05, 0.05))
        self.assertEqual(b.pos, (18.0, 0.0, 5.0))
        self.assertEqual(b.stick, (40, 0))


def real(map_id):
    if NavMap is None:
        return None
    try:
        return NavMap.load(map_id)
    except Exception:
        return None


class MapGuards(unittest.TestCase):
    """The places the offline route check stopped at."""

    def climb(self, map_id, low, high):
        nav = real(map_id)
        if nav is None:
            self.skipTest('no nav for %s' % map_id)
        a, b = nav.pos(nav.node_at(*low)), nav.pos(nav.node_at(*high))
        self.assertGreater(b[1] - a[1], C.STEP)
        mid = ((a[0] + b[0]) / 2.0, (a[2] + b[2]) / 2.0)
        start = (a[0] + (mid[0] - a[0]) * 0.8, a[1], a[2] + (mid[1] - a[2]) * 0.8)
        step = (a[0] + (mid[0] - a[0]) * 1.2, a[2] + (mid[1] - a[2]) * 1.2)
        self.assertIsNone(L.step_height(nav, start[0], start[1], start[2], step[0], step[1]),
                          'the step rule alone stops at the ledge')
        bt = bot(nav, start, [(b[0] / 10.0, b[2] / 10.0, b[1] / 10.0)])
        self.assertTrue(C.begin(bt, 0.0, step[0], step[1]))
        now = 0.0
        while bt.climb is not None:
            now += 0.05
            C.advance(bt, now, 0.05)
        self.assertEqual(bt.pos, b)
        self.assertLess(now, 2.2)
        # and back down the same ledge
        bt = bot(nav, (b[0] + (mid[0] - b[0]) * 0.8, b[1], b[2] + (mid[1] - b[2]) * 0.8),
                 [(a[0] / 10.0, a[2] / 10.0, a[1] / 10.0)])
        self.assertTrue(C.begin(bt, 0.0, b[0] + (mid[0] - b[0]) * 1.2, b[2] + (mid[1] - b[2]) * 1.2))

    def test_cutoff_ledge(self):
        self.climb('border-town', (1115.0, 72.8, -495.0), (1125.0, 94.7, -495.0))

    def test_siege_ledge(self):
        self.climb('fort', (743.5, 64.2, 777.9), (743.5, 81.7, 767.9))

    def test_tripwire_ladder(self):
        nav = real('water-rig')
        if nav is None:
            self.skipTest('no Tripwire nav')
        foot = nav.pos(nav.node_at(1673.5, 9.8, 1427.9))
        top = [nav.pos(n) for n, dy, vert in nav.links[nav.node_at(*foot)] if vert and dy > 50.0][0]
        bt = bot(nav, foot, [(top[0] / 10.0, top[2] / 10.0, top[1] / 10.0)])
        self.assertTrue(C.advance(bt, 0.0, 0.05))
        self.assertEqual(bt.climb['kind'], 'ladder')
        now = 0.0
        while bt.climb is not None:
            now += 0.05
            C.advance(bt, now, 0.05)
        self.assertEqual(bt.pos, top)
        self.assertGreater(now, 4.0)


GOON = (697.0, 46.0, 1382.0)        # Market Day, the ring of crates at the SEAL tent (test_c1)


@unittest.skipUnless(load_mesh('morocco-market') is not None, 'Market Day mesh not present')
class SweepTests(unittest.TestCase):
    def setUp(self):
        self.mesh = load_mesh('morocco-market')

    def outside(self):
        x, y, z = GOON
        k = 2
        while L.mesh_blocked(self.mesh, x, y, z + 10.0 * k):
            k += 1
        return (x, y, z + 10.0 * k), (x, z + 10.0 * (k - 1))

    def test_crates_on_the_way_block(self):
        out, ring = self.outside()
        self.assertTrue(S.blocked(self.mesh, out[0], out[1], out[2], ring[0], ring[1]))

    def test_open_floor_is_free(self):
        out, _ = self.outside()
        self.assertIs(S.blocked(self.mesh, out[0], out[1], out[2], out[0], out[2] + 3.0), False)
        self.assertIs(S.blocked(self.mesh, out[0], out[1], out[2], out[0], out[2]), False)

    def test_no_ground_is_no_answer(self):
        self.assertIsNone(S.blocked(self.mesh, GOON[0], GOON[1] + 500.0, GOON[2], GOON[0] + 3.0, GOON[2]))

    def test_step_rule_with_and_without_the_sweep(self):
        nav = real('morocco-market')            # a nav of its own: the shared one may carry a mask
        if hasattr(L, 'reset_learned'):
            L.reset_learned()                   # refusals other tests taught the fleet take cells out
        out, ring = self.outside()
        was = switches._values.get('sweep_steps', True)
        try:
            for on in (True, False):
                switches.on('sweep_steps')
                switches._values['sweep_steps'] = on
                self.assertIsNone(L.step_height(nav, out[0], out[1], out[2], ring[0], ring[1], self.mesh),
                                  'into the crates: refused either way')
                self.assertIsNotNone(L.step_height(nav, GOON[0], GOON[1], GOON[2], GOON[0], GOON[2] + 10.0,
                                                   self.mesh), 'out of the pocket: allowed')
        finally:
            switches._values['sweep_steps'] = was


class Sweep(object):
    """sweep_steps on for a test."""

    def __enter__(self):
        switches.on('sweep_steps')
        self.was = switches._values.get('sweep_steps', False)
        switches._values['sweep_steps'] = True

    def __exit__(self, *a):
        switches._values['sweep_steps'] = self.was


def mesh_bot(map_id, pos, path):
    nav, mesh = real(map_id), load_mesh(map_id)
    if nav is None or mesh is None:
        return None
    b = bot(nav, pos, [(x / 10.0, z / 10.0, y / 10.0) for x, y, z in path])
    b.world = types.SimpleNamespace(mesh=mesh)
    return b


def run_move(b, now=0.0):
    seen = []
    while b.climb is not None:
        now += 0.05
        C.advance(b, now, 0.05)
        seen.append(b.pos)
    return now, seen


class MeshMoveGuards(unittest.TestCase):
    def test_frostys_parapet(self):
        b = mesh_bot('soviet-base', (343.0, 15.0, 1203.0), [(343.0, 22.0, 1225.0), (343.0, 22.0, 1245.0)])
        if b is None:
            self.skipTest("no Frosty's Revenge data")
        with Sweep():
            self.assertTrue(S.blocked(b.world.mesh, 343.0, 15.0, 1203.0, 343.0, 1206.0))
            self.assertIsNone(C.edge(b.nav, 343.0, 15.0, 1203.0, 343.0, 1206.0), 'the grid shows a ramp here')
            self.assertTrue(C.begin(b, 0.0, 343.0, 1206.0))
        self.assertEqual(b.climb['kind'], 'climb')
        self.assertAlmostEqual(b.climb['top'], 30.0, delta=0.5)
        t, seen = run_move(b)
        self.assertAlmostEqual(b.pos[1], 22.5, delta=0.5)
        self.assertGreater(b.pos[2], 1209.0)
        self.assertAlmostEqual(max(p[1] for p in seen), 30.0, delta=0.5)
        self.assertLess(t, 2.0)
        for p, q in zip(seen, seen[1:]):
            self.assertLess(abs(q[1] - p[1]), 3.0)
            self.assertLess(math.hypot(q[0] - p[0], q[2] - p[2]), 2.5)

    def test_cutoff_window(self):
        b = mesh_bot('border-town', (679.0, 70.0, -335.0), [(705.0, 65.0, -335.0), (725.0, 65.0, -335.0)])
        if b is None:
            self.skipTest('no Cutoff data')
        with Sweep():
            self.assertTrue(C.begin(b, 0.0, 682.0, -335.0))
        self.assertEqual(b.climb['kind'], 'window')
        self.assertAlmostEqual(b.climb['top'], 85.0, delta=1.0)
        self.assertAlmostEqual(b.climb['to'][2], -331.0, delta=1.5, msg='through the middle of the opening')
        t, seen = run_move(b)
        self.assertGreater(b.pos[0], 689.0)
        self.assertAlmostEqual(b.pos[1], 70.0, delta=1.0)
        self.assertLess(t, 2.2)

    def test_the_wall_beside_the_window_is_a_wall(self):
        b = mesh_bot('border-town', (679.0, 70.0, -347.0), [(705.0, 65.0, -347.0)])
        if b is None:
            self.skipTest('no Cutoff data')
        with Sweep():
            self.assertFalse(C.begin(b, 0.0, 682.0, -347.0))

    def test_no_move_when_the_path_goes_elsewhere(self):
        b = mesh_bot('border-town', (679.0, 70.0, -335.0), [(679.0, 70.0, -300.0)])
        if b is None:
            self.skipTest('no Cutoff data')
        with Sweep():
            self.assertFalse(C.begin(b, 0.0, 682.0, -335.0))
            self.assertFalse(hasattr(b, 'over_check'), 'and the mesh was not read')

    def test_the_mesh_is_read_only_with_the_step_test_on(self):
        b = mesh_bot('border-town', (679.0, 70.0, -335.0), [(705.0, 65.0, -335.0)])
        if b is None:
            self.skipTest('no Cutoff data')
        was = switches._values.get('sweep_steps', False) if switches.on('sweep_steps') or True else False
        switches._values['sweep_steps'] = False
        try:
            self.assertFalse(C.begin(b, 0.0, 682.0, -335.0))
        finally:
            switches._values['sweep_steps'] = was

    def test_crates_are_never_vaulted(self):
        x, y, z = GOON
        mesh = load_mesh('morocco-market')
        if mesh is None or real('morocco-market') is None:
            self.skipTest('no Market Day data')
        k = 2
        while L.mesh_blocked(mesh, x, y, z + 10.0 * k):
            k += 1
        with Sweep():
            for back in (2.0, 5.0, 8.0):
                zz = z + 10.0 * k - 5.0 + back
                b = mesh_bot('morocco-market', (x, y, zz), [(x, y, z - 10.0), (x, y, z - 40.0)])
                if S.blocked(mesh, x, y, zz, x, zz - 3.0):
                    self.assertIsNone(C.over(b, x, zz - 3.0), zz)
                self.assertFalse(C.begin(b, 0.0, x, zz - 3.0), zz)

    def test_mesh_read_at_most_every_third_of_a_second(self):
        b = mesh_bot('border-town', (679.0, 70.0, -347.0), [(705.0, 65.0, -347.0)])
        if b is None:
            self.skipTest('no Cutoff data')
        with Sweep():
            C.begin(b, 1.0, 682.0, -347.0)
            self.assertAlmostEqual(b.over_check, 1.3)


if __name__ == '__main__':
    unittest.main()
