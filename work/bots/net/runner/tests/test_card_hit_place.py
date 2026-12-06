"""FTB218 guard: the card judges a blocked Hit where the victim was at the moment of the Hit.

The card's position for a victim is his last update, up to 0.15 s old. A running man covers 7 units
in that time and a stall post is 2 wide, so a clean shot between the posts read as "blocked"
(late-join Market Day card of 2026-11-16: 1 of 156, the runner's own points clear).
* between two close updates the victim is placed on the line between them;
* updates too far apart, or a Hit outside them, give no place: the Hit stays blocked;
* the case from the card: clear at the moment of the Hit, a post in the way 0.13 s earlier.
"""
import os
import sys
import unittest

from runner import bot_runner as R                                     # noqa: F401 (puts the bots folder on the path)
from runner import sight
from brain import switches

sys.path.insert(0, os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(sight.__file__)), "..", "rig")))
import quick_audit as Q                                                # noqa: E402

MAP = "morocco-market"
EYE = (789.144, 8.5, 838.732)            # the shooter, prone at the south edge of the square
AT_HIT = (874.061, 5.0, 660.017)         # the victim, running west at 45 units a second
BEFORE = (880.061, 5.0, 660.017)         # his last update, 0.13 s before the Hit
AFTER = (870.461, 5.0, 660.017)          # his next one, 0.08 s after it


def clear(m, p):
    return any(m.sight(EYE, (p[0], p[1] + z, p[2])) for z in (16.0, 11.2))


class HitPlace(unittest.TestCase):
    def test_place_between_two_updates(self):
        p = Q.place_at((0.0, 5.0, 0.0), 10.0, (10.0, 5.0, 20.0), 10.2, 10.05)
        self.assertEqual(tuple(round(v, 6) for v in p), (2.5, 5.0, 5.0))

    def test_no_place_when_the_updates_are_far_apart_or_the_hit_is_outside(self):
        self.assertIsNone(Q.place_at((0, 0, 0), 10.0, (1, 0, 1), 10.0 + Q.BETWEEN_S + 0.01, 10.1))
        self.assertIsNone(Q.place_at((0, 0, 0), 10.0, (1, 0, 1), 10.2, 10.3))
        self.assertIsNone(Q.place_at((0, 0, 0), 10.0, (1, 0, 1), 10.0, 10.0))

    def test_the_market_day_case(self):
        switches._values = dict(switches.DEFAULTS, open_stalls=True)
        sight._meshes.pop(MAP, None)
        m = sight.load_mesh(MAP)
        self.assertFalse(clear(m, BEFORE))                 # a post stands in the old line
        p = Q.place_at(BEFORE, 62.41, AFTER, 62.62, 62.5433)
        self.assertLess(abs(p[0] - AT_HIT[0]), 0.1)
        self.assertTrue(clear(m, p))

    def test_the_card_stands_on_the_runners_heights(self):
        # FTB218b: with 3.0 for a prone eye the same shot met the counter at (827.3, 13.8, 758.4);
        # the runner's 3.5 passes 0.1 above it
        from runner import bot_runner as R
        # FTB218c: every body state the runner knows, the two moving ones (37, 38) included
        from runner import soldier_wire as SW
        self.assertEqual(Q.EYE, {state: R.EYE[stance] * 10 for state, stance in SW.STATE_STANCE.items()})

    def test_an_action_record_is_not_a_stance(self):
        # FTB218d: a hit reaction (25), a use (39) or a death (11) in field 36 leaves the stance
        from runner import soldier_wire as SW
        self.assertEqual(Q.stance_state(1, bytes((SW.HIT_REACTION, 3, 0))), 1)
        self.assertEqual(Q.stance_state(3, bytes((SW.USE,))), 3)
        self.assertEqual(Q.stance_state(37, bytes((SW.DEAD, 0))), 37)
        self.assertEqual(Q.stance_state(1, SW.SPAWN_RECORD), 2)
        self.assertEqual(Q.stance_state(2, bytes((38,))), 38)

    def test_a_blocked_hit_explains_itself(self):
        switches._values = dict(switches.DEFAULTS, open_stalls=True)
        sight._meshes.pop(MAP, None)
        m = sight.load_mesh(MAP)
        low = (EYE[0], 8.0, EYE[2])                          # the old prone eye
        text = Q.blocked_detail(m, "05", 62.54, 802, low, 16.0, AT_HIT, 62.41, AFTER, 62.62, None)
        self.assertIn("bot 05", text)
        self.assertIn("soldier 802 last seen 0.13 s before", text)
        self.assertIn("head line stops at (827.3, 13.8, 758.4), surface 78", text)
        self.assertIn("too far apart", text)

    def tearDown(self):
        switches._values = dict(switches.DEFAULTS)
        sight._meshes.pop(MAP, None)


if __name__ == "__main__":
    unittest.main()
