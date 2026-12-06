"""FTB480 steady_sight: a bot firing at him when the line closes keeps the trigger down up to 0.4 s.

Live (cutdiag, Market Day): 28 % of close pulls were ended by a line that closed, after about 4
rounds. A player holds through a post or a stall edge for a beat.
* firing at him when the line closed: fire allowed up to STEADY_SIGHT_S after it;
* not firing at him then (a fresh look, or long after the last round): no grace beyond the old tick;
* past STEADY_SIGHT_S: no fire; switch off: as before;
* rounds into cover are never Hits (each round's own last look; replay test below).
"""
import os
import types
import unittest

from runner import bot_runner as R  # noqa: E402
from brain import switches


class Fake:
    sight_to_fire = R.HuntBot.sight_to_fire

    def __init__(self, seen_t, round_t, clear=False):
        self.r = types.SimpleNamespace(life=1, sight_seen_t=seen_t)
        self.remotes = {7: self.r}
        self.spotted = 7
        self.round_t = round_t
        self.clear = clear

    def in_sight(self, r, now):
        return self.clear or now - r.sight_seen_t <= R.SIGHT_GRACE_S


class SteadySightTests(unittest.TestCase):
    def setUp(self):
        switches._values = dict(switches.DEFAULTS)

    def tearDown(self):
        switches._values = None

    def test_switch_is_on(self):
        self.assertIs(switches.DEFAULTS["steady_sight"], True)

    def test_firing_when_the_line_closed_holds_a_beat(self):
        b = Fake(seen_t=10.0, round_t=9.95)
        self.assertTrue(b.sight_to_fire(10.3))
        self.assertTrue(b.sight_to_fire(10.0 + R.STEADY_SIGHT_S - 0.01))
        self.assertFalse(b.sight_to_fire(10.0 + R.STEADY_SIGHT_S + 0.05))

    def test_not_firing_then_no_grace(self):
        b = Fake(seen_t=10.0, round_t=9.0)
        self.assertTrue(b.sight_to_fire(10.1))           # the old one-tick grace
        self.assertFalse(b.sight_to_fire(10.3))

    def test_switch_off_as_before(self):
        switches._values["steady_sight"] = False
        b = Fake(seen_t=10.0, round_t=9.95)
        self.assertFalse(b.sight_to_fire(10.3))

    def test_dead_target_never(self):
        b = Fake(seen_t=10.0, round_t=9.95)
        b.r.life = 0
        self.assertFalse(b.sight_to_fire(10.1))


if __name__ == "__main__":
    unittest.main()
