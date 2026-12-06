"""FTB132 steady_steer, the path follower: forward-only waypoints (passed the plane counts),
look-ahead aim, a goal that moved a little keeps the path with a new tail, a timed re-plan only
takes a clearly shorter path, and the follower has no stuck sidestep of its own."""
import random
import unittest

from brain import switches
from brain.interface import Vec3
from brain.navigation import PathFollower


class Corridor:
    """An L-shaped route (0,0) -> (20,0) -> (20,20); clear lines everywhere except across the corner."""

    def __init__(self):
        self.plans = 0

    def find_path(self, a, b):
        self.plans += 1
        return [a, Vec3(20, 0, 0), b] if b.y > 5 else [a, b]

    def nearest_walkable(self, p):
        return p

    def line_of_sight(self, a, b):
        # the corner at (20, 0) hides (20, y > 2) from points with y < 0.5 and x < 18
        return not ((a.x < 18 and a.y < 0.5 and b.y > 2) or (b.x < 18 and b.y < 0.5 and a.y > 2))


class SteadyNavTests(unittest.TestCase):
    def setUp(self):
        switches._values = dict(switches.DEFAULTS, steady_steer=True)
        self.m = Corridor()
        self.f = PathFollower(self.m, random.Random(1))

    def tearDown(self):
        switches._values = None

    def test_passed_waypoint_is_not_chased(self):
        f = self.f
        f.set_goal(Vec3(20, 20, 0), Vec3(0, 0, 0), 0.0)
        f._nudge = lambda p, last: p
        f.path = [Vec3(0, 0, 0), Vec3(20, 0, 0), Vec3(20, 20, 0)]
        f.index = 1
        # pushed past the corner waypoint 1.5 m beyond it, never inside 1.2 m of it
        d = f.steer(Vec3(21.5, 1.6, 0), 1.0)
        self.assertEqual(f.index, 2)
        self.assertGreater(d.y, 0.8)                   # on toward the goal, not back to the corner (FTB299: back onto the line too)

    def test_look_ahead_cuts_only_where_clear(self):
        f = self.f
        f.set_goal(Vec3(20, 20, 0), Vec3(0, 0, 0), 0.0)
        f.path = [Vec3(0, 0, 0), Vec3(20, 0, 0), Vec3(20, 20, 0)]
        f.index = 1
        d = f.steer(Vec3(10, 0, 0), 1.0)              # far from the corner: straight along
        self.assertAlmostEqual(d.y, 0.0, places=3)
        d = f.steer(Vec3(18.5, 0, 0), 1.1)            # near it: the look-ahead rounds the corner
        self.assertGreater(d.y, 0.1)

    def test_small_goal_move_keeps_path(self):
        f = self.f
        f.set_goal(Vec3(20, 20, 0), Vec3(0, 0, 0), 0.0)
        plans = self.m.plans
        f.set_goal(Vec3(21, 21, 0), Vec3(1, 0, 0), 0.2)
        self.assertEqual(self.m.plans, plans)
        self.assertEqual(f.path[-1], Vec3(21, 21, 0))

    def test_timed_replan_keeps_unless_shorter(self):
        f = self.f
        f.set_goal(Vec3(20, 20, 0), Vec3(0, 0, 0), 0.0)
        path = list(f.path)
        f.set_goal(Vec3(20, 20, 0), Vec3(2, 0, 0), 3.0)   # same goal, timer: same length, kept
        self.assertEqual(f.path, path)

    def test_no_stuck_sidestep(self):
        f = self.f
        f.set_goal(Vec3(20, 20, 0), Vec3(0, 0, 0), 0.0)
        a = f.steer(Vec3(0, 0, 0), 1.0)
        b = f.steer(Vec3(0, 0, 0), 2.5)               # not moved for 1.5 s: still the same way
        self.assertGreater(a.x * b.x + a.y * b.y, 0.98)   # the same way (FTB299 may take the waypoint wobble off)
        self.assertTrue(f.path)


if __name__ == '__main__':
    unittest.main()
