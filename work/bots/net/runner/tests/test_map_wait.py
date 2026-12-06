"""FTB367 map_wait: after a map loads, no brain and no fail-safe until the spawn on it."""
import unittest

from runner import bot_runner as R
from runner import maps as MAPS
from runner.tests.test_map_switch import MapSwitchTests
from brain.tests.roles_rig import switched


class MapWaitTests(MapSwitchTests):
    def test_no_brain_until_the_spawn(self):
        bot = self.bot
        ticks = {'n': 0}
        old = MAPS.table().find('poppy-field', 'DEMOLITION')
        new = MAPS.table().find('heroin-complex', 'SUPPRESSION')
        with switched(map_wait=True):
            bot.mission_changed(old, new, 'test')
            real = bot.brain.tick

            def counting(snap):
                ticks['n'] += 1
                return real(snap)
            bot.brain.tick = counting
            self.walk(50)
            self.assertEqual(ticks['n'], 0)
            self.assertTrue(bot.map_wait)
            bot.new_life(bot.pick_spawn())
            self.assertFalse(bot.map_wait)
            self.walk(50)
            self.assertGreater(ticks['n'], 0)

    def test_off_as_before(self):
        bot = self.bot
        n = {'n': 0}
        with switched(map_wait=False):
            bot.mission_changed(MAPS.table().find('poppy-field', 'DEMOLITION'),
                                MAPS.table().find('heroin-complex', 'SUPPRESSION'), 'test')
            real = bot.brain.tick
            bot.brain.tick = lambda snap: (n.__setitem__('n', n['n'] + 1), real(snap))[1]
            self.walk(50)
        self.assertGreater(n['n'], 0)


del MapSwitchTests

if __name__ == '__main__':
    unittest.main()
