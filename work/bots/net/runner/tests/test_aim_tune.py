"""FTB329 (switch aim_tune): a still bot that has held its man sets its aim at range; a prone man
is aimed at mid-body.

Player report, 2026-11-17 7:25 PM: prone in a good spot he wipes whole teams; bots miss a lot past
close range. PC sessions: average bots hit 5 % of rounds at 25-40 m against his 9 %; 0 of 42
rounds on him prone at 5-25 m.
"""
import unittest

from runner import bot_runner as R  # noqa: F401  (puts the brain on the path)
from runner import aim_tune as A
from brain.tests.roles_rig import switched


class AimTuneTests(unittest.TestCase):
    def test_off_changes_nothing(self):
        with switched(aim_tune=False):
            self.assertEqual(A.set_factor(0.9, 5.0, 40.0, False, True, False, False), 1.0)
            self.assertAlmostEqual(A.aim_height("prone", R.EYE["prone"], R.BODY_H["prone"]), R.EYE["prone"] - 0.3)

    def test_set_aim_at_range(self):
        with switched(aim_tune=True):
            self.assertAlmostEqual(A.set_factor(0.5, 2.0, 40.0, False, False, False, False), A.SET_K)
            self.assertAlmostEqual(A.set_factor(0.5, 2.0, 30.0, False, False, False, False), A.SET_K)
            mid = A.set_factor(0.5, 2.0, 21.0, False, False, False, False)
            self.assertAlmostEqual(mid, 1.0 - (1.0 - A.SET_K) * 0.5)
            self.assertAlmostEqual(A.set_factor(0.5, 2.0, 40.0, False, True, False, False), A.SET_K * A.LOW_K)

    def test_close_moving_fresh_dazed_shotgun_unchanged(self):
        with switched(aim_tune=True):
            self.assertEqual(A.set_factor(0.5, 2.0, 12.0, False, False, False, False), 1.0)
            self.assertEqual(A.set_factor(0.5, 2.0, 8.0, False, True, False, False), 1.0)
            self.assertEqual(A.set_factor(0.5, 2.0, 40.0, True, False, False, False), 1.0)
            self.assertEqual(A.set_factor(0.5, 0.3, 40.0, False, False, False, False), 1.0)
            self.assertEqual(A.set_factor(0.5, 2.0, 40.0, False, False, True, False), 1.0)
            self.assertEqual(A.set_factor(0.5, 2.0, 40.0, False, False, False, True), 1.0)
            self.assertEqual(A.set_factor(0.5, 2.0, None, False, False, False, False), 1.0)

    def test_better_players_set_sooner_same_factor(self):
        with switched(aim_tune=True):
            self.assertEqual(A.set_factor(0.0, 0.8, 40.0, False, False, False, False), 1.0)
            self.assertAlmostEqual(A.set_factor(1.0, 0.8, 40.0, False, False, False, False), A.SET_K)
            self.assertAlmostEqual(A.set_factor(0.0, 1.2, 40.0, False, False, False, False), A.SET_K)

    def test_prone_aimed_mid_body_others_unchanged(self):
        with switched(aim_tune=True):
            self.assertAlmostEqual(A.aim_height("prone", R.EYE["prone"], R.BODY_H["prone"]), R.BODY_H["prone"] / 2)
            for st in ("stand", "crouch"):
                self.assertAlmostEqual(A.aim_height(st, R.EYE[st], R.BODY_H[st]), R.EYE[st] - 0.3)


if __name__ == "__main__":
    unittest.main()
