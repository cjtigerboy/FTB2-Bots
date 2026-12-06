"""Aim, perception and behaviour: human-scale, never robotic."""
import math
import random
import unittest

from brain.aim import AimModel
from brain.brain import BotBrain
from brain.catalog import Catalog
from brain.difficulty import Skill, lobby_levels
from brain.interface import (Event, EventKind, GameMode, MatchState, PlayerView, RoundPhase, SelfState, Slot,
                             Snapshot, Stance, Team, Vec3, WeaponState, wrap_angle)
from brain.perception import Perception
from brain.personas import PERSONAS
from brain.sim.gridmap import GridMap
from brain.worldmap import OpenField

DT = 0.05


def me_at(pos, yaw=0.0, alive=True, ammo=30):
    gun = WeaponState(Slot.PRIMARY, 'M4A1', ammo, 90, 30)
    return SelfState(1, Team.SEAL, alive, pos, Vec3(), yaw, 0.0, Stance.STAND, 1.0, Slot.PRIMARY,
                     {Slot.PRIMARY: gun})


def enemy_at(pos, pid=2):
    return PlayerView(pid, Team.MERC, True, pos)


class AimTest(unittest.TestCase):
    def test_turns_smoothly_and_within_human_speed(self):
        for level in (0.1, 0.5, 0.95):
            sk = Skill.from_level(level)
            aim = AimModel(sk, random.Random(1))
            aim.sync(0.0, 0.0)
            prev, rates = 0.0, []
            for i in range(60):
                yaw, _ = aim.update(DT, math.radians(150.0), 0.0, target_id=7)
                rates.append(abs(wrap_angle(yaw - prev)) / DT)
                prev = yaw
            top = math.radians(sk.turn_speed_deg)
            self.assertLessEqual(max(rates), top * 1.01)
            self.assertLess(rates[0], top * 0.6)                 # eases in: no snap on the first tick
            self.assertLess(abs(wrap_angle(prev - math.radians(150.0))), math.radians(25.0))

    def test_better_players_aim_tighter(self):
        def spread(level):
            sk = Skill.from_level(level)
            aim = AimModel(sk, random.Random(3))
            aim.sync(0.0, 0.0)
            errs = []
            for i in range(2000):
                yaw, _ = aim.update(DT, 0.3, 0.0, target_id=7)
                if i > 100:
                    errs.append(abs(wrap_angle(yaw - 0.3)))
            return sum(errs) / len(errs)
        low, high = spread(0.1), spread(0.9)
        self.assertGreater(low, high * 2.0)
        self.assertGreater(high, math.radians(0.2))              # even the best never hold dead centre

    def test_getting_hit_throws_the_aim(self):
        sk = Skill.from_level(0.5)
        aim = AimModel(sk, random.Random(3))
        before = abs(aim.wobble_yaw)
        aim.hit(1.0)
        self.assertGreater(aim.flinch, 0.5)
        self.assertNotEqual(abs(aim.wobble_yaw), before)


class PerceptionTest(unittest.TestCase):
    def run_for(self, perception, me, players, seconds, events=(), start=0.0):
        t, noticed_at = start, None
        for i in range(int(seconds / DT)):
            t += DT
            snap = Snapshot(t, me, players, MatchState(), list(events) if i == 0 else [])
            perception.update(snap)
            if noticed_at is None and perception.visible_enemies():
                noticed_at = t - start
        return noticed_at

    def test_reaction_time_is_human(self):
        times = []
        for seed in range(60):
            sk = Skill.from_level(0.5, random.Random(seed))
            p = Perception(sk, random.Random(seed), OpenField())
            t = self.run_for(p, me_at(Vec3(10, 50, 0)), [enemy_at(Vec3(40, 50, 0))], 4.0)
            self.assertIsNotNone(t)
            times.append(t)
        self.assertGreaterEqual(min(times), 0.1)
        self.assertLess(max(times), 2.6)
        mean = sum(times) / len(times)
        self.assertTrue(0.25 < mean < 0.7, mean)
        self.assertGreater(max(times) - min(times), 0.15)        # it varies from one time to the next

    def test_does_not_see_behind_or_through_walls(self):
        sk = Skill.from_level(0.9)
        p = Perception(sk, random.Random(1), OpenField())
        self.assertIsNone(self.run_for(p, me_at(Vec3(50, 50, 0), yaw=0.0), [enemy_at(Vec3(20, 50, 0))], 3.0))
        grid = GridMap(['#######', '#..#..#', '#..#..#', '#######'], cell=4.0)
        p = Perception(sk, random.Random(1), grid)
        a, b = grid.center(1, 1), grid.center(4, 1)
        self.assertIsNone(self.run_for(p, me_at(a, yaw=0.0), [enemy_at(b)], 3.0))

    def test_gunfire_gives_a_place_to_check_not_a_target(self):
        sk = Skill.from_level(0.5)
        p = Perception(sk, random.Random(1), OpenField())
        me = me_at(Vec3(50, 50, 0), yaw=0.0)
        shot = Event(EventKind.SHOT_HEARD, 0.0, Vec3(30, 50, 0), 2)
        self.run_for(p, me, [enemy_at(Vec3(30, 50, 0))], 0.5, events=[shot])
        self.assertFalse(p.visible_enemies())
        s = p.best_suspect(me, 0.5)
        self.assertIsNotNone(s)
        self.assertLess(s.pos.dist2d(Vec3(30, 50, 0)), 25.0)
        far = Event(EventKind.SHOT_HEARD, 0.0, Vec3(50 + sk.hearing_radius + 30, 50, 0), 2)
        q = Perception(sk, random.Random(1), OpenField())
        self.run_for(q, me, [], 0.5, events=[far])
        self.assertIsNone(q.best_suspect(me, 0.5))


