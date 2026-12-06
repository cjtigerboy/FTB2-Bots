"""FTB225 guards: a detour's path searches go one a step (switch spread_detours).

A detour was three path searches in one step of one bot (the direct way, to the waypoint, on
from it): 30 to 150 ms on Tripwire, Getaway and Surge, and the fleet is one thread, so all 15
bots stood still for that long (player session, 2026-11-16: 86 to 133 slow steps a room).

* find_path runs one search and returns the direct way; detour_step runs one search a call and
  hands the detour over on the second call;
* the detour is the one the old code found (same waypoint, same legs, same length limit);
* a goal that is another one by now, a leg without a path or a detour over the limit: no detour;
* a new plan or a new life drops a waiting detour;
* the brain's follower takes the detour while it walks, and a follower on a map without the
  step is as before;
* switch off: three searches in the call, the detour at once.
"""
import math
import random
import unittest

from runner import bot_runner as R
from runner.routes import RouteVariety, path_length, MAX_DETOUR
from brain import switches
from brain.navigation import PathFollower

V = R.Vec3


class World(object):
    """Open ground: a path is the straight line, in 5 m pieces. Counts its searches."""

    def __init__(self, wall=None):
        self.searches = 0
        self.wall = wall                    # a point no path reaches

    def find_path(self, a, b):
        self.searches += 1
        if self.wall is not None and (b.dist2d(self.wall) < 1.0 or a.dist2d(self.wall) < 1.0):
            return None
        n = max(1, int(a.dist2d(b) // 5.0))
        return [V(a.x + (b.x - a.x) * i / n, a.y + (b.y - a.y) * i / n, a.z) for i in range(n + 1)]

    def nearest_walkable(self, p):
        return p

    def line_of_sight(self, a, b):
        return False


def detouring(world, seed=3):
    rv = RouteVariety(world, random.Random(seed), 'flanker')
    while not rv.detour:
        rv.new_life()
    return rv


START, GOAL = V(0.0, 0.0, 0.0), V(100.0, 0.0, 0.0)


class SpreadTests(unittest.TestCase):
    def setUp(self):
        switches.on('spread_detours')
        self.was = dict(switches._values)
        switches._values['spread_detours'] = True
        switches._values['steady_steer'] = True
        switches._values['path_vary'] = False     # FTB347 draws the plan per trip; these pin a life's plan

    def tearDown(self):
        switches._values.update(self.was)

    def test_one_search_a_step(self):
        w = World()
        rv = detouring(w)
        direct = rv.find_path(START, GOAL)
        self.assertEqual(w.searches, 1)
        self.assertAlmostEqual(path_length(direct), 100.0, places=6)
        self.assertIsNone(rv.detour_step(START, GOAL))
        self.assertEqual(w.searches, 2)
        route = rv.detour_step(START, GOAL)
        self.assertEqual(w.searches, 3)
        self.assertTrue(route)
        self.assertGreater(path_length(route), 105.0)
        self.assertLessEqual(path_length(route), MAX_DETOUR * 100.0)
        self.assertEqual((route[0].x, route[0].y), (0.0, 0.0))
        self.assertEqual((route[-1].x, route[-1].y), (100.0, 0.0))
        self.assertIsNone(rv.detour_step(START, GOAL), 'handed over once')
        self.assertEqual(w.searches, 3)

    def test_the_same_detour_as_all_at_once(self):
        w = World()
        rv = detouring(w)
        rv.find_path(START, GOAL)
        rv.detour_step(START, GOAL)
        spread = rv.detour_step(START, GOAL)
        switches._values['spread_detours'] = False
        w2 = World()
        rv2 = detouring(w2)
        at_once = rv2.find_path(START, GOAL)
        self.assertEqual(w2.searches, 3)
        self.assertIsNone(rv2.pending)
        self.assertEqual([(p.x, p.y) for p in spread], [(p.x, p.y) for p in at_once])

    def test_short_trips_and_direct_lives_wait_for_nothing(self):
        w = World()
        rv = detouring(w)
        rv.find_path(START, V(20.0, 0.0, 0.0))
        self.assertIsNone(rv.pending)
        rv.detour = False
        rv.find_path(START, GOAL)
        self.assertIsNone(rv.pending)
        self.assertIsNone(rv.detour_step(START, GOAL))
        self.assertEqual(w.searches, 2)

    def test_another_goal_drops_it(self):
        w = World()
        rv = detouring(w)
        rv.find_path(START, GOAL)
        self.assertIsNone(rv.detour_step(START, V(100.0, 30.0, 0.0)))
        self.assertIsNone(rv.pending)
        self.assertEqual(w.searches, 1, 'no search for a goal that is gone')

    def test_a_leg_without_a_path_is_no_detour(self):
        w = World()
        rv = detouring(w)
        rv.find_path(START, GOAL)
        w.wall = rv.pending["wp"]
        self.assertIsNone(rv.detour_step(START, GOAL))
        self.assertIsNone(rv.pending)

    def test_a_new_plan_or_life_drops_it(self):
        w = World()
        rv = detouring(w)
        rv.find_path(START, GOAL)
        self.assertIsNotNone(rv.pending)
        rv.find_path(START, V(10.0, 0.0, 0.0))
        self.assertIsNone(rv.pending)
        rv.find_path(START, GOAL)
        rv.new_life()
        self.assertIsNone(rv.pending)

    def test_the_follower_takes_the_detour_while_it_walks(self):
        w = World()
        rv = detouring(w)
        nav = PathFollower(rv, random.Random(1))
        nav.set_goal(GOAL, START, 10.0)
        self.assertEqual(w.searches, 1)
        self.assertAlmostEqual(sum(a.dist2d(b) for a, b in zip(nav.path, nav.path[1:])), 100.0, delta=3.0)
        nav.set_goal(GOAL, V(0.3, 0.0, 0.0), 10.1)
        self.assertEqual(w.searches, 2)
        nav.set_goal(GOAL, V(0.6, 0.0, 0.0), 10.2)
        self.assertEqual(w.searches, 3)
        self.assertGreater(sum(a.dist2d(b) for a, b in zip(nav.path, nav.path[1:])), 104.0)
        self.assertEqual(nav.index, 0)
        self.assertLess(nav.path[-1].dist2d(GOAL), 1.0)
        for i in range(20):
            nav.set_goal(GOAL, V(0.9, 0.0, 0.0), 10.3 + i * 0.1)
        self.assertEqual(w.searches, 3, 'nothing more to search')

    def test_a_map_without_the_step_is_as_before(self):
        w = World()
        nav = PathFollower(w, random.Random(1))
        nav.set_goal(GOAL, START, 10.0)
        nav.set_goal(GOAL, V(0.3, 0.0, 0.0), 10.1)
        self.assertEqual(w.searches, 1)


if __name__ == '__main__':
    unittest.main()
