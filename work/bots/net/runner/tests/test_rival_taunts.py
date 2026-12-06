"""Rivals (FTB488, switch rivalries): a rival's kill of the player taunts more often, through the
same taunt_moments path (voice.kill boost): still no taunt from a non-taunter, still the per-bot
gap between taunts, never a typed line."""
import random
import unittest

from runner import voice as V
from brain import personas, switches


def box(seed, taunter=True):
    b = V.VoiceBox(personas.PERSONAS['newbie'], 'seal', random.Random(seed))
    b.room = V.RoomTaunts()
    b.tm_taunter = taunter
    return b


def taunts(b, t0, t1, dt=0.05):
    out, t = [], t0
    while t < t1:
        out += [o for o in b.tick(t, 102, alive=True, live=True) if o.line in V.TAUNTS]
        t += dt
    return out


class RivalTauntTests(unittest.TestCase):
    def setUp(self):
        switches._values = dict(switches.DEFAULTS, taunt_moments=True, rivalries=True)

    def tearDown(self):
        switches._values = None

    def count(self, boost, taunter=True, n=300):
        got = 0
        for seed in range(n):
            b = box(seed, taunter)
            b.kill(10.0, boost=boost)
            got += len(taunts(b, 10.0, 18.0))
        return got

    def test_boost_raises_the_kill_taunt(self):
        plain, rival = self.count(1.0), self.count(2.2)
        self.assertGreater(rival, plain * 1.5)
        self.assertEqual(self.count(2.2, taunter=False), 0)

    def test_gap_and_no_typing_kept(self):
        b = box(3)
        times, t = [], 0.0
        for k in range(80):
            b.kill(t, boost=2.2)
            got = taunts(b, t, t + 6.0)
            self.assertFalse([o for o in got if o.app == V.CHAT_APP])
            times += [o.t for o in got]
            t += 6.0
        self.assertGreater(len(times), 3)
        self.assertGreaterEqual(min(y - x for x, y in zip(times, times[1:])), V.TM_GAP - 0.01)


if __name__ == '__main__':
    unittest.main()
