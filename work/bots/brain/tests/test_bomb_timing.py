"""Smarter bomb timing (FTB434; switch bomb_timing).

* late plant: a carrier near the site with defenders he saw on it holds (when his roll says so),
  for no longer than the round clock allows the walk, the plant and the 30 s fuse; he goes when a
  teammate reaches the site or the time is up; without defenders, or too late in the round, no wait;
* ninja defuse: with enemies he knows of near the bomb and teammates there, the defuser goes to a
  point beside the bomb off their line, crouched and slow, then straight in; not when the fuse is
  too short for the long way, not without teammates near the bomb;
* fake push: two teammates (not the carrier's escort) go loud down another lane while the
  carrier holds a few seconds;
* each part on its own random stream; the runner keeps a ninja's crouch only on that tick.
"""
import random
import unittest

from brain.interface import (GameMode, MatchState, Objective, ObjectiveKind, PlayerView, RoundPhase, SelfState,
                             Snapshot, Stance, Team, Vec3)
from brain.perception import Contact
from brain.personas import PERSONAS
from brain.difficulty import Skill
from brain.states.base import Desire as Want
from brain import bomb_timing as BT
from brain.objectives import Task


class Always:
    """A stream that always says yes."""
    def random(self):
        return 0.0

    def uniform(self, a, b):
        return a

    def choice(self, seq):
        return seq[0]


class Map:
    def nearest_walkable(self, p):
        return p


class Perception:
    def __init__(self):
        self.contacts = {}


class Brain:
    def __init__(self, pos, persona='objective', time_left=200.0, mates=()):
        self.persona = PERSONAS[persona]
        self.skill = Skill.from_level(0.6)
        self.map = Map()
        self.perception = Perception()
        self.lives = 1
        self.now = 50.0
        self.rng = random.Random(4)
        self.route = None
        self.me = SelfState(1, Team.SEAL, True, pos)
        players = [PlayerView(pid, Team.SEAL, True, p) for pid, p in mates]
        self.snap = Snapshot(self.now, self.me, players, MatchState(GameMode.DEMOLITION, RoundPhase.LIVE, time_left))

    def see(self, pid, pos, ago=1.0):
        self.perception.contacts[pid] = Contact(pid, 0.0, 0.0, self.now - ago, pos, Vec3(), Stance.STAND,
                                                visible=False, noticed=True)


SITE = Vec3(100.0, 0.0, 0.0)


class LatePlantTests(unittest.TestCase):
    def setUp(self):
        BT.reset()

    def task(self):
        return Task('goto', SITE, 'site_1', 1.0, True, 'deliver')

    def test_waits_for_defenders_and_goes_when_a_mate_arrives(self):
        b = Brain(Vec3(70.0, 0.0, 0.0))
        b._bt_rng_late = Always()
        b.see(101, Vec3(102.0, 3.0, 0.0))
        w = Want(move_to=SITE)
        self.assertTrue(BT.deliver(b, self.task(), w))
        self.assertIsNone(w.move_to)
        b.now += 3.0
        self.assertTrue(BT.deliver(b, self.task(), Want(move_to=SITE)))
        b.snap.players.append(PlayerView(2, Team.SEAL, True, Vec3(98.0, 0.0, 0.0)))
        b.now += 0.5
        self.assertFalse(BT.deliver(b, self.task(), Want(move_to=SITE)))

    def test_the_clock_caps_the_wait_and_no_wait_late_or_without_defenders(self):
        b = Brain(Vec3(70.0, 0.0, 0.0), time_left=60.0)
        b._bt_rng_late = Always()
        b.see(101, Vec3(102.0, 3.0, 0.0))
        self.assertTrue(BT.deliver(b, self.task(), Want()))
        self.assertLessEqual(b._bt_carry['until'] - b.now, 60.0 - BT._need(30.0) + 1e-6)
        late = Brain(Vec3(70.0, 0.0, 0.0), time_left=50.0)
        late._bt_rng_late = Always()
        late.see(101, Vec3(102.0, 3.0, 0.0))
        self.assertFalse(BT.deliver(late, self.task(), Want()))
        clear = Brain(Vec3(70.0, 0.0, 0.0))
        clear._bt_rng_late = Always()
        self.assertFalse(BT.deliver(clear, self.task(), Want()))

    def test_rolled_once_a_carry_and_a_rusher_rarely_waits(self):
        waits = 0
        for seed in range(200):
            b = Brain(Vec3(70.0, 0.0, 0.0), persona='rusher')
            b._bt_rng_late = random.Random(seed)
            b.see(101, Vec3(102.0, 3.0, 0.0))
            waits += BT.deliver(b, self.task(), Want())
        self.assertLess(waits, 60)
        self.assertGreater(waits, 0)


