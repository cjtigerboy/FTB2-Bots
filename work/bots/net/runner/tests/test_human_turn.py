"""human_turn guards: outside fights the view turns the way Clayton's thumb does (fitted to his own turn stick,
9 sessions, 72 alive min; cloud smooth/fit_steps.py), and fights keep the game's turn rate.

* the stick is picked from the turn's size: a 6 degree look is a small stick, a 120 degree turn tops out at 37;
* it starts at once at part of its rate and builds (no flat full-stick turn from the first packet);
* field 19 keeps the real client's sign, goes back to 0 when the turn ends, and the other screen's
  jump at each heading update stays small (FTB262 contract);
* a bot with its gun raised turns as before (29 on the first packet of a 120 degree turn);
* a standing bot whose wanted heading jitters by a degree or two does not rock: each step only goes toward
  the wanted heading, never past it, so the view never swings back on a still target, and it moves less than
  the flat turn does on the same jitter.
"""
import unittest

from runner import bot_runner as R
from runner.tests.test_net_feel import NetFeelBase, wrap16


class HumanTurnTests(NetFeelBase):
    sw = {'turn_stick_sign': True, 'head_beat': True, 'human_turn': True}

    def setUp(self):
        super().setUp()
        self.bot.raised, self.bot.fire_t = False, -99.0      # out of the fight the replay left it in

    def test_stick_by_turn_size(self):
        small = self.turn(6.0, 0.8)
        self.assertTrue(small)
        self.assertLessEqual(max(abs(f) for _, _, f in small), 6)
        big = self.turn(120.0, 2.0)
        peak = max(abs(f) for _, _, f in big)
        self.assertGreater(peak, 29, 'a big turn goes past the old flat 150 deg/s')
        self.assertLessEqual(peak, 37)

    def test_quick_start_then_build(self):
        sent = self.turn(120.0, 2.0)
        first = abs(sent[0][2])
        peak = max(abs(f) for _, _, f in sent)
        self.assertGreater(first, 5)
        self.assertLess(first, peak, 'the stick builds after its first jump')

    def test_sign_end_and_snap(self):
        for by in (120.0, -120.0):
            sent = self.turn(by, 2.0)
            worst = 0.0
            for (t0, h0, f0), (t1, h1, f1) in zip(sent, sent[1:]):
                dh = wrap16(h1 - h0)
                if f0 and abs(dh) > 50:
                    self.assertEqual(f0 > 0, dh > 0)
                drawn = f0 * R.TURN_DEG_PER_UNIT * (t1 - t0)
                worst = max(worst, abs(dh * 360.0 / 65536.0 - drawn))
            self.assertEqual(sent[-1][2], 0, 'the last heading update says the turn is over')
            self.assertLess(worst, 8.0)

    def jitter(self, seconds=3.0, amp=2.0):
        """Stand still with the wanted heading jittering by +-amp deg every 0.1 s (a held angle, a look
        offset); returns [(want left before the pass, yaw step)] per pass."""
        import math, random
        bot, rng, base, out = self.bot, random.Random(7), self.bot.yaw, []
        nxt = self.t
        for _ in range(int(seconds / (1.0 / 30.0))):
            self.t += 1.0 / 30.0
            if self.t >= nxt:
                bot.target_yaw = R.wrap_angle(base + math.radians(rng.uniform(-amp, amp)))
                nxt = self.t + 0.1
            bot.clock = (lambda v: (lambda: v))(self.t)
            left, y0 = R.wrap_angle(bot.target_yaw - bot.yaw), bot.yaw
            bot.integrate(self.t)
            bot.stick = (0, 0)
            bot.send_state(self.t)
            out.append((left, R.wrap_angle(bot.yaw - y0)))
        return out

    def test_standing_jitter_does_not_rock(self):
        steps = self.jitter()
        for left, step in steps:
            if step:
                self.assertEqual(step > 0, left > 0, 'a step goes toward the wanted heading')
            self.assertLessEqual(abs(step), abs(left) + 1e-9, 'never past it')
        travel = sum(abs(s) for _, s in steps)
        from brain import switches
        old = self.old
        self.setUp()                                    # the same stand again, the switch off
        self.old = old
        switches._values['human_turn'] = False
        flat = sum(abs(s) for _, s in self.jitter())
        self.assertLess(travel, flat, 'the thumb follows a jittering target less than the flat turn')

    def test_still_target_never_swings_back(self):
        import math
        bot = self.bot
        for by in (3.0, 40.0, 150.0):
            bot.target_yaw = R.wrap_angle(bot.yaw + math.radians(by))
            signs = set()
            for _ in range(90):
                self.t += 1.0 / 30.0
                y0 = bot.yaw
                bot.integrate(self.t)
                d = R.wrap_angle(bot.yaw - y0)
                if abs(d) > 1e-9:
                    signs.add(d > 0)
            self.assertEqual(len(signs), 1, 'one way only, %s deg' % by)
            self.assertAlmostEqual(R.wrap_angle(bot.target_yaw - bot.yaw), 0.0, places=6)

    def test_fights_keep_the_game_rate(self):
        self.bot.raised = True
        self.bot.fire_t = self.t
        sent = self.turn(120.0, 0.6)
        self.assertEqual(abs(sent[0][2]), 29)


class HumanTurnOffTests(NetFeelBase):
    sw = {'turn_stick_sign': True, 'head_beat': True, 'human_turn': False}   # the switch off

    def test_off_is_the_flat_turn(self):
        sent = self.turn(120.0, 0.6)
        self.assertEqual(abs(sent[0][2]), 29)


if __name__ == '__main__':
    unittest.main()
