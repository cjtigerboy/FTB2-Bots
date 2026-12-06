"""Guard bands for bot accuracy and time to kill: later tuning must not drift.

Target bands: a settled, standing, still average bot lands
10 m 50-85 %, 20 m 15-32 %, 40 m 5-16 % of its rounds on a standing target; the best skill stays
under 45 % at 20 m (no aimbots); a 20 m rifle duel (4 torso hits) takes 1.5-2.5 s of trigger time
for the average bot.
"""
import math
import os
import random
import unittest

from runner import bot_runner as R
from runner import weapons
Vec3 = R.Vec3
from runner.firing import Trigger
from runner.tests.test_replay import run_replay, HUNT

BANDS = {10.0: (0.50, 0.85), 20.0: (0.15, 0.32), 40.0: (0.05, 0.16)}


def hit_rate(bot, dist_m, n=1500, seed=1):
    """Rounds that land on a standing target dist_m ahead, aim settled, shooter still."""
    bot.rng = random.Random(seed)
    me = bot.vec(*bot.pos)
    target = R.Remote(999)
    target.life, target.team_mask, target.seen = 1, 0x40000001 if bot.team_mask == 0x80000100 else 0x80000100, True
    target.x, target.y, target.z = bot.pos[0] + dist_m * 10.0, bot.pos[1], bot.pos[2]
    target.stance = "stand"
    bot.remotes = {999: target}
    bot.world.line_of_sight = lambda a, b: True
    bot.world.mesh = None                            # an open range: no walls for the last look either (FTB170)
    bot.revealed = lambda r: True
    bot.link.send_reliable = lambda *a, **k: None
    bot.say = lambda *a, **k: None
    bot.stance = "stand"
    bot.move = Vec3()
    t = bot.vec(target.x, target.y, target.z)
    bot.yaw = math.atan2(t.y - me.y, t.x - me.x)
    bot.pitch = math.atan2((t.z + R.EYE["stand"] - 0.3) - (me.z + R.EYE["stand"]), dist_m)
    bot.aim_err0, bot.spotted_t = 0.0, -99.0
    bot.trigger.recoil = 0.0
    bot.stats = {}
    for _ in range(n):
        bot.trigger.recoil = 0.0
        bot.shoot_round(0.0)
    return bot.stats.get("rounds_hit", 0) / float(bot.stats.get("rounds", 1))


@unittest.skipUnless(os.path.isfile(HUNT), 'live hunt log not present')
class AccuracyBandTests(unittest.TestCase):
    def bot(self, level=None):
        bot, _ = run_replay(HUNT, until=100)
        if level is not None:
            bot.ident.skill.level = level
            if hasattr(bot, "aim_sigma"):
                del bot.aim_sigma
        return bot

    def test_average_bot_by_range(self):
        bot = self.bot(0.45)
        for d, (lo, hi) in BANDS.items():
            r = hit_rate(bot, d)
            self.assertTrue(lo <= r <= hi, "%.0f m: %.2f outside %.2f-%.2f" % (d, r, lo, hi))

    def test_best_bot_is_no_aimbot(self):
        from brain.tests.roles_rig import switched
        with switched(aim_tune=False):
            self.assertLess(hit_rate(self.bot(0.99), 20.0), 0.45)
        # FTB329 aim_tune (player report, 2026-11-17: a modest accuracy tune at range): a still,
        # set best bot at 20 m may land a little more, never half its rounds
        with switched(aim_tune=True):
            self.assertLess(hit_rate(self.bot(0.99), 20.0), 0.50)

    def test_rifle_duel_time_to_kill(self):
        """Trigger time for 4 torso hits at 20 m with the average hit rate, AK-47 rhythm."""
        p = hit_rate(self.bot(0.45), 20.0)
        rng = random.Random(3)
        times = []
        for k in range(300):
            trig = Trigger("assault_rifle", "tryhard", random.Random(k))
            prof = weapons.fire_profile("AK_47")
            if prof:
                trig.apply_profile(*prof)
            t, hits = 0.0, 0
            while hits < 4 and t < 20.0:
                if trig.want_shot(t, True, 20.0) and rng.random() < p:
                    hits += 1
                t += 0.01
            times.append(t)
        times.sort()
        med = times[len(times) // 2]
        self.assertTrue(1.5 <= med <= 2.5, "20 m TTK median %.2f s" % med)


if __name__ == '__main__':
    unittest.main()
