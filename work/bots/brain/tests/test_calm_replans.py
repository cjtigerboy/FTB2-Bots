"""FTB176: the timed re-plan of the path follower. Every moving bot planned its path again every
2.5 s for a goal that had not moved (about 100 plans in four minutes, up to three searches each
with a detour) and nearly always kept the old path: the fleet's processor load on big maps
(Clayton's Rockslide session on 17e95bd: 45-69 % of a core with every bot alive and walking).
Own fixed scene, no replay."""
import random
import unittest

from brain import switches
from brain.interface import Vec3
from brain.navigation import PathFollower


class Map:
    """A straight corridor along x. Counts the searches."""

    def __init__(self):
        self.full = 0       # find_path: the detour-seeking planner
        self.direct = 0     # direct_path: the plain shortest way

    def _line(self, a, b):
        n = max(2, int(a.dist2d(b) / 5.0) + 1)
        return [Vec3(a.x + (b.x - a.x) * i / (n - 1), a.y + (b.y - a.y) * i / (n - 1), 0.0) for i in range(n)]

    def find_path(self, a, b):
        self.full += 1
        return self._line(a, b)

    def direct_path(self, a, b):
        self.direct += 1
        return self._line(a, b)

    def nearest_walkable(self, p):
        return p

    def line_of_sight(self, a, b):
        return True


def walk(calm, seconds, drift=0.0, goal_step=None, speed=4.0):
    """A bot walks the corridor at `speed` m/s for `seconds`, asking for the same goal ten times a
    second. drift: metres it is pushed off the path sideways from 1 s on. goal_step: (time, new goal)."""
    switches.on("calm_replans")
    old = switches._values.get("calm_replans", True)
    switches._values["calm_replans"] = calm
    try:
        m = Map()
        f = PathFollower(m, random.Random(3))
        goal = Vec3(400.0, 0.0, 0.0)
        t = 0.0
        while t < seconds:
            pos = Vec3(speed * t, drift if t >= 1.0 else 0.0, 0.0)
            if goal_step and t >= goal_step[0]:
                goal = goal_step[1]
            f.set_goal(goal, pos, t)
            f._steer_steady(pos, t)
            t += 0.1
        return m, f
    finally:
        switches._values["calm_replans"] = old


class CalmReplanTests(unittest.TestCase):
    def test_on_the_path_few_plans(self):
        calm, _ = walk(True, 60.0)
        old, _ = walk(False, 60.0)
        self.assertEqual(calm.full, 1)                    # the first plan
        self.assertLessEqual(calm.direct, 5)              # one at 2.5 s (progress not known yet), then every 15 s
        self.assertGreaterEqual(old.full, 20)             # the old rate: one every 2.5 s
        self.assertEqual(old.direct, 0)

    def test_off_the_path_old_rate(self):
        on_path, _ = walk(True, 12.0)
        pushed, _ = walk(True, 12.0, drift=6.0)
        self.assertEqual((on_path.full, on_path.direct), (1, 1))
        self.assertEqual(pushed.full, 1)
        self.assertGreaterEqual(pushed.direct, 4)         # 6 m aside: the direct way looked for every 2.5 s

    def test_a_bot_that_does_not_get_on_keeps_the_old_rate(self):
        stalled, _ = walk(True, 12.0, speed=0.3)          # on its path but under 1 m/s
        self.assertGreaterEqual(stalled.full + stalled.direct, 5)

    def test_off_path_measure(self):
        f = PathFollower(Map(), random.Random(1))
        f.set_goal(Vec3(100.0, 0.0, 0.0), Vec3(0.0, 0.0, 0.0), 0.0)
        self.assertFalse(f._off_path(Vec3(2.0, 2.9, 0.0)))
        self.assertTrue(f._off_path(Vec3(2.0, 3.2, 0.0)))
        f.path, f.index = [], 0
        self.assertTrue(f._off_path(Vec3(0.0, 0.0, 0.0)))

    def test_a_moved_goal_is_planned_at_once(self):
        new = Vec3(400.0, 60.0, 0.0)
        calm, f = walk(True, 12.0, goal_step=(6.0, new))
        self.assertEqual(calm.full, 2)                    # first plan, and the moved goal
        self.assertEqual((f.goal.x, f.goal.y), (new.x, new.y))

    def test_same_first_path_either_way(self):
        a = walk(True, 1.0)[1].path
        b = walk(False, 1.0)[1].path
        self.assertEqual([(p.x, p.y) for p in a], [(p.x, p.y) for p in b])


if __name__ == '__main__':
    unittest.main()
