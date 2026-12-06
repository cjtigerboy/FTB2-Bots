"""FTB456 (dead_forget): a dead bot takes in no enemy news, and comes back with only its own
old leads, aged; with the switch off nothing changes."""
import random
import unittest

from brain import dead_forget, switches
from brain.brain import BotBrain
from brain.catalog import Catalog
from brain.difficulty import Skill
from brain.interface import (Event, EventKind, GameMode, MatchState, PlayerView, RoundPhase, SelfState, Slot,
                             Snapshot, Team, Vec3, WeaponState)
from brain.personas import PERSONAS
from brain.worldmap import OpenField

DT = 0.05


def me_at(pos, alive=True):
    gun = WeaponState(Slot.PRIMARY, 'M4A1', 30, 90, 30)
    return SelfState(1, Team.SEAL, alive, pos, Vec3(), 0.0, 0.0, weapons={Slot.PRIMARY: gun})


class DeadForgetTest(unittest.TestCase):
    def setUp(self):
        self.old = switches._values
        switches._values = dict(switches.DEFAULTS, dead_forget=True)

    def tearDown(self):
        switches._values = self.old

    def make(self):
        return BotBrain(PERSONAS['objective'], Skill.from_level(0.6), OpenField(), random.Random(3), Catalog.load())

    def tick(self, b, t, me, players=(), events=()):
        return b.tick(Snapshot(t, me, list(players), MatchState(GameMode.SUPPRESSION, RoundPhase.LIVE), list(events)))

    def life_then_death(self, b):
        me = me_at(Vec3(10, 50, 0))
        enemy = PlayerView(2, Team.MERC, True, Vec3(40, 50, 0))
        t = 0.0
        for _ in range(int(3.0 / DT)):
            t += DT
            self.tick(b, t, me, [enemy])
        self.assertTrue(b.perception.visible_enemies())
        dead = me_at(Vec3(10, 50, 0), alive=False)
        t += DT
        self.tick(b, t, dead, [enemy], [Event(EventKind.KILLED, t, None, 2)])
        return t, dead

    def test_no_news_while_dead(self):
        b = self.make()
        t, dead = self.life_then_death(b)
        heat = list(b.heat)
        far = Vec3(80, 10, 0)
        for _ in range(int(4.0 / DT)):
            t += DT
            self.tick(b, t, dead, [PlayerView(3, Team.MERC, True, far)],
                      [Event(EventKind.TEAMMATE_DOWN, t, far, 5), Event(EventKind.SHOT_HEARD, t, far, 3)])
        self.assertEqual(b.heat, heat)
        self.assertFalse(dead_forget.feed_open(b))

    def test_back_with_own_old_leads_only(self):
        b = self.make()
        t, dead = self.life_then_death(b)
        for _ in range(int(2.0 / DT)):
            t += DT
            self.tick(b, t, dead, [PlayerView(2, Team.MERC, True, Vec3(90, 90, 0))])
        me = me_at(Vec3(10, 50, 0))
        t += DT
        self.tick(b, t, me, [PlayerView(2, Team.MERC, True, Vec3(90, 90, 0), visible=False)])
        self.assertTrue(dead_forget.feed_open(b))
        self.assertEqual(b.perception.contacts, {})                    # nothing live
        spots = [s.pos for s in b.perception.suspects]
        self.assertTrue(any(p.dist2d(Vec3(40, 50, 0)) < 1.0 for p in spots))     # where it saw him itself
        self.assertFalse(any(p.dist2d(Vec3(90, 90, 0)) < 10.0 for p in spots))   # not where he is now
        s = min(b.perception.suspects, key=lambda s: s.pos.dist2d(Vec3(40, 50, 0)))
        self.assertLess(s.time, t - 1.5)                                        # old, it ages

    def test_old_leads_drop_out(self):
        b = self.make()
        t, dead = self.life_then_death(b)
        for _ in range(int(30.0 / DT)):
            t += DT
            self.tick(b, t, dead)
        t += DT
        self.tick(b, t, me_at(Vec3(10, 50, 0)))
        self.assertEqual(b.perception.suspects, [])

    def test_switch_off(self):
        switches._values['dead_forget'] = False
        b = self.make()
        t, dead = self.life_then_death(b)
        far = Vec3(80, 10, 0)
        t += DT
        self.tick(b, t, dead, [], [Event(EventKind.TEAMMATE_DOWN, t, far, 5)])
        self.assertIn(far, b.heat)


if __name__ == '__main__':
    unittest.main()
