"""Overwatch posts from tactical.json (runner/tactical.py, RouteVariety.points_of_interest)."""
import random
import unittest

from runner import tactical as T
from runner.routes import RouteVariety


class World:
    def points_of_interest(self):
        return ['map point']


class TacticalTests(unittest.TestCase):
    def test_sniper_spots_by_side(self):
        a = T.sniper_spots('poppy-field', 'DEM', 0)
        b = T.sniper_spots('poppy-field', 'DEM', 1)
        self.assertTrue(a and b)
        self.assertFalse(set(a) & set(b))

    def test_overwatch_replaces_map_points(self):
        r = RouteVariety(World(), random.Random(1), 'sniper')
        self.assertEqual(r.points_of_interest(), ['map point'])
        r.overwatch = ['spot']
        self.assertEqual(r.points_of_interest(), ['spot'])


if __name__ == '__main__':
    unittest.main()
