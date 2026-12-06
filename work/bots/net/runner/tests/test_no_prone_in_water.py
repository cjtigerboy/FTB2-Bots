"""FTB223 guards: no bot goes prone in water (switch no_prone_in_water).

The game does not let a player lie down in water (player report, 2026-11-16). Water is in the
collision mesh as its own surface type (0x3c) over a bed up to a metre lower: the river on
Rockslide, the creek on Silent Canyon, the sea on Getaway and Tripwire, the river on Bad Habit.
* the mesh knows the water surface over a point, and feet on a deck over the sea are not in it;
* maps without water have none;
* a bot told to go prone in the river crouches instead, a prone bot that gets into water rises
  at once, and on dry ground prone is as before;
* switch off: prone in water as before.
"""
import os
import unittest

from runner import bot_runner as R
from runner import sight
from runner.tests import test_replay as T
from runner.tests.test_off_grid import bot_on
from brain import switches
from brain.interface import Intent, Stance, Vec3

RIVER = ("morocco-rockslide", (989.0, -110.6, -201.0))        # in the river
BANK = ("morocco-rockslide", (209.0, -100.0, 819.0))          # the island's shore, a metre over it
CREEK = ("poppy-field", (527.0, -19.5, -561.0))               # on the creek's bed, surface -17
SEA = ("water-rig", (1563.0, -27.0, 388.0))                   # at sea level
DECK = ("water-rig", (403.0, 110.0, 418.0))                   # a deck 13.7 m over the sea
SHALLOWS = ("villa", (-345.0, -48.0, 1000.0))                 # the sea off Getaway's shore
WET = ("morocco-rockslide", "poppy-field", "villa", "water-rig", "heroin-complex")
DRY = ("morocco-market", "poland-winter", "fort", "soviet-base", "chile-neighborhood", "border-town", "dam")


class WaterSurfaceTests(unittest.TestCase):
    def test_water_is_known_where_it_is(self):
        for map_id, p in (RIVER, CREEK, SEA):
            m = sight.load_mesh(map_id)
            self.assertIsNotNone(m.water_y(p[0], p[2]), (map_id, p))
            self.assertTrue(m.in_water(*p), (map_id, p))
        self.assertAlmostEqual(sight.load_mesh(RIVER[0]).water_y(RIVER[1][0], RIVER[1][2]), -110.6, places=1)
        self.assertAlmostEqual(sight.load_mesh(CREEK[0]).water_y(CREEK[1][0], CREEK[1][2]), -17.0, delta=0.2)

    def test_over_the_water_is_not_in_it(self):
        for map_id, p in (DECK, BANK):
            m = sight.load_mesh(map_id)
            self.assertFalse(m.in_water(*p), (map_id, p))
        self.assertAlmostEqual(sight.load_mesh(DECK[0]).water_y(DECK[1][0], DECK[1][2]), -27.0, places=1)

    def test_which_maps_have_water(self):
        for map_id in WET:
            m = sight.load_mesh(map_id)
            m.water_y(0.0, 0.0)
            self.assertTrue(m._wet, map_id)
        for map_id in DRY:
            m = sight.load_mesh(map_id)
            self.assertIsNone(m.water_y(m.x0 + 50.0, m.z0 + 50.0), map_id)
            self.assertEqual(m._wet, {}, map_id)

    def test_off_the_map_is_dry(self):
        m = sight.load_mesh(RIVER[0])
        self.assertIsNone(m.water_y(m.x0 - 500.0, m.z0 - 500.0))


def told_prone(bot, now):
    it = Intent(stance=Stance.PRONE, fire=True)
    bot.decide(it, now)
    return bot.stance


@unittest.skipUnless(os.path.isfile(T.HUNT), 'live hunt log not present')
class NoProneInWaterTests(unittest.TestCase):
    def tearDown(self):
        switches._values = None

    def test_prone_in_the_river_is_a_crouch(self):
        bot, notes = bot_on(RIVER[0], RIVER[1], secs=0.05)
        bot.pos = RIVER[1]
        bot.stance, bot.stance_t = "stand", -99.0
        self.assertTrue(bot.in_water())
        self.assertEqual(told_prone(bot, bot.clock() + 10.0), "crouch")
        self.assertTrue(any(n.startswith("no prone in water") for n in notes), notes[-3:])

    def test_a_prone_bot_rises_as_it_enters_the_water(self):
        bot, _ = bot_on(RIVER[0], RIVER[1], secs=0.05)
        now = bot.clock() + 10.0
        bot.pos = BANK[1]
        bot.stance, bot.stance_t = "stand", -99.0
        self.assertFalse(bot.in_water())
        self.assertEqual(told_prone(bot, now), "prone")                 # dry ground: as before
        bot.pos = RIVER[1]
        self.assertEqual(told_prone(bot, now + 0.1), "crouch")          # no wait for the stance hold

    def test_switch_off_is_the_rule_before(self):
        switches._values = dict(switches.DEFAULTS, no_prone_in_water=False)
        bot, _ = bot_on(RIVER[0], RIVER[1], secs=0.05)
        bot.pos = RIVER[1]
        bot.stance, bot.stance_t = "stand", -99.0
        self.assertEqual(told_prone(bot, bot.clock() + 10.0), "prone")


if __name__ == "__main__":
    unittest.main()
