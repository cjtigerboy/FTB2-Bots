"""FTB340 guards: a body in the air off a spawn room's walked floor steps back onto it (switch
room_air).

Tripwire, B3 card run-20261118-110756, bots 01 and 06: off the oil-rig room's walked cells under
the deck, at (89, 11, 1583) and (104, 10, 1566), with no floor under them; every step toward the
nearest walked cell was refused and they stood still 97 s and 86 s.
"""
import os
import sys
import types
import unittest

from runner import bot_runner as R  # noqa: F401  (puts work/bots/net on the path)
from runner import room_air as RA
from brain import switches

TOOLS = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..', '..', '..', 'nav', 'tools'))
if TOOLS not in sys.path:
    sys.path.insert(0, TOOLS)

DECK = (36.8, 72.9, 1753.2)          # the deck past the room's exit, south-west of the low ground


class Room(object):
    """Walked cells only for x >= 0 (2.5-unit cells), floor at 0."""
    width, rows = 8, 1

    def __init__(self):
        self.h = [0.0] * 8

    def key(self, x, z):
        return int(x // 2.5), 0


class Mesh(object):
    def __init__(self, floor):
        self.floor = floor

    def ground_y(self, x, z, y, reach=0.0, depth=0.0):
        return 0.0 if self.floor and y - depth <= 0.0 <= y + reach else None


def _no_nav(nav, x, y, z):
    return False


class _Switch(unittest.TestCase):
    def setUp(self):
        switches.on('room_air')
        self.was = switches._values.get('room_air', True)
        switches._values['room_air'] = True

    def tearDown(self):
        switches._values['room_air'] = self.was


class Rule(_Switch):
    def test_a_body_in_the_air_steps_back(self):
        h = RA.step(None, [Room()], Mesh(False), -5.0, 4.0, 0.0, (1.25, 0.0, 0.0), 6.25, 4.75, _no_nav)
        self.assertIsNotNone(h)
        self.assertLess(h, 4.0)

    def test_not_a_step_that_gets_no_closer(self):
        self.assertIsNone(RA.step(None, [Room()], Mesh(False), -5.0, 4.0, 0.0, (1.25, 0.0, 0.0), 6.25, 6.5, _no_nav))

    def test_not_from_a_walked_cell_a_floor_or_the_nav(self):
        self.assertIsNone(RA.step(None, [Room()], Mesh(False), 1.0, 4.0, 0.0, (5.0, 0.0, 0.0), 4.0, 3.0, _no_nav))
        self.assertIsNone(RA.step(None, [Room()], Mesh(True), -5.0, 4.0, 0.0, (1.25, 0.0, 0.0), 6.25, 4.75, _no_nav))
        self.assertIsNone(RA.step(None, [Room()], Mesh(False), -5.0, 4.0, 0.0, (1.25, 0.0, 0.0), 6.25, 4.75,
                                  lambda *a: True))

    def test_switch_off_or_no_mesh(self):
        self.assertIsNone(RA.step(None, [Room()], None, -5.0, 4.0, 0.0, (1.25, 0.0, 0.0), 6.25, 4.75, _no_nav))
        switches._values['room_air'] = False
        self.assertIsNone(RA.step(None, [Room()], Mesh(False), -5.0, 4.0, 0.0, (1.25, 0.0, 0.0), 6.25, 4.75, _no_nav))


class Tripwire(_Switch):
    @classmethod
    def setUpClass(cls):
        import dem_check as D
        switches.on('decks')
        cls.nav, cls.world = D.prepare('water-rig')

    def _walk(self, start, seed, limit=40.0):
        """The route check's walker from start itself (walk_route would start it on the nav's
        nearest cell, the deck over it) to DECK: (ok, walker)."""
        import math
        import route_check as RC
        if hasattr(RC.LEVELS, 'reset_learned'):
            RC.LEVELS.reset_learned()
        b = self.nav.pos(self.nav.nearest_node(*DECK))
        w = RC.Walker(self.nav, self.world, start, seed)
        goal = RC.Vec3(b[0] / RC.UNITS, b[2] / RC.UNITS, b[1] / RC.UNITS)
        now = 0.0
        while now < limit and not w.gave_up:
            now += RC.DT
            w.step(goal, now)
            if math.hypot(w.pos[0] - b[0], w.pos[2] - b[2]) <= 40.0 and abs(w.pos[1] - b[1]) <= 12.0:
                return True, w
        return False, w

    def test_out_from_under_the_deck(self):
        for start in ((89.0, 11.0, 1583.0), (104.0, 10.0, 1566.0)):
            for seed in (1, 2):
                ok, w = self._walk(start, seed)
                self.assertTrue(ok, '%s seed %d stopped at %s' % (start, seed, w.pos))

    def test_with_the_switch_off_the_body_stays(self):
        switches._values['room_air'] = False
        ok, w = self._walk((89.0, 11.0, 1583.0), 1, 20.0)
        self.assertFalse(ok)
        self.assertLess(abs(w.pos[0] - 89.0) + abs(w.pos[2] - 1583.0), 1.0)


if __name__ == '__main__':
    unittest.main()
