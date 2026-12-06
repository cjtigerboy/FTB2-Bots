"""FTB348 plan_ahead: AHEAD_M before a roaming destination the bot knows its next step.

* a bot that will not hold picks its next destination before it reaches the old one;
* a bot that will hold walks in and holds at the door, with one roll;
* short legs go the old way.
"""
import types
import unittest

from brain.interface import Vec3
from brain.states import hunt as H


class Nav:
    def __init__(self, me):
        self.me = me

    def arrived(self, pos, radius=1.2):
        return pos.dist2d(self.dest) <= radius


def ctx(x):
    me = types.SimpleNamespace(pos=Vec3(x, 0.0, 0.0), player_id=3)
    c = types.SimpleNamespace(me=me, now=1.0)
    c.nav = Nav(me)
    c.late_round = lambda: False
    c.last_alive = lambda: False
    return c


def hunt(patience, dest=Vec3(20.0, 0.0, 0.0), kind='roam'):
    s = H.HuntState()
    s.dest, s.dest_kind, s.leg_len, s.leg_started = dest, kind, 20.0, 0.0
    s.picks = 0

    def pick(c):
        s.picks += 1
        s.dest, s.ahead, s.leg_len = Vec3(60.0, 0.0, 0.0), None, 40.0
    s._pick_destination = pick
    return s, types.SimpleNamespace(patience=patience)


class PlanAheadTests(unittest.TestCase):
    def walk(self, s, p):
        for x in range(0, 21):
            c = ctx(float(x))
            c.nav.dest = s.dest
            if s._ahead(c, 1.0, p):
                return 'hold', x
            if s.picks:
                return 'next', x
        return None, None

    def test_picks_the_next_step_before_arriving(self):
        s, p = hunt(0.0)                              # never holds
        what, x = self.walk(s, p)
        self.assertEqual(what, 'next')
        self.assertLessEqual(20.0 - x, H.AHEAD_M)
        self.assertGreater(20.0 - x, 2.0)             # before the old arrival radius

    def test_a_holder_walks_in_and_holds(self):
        s, p = hunt(1.0, kind='post')                 # always holds a post
        what, x = self.walk(s, p)
        self.assertEqual(what, 'hold')
        self.assertGreaterEqual(x, 17.5)
        self.assertEqual(s.picks, 0)

    def test_short_legs_go_the_old_way(self):
        s, p = hunt(0.0)
        s.leg_len = H.AHEAD_M
        self.assertEqual(self.walk(s, p), (None, None))


if __name__ == '__main__':
    unittest.main()
