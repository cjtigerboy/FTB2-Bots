"""Diagonal moves come in spells (Clayton, 2026-11-16: "a bit of a too smooth glide when diagonal
moving"): a held diagonal lets the weaker axis go for short gaps, the stronger axis keeps going."""
import random
import unittest

from runner import bot_runner as R


class Stub:
    rng = random.Random(3)
    diagonal_steps = R.HuntBot.diagonal_steps


class DiagonalTests(unittest.TestCase):
    def test_spells_and_gaps(self):
        b = Stub()
        both = fwd_only = 0
        t = 0.0
        while t < 20.0:
            fwd, side = b.diagonal_steps(t, 127, 127, 0.8, 0.6)
            both += bool(fwd and side)
            fwd_only += bool(fwd and not side)
            self.assertTrue(fwd or side)
            t += 0.1
        self.assertGreater(fwd_only, 15, 'gaps on the stronger axis')
        self.assertGreater(both, 80, 'still mostly diagonal')
        self.assertLess(both, 190)

    def test_straight_moves_untouched(self):
        b = Stub()
        for t in range(50):
            self.assertEqual(b.diagonal_steps(t * 0.1, 127, 0, 1.0, 0.0), (127, 0))
            self.assertEqual(b.diagonal_steps(t * 0.1, 0, -127, 0.0, -1.0), (0, -127))


if __name__ == '__main__':
    unittest.main()
