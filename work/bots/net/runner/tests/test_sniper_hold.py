"""FTB338 (switch sniper_hold): a bot fighting with a single-shot sniper rifle past 15 m stands
still to shoot, so its scope settles; up close, with an automatic or another gun, as before.

Player report, 2026-11-17 9:31 PM: snipers should be at least 10-15 % better, no aimbot. Duels
showed snipers firing on the move 45 % of the time, so the settled scope (FTB215) seldom applied.
"""
import types
import unittest

from runner import bot_runner as R
from runner import aim_tune as A
from brain.tests.roles_rig import switched


def fighter(gun="sniper", auto=False, dist=40.0):
    b = types.SimpleNamespace(gun=gun, trigger=types.SimpleNamespace(auto=auto), spell="strafe",
                              spell_until=99.0, strafe_dir=1, strafe_mag=90, sduel=None, spotted=None,
                              ident=types.SimpleNamespace(persona=types.SimpleNamespace(key="sniper")))
    b.aim_distance = lambda: dist
    return b


class SniperHoldTests(unittest.TestCase):
    def test_rule(self):
        self.assertTrue(A.sniper_holds("sniper", False, 40.0))
        self.assertFalse(A.sniper_holds("sniper", False, 12.0))
        self.assertFalse(A.sniper_holds("sniper", True, 40.0))
        self.assertFalse(A.sniper_holds("assault_rifle", False, 40.0))
        self.assertFalse(A.sniper_holds("sniper", False, None))

    def test_combat_sticks_hold_still_at_range_only(self):
        with switched(sniper_hold=True, strafe_duel=False, close_moves=False):
            self.assertEqual(R.HuntBot.combat_sticks(fighter(), 1.0, 127, 0), (0, 0))
            self.assertNotEqual(R.HuntBot.combat_sticks(fighter(dist=10.0), 1.0, 127, 0), (0, 0))
            self.assertNotEqual(R.HuntBot.combat_sticks(fighter(gun="assault_rifle"), 1.0, 127, 0), (0, 0))

    def test_peek_holds_then_steps_aside(self):
        """sniper_peek: holds PEEK_HOLD, a step aside PEEK_SHIFT, holds again; never a still spell
        past PEEK_HOLD's top, and a fresh fight starts with a hold."""
        with switched(sniper_hold=True, sniper_peek=True, strafe_duel=False, close_moves=False):
            b = fighter()
            sticks = [R.HuntBot.combat_sticks(b, 0.05 * i, 127, 0) for i in range(400)]
            self.assertEqual(sticks[0], (0, 0))
            still, longest, shifts = 0, 0, 0
            for s in sticks:
                if s == (0, 0):
                    still += 1
                    longest = max(longest, still)
                else:
                    if still:
                        shifts += 1
                    still = 0
                    self.assertEqual(s[0], 0)
                    self.assertTrue(76 <= abs(s[1]) <= 96, s)
            self.assertLessEqual(longest * 0.05, A.PEEK_HOLD[1] + 0.06)
            self.assertGreaterEqual(shifts, 4)
            self.assertEqual(R.HuntBot.combat_sticks(b, 40.0, 127, 0), (0, 0))   # a new fight

    def test_off_as_before(self):
        with switched(sniper_hold=False, strafe_duel=False, close_moves=False):
            self.assertNotEqual(R.HuntBot.combat_sticks(fighter(), 1.0, 127, 0), (0, 0))


if __name__ == "__main__":
    unittest.main()
