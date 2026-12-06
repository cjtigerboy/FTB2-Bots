"""Bot movement and accuracy against Clayton's measured numbers."""

import math
import os
import random
import unittest

from runner import bot_runner as R
from runner.tests.test_replay import run_replay, HUNT


@unittest.skipUnless(os.path.isfile(HUNT), 'live hunt log not present')
class MotionTests(unittest.TestCase):
    def speed_for(self, stick, seconds=1.0):
        best = (0.0, [])
        for k in range(8):                               # a direction with open ground
            bot, _ = run_replay(HUNT, until=100)
            s = bot.nav.spawns('DEM', side=1)[0]
            bot.pos = (s['x'], s['y'], s['z'])
            bot.yaw = bot.target_yaw = k * math.pi / 4
            bot.stance = 'stand'
            bot.speed = 0.0
            t = bot.clock()
            bot.last_int = t
            start = bot.pos
            samples = []
            # drive it as play does: a wanted world direction (steady_steer turns it into the pad
            # against the heading each packet carries); without steady_steer, the sticks as given
            way = bot.yaw + math.atan2(stick[1], stick[0])
            bot.neutral_until = bot.stop_t = -99.0
            bot.slide = None
            bot.oct = None                              # the pad direction the replay ended on
            for i in range(int(seconds / 0.01)):
                bot.stick = stick
                if getattr(bot, "steer_mode", None) is not None:
                    bot.steer_mode = ("world", way)
                t += 0.01
                bot.integrate(t)
                samples.append(bot.speed)
            v = math.dist((start[0], start[2]), (bot.pos[0], bot.pos[2])) / seconds
            if v > best[0]:
                best = (v, samples)
        return best

    def test_speeds_match_measured(self):
        fwd, ramp = self.speed_for((127, 0))
        side, _ = self.speed_for((0, 127))
        self.assertAlmostEqual(fwd, 58.0, delta=8.0)          # Clayton forward: 57.8 u/s median
        self.assertAlmostEqual(side, 38.0, delta=6.0)         # Clayton sideways: 38.3 u/s median
        self.assertLess(ramp[0], 0.5 * ramp[-1])              # no instant full speed
        self.assertLess(side, fwd)


if __name__ == '__main__':
    unittest.main()
