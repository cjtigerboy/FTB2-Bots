"""Guards from run-20261116-090656 (Bad Habit -> Silent Canyon at 09:15:55): six bots threw on
every tick after the map switch (a teammate's old-map position had no node on the new nav) and
the manager dropped them.

* a map switch with other soldiers' old-map positions, before and after, runs 100 ticks with
  no fault;
* None, NaN and off-map positions into every map entry point the brain uses never raise;
* a fault in brain.tick keeps the runner sending, and repeated faults rebuild the brain.
"""
import math
import os
import random
import unittest

from runner import bot_runner as R
from runner import maps as MAPS
from runner.tests.test_replay import HUNT, run_replay


@unittest.skipUnless(os.path.isfile(HUNT), 'live hunt log not present')
class MapSwitchTests(unittest.TestCase):
    def setUp(self):
        self.bot, self.sent = run_replay(HUNT, until=200)
        self.assertTrue(self.bot.alive)

    def walk(self, ticks):
        bot = self.bot
        t = bot.clock()
        for _ in range(ticks * 10):            # brain at 10 Hz, main loop every 10 ms
            t += 0.01
            bot.clock = (lambda v: (lambda: v))(t)
            bot.walk(t)

    def plant_old_positions(self, x):
        for i, r in enumerate(list(self.bot.remotes.values())):
            r.life = 1
            r.team_mask = self.bot.team_mask if i % 2 else (0x40000001 if self.bot.team_mask != 0x40000001 else 0x80000100)
            r.x, r.y, r.z = x + i * 37.0, -500.0, x - i * 53.0

    def test_switch_with_old_positions_runs_clean(self):
        bot = self.bot
        old = MAPS.table().find('poppy-field', 'DEMOLITION')
        new = MAPS.table().find('heroin-complex', 'SUPPRESSION')
        self.assertIsNotNone(new)
        self.plant_old_positions(9000.0)
        bot.mission_changed(old, new, 'test')
        self.assertEqual(bot.map_nav_id, 'heroin-complex')
        self.assertTrue(all(r.life != 1 for r in bot.remotes.values()), 'old positions forgotten')
        self.plant_old_positions(-7000.0)       # stale updates arriving after the switch
        bot.pos = (bot.pos[0] + 4000.0, bot.pos[1], bot.pos[2] - 4000.0)   # even our own
        self.walk(100)
        self.assertEqual(getattr(bot, 'faults', {}), {})

    def test_fault_in_brain_keeps_sending(self):
        bot = self.bot
        calls = {'state': 0}
        orig = bot.send_state

        def counting(now):
            calls['state'] += 1
            return orig(now)
        bot.send_state = counting
        first = bot.brain

        def broken(snap):
            raise TypeError("'<' not supported between instances of 'NoneType' and 'int'")
        bot.brain.tick = broken
        self.walk(10)
        self.assertGreater(calls['state'], 50, 'the runner kept its send loop')
        self.assertTrue(any('TypeError' in k for k in bot.faults))
        self.assertIsNot(bot.brain, first, 'repeated faults rebuild the brain')


class SafeMapFuzzTests(unittest.TestCase):
    def test_bad_points_never_raise(self):
        from brain.worldmap import load_map
        from brain.interface import Vec3
        try:
            m = load_map('heroin-complex', 'SUPPRESSION')
        except FileNotFoundError:
            self.skipTest('nav not present')
        rng = random.Random(3)
        good = m.random_point(rng)
        bad = [None, Vec3(float('nan'), 0.0, 0.0), Vec3(1e6, -1e6, 1e6), Vec3(-900.0, 900.0, -50.0),
               Vec3(float('inf'), 1.0, 1.0), (0.0, 0.0, 0.0)]
        for p in bad:
            q = m.random_point(rng, near=p, radius=6.0)
            self.assertTrue(all(math.isfinite(c) for c in q), (p, q))
            m.nearest_walkable(p)
            self.assertIn(m.line_of_sight(p, good), (True, False))
            self.assertIn(m.line_of_sight(good, p), (True, False))
            m.find_path(p, good)
            m.find_path(good, p)


if __name__ == '__main__':
    unittest.main()
