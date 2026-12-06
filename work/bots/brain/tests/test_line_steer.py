"""FTB299 line_steer: a bot off its path's line steers back onto it, goes back to a corner it cut
when that makes no way, and drops the waypoint wobble on a level leg it makes no way on."""
import random
import unittest

from brain import switches
from brain import line_steer as LS
from brain.interface import Vec3
from brain.navigation import PathFollower


class Open:
    """Clear lines everywhere; nearest_walkable snaps to whole metres (the cell centres)."""

    def find_path(self, a, b):
        return [a, Vec3(20, 0, 0), b]

    def nearest_walkable(self, p):
        return Vec3(round(p.x), round(p.y), p.z)

    def line_of_sight(self, a, b):
        return True


class LineSteerTests(unittest.TestCase):
    def setUp(self):
        switches._values = dict(switches.DEFAULTS, steady_steer=True, line_steer=True)
        self.f = PathFollower(Open(), random.Random(1))
        self.f.set_goal(Vec3(20, 20, 0), Vec3(0, 0, 0), 0.0)
        self.f.path = [Vec3(0, 0, 0), Vec3(20, 0, 0), Vec3(20, 20, 0)]
        self.f.index = 2

    def tearDown(self):
        switches._values = None

    def test_off_the_line_the_bot_steers_back_onto_it(self):
        d = self.f.steer(Vec3(21.5, 5.0, 0), 1.0)
        self.assertLess(d.x, -0.3)                    # back toward x = 20
        self.assertGreater(d.y, 0.5)                  # and on along the leg

    def test_on_the_line_and_with_the_switch_off_nothing_changes(self):
        d = self.f.steer(Vec3(20.1, 5.0, 0), 1.0)
        self.assertAlmostEqual(d.x, -0.04, places=1)
        switches._values['line_steer'] = False
        d = self.f.steer(Vec3(21.5, 5.0, 0), 1.1)
        self.assertGreater(d.x, -0.15)                # steady_steer's own aim, nearly straight up

    def test_no_way_back_to_the_cut_corner(self):
        f = self.f
        f.path[1] = Vec3(20.0, 0.0, 0)
        p = Vec3(23.0, 3.0, 0)
        t = 1.0
        while t < 2.0:
            d = f.steer(p, t)
            t += 0.1
        self.assertLess(d.x, 0.0)
        self.assertLess(d.y, 0.0)                     # to (20, 0), the leg's start

    def test_a_walk_back_that_makes_no_way_ends(self):
        f = self.f
        f.path[1] = Vec3(20.0, 0.0, 0)
        p = Vec3(23.0, 3.0, 0)
        t, backs = 1.0, []
        while t < 4.0:
            d = f.steer(p, t)
            backs.append(d.y < 0.0)
            t += 0.1
        self.assertTrue(any(backs))                   # it walked back for a while
        self.assertFalse(backs[-1])                   # and stopped once that made no way

    def test_no_way_on_a_level_leg_drops_the_wobble(self):
        f = self.f
        f.path[1] = Vec3(20.3, 0.4, 0)                # nudged
        p = Vec3(20.0, 5.0, 0)
        t = 1.0
        while t < 2.0:
            f.steer(p, t)
            t += 0.1
        self.assertEqual((f.path[1].x, f.path[1].y), (20, 0))
        self.assertEqual((f.path[2].x, f.path[2].y), (20, 20))      # the goal is never moved

    def test_a_stair_leg_is_left_to_steady_steer(self):
        f = self.f
        f.path = [Vec3(0, 0, 0), Vec3(20, 0, 0), Vec3(20, 20, 3.0)]
        d = f.steer(Vec3(21.5, 5.0, 0.8), 1.0)
        self.assertGreater(d.x, -0.15)


