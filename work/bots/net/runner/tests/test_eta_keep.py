"""FTB248 guards: the fuse rule does not search for a path on every step (switch eta_keep).

Rig card, Tripwire, 2026-11-17 (1eb79aa): for the 20 s after a plant the fleet's loop passes
took 96 to 171 ms at 91 % of a core. While a bomb lies at their base every defender asks on
every step whether it can still reach and defuse it, and each question ran one whole path
search across the map. The fleet is one thread, so all bots stood still for it.

* over a second of steps a defender searches once, not a hundred times; with the switch off it
  searches every step as before;
* between searches the kept length follows the bot: 100 units nearer is 100 units less;
* a search comes again after ETA_KEEP_S, and at once for a bomb somewhere else;
* the first search waits by the soldier's number (0 to 0.56 s), with the straight-line guess
  until then, so a team does not search in one pass;
* a search that finds no path keeps "no path" (the straight-line guess) for the same time.
"""
import random
import unittest

from runner import bot_runner as R  # noqa: F401  (puts the brain on the path)
from runner import objectives as O
from brain import switches
from brain.personas import PERSONAS

OWN = (0.0, 0.0, -500.0)
ENEMY = (0.0, 0.0, 500.0)
FAR = (0.0, 0.0, 300.0)


class EtaKeepTests(unittest.TestCase):
    def setUp(self):
        self.old = switches._values
        switches._values = dict(switches.DEFAULTS, eta_keep=True)
        self.calls = []

    def tearDown(self):
        switches._values = self.old

    def demo(self, seal=802, factor=2.0):
        def path_len(a, b):
            self.calls.append((a, b))
            return None if factor is None else O.hdist(a, b) * factor
        sites = O.Sites('test', (0.0, 0.0, 0.0), {0: [ENEMY], 1: [OWN]}, {0: [], 1: []})
        d = O.Demolition(seal, O.MERC_MASK, sites, PERSONAS['objective'], random.Random(1), path_len)
        d.role = 'defend'
        d.on_bomb_state([(0, OWN), (1, O.PLANTED), (2, 4), (3, 0)], 100.0, full=True)
        return d

    def test_one_search_a_second_not_one_a_step(self):
        d = self.demo()
        near = (0.0, 0.0, -100.0)                    # 800 units of path: 13.8 s and the 5 s defuse fit the fuse
        for i in range(100):
            g = d.goal(100.0 + i * 0.01, near, {})
            self.assertEqual(g.reason, 'run to defuse')
        self.assertEqual(len(self.calls), 1)
        switches._values['eta_keep'] = False
        del self.calls[:]
        for i in range(100):
            d.goal(101.0 + i * 0.01, near, {})
        self.assertGreaterEqual(len(self.calls), 100)

    def test_the_kept_length_follows_the_bot(self):
        d = self.demo()
        first = d.eta(FAR, OWN, now=100.0)
        self.assertAlmostEqual(first, 800.0 * 2.0 / O.RUN_SPEED, places=3)
        nearer = (0.0, 0.0, 200.0)
        self.assertAlmostEqual(d.eta(nearer, OWN, now=100.5), (1600.0 - 100.0) / O.RUN_SPEED, places=3)
        self.assertEqual(len(self.calls), 1)

    def test_again_after_the_keep_time_and_for_another_bomb(self):
        d = self.demo()
        d.eta(FAR, OWN, now=100.0)
        d.eta(FAR, OWN, now=100.0 + O.ETA_KEEP_S - 0.05)
        self.assertEqual(len(self.calls), 1)
        d.eta(FAR, OWN, now=100.0 + O.ETA_KEEP_S + 0.05)
        self.assertEqual(len(self.calls), 2)
        d.eta(FAR, (300.0, 0.0, -500.0), now=100.0 + O.ETA_KEEP_S + 0.1)
        self.assertEqual(len(self.calls), 3)

    def test_the_first_search_waits_by_soldier_number(self):
        for seal, lag in ((802, 0.0), (102, 0.08), (702, 0.56)):
            del self.calls[:]
            d = self.demo(seal=seal)
            guess = d.eta(FAR, OWN, now=100.0)
            if lag:
                self.assertEqual(self.calls, [], seal)
                self.assertAlmostEqual(guess, 800.0 * O.PATH_FACTOR / O.RUN_SPEED, places=3)
                d.eta(FAR, OWN, now=100.0 + lag - 0.01)
                self.assertEqual(self.calls, [], seal)
            d.eta(FAR, OWN, now=100.0 + lag + 0.001)
            self.assertEqual(len(self.calls), 1, seal)

    def test_no_path_is_kept_too(self):
        d = self.demo(factor=None)
        for i in range(50):
            got = d.eta(FAR, OWN, now=100.0 + i * 0.01)
            self.assertAlmostEqual(got, 800.0 * O.PATH_FACTOR / O.RUN_SPEED, places=3)
        self.assertEqual(len(self.calls), 1)

    def test_without_a_time_it_searches_as_before(self):
        d = self.demo()
        d.eta(FAR, OWN)
        d.eta(FAR, OWN)
        self.assertEqual(len(self.calls), 2)


if __name__ == '__main__':
    unittest.main()
