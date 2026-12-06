"""FTB235 guards: a standing bot is moved out of a wall it stands within a body's width of
(switch push_out).

The game pushes a real player's body (a sphere of radius 5) out of walls; a bot's body is where
the runner puts it, and the step rule lets it stop with half its body in a wall. Cutoff, card on
9deac9c: a hold of 32 s at (164, 0, 300), a slanted wall 1 to 2 units from the body.
"""
import math
import os
import random
import sys
import types
import unittest
from unittest import mock

from runner import bot_runner as R
from runner import levels as L
from runner import push_out as PO
from brain import switches

NAV_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..', '..', '..', 'nav'))
for p in (NAV_DIR, os.path.join(NAV_DIR, 'tools')):
    if p not in sys.path:
        sys.path.insert(0, p)
try:
    import build_rooms as BR
except Exception:
    BR = None

NAMES = ('push_out', 'sweep_steps', 'wall_cuts', 'mesh_steps', 'mesh_floors', 'mesh_runs',
         'slide_ledges', 'link_climbs')
CUTOFF = 'border-town'
HOLD = (164.0, 0.0, 300.0)          # the card's hold in the slanted wall


def setUpModule():
    setUpModule.was = {}
    for name in NAMES:
        switches.on(name)
        setUpModule.was[name] = switches._values.get(name, False)
        switches._values[name] = True


def tearDownModule():
    switches._values.update(setUpModule.was)


_NAV = {}


def cutoff():
    """(nav, mesh, main two-way part) as the runner has them, once."""
    if BR is None:
        return None
    if 'nav' not in _NAV:
        try:
            _NAV['nav'] = BR.runner_nav(CUTOFF)
        except Exception:
            _NAV['nav'] = None
    return _NAV['nav']


class Walls(object):
    """A mesh of straight walls along x at the given z values (a line crossing one is blocked)."""

    def __init__(self, *zs):
        self.zs = zs

    def visible(self, a, b):
        return not any((a[2] - w) * (b[2] - w) <= 0.0 and a[2] != b[2] for w in self.zs)


def flat(nav, x, y, z, nx, nz, mesh):
    return y


def body(pos, nav, mesh, goal=None):
    b = types.SimpleNamespace(pos=pos, nav=nav, world=types.SimpleNamespace(mesh=mesh),
                              demo=types.SimpleNamespace(last_goal=goal), stats={})
    b.stat = lambda k, n=1: b.stats.__setitem__(k, b.stats.get(k, 0) + n)
    return b


class RuleTests(unittest.TestCase):
    """The push on straight walls (the runner's step rule stood in for by a flat floor)."""

    def setUp(self):
        self.p = [mock.patch.object(PO.LEVELS, 'step_height', flat),
                  mock.patch.object(PO.LEVELS, 'solid_at', lambda *a: False)]
        for p in self.p:
            p.start()

    def tearDown(self):
        for p in self.p:
            p.stop()

    def test_a_wall_on_one_side_pushes_the_body_away_from_it(self):
        mesh = Walls(2.0)
        x, y, z = PO.push(None, mesh, 0.0, 0.0, 0.0)
        self.assertLess(z, 0.0)
        self.assertAlmostEqual(x, 0.0, places=3)
        self.assertLessEqual(-z, PO.MOVE + 1e-6)
        self.assertGreater(PO.nearest(PO.hits(mesh, x, y, z)), 2.0)

    def test_out_to_a_body_width_in_a_few_looks(self):
        mesh, p = Walls(1.0), (0.0, 0.0, 0.0)
        for _ in range(3):
            p = PO.push(None, mesh, *p) or p
        self.assertGreaterEqual(PO.nearest(PO.hits(mesh, *p)), PO.RADIUS - 0.25)
        self.assertIsNone(PO.push(None, mesh, *p))

    def test_open_floor_and_walls_on_both_sides_stay(self):
        self.assertIsNone(PO.push(None, Walls(), 0.0, 0.0, 0.0))
        self.assertIsNone(PO.push(None, Walls(30.0), 0.0, 0.0, 0.0))
        self.assertIsNone(PO.push(None, Walls(-3.0, 3.0), 0.0, 0.0, 0.0))     # a passage under a body's width

    def test_the_step_rule_and_the_floor_decide(self):
        with mock.patch.object(PO.LEVELS, 'step_height', lambda *a: None):
            self.assertIsNone(PO.push(None, Walls(2.0), 0.0, 0.0, 0.0))
        with mock.patch.object(PO.LEVELS, 'step_height', lambda *a: 10.0):
            self.assertIsNone(PO.push(None, Walls(2.0), 0.0, 0.0, 0.0))        # up a stair: not a push
        with mock.patch.object(PO.LEVELS, 'solid_at', lambda nav, mesh, x, y, z: z < 0.0):
            self.assertIsNone(PO.push(None, Walls(2.0), 0.0, 0.0, 0.0))        # into a cell no body can be in

    def test_the_hook_looks_every_quarter_second_and_not_at_the_objective(self):
        b = body((0.0, 0.0, 0.0), object(), Walls(1.0))
        self.assertTrue(PO.standing(b, 10.0))
        moved = b.pos
        self.assertFalse(PO.standing(b, 10.1))
        self.assertEqual(b.pos, moved)
        self.assertTrue(PO.standing(b, 10.3))
        self.assertEqual(b.stats.get('push_out'), 2)
        for goal in (types.SimpleNamespace(kind='plant', busy=True, point=None),
                     types.SimpleNamespace(kind='defuse', busy=False, point=None),
                     types.SimpleNamespace(kind='use', busy=True, point=None),
                     types.SimpleNamespace(kind='move', busy=False, point=(10.0, 0.0, 10.0))):
            b = body((0.0, 0.0, 0.0), object(), Walls(1.0), goal)
            self.assertFalse(PO.standing(b, 10.0), goal)
            self.assertEqual(b.pos, (0.0, 0.0, 0.0))
        b = body((0.0, 0.0, 0.0), object(), Walls(1.0), types.SimpleNamespace(kind='hold', busy=False, point=(0.0, 0.0, 0.0)))
        self.assertTrue(PO.standing(b, 10.0))

    def test_switch_off_or_no_mesh_leaves_the_body(self):
        b = body((0.0, 0.0, 0.0), object(), None)
        self.assertFalse(PO.standing(b, 10.0))
        switches._values['push_out'] = False
        try:
            b = body((0.0, 0.0, 0.0), object(), Walls(1.0))
            self.assertFalse(PO.standing(b, 10.0))
            self.assertEqual(b.pos, (0.0, 0.0, 0.0))
        finally:
            switches._values['push_out'] = True


