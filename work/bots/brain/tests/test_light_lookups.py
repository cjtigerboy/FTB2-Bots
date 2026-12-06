"""FTB483 light_lookups: the night-sight share is kept on the map object and equals the looked-up one."""
import unittest

from brain import dark_sight, switches


class Nav:
    def __init__(self, mid):
        self.map_id = mid


class Map:
    def __init__(self, mid):
        self.nav = Nav(mid)


class LightLookups(unittest.TestCase):
    def tearDown(self):
        switches._values = None

    def test_kept_answer_matches(self):
        for on in (True, False):
            switches._values = dict(switches.DEFAULTS, light_lookups=on)
            for mid in ("poland-winter", "morocco-market"):
                m = Map(mid)
                first = dark_sight.kept(m)
                self.assertEqual(first, dark_sight.DARK.get(mid, 1.0))
                self.assertEqual(dark_sight.kept(m), first)
                self.assertEqual(hasattr(m, "_dark_kept"), on)


if __name__ == "__main__":
    unittest.main()
