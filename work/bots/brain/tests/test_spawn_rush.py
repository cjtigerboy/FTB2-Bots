"""FTB437 spawn rushes (brain/spawn_rush.py)."""
import unittest
from types import SimpleNamespace as NS

from brain import spawn_rush as R
from brain.interface import GameMode, Team, Vec3
from brain.personas import PERSONAS


class _Map:
    def spawn_points(self, team):
        return [Vec3(-100, 0, 0)] if team == Team.SEAL else [Vec3(100, 0, 0)]

    def points_of_interest(self):
        return [Vec3(-90, 0, 0), Vec3(-15, 10, 0), Vec3(30, 0, 0)]

    def nearest_walkable(self, p):
        return p


MAP = _Map()


def bot(persona='rusher', pid=1, route=None, team=Team.SEAL, now=0.0):
    me = NS(player_id=pid, team=team, carrying=None, pos=Vec3(-100, 0, 0))
    return NS(me=me, now=now, persona=PERSONAS[persona], lives=1, map=MAP, route=route, lane_index=0,
              snap=NS(match=NS(mode=GameMode.DEMOLITION, respawn=False)))


ROUTE = [Vec3(-100 + 10 * i, 0, (5.0 if i == 8 else 0.0)) for i in range(21)]   # 200 m, a rise at 80 m


class SpawnRushTests(unittest.TestCase):
    def setUp(self):
        R.reset()

    def rusher(self, persona='rusher', route=ROUTE, start=1):
        for pid in range(start, start + 400):
            b = bot(persona, pid, route)
            if R.roll(b) is not None:
                return b
        self.fail('nobody rushed')

    def test_lane_spot_is_on_own_half_of_the_lane(self):
        b = self.rusher()
        self.assertIn(b.rush_point, ROUTE)
        self.assertTrue(-40.0 <= b.rush_point.x <= 0.0)

    def test_sniper_takes_the_high_ground(self):
        b = self.rusher('sniper')
        self.assertEqual(b.rush_point.z, 5.0)

    def test_points_of_interest_without_a_lane(self):
        b = self.rusher(route=None)
        self.assertEqual((b.rush_point.x, b.rush_point.y), (-15, 10))

    def test_team_cap_and_personas(self):
        n = sum(1 for pid in range(40) if R.roll(bot('rusher', pid, ROUTE)) is not None)
        self.assertEqual(n, R.TEAM_CAP)
        R.reset()
        campers = sum(1 for pid in range(400) if R.roll(bot('camper', pid, ROUTE, now=pid * 100.0)) is not None)
        rushers = sum(1 for pid in range(400) if R.roll(bot('rusher', pid, ROUTE, now=pid * 100.0)) is not None)
        self.assertLess(campers * 4, rushers)

    def test_no_rush_for_carrier_or_later_lives(self):
        b = bot()
        b.me.carrying = 'bomb'
        self.assertIsNone(R.roll(b))
        b = bot()
        b.snap.match.respawn, b.lives = True, 2
        self.assertIsNone(R.roll(b))

    def test_take_once_and_end(self):
        b = self.rusher()
        self.assertLess(R.depart(b, 5.0), 0.8)
        p = R.take(b)
        self.assertIsNotNone(p)
        self.assertIsNone(R.take(b))
        hunt = NS(dest_kind='rush', dest=p)
        self.assertTrue(R.check(b, hunt))
        b.me.pos = p
        self.assertFalse(R.check(b, hunt))
        self.assertEqual(R.depart(b, 5.0), 5.0)


if __name__ == '__main__':
    unittest.main()
