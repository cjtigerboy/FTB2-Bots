"""FTB321 guards: climbs that undo themselves (switches over_level, climb_hold).

Surge (932, 800): a body that cut the corner of the 120 block on its way along the 100 level was
climbed onto the block by the mesh's ledge test, then dropped back by the next plan, 15 times in
15 s (sweep card run-20261118-051952, bot 06). Bad Habit's ladder at (993, 1208): the goal moved
between places the ladder goes up and down for.
"""
import types
import unittest

from runner import bot_runner as R  # noqa: F401  (puts work/bots on the path)
from runner import climb_hold as H
from brain import switches
from brain.interface import Vec3


class _Link(object):
    def __init__(self):
        self.notes = []

    def note(self, s):
        self.notes.append(s)


def _bot(goal_y=8.0):
    b = types.SimpleNamespace()
    b.brain = types.SimpleNamespace(nav=types.SimpleNamespace(goal=Vec3(70.2, 69.5, goal_y)))
    b.link = _Link()
    b.stats = {}
    b.stat = lambda k, n=1: b.stats.__setitem__(k, b.stats.get(k, 0) + n)
    return b


def _levels(*ys):
    return [(y, None) for y in ys]


class Switches(unittest.TestCase):
    def setUp(self):
        switches.on('climb_hold')
        self.was = {k: switches._values.get(k) for k in ('over_level', 'climb_hold')}
        for k in self.was:
            switches._values[k] = True

    def tearDown(self):
        for k, v in self.was.items():
            if v is None:
                switches._values.pop(k, None)
            else:
                switches._values[k] = v


class OverLevel(Switches):
    def test_surge_block_refused_while_the_path_stays_on_100(self):
        self.assertTrue(H.over_refuses(_bot(), 100.0, 120.0, _levels(100.0, 100.0, 80.0)))

    def test_ledge_the_path_climbs_to_is_taken(self):
        self.assertFalse(H.over_refuses(_bot(), 15.0, 22.0, _levels(15.5, 19.0, 22.0)))

    def test_window_on_one_level_is_never_refused(self):
        self.assertFalse(H.over_refuses(_bot(), 40.0, 40.5, _levels(40.0, 40.0)))

    def test_no_path_no_refusal(self):
        self.assertFalse(H.over_refuses(_bot(), 100.0, 120.0, []))

    def test_switch_off(self):
        switches._values['over_level'] = False
        self.assertFalse(H.over_refuses(_bot(), 100.0, 120.0, _levels(100.0, 100.0, 80.0)))


class Hold(Switches):
    UP_FROM, UP_TO = (932.0, 100.0, 805.0), (930.0, 120.0, 795.0)

    def test_move_back_waits(self):
        b = _bot()
        H.started(b, 0.0, self.UP_FROM, self.UP_TO, 1.4)
        self.assertTrue(H.holds(b, 3.0, (931.0, 120.0, 797.0), (932.0, 100.0, 806.0)))
        self.assertEqual(b.stats.get('climb_held'), 1)
        self.assertTrue(any(n.startswith('climb hold') for n in b.link.notes))

    def test_after_the_hold_it_goes(self):
        b = _bot()
        H.started(b, 0.0, self.UP_FROM, self.UP_TO, 1.4)
        self.assertFalse(H.holds(b, 1.4 + H.HOLD_S + 0.1, (931.0, 120.0, 797.0), (932.0, 100.0, 806.0)))

    def test_goal_on_another_level_lifts_the_hold(self):
        b = _bot(goal_y=8.0)
        H.started(b, 0.0, self.UP_FROM, self.UP_TO, 1.4)
        b.brain.nav.goal = Vec3(70.2, 69.5, 12.0)      # 120 units
        self.assertFalse(H.holds(b, 3.0, (931.0, 120.0, 797.0), (932.0, 100.0, 806.0)))

    def test_another_edge_goes(self):
        b = _bot()
        H.started(b, 0.0, self.UP_FROM, self.UP_TO, 1.4)
        self.assertFalse(H.holds(b, 3.0, (980.0, 120.0, 760.0), (985.0, 100.0, 770.0)))

    def test_on_a_level_goes(self):
        b = _bot()
        H.started(b, 0.0, self.UP_FROM, self.UP_TO, 1.4)
        self.assertFalse(H.holds(b, 3.0, (931.0, 120.0, 797.0), (932.0, 121.0, 806.0)))

    def test_switch_off(self):
        switches._values['climb_hold'] = False
        b = _bot()
        H.started(b, 0.0, self.UP_FROM, self.UP_TO, 1.4)
        self.assertFalse(H.holds(b, 3.0, (931.0, 120.0, 797.0), (932.0, 100.0, 806.0)))


if __name__ == '__main__':
    unittest.main()
