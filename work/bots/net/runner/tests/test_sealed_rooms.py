"""sealed_rooms guards: rooms of the nav the body never walks into are taken out (switch sealed_rooms)."""
import json
import os
import shutil
import sys
import tempfile
import types
import unittest

from runner import bot_runner as R  # noqa: F401  (puts work/bots on the path)
from runner import sealed_rooms as SR
from brain import switches

NAV_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..', '..', '..', 'nav'))
for p in (NAV_DIR, os.path.join(NAV_DIR, 'tools')):
    if p not in sys.path:
        sys.path.insert(0, p)
try:
    import build_walls as BW
except Exception:
    BW = None


class Grid(object):
    def __init__(self, n):
        self.base, self.size, self.width = 0, n, n
        self.walk = bytearray([1] * n)


class Nav(object):
    def __init__(self, n=10):
        self.map_id = 'test-map'
        self.grids = [Grid(n)]

    def _split(self, node):
        g = self.grids[0]
        if node >= g.size:
            raise ValueError(node)
        return g, node % g.width, node // g.width


class RuleTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        with open(os.path.join(self.dir, 'sealed.json'), 'w') as f:
            json.dump({'format': 1, 'maps': {'test-map': {'rooms': [
                {'cells': [2, 3], 'spawn_modes': []},
                {'cells': [6, 7], 'spawn_modes': ['FFA']}]}}}, f)
        SR._lists.clear()
        switches.on('sealed_rooms')
        self.sw = switches._values.get('sealed_rooms', True)
        switches._values['sealed_rooms'] = True

    def tearDown(self):
        shutil.rmtree(self.dir)
        SR._lists.clear()
        switches._values['sealed_rooms'] = self.sw

    def test_a_room_without_a_spawn_of_the_mode_is_taken_out(self):
        nav = Nav()
        self.assertEqual(SR.apply(nav, 'DEM', self.dir), 4)
        self.assertEqual([i for i, w in enumerate(nav.grids[0].walk) if not w], [2, 3, 6, 7])
        self.assertEqual(SR.apply(nav, 'DEM', self.dir), 4)              # once per nav

    def test_a_room_with_a_spawn_of_the_mode_stays(self):
        nav = Nav()
        self.assertEqual(SR.apply(nav, 'FFA', self.dir), 2)
        self.assertEqual([i for i, w in enumerate(nav.grids[0].walk) if not w], [2, 3])

    def test_with_the_switch_off_or_no_data_nothing_changes(self):
        nav = Nav()
        switches._values['sealed_rooms'] = False
        self.assertEqual(SR.apply(nav, 'DEM', self.dir), 0)
        switches._values['sealed_rooms'] = True
        nav = Nav()
        nav.map_id = 'no-such-map'
        self.assertEqual(SR.apply(nav, 'DEM', self.dir), 0)
        self.assertTrue(all(nav.grids[0].walk))

    def test_apply_bot_takes_the_mode_from_the_match(self):
        nav = Nav()
        bot = types.SimpleNamespace(nav=nav, world=types.SimpleNamespace(world=None),
                                    match=types.SimpleNamespace(current=lambda: types.SimpleNamespace(mode='FREEFORALL')))
        was = SR._entry
        SR._entry = lambda map_id, data_dir=None: was(map_id, self.dir)
        try:
            SR.apply_bot(bot)
        finally:
            SR._entry = was
        from runner import maps as MAPS
        want = 2 if MAPS.NAV_KEYS.get('FREEFORALL') == 'FFA' else 4
        self.assertEqual(nav._sealed_applied, want)


@unittest.skipIf(BW is None, 'nav tools not present')
class FrostyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        SR._lists.clear()
        cls.nav, cls.mesh = BW.runner_nav('soviet-base')

    def test_the_door_buildings_are_out_in_demolition(self):
        nav = self.nav
        for x, z in ((303.45, 977.93), (213.45, 997.93), (1213.45, 957.93)):
            self.assertFalse(nav.is_walkable(x, 0.0, z), (x, z))
        self.assertGreaterEqual(nav._sealed_applied, 103)

    def test_a_plan_to_the_west_door_point_ends_outside_the_building(self):
        path = self.nav.find_path((1273.45, -35.07, 1617.93), (213.45, -0.07, 997.93))
        self.assertIsNotNone(path)
        self.assertLess(path[-1][0], 208.0)                 # on the corridor side of the west wall
        for p in path:                                      # never through the south wall
            self.assertFalse(208.0 < p[0] < 380.0 and 972.0 < p[2] < 1012.0, p)


if __name__ == '__main__':
    unittest.main()