class StandStub:
    integrate = R.HuntBot.integrate
    unstick = R.HuntBot.unstick
    watchdog = R.HuntBot.watchdog
    wants_to_move = R.HuntBot.wants_to_move

    def __init__(self, pos, nav, mesh):
        self.pos, self.nav = pos, nav
        self.world = types.SimpleNamespace(mesh=mesh)
        self.yaw = self.target_yaw = 0.0
        self.stick = (0, 0)
        self.raised, self.fire_t, self.spotted = False, -99.0, None
        self.last_intent = types.SimpleNamespace(move=None)
        self.stats, self.notes = {}, []
        self.demo = types.SimpleNamespace(last_goal=types.SimpleNamespace(busy=False, kind='none', point=None))
        self.link = types.SimpleNamespace(note=self.notes.append)

    def stat(self, k, n=1):
        self.stats[k] = self.stats.get(k, 0) + n


@unittest.skipIf(cutoff() is None, 'Cutoff nav or mesh not present')
class CutoffTests(unittest.TestCase):
    def test_the_fault_the_hold_stood_in_the_slanted_wall(self):
        nav, mesh, main = cutoff()
        self.assertLess(PO.nearest(PO.hits(mesh, *HOLD)), 2.0)       # the card's place: in the wall
        n = nav.node_at(*HOLD)
        self.assertTrue(n is None or not L.cell_solid(nav, mesh, n))  # and not a cell the card's test calls solid

    def test_a_standing_bot_leaves_the_slanted_wall(self):
        nav, mesh, main = cutoff()
        b, t = StandStub(HOLD, nav, mesh), 0.0
        b.last_int = 0.0
        while t < 2.0:
            t += 0.05
            b.integrate(t)
        self.assertGreaterEqual(PO.nearest(PO.hits(mesh, *b.pos)), PO.RADIUS - 0.25, b.pos)
        self.assertLess(math.hypot(b.pos[0] - HOLD[0], b.pos[2] - HOLD[2]), PO.RADIUS + 1.0)
        self.assertIsNotNone(nav.node_at(*b.pos))
        self.assertGreaterEqual(b.stats.get('push_out', 0), 1)
        switches._values['push_out'] = False
        try:
            b = StandStub(HOLD, nav, mesh)
            b.last_int, t = 0.0, 0.0
            while t < 2.0:
                t += 0.05
                b.integrate(t)
            self.assertEqual(b.pos, HOLD)
        finally:
            switches._values['push_out'] = True

    def test_no_push_goes_into_solid_off_the_nav_or_up_a_stair(self):
        nav, mesh, main = cutoff()
        rng = random.Random('push_out:cutoff')
        nodes = sorted(main)
        rng.shuffle(nodes)
        near = out = 0
        for n in nodes[:1500]:
            x, y, z = nav.pos(n)
            x, z = x + rng.uniform(-5, 5), z + rng.uniform(-5, 5)
            y2 = nav.height_at(x, z, y)
            if y2 is None or nav.node_at(x, y2, z) is None or abs(y2 - y) > 3.0:
                continue
            p = (x, y2, z)
            if PO.nearest(PO.hits(mesh, *p)) >= PO.RADIUS:
                continue
            near += 1
            for _ in range(4):
                q = PO.push(nav, mesh, *p)
                if q is None:
                    break
                self.assertLessEqual(abs(q[1] - p[1]), PO.LIFT, (p, q))
                m = nav.node_at(*q)
                self.assertIsNotNone(m, (p, q))
                self.assertFalse(L.cell_solid(nav, mesh, m) and not L.solid_at(nav, mesh, *p), (p, q))
                p = q
            out += PO.nearest(PO.hits(mesh, *p)) >= PO.RADIUS - 0.5
        self.assertGreater(near, 50)
        self.assertGreater(out, 0.7 * near, (out, near))


if __name__ == '__main__':
    unittest.main()
