"""FTB432 guards: weapon handling by gun and range (switch gun_handling, brain\\gun_handling.py).

* a burst-mode gun past 30 m (in effective range) fires fewer pulls a minute than with the switch
  off, and the same close in; automatic guns, sniper rifles and shotguns are left as they were;
* a single-shot sniper rifle's first round on a new man inside 22 m waits for its scope (never
  sooner); past 22 m and on other guns nothing changes;
* switch off: nothing.
"""
import random
import unittest

from runner import bot_runner as R  # noqa: F401  (sets the brain path)
from runner import weapons
from runner.firing import Trigger
from brain import fightfeel, gun_handling, switches


def rounds(gun, dist_m, on, secs=60.0, seed=5):
    switches._values = dict(switches.DEFAULTS, gun_handling=on, human_pulls=False)
    rng = random.Random(seed)
    w = weapons.get(gun)
    t = Trigger(w.get("class"), "tryhard", rng, rhythm=fightfeel.rhythm_for("tryhard", w.get("class"), rng))
    t.apply_profile(*weapons.fire_profile(gun))
    t.effective_m, t.max_m = 45.0, 80.0
    n, now = 0, 0.0
    while now < secs:
        n += t.want_shot(now, True, dist_m)
        now += 0.005
    return n


class Bot:
    def __init__(self, gun="sniper", auto=False, dist=10.0):
        self.rng = random.Random(3)
        self.gun = gun
        self.trigger = Trigger(gun, "sniper", random.Random(3))
        self.trigger.auto = auto
        self.spotted = None
        self.dist = dist

    def aim_distance(self):
        return self.dist


class GunHandlingTests(unittest.TestCase):
    def tearDown(self):
        switches._values = None

    def test_burst_gun_paced_at_long_range_only(self):
        self.assertLess(rounds("M16A2", 38.0, True), rounds("M16A2", 38.0, False) * 0.95)
        self.assertEqual(rounds("M16A2", 15.0, True), rounds("M16A2", 15.0, False))
        self.assertEqual(rounds("AK_47", 38.0, True), rounds("AK_47", 38.0, False))
        self.assertEqual(rounds("SPAS15", 38.0, True), rounds("SPAS15", 38.0, False))
        self.assertEqual(rounds("M40A1", 38.0, True), rounds("M40A1", 38.0, False))

    def test_runner_hook_is_this_module(self):
        self.assertIs(R.GUNHAND, gun_handling)                  # not the runner's own GUNS table

    def test_quick_scope_close_in(self):
        switches._values = dict(switches.DEFAULTS, gun_handling=True)
        b = Bot()
        b.spotted = 4
        gun_handling.quick_scope(b, 20.0)
        self.assertTrue(20.4 <= b.trigger.not_before <= 20.7)
        b.trigger.not_before = 25.0                              # never sooner than it was
        b.spotted = 5
        gun_handling.quick_scope(b, 20.0)
        self.assertEqual(b.trigger.not_before, 25.0)
        for bot in (Bot(dist=30.0), Bot(gun="assault_rifle", auto=True), Bot(auto=True)):
            bot.spotted = 4
            gun_handling.quick_scope(bot, 20.0)
            self.assertEqual(bot.trigger.not_before, 0.0)
        switches._values = dict(switches.DEFAULTS, gun_handling=False)
        b = Bot()
        b.spotted = 4
        gun_handling.quick_scope(b, 20.0)
        self.assertEqual(b.trigger.not_before, 0.0)


if __name__ == "__main__":
    unittest.main()
