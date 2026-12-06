"""FTB228 guards: a bot climbs out of the water where its path crosses the bank (switch shore_climbs).

Rig card, Getaway, 2026-11-16 23:53 (55fb02c): a bomb carrier stood in the sea 3 m south of the
site for 38 s, back and forth, and never planted. The grid joins the sea's cells (height -48, the
water surface) and the shore's (-37) as plain neighbours, a rise of 1.1 m with no climb mark; the
planner goes that way, and since the step test follows the mesh (FTB233) the step is refused. A
player climbs out there: the player's own soldier left Getaway's sea with the climb state.

* from the water at (-313, -48, 946) with the path going on to the site, the blocked step starts
  a climb onto the shore at -37, and the bot gets there;
* with the path staying in the water nothing starts;
* the same bank from dry ground on a cell without the game's mark is still not climbed (crates
  are never vaulted: test_climb), and with the switch off the shore is as before.
"""
import os
import unittest

from runner import bot_runner as R  # noqa: F401
from runner import climb as C
from runner.tests import test_replay as T
from runner.tests.test_off_grid import bot_on
from brain import switches
from brain.interface import Vec3

SEA = (-313.0, -48.0, 946.0)                 # Getaway, in the sea south of site 0
ON = [Vec3(-31.3, 93.2, -3.7), Vec3(-31.3, 92.0, -3.7)]      # the path goes on to the shore
STAY = [Vec3(-29.0, 95.5, -4.8), Vec3(-27.0, 96.0, -4.8)]    # the path stays in the water


@unittest.skipUnless(os.path.isfile(T.HUNT), 'live hunt log not present')
class ShoreClimbTests(unittest.TestCase):
    def setUp(self):
        self.old = switches._values
        switches._values = dict(switches.DEFAULTS, shore_climbs=True, climb_states=True)
        self.bot, _ = bot_on("villa", SEA, secs=0.02)
        self.bot.pos, self.bot.climb, self.bot.over_check = SEA, None, 0.0

    def tearDown(self):
        switches._values = self.old

    def path(self, pts):
        self.bot.brain.nav.path, self.bot.brain.nav.index = list(pts), 0

    def test_out_of_the_sea_onto_the_shore(self):
        bot = self.bot
        self.assertTrue(bot.world.mesh.in_water(*SEA))
        self.path(ON)
        self.assertTrue(C.begin(bot, 10.0, SEA[0], SEA[2] - 3.0))
        self.assertEqual(bot.climb['kind'], 'climb')
        self.assertAlmostEqual(bot.climb['to'][1], -37.0, delta=0.5)
        self.assertLess(bot.climb['to'][2], 941.0)
        self.assertLess(bot.climb['t1'] - 10.0, 1.0, 'a low ledge: the short climb')
        now = 10.0
        while bot.climb is not None:
            now += 0.02
            C.advance(bot, now, 0.02)
            self.assertLess(now, 12.0)
        self.assertAlmostEqual(bot.pos[1], -37.0, delta=0.5)
        self.assertIsNotNone(bot.nav.node_at(*bot.pos))

    def test_not_when_the_path_stays_in_the_water(self):
        self.path(STAY)
        self.assertFalse(C.begin(self.bot, 10.0, SEA[0], SEA[2] - 3.0))
        self.assertIsNone(self.bot.climb)

    def test_switch_off(self):
        switches._values['shore_climbs'] = False
        self.path(ON)
        self.assertFalse(C.begin(self.bot, 10.0, SEA[0], SEA[2] - 3.0))


if __name__ == '__main__':
    unittest.main()
