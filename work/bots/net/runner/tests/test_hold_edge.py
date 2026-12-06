"""FTB345 (switch hold_edge): at a hold goal's edge the bot no longer walks out and back every
few tenths of a second (Getaway B2 card, bot 05: sticks reversing for 8 s in one spot while the
brain headed for a goal outside the hold)."""
import types
import unittest

from runner import bot_runner as R
from runner.bot_runner import Vec3


def bot(x):
    return types.SimpleNamespace(pos=(x, 0.0, 0.0))


GOAL = types.SimpleNamespace(kind="hold", point=(0.0, 0.0, 0.0), radius=100.0)


def intent(dx):
    return types.SimpleNamespace(move=Vec3(dx, 0.0, 0.0))


class HoldEdgeTests(unittest.TestCase):
    def test_return_goes_well_inside(self):
        b = bot(110.0)
        self.assertEqual(R.HuntBot.hold_edge(b, GOAL, (-1.0, 0.0), intent(1.0)), (-1.0, 0.0))
        b.pos = (90.0, 0.0, 0.0)                         # back inside the radius: keeps coming
        v = R.HuntBot.hold_edge(b, GOAL, None, intent(1.0))
        self.assertIsNotNone(v)
        self.assertLess(v[0], 0.0)
        b.pos = (65.0, 0.0, 0.0)                         # past 70 %: the brain has the sticks again
        it = intent(-1.0)
        self.assertIsNone(R.HuntBot.hold_edge(b, GOAL, None, it))
        self.assertEqual(it.move.x, -1.0)

    def test_outward_move_held_at_the_edge_inward_free(self):
        b = bot(90.0)
        it = intent(1.0)
        self.assertIsNone(R.HuntBot.hold_edge(b, GOAL, None, it))
        self.assertEqual((it.move.x, it.move.y), (0.0, 0.0))
        it = intent(-1.0)
        R.HuntBot.hold_edge(b, GOAL, None, it)
        self.assertEqual(it.move.x, -1.0)
        b = bot(50.0)                                    # well inside: the brain walks where it likes
        it = intent(1.0)
        R.HuntBot.hold_edge(b, GOAL, None, it)
        self.assertEqual(it.move.x, 1.0)

    def test_no_reversal_in_a_walk_out_loop(self):
        """The brain keeps heading out (+x); the bot never alternates out-and-back pass to pass."""
        b, x, dirs = bot(95.0), 95.0, []
        for _ in range(60):
            b.pos = (x, 0.0, 0.0)
            v = (-1.0, 0.0) if x > GOAL.radius else None
            it = intent(1.0)
            v = R.HuntBot.hold_edge(b, GOAL, v, it)
            step = v[0] if v is not None else it.move.x
            dirs.append(step)
            x += 2.0 * step
        flips = sum(1 for a, c in zip(dirs, dirs[1:]) if a * c < 0)
        self.assertLessEqual(flips, 1, dirs)


if __name__ == "__main__":
    unittest.main()
