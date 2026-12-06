"""Guards for FTB215 (switch steady_scope): a sniper bot that stands still with its man in the
scope lands far more of its shots than a rifle at range, and nothing else changes.

Bands for the average bot (skill 0.45), still, target standing, shots 2 s apart: 40 m 40-65 %,
60 m 25-45 %, 100 m 8-25 %; the best skill stays under 65 % at 60 m (capable, not overpowered);
close in the scope is clumsy (20 m under 80 %). Walking, a target seen for a moment only, a
second shot at once: as without the switch. Rifles and automatic sniper rifles: untouched.
"""
import os
import random
import time
import unittest

from runner import bot_runner as R
from brain import switches                                    # noqa: E402 (bot_runner puts work\bots on the path)
from runner.tests import test_accuracy as TA
from runner.tests.test_replay import run_replay, HUNT

Vec3 = R.Vec3


def rate(bot, dist_m, n=900, seed=1, gap=2.0, running=False, moving=False, fresh=False):
    TA.hit_rate(bot, dist_m, n=1, seed=seed)                 # an open range with one standing target
    bot.rng = random.Random(seed)
    bot.stats = {}
    target = bot.remotes[999]
    target.fwd = 30 if running else 0
    bot.spotted = 999
    bot.move = Vec3(1.0, 0.0, 0.0) if moving else Vec3()
    now = 100.0
    for _ in range(n):
        now += gap
        bot.spotted_t = now - 0.2 if fresh else -99.0
        bot.trigger.recoil = 0.0
        target.pos_t = time.time()
        bot.shoot_round(now)
    return bot.stats.get("rounds_hit", 0) / float(bot.stats.get("rounds", 1))


@unittest.skipUnless(os.path.isfile(HUNT), 'live hunt log not present')
class SteadyScopeTests(unittest.TestCase):
    def setUp(self):
        self.old = switches._values
        switches._values = dict(switches.DEFAULTS, steady_scope=True, bot_lock_on=False)   # FTB523 locks inside 60 m

    def tearDown(self):
        switches._values = self.old

    def bot(self, level=0.45, gun="sniper", auto=False):
        bot, _ = run_replay(HUNT, until=100)
        bot.ident.skill.level = level
        if hasattr(bot, "aim_sigma"):
            del bot.aim_sigma
        bot.gun, bot.trigger.auto, bot.weapon_name = gun, auto, "M40A1" if gun == "sniper" else bot.weapon_name
        return bot

    def test_average_sniper_by_range(self):
        bot = self.bot()
        for d, (lo, hi) in {40.0: (0.40, 0.65), 60.0: (0.25, 0.45), 100.0: (0.08, 0.25)}.items():
            r = rate(bot, d)
            self.assertTrue(lo <= r <= hi, "%.0f m: %.2f outside %.2f-%.2f" % (d, r, lo, hi))
        self.assertLess(rate(bot, 20.0), 0.80, 'the scope is clumsy close in')

    def test_far_better_than_a_rifle_at_range(self):
        sniper, rifle = self.bot(), self.bot(gun="assault_rifle", auto=True)
        self.assertGreater(rate(sniper, 60.0), 4.0 * max(0.01, rate(rifle, 60.0)))

    def test_the_best_sniper_is_no_aimbot(self):
        self.assertLess(rate(self.bot(0.99), 60.0), 0.65)

    def test_only_still_settled_and_between_shots(self):
        bot = self.bot()
        steady = rate(bot, 60.0)
        for name, kw in (('walking', dict(moving=True)), ('a man seen a moment ago', dict(fresh=True)),
                         ('a second shot at once', dict(gap=0.5))):
            self.assertLess(rate(bot, 60.0, **kw), 0.3 * steady, name)
        self.assertLess(rate(bot, 60.0, running=True), 0.6 * steady, 'a running man')

    def test_off_and_other_weapons_are_as_before(self):
        rifle = self.bot(gun="assault_rifle", auto=True)
        on = rate(rifle, 40.0)
        vint = rate(self.bot(auto=True), 60.0)               # an automatic sniper rifle sprays as a rifle does
        switches._values = dict(switches.DEFAULTS, steady_scope=False, bot_lock_on=False)
        self.assertEqual(rate(rifle, 40.0), on)
        self.assertEqual(rate(self.bot(auto=True), 60.0), vint)
        self.assertLess(rate(self.bot(), 60.0), 0.10, 'the sniper without the switch')


if __name__ == '__main__':
    unittest.main()
