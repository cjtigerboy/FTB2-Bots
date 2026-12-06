"""FTB516-520 variety: staggered starts, called spots, last life's openings, the home spot."""
import types
import unittest

from brain import switches, variety
from brain.interface import Team, Vec3


class Map:
    def __init__(self):
        self.nav = types.SimpleNamespace(map_id='morocco-market')
        self.mode = 'DEMOLITION'

    def points_of_interest(self):
        return [Vec3(10, 0, 0), Vec3(50, 50, 0), Vec3(-40, 20, 0)]


def bot(pid, pos, now=0.0):
    me = types.SimpleNamespace(player_id=pid, team=Team.SEAL, pos=pos, health=1.0, alive=True)
    b = types.SimpleNamespace(me=me, map=Map(), now=now, rush_point=None, rushing=False)
    b.snap = types.SimpleNamespace(players=[], match=types.SimpleNamespace(mode='DEMOLITION'))
    return b


class Hunt:
    def _near(self, ctx, p, r):
        return p


class Variety(unittest.TestCase):
    def setUp(self):
        switches._values = dict(switches.DEFAULTS)
        variety.reset()

    def tearDown(self):
        switches._values = None
        variety.reset()

    def test_starts_spread_and_rushers_go(self):
        waits = []
        for pid in range(60):
            b = bot(pid, Vec3())
            variety.on_spawn(b)
            waits.append(variety.depart(b, 1.0))
        self.assertTrue(min(waits) < 2.0 and max(waits) > 5.0)
        self.assertTrue(all(w <= variety.START_MAX_S for w in waits))
        b.rush_point = Vec3(1, 1, 0)
        self.assertEqual(variety.depart(b, 0.4), 0.4)
        b.rush_point = None
        b.me.health = 0.6
        self.assertTrue(variety.hurt(b))
        switches._values['staggered_start'] = False
        self.assertEqual(variety.depart(b, 1.0), 1.0)

    def test_a_called_spot_is_crowded_for_mates(self):
        a, c = bot(1, Vec3()), bot(2, Vec3())
        for x in (a, c):
            variety.on_spawn(x)
        variety.claim(a, Vec3(30, 0, 0))
        self.assertTrue(variety.crowded(c, Vec3(35, 0, 0)))
        self.assertFalse(variety.crowded(c, Vec3(60, 0, 0)))
        self.assertFalse(variety.crowded(a, Vec3(30, 0, 0)))
        switches._values['opening_spread'] = False
        self.assertFalse(variety.crowded(c, Vec3(35, 0, 0)))

    def test_last_openings_weigh_less_and_home_is_fixed(self):
        b = bot(3, Vec3())
        variety.on_spawn(b)
        variety.claim(b, Vec3(30, 0, 0))
        variety.on_spawn(b)
        opts = variety.weigh(b, Hunt(), [(1.0, 'roam', Vec3(32, 0, 0)), (1.0, 'group', Vec3(90, 0, 0))])
        self.assertAlmostEqual(opts[0][0], variety.REPEAT_W)
        self.assertAlmostEqual(opts[1][0], variety.GROUP_OPEN)
        homes = [o for o in opts if o[1] == 'home']
        self.assertEqual(len(homes), 1)
        self.assertEqual(variety._home(bot(3, Vec3())), variety._home(b))
        for k in ('round_variety', 'opening_spread', 'home_areas'):
            switches._values[k] = False
        self.assertEqual(variety.weigh(b, Hunt(), [(1.0, 'roam', Vec3(32, 0, 0))]), [(1.0, 'roam', Vec3(32, 0, 0))])

    def test_the_bot_behind_waits_a_moment(self):
        b = bot(5, Vec3(0, 0, 0))
        b.persona = types.SimpleNamespace(key='camper')
        b.late_round = lambda: False
        b.last_alive = lambda: False
        mate = types.SimpleNamespace(player_id=6, team=Team.SEAL, pos=Vec3(4, 0, 0), alive=True)
        b.snap.players = [mate]
        variety.on_spawn(b)
        hunt = types.SimpleNamespace(dest=Vec3(60, 0, 0))
        waited = False
        for i in range(12):
            b.now = float(i)
            waited = waited or variety.trail_wait(b, hunt)
        self.assertTrue(waited)
        self.assertLessEqual(b._var_waits, variety.WAITS)
        mate.pos = Vec3(-4, 0, 0)                 # the mate is behind: this bot walks on
        variety.on_spawn(b)
        self.assertFalse(any(variety.trail_wait(b, hunt) for b.now in [20.0 + i for i in range(10)]))
        switches._values['lane_spacing'] = False
        mate.pos = Vec3(4, 0, 0)
        variety.on_spawn(b)
        self.assertFalse(variety.trail_wait(b, hunt))

    def test_home_spots_uses_lane_stops_outside_bases(self):
        from brain.worldmap import load_map
        from brain import lanes
        for mid in ('fort', 'chile-neighborhood', 'morocco-rockslide', 'morocco-market'):
            m = load_map(mid, 'DEM')
            b = bot(7, Vec3())
            b.map = m
            cands = variety.home_candidates(b)
            self.assertGreater(len(cands), 3, mid)
            own = lanes._centroid(m.spawn_points(Team.SEAL))
            away = lanes._centroid(m.spawn_points(Team.MERC))
            for p in cands:
                self.assertGreater(p.dist2d(own), lanes.BASE_EDGE_M - 0.1, mid)
                self.assertGreater(p.dist2d(away), lanes.BASE_EDGE_M - 0.1, mid)
        # switch off falls back to POIs
        b = bot(7, Vec3())
        b.map = load_map('fort', 'DEM')
        switches._values['home_spots'] = False
        self.assertIn(variety._home(b), b.map.points_of_interest())

    def test_spacing_levels_ignores_other_floors_and_bomb_urgency(self):
        from brain.interface import Objective, ObjectiveKind
        b = bot(8, Vec3(0, 0, 0))
        b.persona = types.SimpleNamespace(key='camper')
        b.late_round = lambda: False
        b.last_alive = lambda: False
        hunt = types.SimpleNamespace(dest=Vec3(60, 0, 0))
        # teammate 3.0 m above: ignored
        mate = types.SimpleNamespace(player_id=9, team=Team.SEAL, pos=Vec3(4, 0, 3.0), alive=True)
        b.snap.players = [mate]
        variety.on_spawn(b)
        self.assertFalse(any(variety.trail_wait(b, hunt) for b.now in [float(i) for i in range(12)]))
        # same floor, but bot carries the bomb: never pauses
        mate.pos = Vec3(4, 0, 0.5)
        b.me.carrying = 'bomb'
        variety.on_spawn(b)
        self.assertFalse(any(variety.trail_wait(b, hunt) for b.now in [20.0 + i for i in range(12)]))
        # not carrying, but bomb is planted (DISARM objective): never pauses
        b.me.carrying = None
        b.snap.match.objectives = [Objective('bomb', ObjectiveKind.DISARM, Vec3(50, 0, 0), Team.MERC, Team.SEAL)]
        variety.on_spawn(b)
        self.assertFalse(any(variety.trail_wait(b, hunt) for b.now in [40.0 + i for i in range(12)]))
        # switch off restores old behavior (ignores z and bomb)
        switches._values['spacing_levels'] = False
        mate.pos = Vec3(4, 0, 4.0)
        variety.on_spawn(b)
        self.assertTrue(any(variety.trail_wait(b, hunt) for b.now in [60.0 + i for i in range(12)]))


if __name__ == '__main__':
    unittest.main()