BOMB = Vec3(0.0, 0.0, 0.0)


class NinjaTests(unittest.TestCase):
    def task(self):
        return Task('goto', BOMB, 'planted', 1.0, True, 'disarm')

    def brain(self, mates=True):
        b = Brain(Vec3(-30.0, 0.0, 0.0), persona='sneaker', mates=[(2, Vec3(-12.0, 4.0, 0.0))] if mates else [])
        b._bt_rng_ninja = Always()
        b.see(101, Vec3(10.0, 0.0, 0.0))           # an enemy beyond the bomb
        return b

    def test_comes_in_from_the_side_crouched_then_straight_in(self):
        b = self.brain()
        w = Want(move_to=BOMB)
        self.assertTrue(BT.disarm(b, self.task(), w))
        side = w.move_to
        self.assertGreater(abs(side.y), 5.0)       # beside the bomb, off the enemy's line
        self.assertLess(side.x, 0.0)               # on the far side from him
        self.assertEqual(w.stance, Stance.CROUCH)
        self.assertLess(w.speed, 1.0)
        self.assertTrue(BT.sneaking(b))
        b.now += 6.0
        b.me = SelfState(1, Team.SEAL, True, Vec3(side.x + 1.0, side.y, 0.0))
        w = Want()
        self.assertTrue(BT.disarm(b, self.task(), w))
        self.assertEqual(w.move_to, BOMB)
        b.now += 0.1
        self.assertFalse(BT.sneaking(b))

    def test_not_without_mates_or_when_the_fuse_is_short(self):
        self.assertFalse(BT.disarm(self.brain(mates=False), self.task(), Want()))
        b = self.brain()
        b._bt_plant = {'key': (0, 0), 't': b.now - 22.0, 'rolled': False, 'side': None}
        self.assertFalse(BT.disarm(b, self.task(), Want()))

    def test_runner_hook_is_off_for_another_brain(self):
        self.assertFalse(BT.sneaking(None))
        self.assertFalse(BT.sneaking(Brain(Vec3())))


class FakePushTests(unittest.TestCase):
    from brain.tests.test_bomb_rotate import RotateTests as _R
    snapshot = _R.snapshot
    brain = _R.brain
    team = _R.team
    facts = _R.facts
    objectives = _R.objectives
    put = _R.put
    setUp = _R.setUp

    def tearDown(self):
        self._R.tearDown(self)
        BT.reset()

    def test_two_decoys_go_down_another_lane_while_the_carrier_holds(self):
        from brain import switches
        switches._values['bomb_timing'] = True
        team = self.team()
        carrier = team[0]
        objs = self.objectives(self.away)
        for b in team:
            self.put(b, self.home, 100.0, objs)
        carrier._bt_rng_fake = Always()
        site = Task('goto', self.away, 'site_1', 1.0, True, 'deliver')
        w = Want(move_to=self.away)
        self.assertTrue(BT.deliver(carrier, site, w))           # the lead: he holds
        fk = BT._fakes[Team.SEAL.value]
        self.assertEqual(len(fk['fakers']), 2)
        self.assertNotEqual(fk['lane'], carrier.lane_index)
        self.assertNotIn(carrier.me.player_id, fk['fakers'])
        moved = 0
        for b in team[1:]:
            hunt = b.states['hunt']
            if BT.fake_push(b, hunt):
                moved += 1
                self.assertEqual(b.lane_index, fk['lane'])
                self.assertEqual(hunt.dest_kind, 'push')
                self.assertFalse(hunt.sneaking)
        self.assertEqual(moved, 2)
        for b in team:
            self.put(b, self.home, 100.0 + fk['lead'] + 0.1, objs)
        self.assertFalse(BT.deliver(carrier, site, Want(move_to=self.away)))     # and off he goes


if __name__ == '__main__':
    unittest.main()
