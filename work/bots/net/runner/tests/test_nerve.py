"""FTB436 guards: panic and nerve (switch nerve, brain\\nerve.py).

* a Hit makes the bot jumpy for 1-3 s: its turn swings past the shooter and settles, its rounds
  carry extra error (never less), a spray waits for its attention and goes wild, a duck crouches;
* the lone survivor crouches in spells and stands in between (still moving, never a camp), not
  with the bomb or in a late round; it takes no FTB334 run and no first-round push;
* switch off: nothing.
"""
import math
import random
import unittest

from runner import bot_runner as R  # noqa: F401  (sets the brain path)
from runner.firing import Trigger
from brain import nerve, switches


class Bot:
    def __init__(self, seed=1):
        self.rng = random.Random(seed)
        self.trigger = Trigger("assault_rifle", "tryhard", random.Random(seed))
        self.alive = True
        self.yaw = 0.0
        self.pos = None
        self.brain = None


class Ctx:
    def __init__(self, last=True, carrying=None, late=False):
        self.snap = object()
        self._last, self._late = last, late
        self.me = type("M", (), {"carrying": carrying})()

    def last_alive(self):
        return self._last

    def late_round(self):
        return self._late


class NerveTests(unittest.TestCase):
    def setUp(self):
        switches._values = dict(switches.DEFAULTS, nerve=True)

    def tearDown(self):
        switches._values = None

    def test_jumpy_after_a_hit(self):
        b = Bot()
        self.assertEqual(nerve.swing(b, 10.0), 0.0)
        b.last_hit_t = 10.0
        nerve.tick(b, 10.0)
        until = b._nerve["until"]
        self.assertTrue(11.0 <= until <= 13.0)
        s0, s1 = abs(nerve.swing(b, 10.0)), abs(nerve.swing(b, 10.8))
        self.assertGreater(s0, math.radians(4.9))
        self.assertLess(s1, s0 * 0.25)                          # it settles
        offs = [nerve.round_off(b, 10.5) for _ in range(500)]
        self.assertGreater(sum(abs(y) for y, _ in offs) / 500.0, math.radians(0.8))
        self.assertEqual(nerve.round_off(b, until + 0.1), (0.0, 0.0))

    def test_spray_and_duck_wait_for_attention(self):
        sprays = ducks = 0
        for i in range(300):
            b = Bot(seed=i)
            b.last_hit_t = 50.0
            self.assertFalse(nerve.tick(b, 50.0))               # nothing at once
            s = b._nerve
            if s["spray"] is not None:
                sprays += 1
                self.assertGreaterEqual(s["spray"][0], 50.25)
                self.assertTrue(nerve.tick(b, s["spray"][0] + 0.01))
                self.assertFalse(nerve.tick(b, s["spray"][1] + 0.01))
            if s["duck"] is not None:
                ducks += 1
                self.assertEqual(nerve.stance(b, s["duck"][0] + 0.01, "stand", True), "crouch")
                self.assertEqual(nerve.stance(b, 50.0, "stand", True), "stand")
        self.assertTrue(40 < sprays < 140 and 50 < ducks < 160, (sprays, ducks))

    def test_lone_survivor_crouches_in_spells(self):
        b = Bot()
        b.brain = Ctx()
        seen, now = [], 0.0
        while now < 60.0:
            seen.append(nerve.stance(b, now, "stand", False))
            now += 0.1
        low = seen.count("crouch") / float(len(seen))
        self.assertTrue(0.4 < low < 0.8, low)
        self.assertEqual(nerve.stance(b, 70.0, "stand", True), "stand")     # its fights are its own
        for c in (Ctx(last=False), Ctx(carrying="bomb"), Ctx(late=True)):
            b = Bot()
            b.brain = c
            self.assertEqual(nerve.stance(b, 1.0, "stand", False), "stand")
        b = Bot()
        b.brain, b.reset_t = Ctx(), 100.0
        self.assertEqual(nerve.stance(b, 102.0, "stand", False), "stand")   # not before mates report in
        self.assertTrue(nerve.alone(Ctx()))
        self.assertFalse(nerve.alone(Ctx(carrying="bomb")))

    def test_runner_hook_is_this_module(self):
        self.assertIs(R.NERVE, nerve)

    def test_switch_off(self):
        switches._values = dict(switches.DEFAULTS, nerve=False)
        b = Bot()
        b.brain = Ctx()
        b.last_hit_t = 10.0
        self.assertFalse(nerve.tick(b, 10.5))
        self.assertEqual(nerve.swing(b, 10.1), 0.0)
        self.assertEqual(nerve.stance(b, 1.0, "stand", False), "stand")
        self.assertFalse(nerve.alone(Ctx()))


if __name__ == "__main__":
    unittest.main()