class Wall(Open):
    """A wall along x = 21 from y 0.2 to y 20: lines across it are blocked at every height."""

    def line_of_sight(self, a, b):
        if (a.x - 21.0) * (b.x - 21.0) >= 0.0:
            return True
        t = (21.0 - a.x) / (b.x - a.x)
        y = a.y + (b.y - a.y) * t
        return not (0.2 <= y <= 20.0)


class ReachTests(unittest.TestCase):
    def setUp(self):
        switches._values = dict(switches.DEFAULTS, steady_steer=True, line_steer=True)
        self.f = PathFollower(Wall(), random.Random(1))
        self.f.set_goal(Vec3(40, 4, 0), Vec3(0, 0, 0), 0.0)
        self.f.path = [Vec3(0, 0, 0), Vec3(21.6, 0, 0), Vec3(21.6, 4, 0), Vec3(40, 4, 0)]
        self.f._start = Vec3(0, 0, 0)

    def tearDown(self):
        switches._values = None

    def test_a_corner_reached_through_a_wall_is_walked_to(self):
        f = self.f
        f.index = 1
        d = f.steer(Vec3(20.6, 0.6, 0), 1.0)              # (21.6, 0) is within 1.2 m, past the wall's end
        self.assertEqual(f.index, 1)                      # still to reach
        self.assertGreater(d.x, 0.3)
        self.assertLess(d.y, -0.4)                        # down round the wall's end

    def test_with_a_clear_line_the_corner_counts(self):
        f = self.f
        f.map = Open()
        f.index = 1
        f.steer(Vec3(20.6, 0.6, 0), 1.0)
        self.assertGreater(f.index, 1)

    def test_it_gives_up_after_three_seconds(self):
        f = self.f
        t, k = 1.0, 0
        while t < 4.5:
            f.index = 1
            f.steer(Vec3(20.6 - 0.4 * (k % 2), 0.6, 0), t)  # moving, but not out
            t, k = t + 0.1, k + 1
        f.index = 1
        f.steer(Vec3(20.6, 0.6, 0), 4.6)
        self.assertGreater(f.index, 1)


class Fence(Open):
    """A fence along y = 1 from x = 10 to its end at x = 21: lines across it are blocked."""

    def line_of_sight(self, a, b):
        if (a.y - 1.0) * (b.y - 1.0) >= 0.0:
            return True
        t = (1.0 - a.y) / (b.y - a.y)
        x = a.x + (b.x - a.x) * t
        return not (10.0 <= x <= 21.0)


class CornerTests(unittest.TestCase):
    """FTB304 corner_reach: coming south past the fence's end, the corner (22, 0.5) just past it."""

    def setUp(self):
        switches._values = dict(switches.DEFAULTS, steady_steer=True, line_steer=True, corner_reach=True)
        self.f = PathFollower(Fence(), random.Random(1))
        self.f.set_goal(Vec3(10, -1, 0), Vec3(22, 10, 0), 0.0)
        self.f.path = [Vec3(22, 10, 0), Vec3(22, 0.5, 0), Vec3(10, -1, 0)]
        self.f._start = Vec3(22, 10, 0)
        self.f.index = 1

    def tearDown(self):
        switches._values = None

    def test_a_corner_cut_short_of_the_fence_end_is_walked_to(self):
        f = self.f
        d = f.steer(Vec3(21.4, 1.2, 0), 1.0)              # within 1.2 m; the way on crosses the fence
        self.assertEqual(f.index, 1)
        self.assertGreater(d.x, 0.3)
        self.assertLess(d.y, -0.4)

    def test_with_the_way_on_clear_the_corner_counts(self):
        f = self.f
        f.map = Open()
        f.steer(Vec3(21.4, 1.2, 0), 1.0)
        self.assertGreater(f.index, 1)

    def test_with_the_switch_off_the_corner_counts(self):
        switches._values['corner_reach'] = False
        f = self.f
        f.steer(Vec3(21.4, 1.2, 0), 1.0)
        self.assertGreater(f.index, 1)


if __name__ == '__main__':
    unittest.main()
