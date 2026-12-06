"""FTB343 guards: a body on a floor the nav has a cell for is not sent back into a spawn room
(switch room_level).

Tripwire: the deck at 71 over the oil-rig room at 55 has cells the grid marks not walkable beside
a rail's end at (-37, 1168). A body that stepped onto the deck there was sent back to the room's
walked cell 16 under it, every step toward it was refused, and the room walk kept the fail-safes
from running (route check, (-6, 71, 1308) to (-46, 71, 1068), seed 1, stood at (-41, 71, 1171)).
"""
import os
import sys
import types
import unittest

from runner import bot_runner as R  # noqa: F401  (puts work/bots on the path)
from runner import room_level as RL
from brain import switches

TOOLS = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..', '..', '..', 'nav', 'tools'))
if TOOLS not in sys.path:
    sys.path.insert(0, TOOLS)

PIN = (-41.12, 71.0, 1170.86)


class Grid(object):
    width, rows = 1, 1

    def __init__(self, h):
        self.h = [h]

    def local(self, x, z):
        return 0, 0

    def inside(self, lx, lz):
        return lx == 0 and lz == 0


class _Switch(unittest.TestCase):
    def setUp(self):
        switches.on('room_level')
        self.was = switches._values.get('room_level', True)
        switches._values['room_level'] = True

    def tearDown(self):
        switches._values['room_level'] = self.was


class Rule(_Switch):
    def test_a_cell_at_the_body_height_counts(self):
        nav = types.SimpleNamespace(grids=[Grid(10.0), Grid(71.0)])
        self.assertTrue(RL.on_level(nav, 0.0, 70.0, 0.0))

    def test_cells_off_the_body_height_do_not(self):
        nav = types.SimpleNamespace(grids=[Grid(10.0), Grid(71.0)])
        self.assertFalse(RL.on_level(nav, 0.0, 64.0, 0.0))     # FTB290's body: the deck 7 over it

    def test_switch_off_or_a_nav_without_grids(self):
        self.assertFalse(RL.on_level(object(), 0.0, 71.0, 0.0))
        switches._values['room_level'] = False
        self.assertFalse(RL.on_level(types.SimpleNamespace(grids=[Grid(71.0)]), 0.0, 71.0, 0.0))


class Tripwire(_Switch):
    @classmethod
    def setUpClass(cls):
        import dem_check as D
        switches.on('decks')
        cls.nav, cls.world = D.prepare('water-rig')

    def _walk(self, seed):
        import route_check as RC
        if hasattr(RC.LEVELS, 'reset_learned'):
            RC.LEVELS.reset_learned()
        return RC.walk_route(self.nav, self.world, (-6.0, 71.0, 1308.0), (-46.0, 71.0, 1068.0), seed)

    def test_the_deck_by_the_rail_end_is_not_the_room(self):
        from runner import rooms as RM
        self.assertIsNone(RM.exit_point(self.nav, *PIN))
        switches._values['room_level'] = False
        to = RM.exit_point(self.nav, *PIN)
        self.assertIsNotNone(to)
        self.assertLess(to[1], 60.0)                  # the room's walked floor at 55

    def test_the_walkway_south_walks(self):
        for seed in (1, 2):
            ok, secs, w = self._walk(seed)
            self.assertTrue(ok, 'seed %d stopped at %s' % (seed, w.pos))


if __name__ == '__main__':
    unittest.main()
