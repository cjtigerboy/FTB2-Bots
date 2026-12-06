"""Rotations (FTB430; switch bomb_rotate), on Market Day's stored lanes.

* an enemy pickup near one lane: after a 1-4 s beat (none before 1 s) teammates on the own half
  move to that lane and get a goal on its approach to the site; one or two stay on other lanes;
* a bot in a fight, the carrier's own team on his side of the map, a bot already on that lane:
  no rotation;
* the plant at our base is an event too; the bot's own random stream is untouched.
"""
import random
import unittest

from brain.tests import test_lanes as TL


class RotateTests(unittest.TestCase):
    snapshot = TL.BrainLaneTests.snapshot
    brain = TL.BrainLaneTests.brain
    team = TL.BrainLaneTests.team
    facts = TL.BrainLaneTests.facts

    def setUp(self):
        from brain import bomb_rotate, lanes, switches
        from brain.interface import Team
        from brain.worldmap import load_map
        lanes.reset()
        bomb_rotate.reset()
        switches.on('lanes')
        self._was = dict(switches._values)
        switches._values.update(lanes=True, lane_guards=True, bomb_rotate=True)
        self.world = load_map('morocco-market', 'DEMOLITION')
        self.home = lanes._centroid(self.world.spawn_points(Team.SEAL))
        self.away = lanes._centroid(self.world.spawn_points(Team.MERC))

    def tearDown(self):
        from brain import bomb_rotate, lanes, switches
        switches._values.clear()
        switches._values.update(self._was)
        lanes.reset()
        bomb_rotate.reset()

    def objectives(self, bomb, carrier=101, planted=False):
        from brain.interface import Objective, ObjectiveKind, Team
        out = [Objective('guard_0', ObjectiveKind.DEFEND, self.home, Team.SEAL, for_team=Team.SEAL),
               Objective('guard_1', ObjectiveKind.DEFEND, self.away, Team.MERC, for_team=Team.MERC)]
        if planted:
            out.append(Objective('planted', ObjectiveKind.DISARM, bomb, Team.SEAL, 'planted', for_team=Team.SEAL))
        else:
            out.append(Objective('bomb', ObjectiveKind.PICKUP, bomb, Team.NONE, 'carried', carrier))
        return out

    def put(self, b, pos, t, objs):
        from brain.interface import GameMode
        snap = self.snapshot(b.me.player_id, pos, time=t, objectives=objs, mode=GameMode.DEMOLITION)
        b.snap, b.me, b.now = snap, snap.me, t
        return b

    def own_half_point(self, lane):
        rs, _ = self.facts()
        r = rs[lane]
        return min(r, key=lambda p: abs(p.dist2d(self.home) - 45.0))

    def run_event(self, objs, team, t0=100.0, at=None):
        """Each bot at its own lane's own-half point; returns {pid: goal} at each time asked."""
        out = {}
        for t in (t0, t0 + 0.9, t0 + 4.5):
            got = {}
            for b in team:
                from brain import bomb_rotate
                pos = at(b) if at else self.own_half_point(b.lane_index)
                self.put(b, pos, t, objs)
                p = bomb_rotate.step(b)
                if p is not None:
                    got[b.me.player_id] = p
            out[t] = got
        return out

    def test_a_pickup_draws_some_defenders_after_a_beat(self):
        team = self.team()
        rs, _ = self.facts()
        target = 0
        bomb = rs[target][len(rs[target]) // 2]
        objs = self.objectives(bomb)
        off = [b for b in team if b.lane_index != target]
        got = self.run_event(objs, team)
        self.assertEqual(got[100.0], {})
        self.assertEqual(got[100.9], {})
        went = got[104.5]
        self.assertTrue(went, 'nobody rotated')
        self.assertLess(len(went), len(off), 'everyone rotated')
        for b in team:
            if b.me.player_id in went:
                self.assertEqual(b.lane_index, target)
                self.assertLess(went[b.me.player_id].dist2d(self.home), 70.0)
        stayed = [b for b in off if b.me.player_id not in went]
        self.assertGreaterEqual(len(stayed), 1)
        self.assertTrue(all(b.lane_index != target for b in stayed))

    def test_no_rotation_in_a_fight_on_their_half_or_on_the_lane(self):
        team = self.team()
        rs, _ = self.facts()
        bomb = rs[0][len(rs[0]) // 2]
        objs = self.objectives(bomb)
        for b in team:
            b.perception.pick_target = lambda me: object()
        self.assertEqual(self.run_event(objs, team)[104.5], {})
        team = self.team()
        far = self.away
        self.assertEqual(self.run_event(objs, team, t0=200.0, at=lambda b: far)[204.5], {})
        team = self.team()
        on = [b for b in team if b.lane_index == 0]
        self.assertEqual(self.run_event(objs, on, t0=300.0)[304.5], {})

    def test_a_plant_at_our_base_is_an_event_and_the_streams_stay(self):
        team = self.team()
        rs, _ = self.facts()
        target = 1
        bomb = min(rs[target], key=lambda p: abs(p.dist2d(self.home) - 25.0))
        objs = self.objectives(bomb, planted=True)
        states = [b.rng.getstate() for b in team]
        got = self.run_event(objs, team)
        self.assertTrue(got[104.5])
        self.assertEqual([b.rng.getstate() for b in team], states)


if __name__ == '__main__':
    unittest.main()
