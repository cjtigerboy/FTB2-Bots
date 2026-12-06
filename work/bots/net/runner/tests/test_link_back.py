"""FTB342 guards: no window, ledge or ladder move straight off the last one's landing before the
path follower has moved on (switch link_back).

Thin Ice's boathouse: the upper room's window onto the sloped roof is a hand-made link. The body
went out through it and straight back in every 1.5 s, on both walker seeds, because the follower's
index still pointed at the waypoint inside the room when the move ended (the lanes thread's flank
lane, (1284, 48, 912) to (1204, 66, 1092)).
"""
import os
import sys
import types
import unittest

from runner import bot_runner as R  # noqa: F401  (puts work/bots on the path)
from runner import link_back as LB
from brain import switches

TOOLS = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..', '..', '..', 'nav', 'tools'))
if TOOLS not in sys.path:
    sys.path.insert(0, TOOLS)


def _bot():
    path = [object(), object(), object()]
    return types.SimpleNamespace(brain=types.SimpleNamespace(nav=types.SimpleNamespace(path=path, index=1)))


class _Switch(unittest.TestCase):
    def setUp(self):
        switches.on('link_back')
        self.was = switches._values.get('link_back', True)
        switches._values['link_back'] = True

    def tearDown(self):
        switches._values['link_back'] = self.was


class Rule(_Switch):
    def test_held_until_the_follower_moves_on(self):
        b = _bot()
        LB.ended(b, 10.0)
        self.assertTrue(LB.holds(b, 10.05))
        b.brain.nav.index = 2
        self.assertFalse(LB.holds(b, 10.1))
        self.assertFalse(LB.holds(b, 10.15))          # the mark is gone

    def test_a_new_path_lets_go(self):
        b = _bot()
        LB.ended(b, 10.0)
        b.brain.nav.path = list(b.brain.nav.path)
        self.assertFalse(LB.holds(b, 10.05))

    def test_at_most_hold_s(self):
        b = _bot()
        LB.ended(b, 10.0)
        self.assertTrue(LB.holds(b, 10.0 + LB.HOLD_S - 0.01))
        self.assertFalse(LB.holds(b, 10.0 + LB.HOLD_S + 0.001))

    def test_nothing_ended_nothing_held(self):
        self.assertFalse(LB.holds(_bot(), 5.0))

    def test_switch_off(self):
        b = _bot()
        switches._values['link_back'] = False
        LB.ended(b, 10.0)
        self.assertFalse(LB.holds(b, 10.05))
        switches._values['link_back'] = True
        b._link_end = (10.0, b.brain.nav.path, b.brain.nav.index)
        switches._values['link_back'] = False
        self.assertFalse(LB.holds(b, 10.05))


class Boathouse(_Switch):
    @classmethod
    def setUpClass(cls):
        import dem_check as D
        switches.on('decks')
        cls.nav, cls.world = D.prepare('poland-winter')

    def _walk(self, seed):
        import route_check as RC
        if hasattr(RC.LEVELS, 'reset_learned'):
            RC.LEVELS.reset_learned()
        return RC.walk_route(self.nav, self.world, (1284.0, 48.0, 912.0), (1204.0, 66.0, 1092.0), seed)

    def test_out_through_the_window_onto_the_roof(self):
        for seed in (1, 2):
            ok, secs, w = self._walk(seed)
            self.assertTrue(ok, 'seed %d stopped at %s' % (seed, w.pos))

    def test_with_the_switch_off_the_body_goes_to_and_fro(self):
        switches._values['link_back'] = False
        ok, secs, w = self._walk(1)
        self.assertFalse(ok)
        self.assertGreater(w.stats.get('climb_window', 0), 4)


if __name__ == '__main__':
    unittest.main()
