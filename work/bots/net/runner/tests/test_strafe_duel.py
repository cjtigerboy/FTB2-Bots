"""FTB336 (switch strafe_duel): most fights at 5-12 m are strafe duels, left and right, no holds.

Player report, 2026-11-17 9:31 PM: players locked on at about 5-10 m and strafed back and forth.
"""
import random
import types
import unittest

from runner import bot_runner as R  # noqa: F401  (puts the brain on the path)
from runner import strafe_duel as SD
from brain.tests.roles_rig import switched


def bot(persona="rusher", seed=1):
    b = types.SimpleNamespace(spotted=7, rng=random.Random(seed), sduel=None, stats=[],
                              ident=types.SimpleNamespace(persona=types.SimpleNamespace(key=persona)))
    b.stat = b.stats.append
    return b


class StrafeDuelTests(unittest.TestCase):
    def test_full_stick_left_right_turning_every_half_to_1_2_s(self):
        with switched(strafe_duel=True):
            for seed in range(40):
                b = bot(seed=seed)
                if SD.sticks(b, 0.0, 8.0) is not None:
                    break
            sides, turns, last, t = [], [], None, 0.0
            while t < 20.0:
                fwd, side = SD.sticks(b, t, 8.0)
                self.assertEqual(fwd, 0)
                self.assertEqual(abs(side), 127)
                if last is not None and side != last:
                    turns.append(t)
                last = side
                t += 0.05
            gaps = [b2 - a for a, b2 in zip(turns, turns[1:])]
            self.assertTrue(all(SD.TURN_S[0] - 0.06 <= g <= SD.TURN_S[1] + 0.06 for g in gaps), gaps)
            self.assertIn("strafe_duels", b.stats)

    def test_often_not_always_by_persona(self):
        with switched(strafe_duel=True):
            n = {}
            for p in ("rusher", "camper"):
                n[p] = sum(1 for s in range(400) if SD.sticks(bot(p, s), 0.0, 8.0) is not None)
            self.assertGreater(n["rusher"], 300)
            self.assertLess(n["rusher"], 380)
            self.assertLess(n["camper"], 200)

    def test_only_from_5_to_12_m_and_ends_past_13(self):
        with switched(strafe_duel=True):
            b = bot()
            self.assertIsNone(SD.sticks(b, 0.0, 20.0))
            self.assertIsNone(SD.sticks(b, 0.0, 3.0))
            b = bot()
            b.rng = types.SimpleNamespace(random=lambda: 0.0, choice=lambda x: 1, uniform=lambda a, c: 1.0)
            self.assertIsNotNone(SD.sticks(b, 0.0, 8.0))
            self.assertIsNotNone(SD.sticks(b, 0.1, 12.5))
            self.assertIsNone(SD.sticks(b, 0.2, 14.0))
            b.spotted = None
            self.assertIsNone(SD.sticks(b, 0.3, 8.0))
            self.assertIsNone(b.sduel)

    def test_a_strafing_man_close_in_is_harder_to_track(self):
        with switched(strafe_duel=True):
            r = types.SimpleNamespace(side=127)
            self.assertEqual(SD.track_factor(r, 8.0), SD.TRACK_K)
            self.assertEqual(SD.track_factor(r, 30.0), 1.0)
            r.side = 0
            self.assertEqual(SD.track_factor(r, 8.0), 1.0)

    def test_switch_off(self):
        with switched(strafe_duel=False):
            self.assertIsNone(SD.sticks(bot(), 0.0, 8.0))
            self.assertEqual(SD.track_factor(types.SimpleNamespace(side=127), 8.0), 1.0)


if __name__ == "__main__":
    unittest.main()
