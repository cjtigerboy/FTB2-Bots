"""Quiet ground (brain/quiet.py, switch roam_quiet) on Market Day's real nav:

* the team's visits are counted once a second, for the bot and its living teammates;
* the quiet pick avoids where the team has been, both bases, and points too near or too far;
* with a lane it stays beside the lane, and lanes.shape keeps it;
* it never draws from the bot's own random stream; switched off or late in a round there is none.
"""
import random
import unittest


class QuietTests(unittest.TestCase):
    def setUp(self):
        from brain import lanes, switches
        from brain.worldmap import load_map
        lanes.reset()
        switches.on('roam_quiet')
        self._was = dict(switches._values)
        switches._values['roam_quiet'] = True
        switches._values['lanes'] = False
        self.world = load_map('morocco-market', 'DEMOLITION')

    def tearDown(self):
        from brain import lanes, switches
        switches._values.clear()
        switches._values.update(self._was)
        lanes.reset()

    def snapshot(self, pid, pos, mates=(), time=0.05, time_left=0.0):
        from brain.interface import (GameMode, MatchState, PlayerView, RoundPhase, SelfState, Slot, Snapshot, Stance,
                                     Team, Vec3, WeaponState)
        gun = WeaponState(Slot.PRIMARY, 'M4A1', 30, 90, 30)
        me = SelfState(pid, Team.SEAL, True, pos, Vec3(), 0.0, 0.0, Stance.STAND, 1.0, Slot.PRIMARY,
                       {Slot.PRIMARY: gun})
        others = [PlayerView(10 + i, Team.SEAL, alive, q) for i, (q, alive) in enumerate(mates)]
        others += [PlayerView(100 + q, Team.MERC, True, self.world.spawn_points(Team.MERC)[0]) for q in range(4)]
        match = MatchState(GameMode.DEMOLITION, RoundPhase.LIVE, time_left, False, [])
        return Snapshot(time, me, others, match)

    def brain(self, pid=1):
        from brain.brain import BotBrain
        from brain.catalog import Catalog
        from brain.difficulty import Skill
        from brain.interface import Team
        from brain.personas import PERSONAS
        b = BotBrain(PERSONAS['flanker'], Skill.from_level(0.5), self.world, random.Random(5), Catalog.load())
        b.tick(self.snapshot(pid, self.world.spawn_points(Team.SEAL)[0]))
        return b

    def put(self, b, pos, **kw):
        snap = self.snapshot(b.me.player_id, pos, **kw)
        b.snap, b.me, b.now = snap, snap.me, snap.time
        return b

    def test_visits_are_counted_once_a_second_for_the_living_team(self):
        from brain import quiet
        from brain.interface import Vec3
        b = self.brain()
        b.quiet_book = None
        a, c, dead = Vec3(80.0, 80.0, 0.5), Vec3(90.0, 100.0, 0.5), Vec3(40.0, 40.0, 0.5)
        for k in range(10):                                    # 0.5 s of ticks, then one at 1.0 s
            self.put(b, a, mates=((c, True), (dead, False)), time=100.0 + 0.05 * k)
            quiet.observe(b)
        self.put(b, a, mates=((c, True), (dead, False)), time=101.0)
        quiet.observe(b)
        _, seen, _ = b.quiet_book
        self.assertEqual(seen[quiet._tile(a)], 2)
        self.assertEqual(seen[quiet._tile(c)], 2)
        self.assertEqual(seen[quiet._tile(dead)], 0)

    def test_the_pick_avoids_visited_ground_and_both_bases(self):
        from brain import quiet
        from brain.interface import Team, Vec3
        b = self.brain()
        here = Vec3(86.0, 90.0, 0.5)
        self.put(b, here)
        own = quiet._centroid(self.world.spawn_points(Team.SEAL))
        away = quiet._centroid(self.world.spawn_points(Team.MERC))
        _, seen, _ = quiet._book(b)
        # the team has been everywhere east of x = 90
        for x in range(90, 200, 5):
            for y in range(-20, 200, 5):
                seen[quiet._tile(Vec3(x + 0.5, y + 0.5, 0.0))] += 50
        state = b.rng.getstate()
        picks = []
        for k in range(12):
            b.lives = k                                        # a fresh generator each life
            got = quiet.option(b, b.persona)
            self.assertIsNotNone(got)
            w, kind, p = got
            self.assertEqual(kind, 'quiet')
            self.assertGreater(w, quiet.WEIGHT)
            picks.append(p)
        self.assertEqual(b.rng.getstate(), state)              # the bot's own stream untouched
        for p in picks:
            d = here.dist2d(p)
            self.assertTrue(quiet.QUIET_NEAR_M <= d <= quiet.QUIET_FAR_M, d)
            self.assertGreaterEqual(p.dist2d(own), quiet.OWN_BASE_M)
            self.assertGreaterEqual(p.dist2d(away), quiet.ENEMY_BASE_M)
        self.assertGreaterEqual(sum(1 for p in picks if p.x < 90.0), 10)   # the unvisited west

    def test_with_a_lane_it_stays_beside_the_lane_and_shape_keeps_it(self):
        from brain import lanes, quiet, switches
        switches._values['lanes'] = True
        lanes.reset()
        b = self.brain()
        self.assertIsNotNone(b.route)
        here = b.route[len(b.route) // 3]
        self.put(b, here)
        for k in range(8):
            b.lives = k
            got = quiet.option(b, b.persona)
            if got is None:
                continue
            p = got[2]
            self.assertLessEqual(lanes._lane_distance(b.route, p), quiet.QUIET_LANE_M + 3.0)
            if lanes._lane_distance(b.route, p) <= lanes.QUIET_LANE_M:
                self.assertIs(lanes.shape(b, 'quiet', p), p)

    def test_none_when_off_or_late(self):
        from brain import quiet, switches
        from brain.interface import Vec3
        b = self.brain()
        self.put(b, Vec3(86.0, 90.0, 0.5), time_left=200.0)
        self.assertIsNotNone(quiet.option(b, b.persona))
        self.put(b, Vec3(86.0, 90.0, 0.5), time_left=30.0)      # the last minutes: everyone pushes
        self.assertIsNone(quiet.option(b, b.persona))
        self.put(b, Vec3(86.0, 90.0, 0.5), time_left=200.0)
        switches._values['roam_quiet'] = False
        self.assertIsNone(quiet.option(b, b.persona))
        b.quiet_book = None
        quiet.observe(b)
        self.assertIsNone(b.quiet_book)


if __name__ == '__main__':
    unittest.main()