class BehaviourTest(unittest.TestCase):
    def make(self, persona='objective', level=0.6, seed=1, world=None):
        return BotBrain(PERSONAS[persona], Skill.from_level(level), world or OpenField(), random.Random(seed),
                        Catalog.load())

    def drive(self, brain, me, players, seconds, phase=RoundPhase.LIVE, start=0.0, mode=GameMode.SUPPRESSION):
        t, out = start, []
        for _ in range(int(seconds / DT)):
            t += DT
            me.yaw = out[-1].yaw if out else me.yaw
            out.append(brain.tick(Snapshot(t, me, players, MatchState(mode, phase))))
        return out

    def test_sees_enemy_then_engages_then_fires(self):
        brain = self.make()
        me = me_at(Vec3(10, 50, 0), yaw=0.0)
        out = self.drive(brain, me, [enemy_at(Vec3(35, 52, 0))], 6.0)
        states = [o.state for o in out]
        self.assertIn('engage', states)
        first_fire = next((i for i, o in enumerate(out) if o.fire), None)
        self.assertIsNotNone(first_fire)
        self.assertGreater(first_fire * DT, 0.3)                 # spawn beat + reaction + swing, never instant
        for o in out:
            self.assertLessEqual(o.move.length2d(), 1.0001)
            self.assertTrue(math.isfinite(o.yaw) and math.isfinite(o.pitch))

    def test_no_shooting_before_the_round_or_when_dead(self):
        brain = self.make()
        me = me_at(Vec3(10, 50, 0))
        out = self.drive(brain, me, [enemy_at(Vec3(30, 50, 0))], 4.0, phase=RoundPhase.WARMUP)
        self.assertFalse(any(o.fire or o.alt_fire for o in out))
        dead = me_at(Vec3(10, 50, 0), alive=False)
        out = self.drive(brain, dead, [enemy_at(Vec3(30, 50, 0))], 2.0, start=4.0)
        self.assertTrue(all(o.state == 'respawn' and not o.fire and o.move.length2d() == 0.0 for o in out))

    def test_empty_gun_gets_reloaded(self):
        brain = self.make(level=0.8)
        me = me_at(Vec3(10, 50, 0), ammo=0)
        out = self.drive(brain, me, [enemy_at(Vec3(30, 50, 0))], 5.0)
        self.assertTrue(any(o.reload for o in out))

    def test_alone_it_roams_and_looks_around(self):
        brain = self.make(persona='rusher')
        me = me_at(Vec3(10, 50, 0))
        pos, yaws = me.pos, set()
        t = 0.0
        for _ in range(int(20 / DT)):
            t += DT
            o = brain.tick(Snapshot(t, me, [], MatchState()))
            pos = Vec3(pos.x + o.move.x * 4.6 * DT, pos.y + o.move.y * 4.6 * DT, 0.0)
            me.pos, me.yaw = pos, o.yaw
            yaws.add(round(o.yaw, 1))
        self.assertGreater(pos.dist2d(Vec3(10, 50, 0)), 15.0)
        self.assertGreater(len(yaws), 8)

    def test_personas_fight_differently(self):
        def crouch_or_prone_share(persona):
            hits = 0
            for seed in range(25):
                brain = self.make(persona=persona, seed=seed)
                out = self.drive(brain, me_at(Vec3(10, 50, 0)), [enemy_at(Vec3(60, 50, 0))], 5.0)
                hits += any(o.state == 'engage' and o.stance != Stance.STAND for o in out)
            return hits
        from brain import switches
        was = switches._values
        # FTB428 pace_mood varies the same bot's pace round to round on purpose; the persona gap is
        # measured without it (with it: sniper 9, rusher 4 of 25)
        switches._values = dict(switches._values or switches.DEFAULTS, pace_mood=False,
                                staggered_start=False, opening_spread=False, mate_spacing=False,
                                round_variety=False, home_areas=False)   # FTB516-520 vary it on purpose too
        try:
            self.assertGreater(crouch_or_prone_share('sniper'), crouch_or_prone_share('rusher') + 5)
        finally:
            switches._values = was

    def test_lobby_levels_spread(self):
        levels = lobby_levels(random.Random(1), 2000)
        self.assertTrue(0.05 < sum(l > 0.75 for l in levels) / 2000 < 0.25)
        self.assertTrue(0.08 < sum(l < 0.25 for l in levels) / 2000 < 0.35)


if __name__ == '__main__':
    unittest.main()
