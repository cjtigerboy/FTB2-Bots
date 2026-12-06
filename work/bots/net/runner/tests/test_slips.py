"""FTB427 guards: more human slips (switch human_slips, brain\\slips.py).

* a panic spray: close surprise contacts only, after the bot's own reaction time, the trigger held
  (more rounds) and the rounds wide (fewer Hits per round than a plain aim);
* a forgotten reload: only after a fight that ended with a low magazine; it blocks reloads by choice
  until the next contact and never a dry gun's;
* a point-blank whiff: only inside 4 m, the first few shots only;
* worse players slip more; switch off: nothing happens.
"""
import math
import random
import unittest

from runner import bot_runner as R  # noqa: F401  (sets the brain path)
from runner.firing import Trigger
from brain import slips, switches
from brain.difficulty import Skill


class Bot:
    def __init__(self, level=0.0, seed=1, gun="assault_rifle"):
        self.rng = random.Random(seed)
        self.ident = type("I", (), {"skill": Skill.from_level(level, random.Random(seed))})()
        self.trigger = Trigger(gun, "tryhard", random.Random(seed))
        self.spotted = None
        self.alive = True
        self.react = 0.5
        self.shots = 0


def contacts(level, dist_m, n=400, gun="assault_rifle"):
    panics = whiffs = 0
    for i in range(n):
        b = Bot(level, seed=i, gun=gun)
        b.spotted = 7
        slips.tick(b, 100.0, dist_m)
        s = b._slips
        panics += s["panic"] is not None
        whiffs += s["whiff"] is not None
    return panics, whiffs


class SlipTests(unittest.TestCase):
    def setUp(self):
        switches._values = dict(switches.DEFAULTS, human_slips=True)

    def tearDown(self):
        switches._values = None

    def test_rare_and_more_for_weaker_bots(self):
        worst, _ = contacts(0.0, 8.0)
        best, _ = contacts(1.0, 8.0)
        self.assertGreater(worst, best)
        self.assertLess(worst / 400.0, 0.25)
        self.assertEqual(contacts(0.0, 20.0)[0], 0)            # not at range
        self.assertEqual(contacts(0.0, 8.0, gun="sniper")[0], 0)   # automatic guns only

    def test_panic_waits_for_reaction_holds_and_goes_wide(self):
        for i in range(400):
            b = Bot(0.0, seed=i)
            b.spotted = 7
            slips.tick(b, 100.0, 8.0)
            if b._slips["panic"] is not None:
                break
        start, end, sig = b._slips["panic"]
        self.assertGreaterEqual(start, 100.5)                   # never before its own reaction
        self.assertFalse(slips.tick(b, 100.2, 8.0))
        self.assertTrue(slips.tick(b, start + 0.01, 8.0))
        self.assertEqual(b.trigger.burst_left, b.trigger.mag)  # held down
        offs = [slips.round_off(b, start + 0.02) for _ in range(300)]
        body = math.atan(0.35 / 8.0)
        inside = sum(abs(y) < body and abs(p) < math.atan(0.9 / 8.0) for y, p in offs) / 300.0
        self.assertLess(inside, 0.15)                          # almost every round wide
        self.assertFalse(slips.tick(b, end + 0.01, 8.0))
        self.assertEqual(b.trigger.burst_left, 0)
        self.assertGreater(b.trigger.pause_until, end)

    def test_forgotten_reload(self):
        got = 0
        for i in range(400):
            b = Bot(0.0, seed=i)
            b.spotted = 7
            slips.tick(b, 100.0, 30.0)
            b.trigger.mag = 5
            b.spotted = None
            slips.tick(b, 110.0, 999.0)
            if slips.forgets_reload(b):
                got += 1
                b.trigger.mag = 0
                self.assertFalse(slips.forgets_reload(b))      # a dry gun reloads
                b.trigger.mag = 5
                b.spotted = 8
                slips.tick(b, 130.0, 30.0)
                self.assertFalse(slips.forgets_reload(b))      # carried into the next fight, then gone
        self.assertTrue(0 < got < 100)
        b = Bot(0.0, seed=1)
        b.spotted = 7
        slips.tick(b, 100.0, 30.0)
        b.spotted = None                                        # a full magazine is never forgotten
        slips.tick(b, 110.0, 999.0)
        self.assertFalse(slips.forgets_reload(b))

    def test_whiff_point_blank_first_shots(self):
        self.assertEqual(contacts(0.0, 6.0)[1], 0)
        for i in range(400):
            b = Bot(0.0, seed=i)
            b.spotted = 7
            slips.tick(b, 100.0, 3.0)
            if b._slips["whiff"] is not None and b._slips["panic"] is None:
                break
        n = b._slips["whiff"]["left"]
        wide = 0
        for shot in range(1, 10):
            b.shots = shot
            y, _ = slips.round_off(b, 101.0)
            wide += abs(y) > math.radians(5.0)
        self.assertEqual(wide, n)

    def test_runner_hook_is_this_module(self):
        self.assertIs(R.SLIPS, slips)

    def test_switch_off(self):
        switches._values = dict(switches.DEFAULTS, human_slips=False)
        b = Bot(0.0, seed=1)
        b.spotted = 7
        self.assertFalse(slips.tick(b, 100.0, 3.0))
        self.assertEqual(slips.round_off(b, 100.0), (0.0, 0.0))
        self.assertFalse(slips.forgets_reload(b))


if __name__ == "__main__":
    unittest.main()
