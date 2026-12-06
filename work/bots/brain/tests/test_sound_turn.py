"""FTB406 sound_turn: bots glance toward enemy gunfire and running footsteps they hear."""
import math
import random
import types
import unittest

from brain import sound_turn as ST
from brain.interface import (Event, EventKind, GameMode, MatchState, PlayerView, SelfState, Snapshot,
                             Stance, Team, Vec3)
from brain.tests.roles_rig import switched


def brain_at(now, players=(), events=(), state="hunt", level=0.6):
    me = SelfState(1, Team.SEAL, True, Vec3(0, 0, 0), yaw=0.0)
    b = types.SimpleNamespace(
        me=me, now=now, rng=random.Random(3), state=types.SimpleNamespace(name=state),
        skill=types.SimpleNamespace(reaction_time=0.3, hearing_radius=45.0, level=level),
        perception=types.SimpleNamespace(contacts={}, added=[]),
        aim=types.SimpleNamespace(yaw=0.0))
    b.perception._add_suspect = lambda p, t, w: b.perception.added.append(p)
    b.snap = Snapshot(now, me, list(players), MatchState(mode=GameMode.DEMOLITION), list(events))
    return b


def want(**kw):
    w = dict(target_id=None, fire=False, interact=False)
    w.update(kw)
    return types.SimpleNamespace(**w)


def tick(b, now, players=(), events=(), w=None):
    b.now = now
    b.snap = Snapshot(now, b.me, list(players), MatchState(mode=GameMode.DEMOLITION), list(events))
    return ST.look(b, w or want())


class SoundTurnTests(unittest.TestCase):
    def test_gunfire_behind_turns_the_bot_after_a_delay_then_lets_go(self):
        with switched(sound_turn=True):
            enemy = PlayerView(7, Team.MERC, True, Vec3(-20, 0, 0))
            b = brain_at(0.0)
            self.assertIsNone(tick(b, 0.0, [enemy], [Event(EventKind.SHOT_HEARD, 0.0, Vec3(-20, 0, 0), 7)]))
            spots = [tick(b, 0.1 * i, [enemy]) for i in range(1, 60)]
            got = [s for s in spots if s is not None]
            self.assertTrue(got)
            self.assertIsNone(spots[0])                     # not at once: a reaction delay
            self.assertLess(got[0].x, -10)                  # toward the shot
            self.assertIsNone(spots[-1])                    # a glance, then it lets go

    def test_team_mate_fire_and_far_fire_and_fights_start_no_turn(self):
        with switched(sound_turn=True):
            mate = PlayerView(5, Team.SEAL, True, Vec3(-20, 0, 0))
            b = brain_at(0.0)
            tick(b, 0.0, [mate], [Event(EventKind.SHOT_HEARD, 0.0, Vec3(-20, 0, 0), 5)])
            self.assertTrue(all(tick(b, 0.1 * i, [mate]) is None for i in range(1, 40)))
            b = brain_at(0.0)
            tick(b, 0.0, [], [Event(EventKind.SHOT_HEARD, 0.0, Vec3(-90, 0, 0), 7)])
            self.assertTrue(all(tick(b, 0.1 * i) is None for i in range(1, 40)))
            b = brain_at(0.0)
            tick(b, 0.0, [], [Event(EventKind.SHOT_HEARD, 0.0, Vec3(-20, 0, 0), 7)])
            self.assertTrue(all(tick(b, 0.1 * i, w=want(target_id=9)) is None for i in range(1, 40)))

    def test_running_footsteps_close_are_heard_walking_ones_are_not(self):
        with switched(sound_turn=True):
            heard = 0
            for seed in range(10):
                b = brain_at(0.0, level=1.0)
                b.rng = random.Random(seed)
                out = []
                for i in range(30):
                    run = PlayerView(7, Team.MERC, True, Vec3(-8 + 0.4 * i, 6, 0))     # 4 m/s
                    out.append(tick(b, 0.1 * i, [run]))
                heard += any(o is not None for o in out)
            self.assertGreaterEqual(heard, 7)
            b = brain_at(0.0, level=1.0)
            out = [tick(b, 0.1 * i, [PlayerView(7, Team.MERC, True, Vec3(-8 + 0.1 * i, 6, 0))]) for i in range(30)]
            self.assertTrue(all(o is None for o in out))
            b = brain_at(0.0, level=1.0)
            out = [tick(b, 0.1 * i, [PlayerView(7, Team.MERC, True, Vec3(-8 + 0.4 * i, 6, 0), stance=Stance.CROUCH)])
                   for i in range(30)]
            self.assertTrue(all(o is None for o in out))

    def test_switch_off_no_turn(self):
        with switched(sound_turn=False):
            b = brain_at(0.0)
            tick(b, 0.0, [], [Event(EventKind.SHOT_HEARD, 0.0, Vec3(-20, 0, 0), 7)])
            self.assertTrue(all(tick(b, 0.1 * i) is None for i in range(1, 40)))


if __name__ == '__main__':
    unittest.main()
