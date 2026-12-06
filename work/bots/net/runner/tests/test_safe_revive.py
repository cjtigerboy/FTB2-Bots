"""Smart revives (FTB429; switch safe_revive).

* a body nobody known is watching: the revive job goes out at once;
* a body in the clear line of an enemy this bot saw a moment ago: no job; a bot with a smoke
  throws it between the shooter and the body and goes after the cloud had time; one without
  waits a beat in cover and looks again; once the shooter is out of its memory it goes;
* a wall between shooter and body, or an enemy it never saw: no wait;
* the wait does not count as walking time for the body (the WALK_S give-up);
* its own random stream.
"""
import random
import unittest

from runner import bot_runner  # noqa: F401  (puts the brain package on the path)
from runner import coords
from runner import grenades as GR
from runner import revive as RV
from runner import safe_revive as SR
from brain.interface import Vec3


class Remote:
    def __init__(self, obj, x, y, z, enemy, life=1):
        self.obj, self.x, self.y, self.z, self.is_enemy, self.life = obj, x, y, z, enemy, life
        self.seen_t = -99.0
        self.hit_us_t = -99.0
        self.killer = 0xFFFF


class Link:
    def __init__(self):
        self.notes = []

    def note(self, s):
        self.notes.append(s)


class Bot:
    def __init__(self, smokes=0, wall=False):
        self.pos = (0.0, 0.0, 0.0)
        self.remotes = {}
        self.link = Link()
        self.wall = wall
        self.world = self
        self.rng = random.Random(1)
        self.smoker = GR.Thrower(self, count=smokes, cooldown=(15.0, 25.0))
        self.thrower = GR.Thrower(self, count=0)
        self.flasher = GR.Thrower(self, count=0)
        self.launcher = GR.Thrower(self, count=0)
        self.reviver = RV.Reviver(random.Random(2))
        self.held = []
        self.clouds = []

    def vec(self, x, y, z):
        return coords.to_brain(x, y, z, Vec3)

    def enemy(self, r):
        return r.is_enemy

    def line_of_sight(self, a, b):
        return not self.wall

    def smoke_between(self, a, b, now):
        return bool(self.clouds)

    def live(self, late=False):
        return True

    def hold_item(self, item, mode):
        self.held.append(item)


class GateTests(unittest.TestCase):
    def setUp(self):
        self.bot = Bot()
        self.body = (150.0, 0.0, 0.0)          # 15 m ahead
        self.bot.remotes[42] = Remote(42, 150.0, 0.0, 0.0, False, life=2)

    def shooter(self, seen_ago=1.0, now=100.0):
        r = self.bot.remotes[7] = Remote(7, 450.0, 0.0, 0.0, True)
        r.seen_t = now - seen_ago
        r.seen_pos = (r.x, r.y, r.z)
        return r

    def test_nobody_watching_goes_at_once(self):
        self.assertTrue(SR.gate(self.bot, 42, self.body, 100.0))

    def test_a_known_shooter_with_a_line_keeps_it_back_then_it_goes(self):
        self.shooter()
        self.assertFalse(SR.gate(self.bot, 42, self.body, 100.0))
        self.assertFalse(SR.gate(self.bot, 42, self.body, 100.5))      # the beat in cover
        self.assertTrue(any('waiting in cover' in n for n in self.bot.link.notes))
        self.assertTrue(SR.gate(self.bot, 42, self.body, 100.0 + SR.THREAT_S + 4.0))    # he is out of mind

    def test_a_wall_or_an_unseen_enemy_is_no_reason(self):
        self.shooter(seen_ago=SR.THREAT_S + 5.0)
        self.assertTrue(SR.gate(self.bot, 42, self.body, 100.0))
        bot = Bot(wall=True)
        bot.remotes = self.bot.remotes
        self.shooter()
        self.assertTrue(SR.gate(bot, 42, self.body, 100.0))

    def test_a_smoke_goes_over_the_body_first(self):
        bot = Bot(smokes=2)
        bot.remotes = self.bot.remotes
        self.bot = bot
        self.shooter()
        self.assertFalse(SR.gate(bot, 42, self.body, 100.0))
        self.assertEqual(bot.held, [GR.SMOKE])
        x, _, z = bot.smoker.target
        self.assertGreater(x, self.body[0])                # between the body and the shooter
        self.assertLess(x, 450.0)
        self.assertFalse(SR.gate(bot, 42, self.body, 103.0))
        self.assertTrue(SR.gate(bot, 42, self.body, 100.0 + SR.SMOKE_WAIT_S + 0.1))

    def test_the_wait_is_not_walking_time(self):
        self.bot.reviver.walking = (42, 90.0)
        self.shooter()
        SR.gate(self.bot, 42, self.body, 100.0)
        self.assertIsNone(self.bot.reviver.walking)

    def test_own_random_stream(self):
        self.shooter()
        state = self.bot.rng.getstate()
        SR.gate(self.bot, 42, self.body, 100.0)
        self.assertEqual(self.bot.rng.getstate(), state)


if __name__ == '__main__':
    unittest.main()
