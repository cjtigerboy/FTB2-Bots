"""Team tactics FTB416-425 (brain\\tactics.py and one file each): each rule, and that with its
switch off nothing changes. Player request, 2026-11-19 ("yep", "yep all of it")."""
import math
import random
import unittest

from brain import body_block, bomb_play, buddies, clutch, drop_shot, hit_react, last_seen, score_mood, \
    sniper_move, tactics, trade_in
from brain.brain import BotBrain
from brain.catalog import Catalog
from brain.difficulty import Skill
from brain.interface import (Event, EventKind, GameMode, MatchState, Objective, ObjectiveKind, PlayerView,
                             RoundPhase, SelfState, Slot, Snapshot, Stance, Team, Vec3, WeaponState)
from brain.objectives import Task
from brain.personas import PERSONAS
from brain.states.base import Desire
from brain.tests.roles_rig import switched
from brain.worldmap import OpenField

DT = 0.05
NAMES = ('last_seen_aim', 'trade_in', 'buddy_pairs', 'retake_stack', 'score_mood', 'sniper_relocate',
         'hit_react', 'drop_shot', 'body_block', 'clutch_play')


def me_at(pos, pid=1, team=Team.SEAL, item='M4A1'):
    gun = WeaponState(Slot.PRIMARY, item, 30, 90, 30)
    return SelfState(pid, team, True, pos, Vec3(), 0.0, 0.0, Stance.STAND, 1.0, Slot.PRIMARY, {Slot.PRIMARY: gun})


def make(persona='objective', level=0.9, seed=1):
    return BotBrain(PERSONAS[persona], Skill.from_level(level), OpenField(), random.Random(seed), Catalog.load())


def snap(t, me, players=(), events=(), phase=RoundPhase.LIVE, mode=GameMode.SUPPRESSION, winner=None, objs=()):
    m = MatchState(mode, phase, objectives=list(objs))
    m.winner = winner
    return Snapshot(t, me, list(players), m, list(events))


def all_on():
    return switched(**{n: True for n in NAMES})


class SwitchesTest(unittest.TestCase):
    def test_names_in_table_and_off_means_nothing_runs(self):
        from brain import switches
        for n in NAMES:
            self.assertIn(n, switches.DEFAULTS)
        with switched(**{n: False for n in NAMES}):
            self.assertEqual(tactics._live(), [])
            b = make()
            me = me_at(Vec3(10, 50, 0))
            b.tick(snap(0.05, me))
            w = Desire(look_yaw=0.3)
            tactics.shape(b, w)
            self.assertEqual(w, Desire(look_yaw=0.3))
            self.assertFalse(any(k.startswith('_tac_') for k in vars(b)))


class LastSeenTest(unittest.TestCase):
    def test_watches_the_spot_then_forgets(self):
        with all_on():
            b = make(level=0.95)
            me = me_at(Vec3(10, 50, 0))
            enemy = PlayerView(2, Team.MERC, True, Vec3(30, 50, 0), visible=True)
            t = 0.0
            for _ in range(40):
                t += DT
                b.tick(snap(t, me, [enemy]))
            self.assertTrue(b.perception.contacts[2].noticed)
            enemy.visible = False
            enemy.pos = Vec3(40, 70, 0)                 # where he went: never looked at
            b.tick(snap(t + DT, me, [enemy]))
            st = last_seen._st(b)
            st.roll = 0.0
            self.assertIsNotNone(st.spot)
            self.assertLess(st.spot[0].dist2d(Vec3(30, 50, 0)), 0.01)
            b.state = b.states['hold']
            w = Desire(look_yaw=2.0)
            last_seen.shape(b, w)
            self.assertIsNotNone(w.look_at)
            self.assertLess(Vec3(w.look_at.x, w.look_at.y, 0).dist2d(Vec3(30, 50, 0)), 0.01)
            self.assertFalse(w.fire)
            self.assertIsNone(w.target_id)
            b.now = st.spot[1] + 13.0
            b.snap = snap(b.now, me, [enemy])
            last_seen.observe(b)
            self.assertIsNone(st.spot)

    def test_not_walking_backwards(self):
        with all_on():
            b = make()
            me = me_at(Vec3(10, 50, 0))
            b.tick(snap(0.05, me))
            st = last_seen._st(b)
            st.roll, st.spot = 0.0, (Vec3(30, 50, 0), 0.0, 2, 10.0)
            b.state = b.states['hunt']
            b.move = Vec3(-1.0, 0.0, 0.0)                # walking away from the spot
            w = Desire(move_to=Vec3(0, 50, 0), look_yaw=math.pi)
            last_seen.shape(b, w)
            self.assertIsNone(w.look_at)


