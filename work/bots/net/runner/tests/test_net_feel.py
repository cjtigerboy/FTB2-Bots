"""FTB262-264 guards: what a bot's soldier sends for turning and dying, against the real client's stream.

* FTB262 (turn_stick_sign): field 19 has the sign the real client's stream shows (+1 turns field 11
  up by about 5.2 deg/s), says the turn still to come over the next heading slot, and goes back to 0
  with its own heading update when the turn ends. Off: the old backwards value.
* FTB263 (host_kill_now): a bot killed by the room host's player (objects under 100) sends its death
  within a frame; killed by another bot it still waits 0.15-0.3 s (FTB038).
* FTB264 (head_beat): with 33 ms passes a turning bot sends heading every 0.1 s, never closer than
  0.05 s; off: every 0.133 s.
"""
import math
import unittest

from runner import bot_runner as R
from brain import switches  # noqa: E402  (bot_runner puts work/bots on the path)
from runner.tests.test_replay import run_replay, HUNT
from runner.tests.test_fields import sent_fields

PASS = 1.0 / 30.0


def heads(bot, start):
    """[(field 11, field 19)] of the unreliable heading updates sent since `start`, one per packet
    (each update goes to the host and to every peer)."""
    out = []
    for c, n, f in sent_fields(bot, start):
        d = dict(f)
        if c == 'unreliable' and 11 in d and 19 in d:
            if not out or out[-1] != (d[11], d[19]):
                out.append((d[11], d[19]))
    return out


def wrap16(v):
    return (v + 32768) % 65536 - 32768


class NetFeelBase(unittest.TestCase):
    sw = {}

    def setUp(self):
        self.old = switches._values
        switches._values = dict(switches.DEFAULTS, **self.sw)
        self.bot, _ = run_replay(HUNT, until=100)
        self.t = self.bot.clock()
        self.bot.stick = (0, 0)
        self.bot.target_yaw = self.bot.yaw

    def tearDown(self):
        switches._values = self.old

    def turn(self, by_deg, seconds):
        """Turn the body by `by_deg` (brain yaw, counter-clockwise) and run passes for `seconds`;
        returns [(time, field 11, field 19)] as sent."""
        bot = self.bot
        bot.target_yaw = R.wrap_angle(bot.yaw + math.radians(by_deg))
        out = []
        n = len(bot.psp.pdp.sent)
        for _ in range(int(seconds / PASS)):
            self.t += PASS
            bot.clock = (lambda v: (lambda: v))(self.t)
            bot.target_yaw = bot.target_yaw
            bot.integrate(self.t)
            bot.stick = (0, 0)
            m = len(bot.psp.pdp.sent)
            bot.send_state(self.t)
            for h, f in heads(bot, m):
                out.append((self.t, h, f))
            n = len(bot.psp.pdp.sent)
        return out


class TurnStickSignTests(NetFeelBase):
    sw = {'turn_stick_sign': True, 'head_beat': True}

    def test_stick_sign_matches_the_heading_change(self):
        for by in (120.0, -120.0):
            sent = self.turn(by, 1.5)
            pairs = 0
            for (t0, h0, f0), (t1, h1, f1) in zip(sent, sent[1:]):
                dh = wrap16(h1 - h0)
                if f0 and abs(dh) > 50:
                    pairs += 1
                    self.assertEqual(f0 > 0, dh > 0, 'field 19 %d, heading moved %d' % (f0, dh))
            self.assertGreaterEqual(pairs, 3)
            # counter-clockwise in brain yaw is heading down: negative field 19
            self.assertLess(sent[0][2], 0) if by > 0 else self.assertGreater(sent[0][2], 0)

    def test_stick_back_to_zero_after_the_turn(self):
        sent = self.turn(40.0, 1.0)
        self.assertTrue(sent)
        self.assertEqual(sent[-1][2], 0, 'the last heading update says the turn is over')
        # no turn stick left on while the heading stands still
        before = len(self.bot.psp.pdp.sent)
        self.turn(0.0, 0.5)
        self.assertEqual(heads(self.bot, before), [])

    def test_stick_says_the_turn_ahead(self):
        # a short turn of 6 degrees: the stick is the rate that finishes it in one slot, not full
        sent = self.turn(6.0, 0.5)
        self.assertTrue(sent)
        self.assertLess(abs(sent[0][2]), 29)

    def test_host_snap_is_small(self):
        """The other screen turns by field 19 x 5.2 deg/s until the next heading: the jump it makes
        at each heading update stays small through a whole 150-degree turn."""
        sent = self.turn(150.0, 2.0)
        worst = 0.0
        for (t0, h0, f0), (t1, h1, f1) in zip(sent, sent[1:]):
            drawn = f0 * R.TURN_DEG_PER_UNIT * (t1 - t0)
            real = wrap16(h1 - h0) * 360.0 / 65536.0
            worst = max(worst, abs(real - drawn))
        self.assertLess(worst, 8.0)


class TurnStickOffTests(NetFeelBase):
    sw = {'turn_stick_sign': False, 'head_beat': False}

    def test_switch_off_sends_the_old_value(self):
        sent = self.turn(120.0, 0.6)
        self.assertTrue(sent)
        self.assertEqual(sent[0][2], 29, 'the old sign: brain rate / 5.2')


class HeadBeatTests(NetFeelBase):
    sw = {'turn_stick_sign': True, 'head_beat': True}

    def gaps(self):
        bot = self.bot
        times = []
        for _ in range(4):
            sent = self.turn(150.0, 1.0)
            sent += self.turn(-150.0, 1.0)
        times = [t for t, h, f in sent]
        return [b - a for a, b in zip(times, times[1:])]

    def test_ten_a_second_on_33_ms_passes(self):
        g = sorted(self.gaps())
        self.assertTrue(g)
        self.assertAlmostEqual(g[len(g) // 2], 0.1, delta=0.005)
        self.assertGreaterEqual(g[0], 0.05)


class HeadBeatOffTests(HeadBeatTests):
    sw = {'turn_stick_sign': True, 'head_beat': False}

    def test_ten_a_second_on_33_ms_passes(self):
        g = sorted(self.gaps())
        self.assertAlmostEqual(g[len(g) // 2], 4 * PASS, delta=0.005)


class HostKillTests(NetFeelBase):
    sw = {'host_kill_now': True}

    def test_host_kill_goes_out_within_a_frame(self):
        bot = self.bot
        bot.die(4, weapon=58)
        self.assertLessEqual(bot.death_msg_due - bot.clock(), 0.03 + 1e-9)

    def test_bot_kill_still_waits(self):
        bot = self.bot
        bot.die(1102, weapon=58)
        self.assertGreaterEqual(bot.death_msg_due - bot.clock(), 0.15)

    def test_death_sent_on_the_next_pass(self):
        bot = self.bot
        bot.die(4, weapon=58)
        n = len(bot.psp.pdp.sent)
        self.t += 0.034
        bot.clock = (lambda v: (lambda: v))(self.t)
        bot.walk(self.t)
        lives = [dict(f).get(30) for c, nm, f in sent_fields(bot, n) if 30 in dict(f)]
        self.assertIn(2, lives)
        self.assertIsNone(bot.death_msg_due)


class HostKillOffTests(NetFeelBase):
    sw = {'host_kill_now': False}

    def test_switch_off_waits_as_before(self):
        bot = self.bot
        bot.die(4, weapon=58)
        self.assertGreaterEqual(bot.death_msg_due - bot.clock(), 0.15)


if __name__ == '__main__':
    unittest.main()
