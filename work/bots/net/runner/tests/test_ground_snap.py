"""FTB261 guards: a bot's sent height is the drawn floor where the nav runs under it (switch ground_snap).

Player report, 2026-11-17: "sometimes when I using R to lockon it pulls the lockon down and I cant
aim". The host's lock-on aims at a node of the drawn body (PRX trace, protocol-research/lock-on),
and the host draws a remote soldier at its sent height. Sweep card line on b2984f9: alive bots sat
a median 0-0.6 units under the collision floor, Thin Ice's east slope 1-3.5 units (a third of the
samples there).
* under the floor by up to GROUND_UP: the floor; on or over it, or deeper (inside cover): nothing;
* a bot sends the floor's height while alive; switch off sends the nav height as before;
* a body in water starts to sink only once its death (the dead flag) has gone out.
"""
import os
import unittest

from runner import bot_runner as R
from runner import sight
from runner.tests import test_replay as T
from brain import switches

SLOPE = ((990.0, 1380.0), 30.59)       # Thin Ice, the east slope strip of the card


class GroundTests(unittest.TestCase):
    def test_under_the_floor_gives_the_floor(self):
        m = sight.load_mesh("poland-winter")
        (x, z), floor = SLOPE
        self.assertAlmostEqual(R.ground_y(m, x, floor - 1.5, z), floor, delta=0.1)
        self.assertAlmostEqual(R.ground_y(m, x, floor - 3.0, z), floor, delta=0.1)

    def test_on_over_or_deep_under_gives_nothing(self):
        switches._values = dict(switches.DEFAULTS, ground_deep=False)
        try:
            m = sight.load_mesh("poland-winter")
            (x, z), floor = SLOPE
            self.assertIsNone(R.ground_y(m, x, floor + 0.5, z))
            self.assertIsNone(R.ground_y(m, x, floor - 5.0, z))
            self.assertIsNone(R.ground_y(None, x, floor, z))
        finally:
            switches._values = None

    def test_deep_under_the_one_floor_gives_the_floor(self):
        """FTB267: Thin Ice's Merc ramp, sweep run-20261117-133523: the nav 3-5 units under the
        only surface there (nav 27.13 at (984, 1401.6), floor 31.9)."""
        m = sight.load_mesh("poland-winter")
        for (x, z), floor in (SLOPE, ((980.0, 1400.0), 31.9), ((980.0, 1460.0), 32.93)):
            self.assertAlmostEqual(R.ground_y(m, x, floor - 4.8, z), floor, delta=0.1)
            self.assertAlmostEqual(R.ground_y(m, x, floor - 5.5, z), floor, delta=0.1)
            self.assertIsNone(R.ground_y(m, x, floor - 6.5, z))
            self.assertIsNone(R.ground_y(m, x, floor + 0.5, z))

    def test_never_past_a_floor_the_bot_stands_on(self):
        """Thin Ice (960, 1460): a deck at 34.51 over the slope at 33.17. Standing on the slope
        sends nothing; under it (nav 31.98) the slope, not the deck. A floor with a surface
        4-5.5 over it: standing on the floor sends nothing."""
        m = sight.load_mesh("poland-winter")
        self.assertIsNone(R.ground_y(m, 960.0, 33.17, 1460.0))
        self.assertAlmostEqual(R.ground_y(m, 960.0, 31.98, 1460.0), 33.17, delta=0.1)  # the slope, not the deck
        under = self.layered(m)
        self.assertIsNotNone(under, "a map spot with a floor and a surface 4-5.5 over it")
        x, z, low, high = under
        self.assertIsNone(R.ground_y(m, x, low + 0.1, z), (x, z, low, high))

    @staticmethod
    def layered(m):
        skip = [((k >> 8) & 0xFF) == 0x3C for k in m.mat]
        for x in range(800, 1200, 4):
            for z in range(1200, 1700, 4):
                r = m._cast((x, 80.0, z), (x, -20.0, z), False, skip)
                if r is None or r[1] < 0:
                    continue
                hi = 80.0 - 100.0 * r[0]
                q = m._cast((x, hi - 0.05, z), (x, -20.0, z), False, skip)
                if q is None or q[1] < 0:
                    continue
                lo = hi - 0.05 - (hi - 0.05 + 20.0) * q[0]
                if 4.0 <= hi - lo <= 5.5:
                    return x, z, lo, hi
        return None


@unittest.skipUnless(os.path.isfile(T.HUNT), 'live hunt log not present')
class SendTests(unittest.TestCase):
    def tearDown(self):
        switches._values = None

    def sent_y(self, on):
        switches._values = dict(switches.DEFAULTS, ground_snap=on, slope_body=False)   # FTB530 adds a skin on top
        bot, _ = T.run_replay(T.HUNT, until=100)
        m = bot.world.mesh
        x, z = bot.pos[0], bot.pos[2]
        skip = [((k >> 8) & 0xFF) == 0x3C for k in m.mat]
        t, _k = m._cast((x, bot.pos[1] + 30.0, z), (x, bot.pos[1] - 30.0, z), False, skip)
        floor = bot.pos[1] + 30.0 - 60.0 * t
        bot.pos = (x, floor - 1.5, z)
        bot.sent.pop(1, None)
        bot.last["pos"] = -99.0
        bot.link.send_unreliable = lambda *a, **k: None
        bot.link.send_reliable = lambda *a, **k: None
        bot.send_state(bot.clock())
        return bot.sent.get(1), floor

    def test_alive_bot_sends_the_floor(self):
        y, floor = self.sent_y(True)
        self.assertAlmostEqual(y, floor, delta=0.1)

    def test_switch_off_sends_the_nav_height(self):
        y, floor = self.sent_y(False)
        self.assertAlmostEqual(y, floor - 1.5, delta=0.01)


if __name__ == "__main__":
    unittest.main()
