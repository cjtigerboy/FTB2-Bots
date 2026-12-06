"""FTB407 push_nades: a cooked frag where a man went out of sight, before the push."""
import random
import types
import unittest

from runner import bot_runner as R  # noqa: F401  (puts the brain on the path)
from runner import push_nades as PN
from brain.interface import Vec3
from brain.tests.roles_rig import switched


class Remote:
    def __init__(self, obj, x, z, enemy=True, seen_t=0.0):
        self.obj, self.x, self.y, self.z = obj, x, 0.0, z
        self.life, self.team_mask, self.is_enemy = 1, 1, enemy
        self.seen_t, self.seen_pos = seen_t, (x, 0.0, z)


class Thrower:
    def __init__(self):
        self.busy, self.count, self.started = False, 2, []

    def start(self, now, target, lob=False, item=None, cook=0.0):
        self.started.append((target, lob, cook))
        return True


class FakeBot:
    def __init__(self, clear=False, move=(1.0, 0.0)):
        self.remotes = {}
        self.pos = (0.0, 0.0, 0.0)
        self.notes, self.stats = [], []
        self.link = types.SimpleNamespace(note=self.notes.append)
        self.thrower = Thrower()
        self.rng = random.Random(1)
        self.ident = types.SimpleNamespace(persona=types.SimpleNamespace(nade_love=1.0, key="tryhard"))
        self.world = types.SimpleNamespace(line_of_sight=lambda a, b: clear)
        self.last_intent = types.SimpleNamespace(move=Vec3(*move))

    def enemy(self, r):
        return r.is_enemy

    def stat(self, k):
        self.stats.append(k)

    @staticmethod
    def vec(x, y, z):
        return Vec3(x / 10.0, z / 10.0, y / 10.0)


class PushNadeTests(unittest.TestCase):
    def test_lost_man_behind_cover_ahead_gets_a_cooked_frag(self):
        with switched(push_nades=True):
            b = FakeBot()
            b.remotes[4] = Remote(4, 200.0, 0.0, seen_t=0.0)
            self.assertTrue(PN.maybe(b, 4.0))
            target, lob, cook = b.thrower.started[0]
            self.assertEqual(target, (200.0, 0.0, 0.0))     # the last seen spot
            self.assertFalse(lob)                            # low arc: a lob outlives the fuse
            self.assertGreater(cook, 0.0)
            self.assertFalse(PN.maybe(b, 5.0))              # once per sighting

    def test_no_throw_in_the_open_behind_us_near_a_mate_or_when_fresh(self):
        with switched(push_nades=True):
            b = FakeBot(clear=True)
            b.remotes[4] = Remote(4, 200.0, 0.0)
            self.assertFalse(PN.maybe(b, 4.0))
            b = FakeBot(move=(-1.0, 0.0))
            b.remotes[4] = Remote(4, 200.0, 0.0)
            self.assertFalse(PN.maybe(b, 4.0))
            b = FakeBot()
            b.remotes[4] = Remote(4, 200.0, 0.0)
            b.remotes[5] = Remote(5, 210.0, 20.0, enemy=False)
            self.assertFalse(PN.maybe(b, 4.0))
            b = FakeBot()
            b.remotes[4] = Remote(4, 200.0, 0.0)
            self.assertFalse(PN.maybe(b, 0.5))              # just lost: the gun's business
            self.assertFalse(PN.maybe(b, 30.0))             # too long ago

    def test_cook_leaves_the_fuse_for_the_flight(self):
        rng = random.Random(2)
        for d in (100.0, 200.0, 300.0):
            c = PN.cook_for((0.0, 0.0, 0.0), (d, 0.0, 0.0), rng)
            self.assertTrue(0.0 <= c <= 1.6)


if __name__ == '__main__':
    unittest.main()
