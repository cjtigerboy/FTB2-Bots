"""FTB370 water_bed: a wading bot is sent on the bed, not on the water's surface."""
import os
import unittest

from runner import bot_runner as R
from runner.tests.test_replay import HUNT, run_replay
from brain import switches


class Mesh:
    """Water surface at y = 0 over x < 1000; bed at -6 under it."""
    mat = [0x3C00, 0x4000]

    def water_y(self, x, z):
        return 0.0 if x < 1000 else None

    def in_water(self, x, y, z):
        return x < 1000 and -30.0 <= y <= 1.5

    def _cast(self, a, b, both, skip):
        top, low = a[1], b[1]
        if low > -6.0 or top < -6.0:
            return None
        return ((top - -6.0) / (top - low), 1)


@unittest.skipUnless(os.path.isfile(HUNT), "live hunt log not present")
class WaterBedTests(unittest.TestCase):
    def setUp(self):
        self.old = switches._values
        self.bot, _ = run_replay(HUNT, until=100)
        self.bot.world.mesh = Mesh()
        self.sent = []
        self.bot.link.send = lambda msgs, *a, **k: self.sent.extend(msgs)

    def tearDown(self):
        switches._values = self.old

    def sent_y(self, on, x):
        switches._values = dict(switches.DEFAULTS, water_bed=on, ground_snap=False)
        self.bot.pos = (x, 0.0, 500.0)
        self.bot.alive = True
        self.bot.sent = {}
        self.bot.last = {}
        got = []
        orig = R.build_field_update

        def spy(cls, obj, fields):
            got.extend(fields)
            return orig(cls, obj, fields)
        R.build_field_update = spy
        try:
            self.bot.send_state(100.0)
        finally:
            R.build_field_update = orig
        return dict(got).get(1)

    def test_wading_bot_sent_on_the_bed(self):
        self.assertAlmostEqual(self.sent_y(True, 500.0), -6.0, places=3)

    def test_off_or_dry_as_before(self):
        self.assertEqual(self.sent_y(False, 500.0), 0.0)
        self.assertEqual(self.sent_y(True, 1500.0), 0.0)


if __name__ == "__main__":
    unittest.main()