class TradeInTest(unittest.TestCase):
    def test_nearest_runs_in_far_one_does_not(self):
        with all_on():
            near, far = make('rusher', seed=3), make('rusher', seed=4)
            mn, mf = me_at(Vec3(10, 50, 0), pid=1), me_at(Vec3(10, 140, 0), pid=3)
            down = Event(EventKind.TEAMMATE_DOWN, 1.0, Vec3(25, 50, 0), 5)
            got = 0
            for seed in range(10):
                near = make('rusher', seed=seed)
                near.tick(snap(0.95, mn))
                near.tick(snap(1.0, mn, events=[down]))
                got += trade_in.active(near)
            self.assertGreaterEqual(got, 6)                       # most go (aggressive persona)
            far.tick(snap(0.95, mf))
            far.tick(snap(1.0, mf, events=[down]))
            self.assertFalse(trade_in.active(far))

    def test_hold_breaks_and_runs(self):
        with all_on():
            b = make('rusher')
            me = me_at(Vec3(10, 50, 0))
            b.tick(snap(0.05, me))
            st = tactics.state_of(b, 'trade_in', trade_in._St)
            st.go, st.fresh = (Vec3(25, 50, 0), b.now + 10.0), True
            self.assertEqual(trade_in.leave_hold(b), 'investigate')
            self.assertIsNone(trade_in.leave_hold(b))             # once
            b.state = b.states['investigate']
            w = Desire(move_to=Vec3(25, 50, 0), speed=0.6, stance=Stance.CROUCH)
            trade_in.shape(b, w)
            self.assertEqual((w.speed, w.stance), (1.0, Stance.STAND))


class BuddiesTest(unittest.TestCase):
    def test_pairs_and_cover_look(self):
        buddies.reset()
        with all_on():
            bs = [make(seed=i) for i in range(3)]
            mes = [me_at(Vec3(10 + 4 * i, 50, 0), pid=i + 1) for i in range(3)]
            for b, me in zip(bs, mes):
                b.tick(snap(0.05, me))
            a, lead = buddies.buddy(bs[0])
            self.assertIs(a, bs[1])
            self.assertTrue(lead)
            a, lead = buddies.buddy(bs[1])
            self.assertIs(a, bs[0])
            self.assertFalse(lead)
            self.assertEqual(buddies.buddy(bs[2]), (None, False))   # odd one out
            bs[1].state = bs[1].states['hunt']
            w = Desire(move_to=Vec3(80, 50, 0), look_yaw=0.0)
            buddies.shape(bs[1], w)
            self.assertGreater(abs(w.look_yaw), math.radians(45.0))
        buddies.reset()


class ScoreMoodTest(unittest.TestCase):
    def test_behind_pushes_ahead_holds(self):
        with all_on():
            b = make('camper')
            me = me_at(Vec3(10, 50, 0))
            t = 0.0
            for winner in (Team.MERC, Team.MERC):
                t += 1.0
                b.tick(snap(t, me, phase=RoundPhase.LIVE))
                t += 1.0
                b.tick(snap(t, me, phase=RoundPhase.OVER, winner=winner))
            self.assertEqual(score_mood.mood(b), 1.0)
            p = score_mood.lean(b, PERSONAS['camper'])
            self.assertGreater(p.aggression, PERSONAS['camper'].aggression)
            self.assertLess(score_mood.hold_until(b, b.now + 20.0) - b.now, 20.0)
            st = tactics.state_of(b, 'score_mood', score_mood._St)
            st.us, st.them = 3, 0
            self.assertEqual(score_mood.mood(b), -1.0)
            self.assertLessEqual(score_mood.hold_until(b, b.now + 40.0) - b.now, 45.0)
            self.assertGreater(score_mood.hold_until(b, b.now + 10.0) - b.now, 10.0)


class SniperMoveTest(unittest.TestCase):
    def test_moves_after_kills(self):
        with all_on():
            b = make('sniper')
            me = me_at(Vec3(10, 50, 0), item='M87ELR')
            b.tick(snap(0.05, me))
            self.assertTrue(sniper_move.is_sniper(b))
            st = sniper_move._st(b)
            st.need = 1
            b.tick(snap(0.1, me, events=[Event(EventKind.KILL, 0.1, Vec3(60, 50, 0), 2)]))
            self.assertTrue(sniper_move.burned(b))
            self.assertEqual(sniper_move.leave_hold(b), 'hunt')
            self.assertEqual(sniper_move.leave_hold(b), 'hunt')     # still burned while near it
            me.pos = Vec3(40, 50, 0)
            self.assertIsNone(sniper_move.leave_hold(b))


class HitReactTest(unittest.TestCase):
    def test_breaks_out_of_a_fight_ducks_in_one(self):
        with all_on():
            b = make()
            me = me_at(Vec3(10, 50, 0))
            b.tick(snap(0.05, me))
            got = 0
            for i in range(10):
                st = tactics.state_of(b, 'hit_react', hit_react._St)
                st.last = -100.0
                b.state = b.states['hunt']
                b.snap = snap(1.0 + i, me, events=[Event(EventKind.DAMAGE_TAKEN, 1.0 + i, Vec3(30, 50, 0), 2)])
                b.now = 1.0 + i
                hit_react.observe(b)
                w = Desire(move_to=Vec3(80, 50, 0))
                hit_react.shape(b, w)
                if w.move_dir is not None:
                    got += 1
                    self.assertLess(abs(w.move_dir.x), 0.01)        # off the line of the shot
            self.assertTrue(4 <= got <= 10)


