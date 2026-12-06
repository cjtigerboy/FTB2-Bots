"""Guards: scoreboard totals and the hostile window.

Run-20261116-075421 (3-round room, two games):
* at every round reset our full soldier object carried fields 12-17 = 0 and pulled the match
  totals (15-17) back to zero on the host until the next stat send; the host's own soldier only
  zeroes them for a new game;
* bots sent 343 Hits in round over (phase 4), 183 in the lobby and loading (1, 2) and killed each
  other while the next game loaded (two kills with no feed line); 38 Hits landed in the first
  1.5 s after a round reset (two fresh soldiers damaged at spawn). The host's own soldier only
  took damage in phase 3.
"""
import os
import unittest

from ftb2proto.frames import parse_frame
from ftb2proto.messages import Hit, parse_messages
from runner.tests.test_replay import HUNT, run_replay


def stat_sends(sent, seal, after=0.0):
    """(time, kind, {field: value}) for fields 15-17 in every soldier update we sent."""
    out = []
    for t, d in sent:
        if t < after:
            continue
        f = parse_frame(d)
        for b in (f.blocks or []):
            try:
                msgs = parse_messages(b.payload)
            except Exception:
                continue
            for m in msgs:
                dec = m.decoded
                if m.name in ('FieldUpdate', 'ObjectUpdate') and dec is not None and dec.cls == 0 and dec.obj == seal:
                    v = {i: x for i, x in dec.fields if 15 <= i <= 17}
                    if v:
                        out.append((t, m.name, v))
    return out


def hits_sent(sent, after=0.0):
    n = 0
    for t, d in sent:
        if t < after:
            continue
        f = parse_frame(d)
        for b in (f.blocks or []):
            try:
                n += sum(1 for m in parse_messages(b.payload) if m.name == 'Hit')
            except Exception:
                pass
    return n


@unittest.skipUnless(os.path.isfile(HUNT), 'live hunt log not present')
class PlayWindowTests(unittest.TestCase):
    def setUp(self):
        self.bot, self.sent = run_replay(HUNT, until=200)
        self.assertTrue(self.bot.alive)
        self.seal = self.bot.obj_base + 2

    def test_totals_survive_a_round_reset(self):
        bot = self.bot
        bot.score.kill()
        bot.score.kill()
        bot.score.death()
        t0 = bot.clock()
        bot.reset_t = -99.0
        bot.new_round("test")
        sends = stat_sends(self.sent, self.seal, after=t0)
        self.assertTrue(any(k == 'ObjectUpdate' for _, k, _ in sends), sends)
        for _, kind, v in sends:
            self.assertEqual((v.get(15), v.get(16), v.get(17)), tuple(bot.score.game), (kind, v))

    def test_no_stat_decreases_within_a_match(self):
        bot = self.bot
        before = len(self.sent)
        for i in range(3):
            bot.score.kill()
            bot.reset_t = -99.0
            bot.new_round("test %d" % i)
        last = {}
        for _, kind, v in stat_sends(self.sent[before:], self.seal):
            for i, x in v.items():
                self.assertGreaterEqual(x, last.get(i, 0), 'field %d went down (%s)' % (i, kind))
                last[i] = x

    def test_no_hits_outside_live_play(self):
        bot = self.bot
        bot.phase = 4                         # round over
        self.assertFalse(bot.live())
        n0 = hits_sent(self.sent)
        for _ in range(50):
            bot.shoot_round(bot.clock())
        self.assertEqual(hits_sent(self.sent), n0)

    def test_hits_ignored_between_rounds_and_just_after_a_reset(self):
        bot = self.bot
        shooter = next(iter(bot.remotes))
        hit = Hit(shooter, self.seal, 0x25, 20, 0, 0x02)      # torso, 140 points
        for phase in (1, 2, 4, 6, 7):
            bot.phase = phase
            bot.take_hit(hit)
            self.assertEqual(bot.health, 1.0, 'phase %d' % phase)
        bot.phase = 3
        now = bot.clock()
        bot.reset_t = now - 1.0
        bot.take_hit(hit)
        self.assertEqual(bot.health, 1.0, 'a Hit 1.0 s after the reset is from the last round')
        bot.reset_t = now - 2.0
        bot.take_hit(hit)
        self.assertLess(bot.health, 1.0, 'a Hit 2 s into the round counts')


if __name__ == '__main__':
    unittest.main()
