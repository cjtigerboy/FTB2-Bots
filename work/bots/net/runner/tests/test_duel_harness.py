"""The duel harness itself: spots are what they claim, a duel is decided by Hits counted once,
and the summary carries the yardstick numbers."""

import os
import unittest

from runner.tests import duel_harness as D

def setUpModule():
    from brain import switches as _sw
    _sw.use_landed(True)          # FTB257: these tests compare with the defaults as they landed


def tearDownModule():
    from brain import switches as _sw
    _sw.use_landed(False)


@unittest.skipUnless(os.path.isfile(D.HUNT), 'live hunt log not present')
class DuelHarnessTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.probe = D.spawned_bot(1, 0.5)

    def tearDown(self):
        D.switches._values = None

    def test_spots(self):
        bot = self.probe
        for dist in (5.0, 30.0):
            for a, b in D.find_spots(bot, dist, 'open', 4):
                self.assertAlmostEqual(((a[0] - b[0]) ** 2 + (a[2] - b[2]) ** 2) ** 0.5, dist * 10.0, delta=0.5)
                self.assertTrue(D._clear(bot, a, b) and D._clear(bot, b, a))
                self.assertFalse(D.hides(bot, a, b) or D.hides(bot, b, a))
            for a, b in D.find_spots(bot, dist, 'cover', 4):
                self.assertTrue(D._clear(bot, a, b) and D._clear(bot, b, a))
                self.assertTrue(any(r <= 30.0 for r, _ in D.hides(bot, a, b)))
                self.assertTrue(any(r <= 30.0 for r, _ in D.hides(bot, b, a)))

    def test_duels_are_decided_and_hits_count_once(self):
        D.set_switches()
        spots = D.find_spots(self.probe, 15.0, 'open', 6)
        rows = [D.duel(500 + i, spots[i]) for i in range(6)]
        decided = [r for r in rows if r.get('winner') is not None]
        self.assertGreaterEqual(len(decided), 4)
        for r in decided:
            if r.get('blast'):
                continue
            pellets = 8 if 'shotgun' in r['classes'] else 1
            self.assertLessEqual(r['hits'], r['rounds_per_kill'] * pellets, r)     # no Hit lands twice
            self.assertGreaterEqual(r['duel_time'], 0.0)
        for r in rows:
            for first in r['first_round']:
                self.assertTrue(first is None or first >= 0.2, r)     # nobody fires the instant he appears
        s = D.summary(rows)
        for key in ('duel_time_median', 'hits_per_s_median', 'rounds_per_kill_median', 'head_share', 'still_share',
                    'first_round_median'):
            self.assertIn(key, s)

    def test_same_seed_same_duel(self):
        D.set_switches()
        spot = D.find_spots(self.probe, 15.0, 'open', 1)[0]
        self.assertEqual(D.duel(77, spot), D.duel(77, spot))

    def test_feel_hooks_are_inert_while_the_switch_is_off(self):
        D.set_switches()
        spot = D.find_spots(self.probe, 15.0, 'open', 1)[0]
        seen = []
        D.duel(78, spot, setup=lambda bot: seen.append((bot.trigger.rhythm, bot.trigger.not_before)))
        self.assertEqual(seen, [(None, 0.0), (None, 0.0)])
        D.set_switches(('burst_discipline',))
        seen = []
        D.duel(78, spot, setup=lambda bot: seen.append(bot.trigger.rhythm))
        self.assertTrue(all(isinstance(x, D.fightfeel.Rhythm) for x in seen))


if __name__ == '__main__':
    unittest.main()