class DropShotTest(unittest.TestCase):
    def test_rare_and_no_fire_going_down(self):
        with all_on():
            drops, fights = 0, 200
            for seed in range(fights):
                b = make('rusher', seed=seed)
                me = me_at(Vec3(10, 50, 0))
                enemy = PlayerView(2, Team.MERC, True, Vec3(18, 50, 0), visible=True)
                b.tick(snap(0.05, me, [enemy]))
                b.perception.contacts[2] = b.perception.contacts.get(2) or __import__('brain.perception', fromlist=['Contact']).Contact(
                    2, 0.0, 0.0, 0.0, enemy.pos, Vec3(), Stance.STAND, True, True)
                b.state = b.states['engage']
                b.state.stance = Stance.STAND
                b.state_since = 0.0
                seen_drop = False
                for k in range(80):
                    b.now = 0.1 + k * DT
                    w = Desire(target_id=2, fire=True)
                    drop_shot.shape(b, w)
                    st = tactics.state_of(b, 'drop_shot', drop_shot._St)
                    if w.stance == Stance.PRONE:
                        seen_drop = True
                        if b.now < st.drop_at + drop_shot.DOWN_S:
                            self.assertFalse(w.fire)
                drops += seen_drop
            self.assertTrue(0.03 * fights <= drops <= 0.22 * fights, drops)


class BombTest(unittest.TestCase):
    def test_retake_waits_for_a_mate_then_goes(self):
        bomb_play.reset()
        with all_on():
            b = make()
            me = me_at(Vec3(10, 50, 0))
            b.tick(snap(0.05, me))
            task = Task('hold', Vec3(60, 50, 0), 'bomb1', 10.0, True, 'retake the bomb')
            mate = PlayerView(4, Team.SEAL, True, Vec3(80, 80, 0))
            enemy = PlayerView(9, Team.MERC, True, Vec3(150, 150, 0))
            b.snap = snap(1.0, me, [mate, enemy])
            b.now = 1.0
            got = bomb_play.job(b, task)
            self.assertEqual(got.note, 'stack for the retake')
            self.assertLess(abs(got.pos.dist2d(task.pos) - bomb_play.STACK_M), 1.0)
            mate.pos = Vec3(14, 52, 0)
            self.assertIs(bomb_play.job(b, task), task)          # a mate with him: in
            mate.pos = Vec3(80, 80, 0)
            b.now = 12.0
            self.assertIs(bomb_play.job(b, task), task)          # the fuse has run: in anyway
        bomb_play.reset()

    def test_body_block_one_guard(self):
        from brain import role_table
        with all_on():
            b = make()
            me = me_at(Vec3(10, 50, 0), pid=2)
            bomb = Objective('bomb1', ObjectiveKind.DISARM, Vec3(30, 50, 0), state='planted')
            b.tick(snap(0.05, me, objs=[bomb]))
            t = role_table.table(Team.SEAL)
            t.join(2)
            t.take(2, 'defender')
            task = Task('hold', Vec3(25, 55, 0), 'bomb1#0', 2.0, False, 'guard the bomb')
            got = body_block.job(b, task)
            self.assertEqual(got.note, 'block the bomb')
            self.assertLessEqual(got.pos.dist2d(bomb.pos), body_block.BLOCK_M + 0.5)
            t.join(1)
            t.take(1, 'defender')
            b.snap = snap(0.1, me, [PlayerView(1, Team.SEAL, True, Vec3(20, 50, 0))], objs=[bomb])
            self.assertIs(body_block.job(b, task), task)         # the lower id blocks, not us
            role_table.reset()


class ClutchTest(unittest.TestCase):
    def test_last_alive_walks_in(self):
        with all_on():
            b = make()
            me = me_at(Vec3(10, 50, 0))
            enemy = PlayerView(9, Team.MERC, True, Vec3(150, 150, 0), visible=False)
            b.tick(snap(0.05, me, [enemy], mode=GameMode.DEMOLITION))
            self.assertTrue(clutch.active(b))
            b.perception._add_suspect(Vec3(30, 50, 0), b.now, 1.0)
            b.state = b.states['hunt']
            w = Desire(move_to=Vec3(40, 50, 0))
            clutch.shape(b, w)
            self.assertEqual(w.speed, clutch.CLUTCH_SPEED)
            mate = PlayerView(4, Team.SEAL, True, Vec3(80, 80, 0))
            b.snap = snap(0.1, me, [enemy, mate], mode=GameMode.DEMOLITION)
            self.assertFalse(clutch.active(b))


if __name__ == '__main__':
    unittest.main()
