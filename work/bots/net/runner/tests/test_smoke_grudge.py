"""FTB466 smoke_cover, FTB467 nade_rush, FTB468 respawn_grudge."""
import random
import types
import unittest

from runner import bot_runner as R  # noqa: F401  (puts the brain on the path)
from runner import grudge as GD
from runner import push_nades as PN
from runner import smoke_cover as SC
from brain.interface import Vec3
from brain.tests.roles_rig import switched


class Remote:
    def __init__(self, obj, x, z, enemy=True, seen_t=0.0, life=1):
        self.obj, self.x, self.y, self.z = obj, x, 0.0, z
        self.life, self.team_mask, self.is_enemy = life, 1, enemy
        self.seen_t, self.seen_pos = seen_t, (x, 0.0, z)


class Thrower:
    def __init__(self):
        self.busy, self.count, self.next_ok, self.started, self.windup = False, 2, 0.0, [], 0.7

    def start(self, now, target, lob=False, item=None, cook=0.0):
        self.started.append((target, item))
        return True


class FakeBot:
    def __init__(self, move=(0.0, 1.0), revives=False, timed=False, persona="rusher"):
        self.remotes, self.pos, self.alive = {}, (0.0, 0.0, 0.0), True
        self.notes = []
        self.link = types.SimpleNamespace(note=self.notes.append)
        self.smoker, self.thrower = Thrower(), Thrower()
        self.ident = types.SimpleNamespace(name="b1", persona=types.SimpleNamespace(key=persona, nade_love=1.0))
        self.world = types.SimpleNamespace(line_of_sight=lambda a, b: True)
        self.last_intent = types.SimpleNamespace(move=Vec3(*move))
        self.revive_rule = lambda: revives
        self.respawn_rule = lambda: timed
        self.suspects = []
        self.brain = types.SimpleNamespace(perception=types.SimpleNamespace(
            _add_suspect=lambda p, t, w: self.suspects.append((p, w))))
        self.down = []

    def downed_mates(self):
        return self.down

    def enemy(self, r):
        return r.is_enemy

    def stat(self, k):
        pass

    def now(self):
        return 0.0

    @staticmethod
    def vec(x, y, z):
        return Vec3(x / 10.0, z / 10.0, y / 10.0)


class SmokeTests(unittest.TestCase):
    def test_crossing_a_seen_mans_line_sometimes_smokes_it(self):
        with switched(smoke_cover=True):
            got = 0
            for i in range(40):
                b = FakeBot()
                b.ident.name = "b%d" % i
                b.remotes[4] = Remote(4, 300.0, 0.0, seen_t=0.0)
                got += SC.maybe(b, 2.0)
            self.assertTrue(4 <= got <= 20, got)
            b = FakeBot(move=(1.0, 0.0))               # running at him: no smoke
            b.remotes[4] = Remote(4, 300.0, 0.0)
            self.assertFalse(SC.maybe(b, 2.0))

    def test_a_revive_under_a_seen_mans_line_is_smoked_toward_him(self):
        with switched(smoke_cover=True):
            got = 0
            for i in range(30):
                b = FakeBot(move=(0.0, 0.0), revives=True)
                b.ident.name = "r%d" % i
                b.down = [(9, (100.0, 0.0, 0.0), 1.0)]
                b.remotes[4] = Remote(4, 400.0, 0.0)
                if SC.maybe(b, 2.0):
                    got += 1
                    spot = b.smoker.started[0][0]
                    self.assertTrue(100.0 < spot[0] < 400.0)
            self.assertGreaterEqual(got, 12)
            b = FakeBot(move=(0.0, 0.0), revives=False)
            b.down = [(9, (100.0, 0.0, 0.0), 1.0)]
            b.remotes[4] = Remote(4, 400.0, 0.0)
            self.assertFalse(SC.maybe(b, 2.0))


class RushTests(unittest.TestCase):
    def test_after_the_burst_the_spot_is_the_strongest_lead(self):
        b = FakeBot()
        b.nade_rush = ((200.0, 0.0, 0.0), 3.0)
        self.assertFalse(PN.rush_tick(b, 2.0))
        self.assertTrue(PN.rush_tick(b, 3.1))
        self.assertEqual(b.suspects[0], (Vec3(20.0, 0.0, 0.0), 3.0))
        self.assertFalse(PN.rush_tick(b, 4.0))


class GrudgeTests(unittest.TestCase):
    def test_classic_rooms_only_and_it_heads_back_to_the_last_seen_killer(self):
        with switched(respawn_grudge=True):
            b = FakeBot(timed=False)
            b.remotes[4] = Remote(4, 300.0, 0.0, seen_t=9.0)
            self.assertFalse(GD.on_death(b, 4, 10.0))
            held = 0
            for i in range(20):
                b = FakeBot(timed=True)
                b.ident.name = "g%d" % i
                b.remotes[4] = Remote(4, 300.0, 0.0, seen_t=9.0)
                if GD.on_death(b, 4, 10.0):
                    held += 1
                    self.assertEqual(b.grudge["spot"], (300.0, 0.0, 0.0))
                    b.pos = (-500.0, 0.0, 0.0)          # back at base
                    self.assertTrue(GD.tick(b, 20.0))
                    self.assertFalse(GD.tick(b, 21.0))  # refreshed every few seconds
                    self.assertTrue(GD.tick(b, 25.5))
                    b.remotes[4].life = 2
                    self.assertFalse(GD.tick(b, 31.0))
                    self.assertIsNone(b.grudge)
            self.assertGreaterEqual(held, 10)

    def test_unseen_killer_gives_the_death_spot_not_his_position(self):
        with switched(respawn_grudge=True):
            for i in range(20):
                b = FakeBot(timed=True)
                b.ident.name = "u%d" % i
                b.pos = (50.0, 0.0, 50.0)
                b.remotes[4] = Remote(4, 300.0, 0.0, seen_t=-50.0)
                if GD.on_death(b, 4, 10.0):
                    self.assertEqual(b.grudge["spot"], (50.0, 0.0, 50.0))
                    return
            self.fail("no grudge in 20 deaths")


if __name__ == '__main__':
    unittest.main()
