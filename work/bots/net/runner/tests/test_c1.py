"""Batch C1 guards.

Goon-96 (Clayton, 13:14, Market Day Demolition): a sniper sat crouched inside the crates at its
own SEAL tent (701, 46, 1387) as the last SEAL alive. The nav grid has no crates there (walkable,
5 m clearance); the collision mesh has a ring of them with an open pocket inside, where it sat.

* the pocket and the crates count as clutter; holds and guard posts are never picked there;
* a step from open floor into the crates is refused; a bot already in the pocket can step out;
* the watchdog climbs its stages in order, once each, and leaves fights and slow progress alone;
* the last bot alive on a team gets no defend task.
"""
import math
import os
import random
import types
import unittest

from runner import bot_runner as R  # noqa: F401  (puts work/bots on the path)
from runner import levels as L
from runner.sight import RelaxedSight, load_mesh

GOON = (697.0, 46.0, 1382.0)


@unittest.skipUnless(load_mesh('morocco-market') is not None, 'Market Day mesh not present')
class GoonTests(unittest.TestCase):
    def setUp(self):
        self.mesh = load_mesh('morocco-market')

    def test_the_spot_is_clutter(self):
        self.assertTrue(L.cluttered(self.mesh, *GOON))
        self.assertTrue(L.mesh_blocked(self.mesh, GOON[0], GOON[1], GOON[2] - 10.0))

    def test_steps(self):
        from brain.worldmap import load_map
        w = load_map('morocco-market', 'DEMOLITION')
        nav = w.nav
        x, y, z = GOON
        # walk south from the pocket to the first open cell outside the ring
        k = 1
        while L.mesh_blocked(self.mesh, x, y, z + 10.0 * k) or k == 1:
            k += 1
            self.assertLess(k, 8)
        outside = (x, y, z + 10.0 * k)
        ring = (x, z + 10.0 * (k - 1))
        self.assertTrue(L.mesh_blocked(self.mesh, ring[0], y, ring[1]))
        # from open floor outside into the crates: refused
        self.assertIsNone(L.step_height(nav, outside[0], y, outside[2], ring[0], ring[1], self.mesh))
        # from the pocket into the ring: allowed (walking out)
        self.assertIsNotNone(L.step_height(nav, x, y, z, x, z + 10.0, self.mesh))

    def test_holds_avoid_clutter(self):
        from brain.worldmap import load_map
        w = load_map('morocco-market', 'DEMOLITION')
        sight = RelaxedSight(w, w.nav, 'morocco-market')
        rng = random.Random(4)
        near = w.from_game((701.0, 46.0, 1387.0))
        for _ in range(40):
            p = sight.random_point(rng, near=near, radius=6.0)
            self.assertFalse(L.cluttered(self.mesh, p.x * 10, p.z * 10, p.y * 10), p)


class StairTests(unittest.TestCase):
    def test_stairs_are_not_clutter_for_steps(self):
        import sys
        nav_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..', '..', '..', 'nav'))
        if nav_dir not in sys.path:
            sys.path.insert(0, nav_dir)
        from navmap import NavMap
        mesh = load_mesh('water-rig')
        if mesh is None:
            self.skipTest('no Tripwire mesh')
        nav = NavMap.load('water-rig')
        n_blocked = n_refused = 0
        for g in nav.grids:
            for o in range(g.size):
                if not g.walk[o] or nav.kind(g.base + o) not in L.STAIR_KINDS:
                    continue
                x, y, z = nav.pos(g.base + o)
                if L.mesh_blocked(mesh, x, y, z):
                    n_blocked += 1
                    if L.step_height(nav, x - 9.0, y, z, x, z, mesh) is None and                             L.step_height(nav, x, y, z - 9.0, x, z, mesh) is None and                             L.floor_at(nav, x, y, z) is not None:
                        n_refused += 1
        self.assertGreater(n_blocked, 0)
        self.assertEqual(n_refused, 0, 'stair cells refused by the clutter rule')


class Stub:
    watchdog = R.HuntBot.watchdog

    def __init__(self):
        self.pos = (0.0, 0.0, 0.0)
        self.stats, self.notes, self.calls = {}, [], []
        self.demo = types.SimpleNamespace(last_goal=types.SimpleNamespace(busy=False))
        self.link = types.SimpleNamespace(note=self.notes.append)
        me = self

        class Brain:
            state = types.SimpleNamespace(dest=None)
            nav = types.SimpleNamespace(clear=lambda: me.calls.append('clear'))

            def forget_destination(self, unreachable=False):
                me.calls.append('forget%s' % (' bad' if unreachable else ''))
        self.brain = Brain()
        self.ident = types.SimpleNamespace(make_brain=lambda routes, cat: (self.calls.append('reset'), Brain())[1])
        self.routes = self.catalog = None

    def stat(self, k, n=1):
        self.stats[k] = self.stats.get(k, 0) + n


class WatchdogTests(unittest.TestCase):
    def test_stages_in_order_once_each(self):
        # the ladder itself; FTB285's move out at stage 3 is tested in test_learned_cost
        from brain import switches
        switches._values = dict(switches.DEFAULTS, wedge_out=False)
        self.addCleanup(setattr, switches, '_values', None)
        b = Stub()
        t = 0.0
        while t < 26.0:                                  # stage 4 at 25 s ends the episode
            b.watchdog(t)
            t += 0.1
        self.assertEqual([k for k in sorted(b.stats)], ['watchdog_1', 'watchdog_2', 'watchdog_3', 'watchdog_4'])
        self.assertTrue(all(v == 1 for v in b.stats.values()), b.stats)
        self.assertEqual(b.calls, ['clear', 'forget', 'forget bad', 'reset'])
        self.assertEqual(len(b.notes), 4)

    def test_slow_progress_is_left_alone(self):
        b = Stub()
        t = 0.0
        while t < 30.0:
            b.pos = (t * 0.8 * 10.0, 0.0, 0.0)              # 0.8 m/s, a crouched walk
            b.watchdog(t)
            t += 0.1
        self.assertEqual(b.stats, {})

    def test_planting_is_left_alone(self):
        b = Stub()
        b.demo.last_goal.busy = True
        for i in range(300):
            b.watchdog(i * 0.1)
        self.assertEqual(b.stats, {})


class LastAliveTests(unittest.TestCase):
    def test_no_defend_task_when_alone(self):
        from brain import objectives
        from brain.interface import ObjectiveKind, Team, Vec3
        base = types.SimpleNamespace(obj_id='guard_0', kind=ObjectiveKind.DEFEND, pos=Vec3(0.0, 0.0, 0.0),
                                     owner=Team.SEAL, state='idle', carrier=None, radius=4.0, for_team=Team.SEAL)
        me = types.SimpleNamespace(player_id=1, team=Team.SEAL, pos=Vec3(3.0, 0.0, 0.0), carrying=None, alive=True)
        persona = types.SimpleNamespace(patience=1.0)
        mate = types.SimpleNamespace(player_id=2, team=Team.SEAL, pos=Vec3(50.0, 0.0, 0.0), alive=True)
        snap = types.SimpleNamespace(me=me, players=[me, mate], match=types.SimpleNamespace(objectives=[base]))
        self.assertIsNotNone(objectives.plan(snap, persona, random.Random(1)))
        mate.alive = False
        self.assertIsNone(objectives.plan(snap, persona, random.Random(1)), 'the last man alive was told to defend')


if __name__ == '__main__':
    unittest.main()
