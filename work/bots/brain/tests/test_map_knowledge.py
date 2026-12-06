"""FTB431 (map_knowledge): each map's classic spots per side, from the lanes and the nav's posts;
hunting bots pick them, look at them when they come into view (the look only) and hold their own."""
import math
import random
import unittest

from brain import lanes, map_knowledge, switches
from brain.brain import BotBrain
from brain.catalog import Catalog
from brain.difficulty import Skill
from brain.interface import (GameMode, MatchState, PlayerView, RoundPhase, SelfState, Slot, Snapshot, Stance, Team,
                             Vec3, WeaponState, wrap_angle)
from brain.personas import PERSONAS
from brain.states.base import Desire
from brain.worldmap import load_map

MAPS = ('morocco-market', 'poppy-field', 'poland-winter', 'heroin-complex', 'villa', 'water-rig')


def centroid(pts):
    return Vec3(sum(p.x for p in pts) / len(pts), sum(p.y for p in pts) / len(pts), 0.0)


class MapKnowledgeTest(unittest.TestCase):
    def setUp(self):
        self.old = switches._values
        switches._values = dict(switches.DEFAULTS, map_knowledge=True)

    def tearDown(self):
        switches._values = self.old

    def test_three_to_six_spots_per_half_on_every_map(self):
        for mid in MAPS:
            w = load_map(mid, 'DEMOLITION')
            for team, other in ((Team.SEAL, Team.MERC), (Team.MERC, Team.SEAL)):
                t = map_knowledge.table(w, team, other)
                home, away = centroid(w.spawn_points(team)), centroid(w.spawn_points(other))
                for half in ('own', 'theirs'):
                    spots = t[half]
                    self.assertTrue(3 <= len(spots) <= 6, (mid, team, half, len(spots)))
                    for i, p in enumerate(spots):
                        self.assertGreater(p.dist2d(home), lanes.BASE_EDGE_M - 6.0)
                        self.assertGreater(p.dist2d(away), lanes.BASE_EDGE_M - 6.0)
                        for q in spots[i + 1:]:
                            self.assertGreaterEqual(p.dist2d(q), map_knowledge.SEP_M)
                own = sum(p.dist2d(home) for p in t['own']) / len(t['own'])
                theirs = sum(p.dist2d(home) for p in t['theirs']) / len(t['theirs'])
                self.assertLess(own, theirs, mid)

    def brain(self, world, pos, now=1.0):
        b = BotBrain(PERSONAS['objective'], Skill.from_level(0.5), world, random.Random(4), Catalog.load())
        gun = WeaponState(Slot.PRIMARY, 'M4A1', 30, 90, 30)
        me = SelfState(1, Team.SEAL, True, pos, Vec3(), 0.0, 0.0, Stance.STAND, 1.0, Slot.PRIMARY, {Slot.PRIMARY: gun})
        enemies = [PlayerView(100 + q, Team.MERC, True, centroid(world.spawn_points(Team.MERC))) for q in range(4)]
        b.snap = Snapshot(now, me, enemies, MatchState(GameMode.DEMOLITION, RoundPhase.LIVE))
        b.me, b.now = me, now
        return b

    def test_hunt_options_name_a_spot(self):
        w = load_map('morocco-market', 'DEMOLITION')
        b = self.brain(w, w.spawn_points(Team.SEAL)[0])
        opts = map_knowledge.options(b)
        kinds = [k for _, k, _ in opts]
        self.assertIn('spot', kinds)
        t = map_knowledge.table(w, Team.SEAL, Team.MERC)
        spot = next(p for _, k, p in opts if k == 'spot')
        self.assertIn(spot, t['theirs'])

    def test_look_holds_on_a_spot_in_view_and_nothing_else(self):
        w = load_map('morocco-market', 'DEMOLITION')
        t = map_knowledge.table(w, Team.SEAL, Team.MERC)
        found = 0
        for spot in t['theirs']:
            for ang in range(0, 360, 30):
                pos = w.nearest_walkable(Vec3(spot.x + 20.0 * math.cos(math.radians(ang)),
                                              spot.y + 20.0 * math.sin(math.radians(ang)), spot.z))
                b = self.brain(w, pos)
                b.move = Vec3(math.cos(pos.yaw_to(spot)), math.sin(pos.yaw_to(spot)), 0.0)
                want = Desire()
                want.look_yaw = 0.0
                map_knowledge.look(b, want)
                if want.look_yaw != 0.0:
                    found += 1
                    best = min(t['theirs'], key=lambda q: abs(wrap_angle(pos.yaw_to(q) - want.look_yaw)))
                    self.assertLess(abs(wrap_angle(pos.yaw_to(best) - want.look_yaw)), 1e-6)
                    self.assertIsNone(want.target_id)            # the look only: no target, no aim
                    self.assertFalse(want.aim)
                    b.now += 1.0                                 # held a moment
                    w2 = Desire()
                    w2.look_yaw = 0.0
                    map_knowledge.look(b, w2)
                    self.assertAlmostEqual(w2.look_yaw, want.look_yaw)
                    b.now += 5.0                                 # then let go, not looked at again soon
                    w3 = Desire()
                    w3.look_yaw = 0.0
                    map_knowledge.look(b, w3)
                    if w3.look_yaw != 0.0:
                        self.assertGreater(abs(wrap_angle(w3.look_yaw - want.look_yaw)), 1e-6)
                    break
        self.assertGreater(found, 0)

    def test_teammates_spread_over_the_spots(self):
        w = load_map('morocco-market', 'DEMOLITION')
        map_knowledge.reset()
        t = map_knowledge.table(w, Team.SEAL, Team.MERC)
        spot = t['theirs'][0]
        b = self.brain(w, spot)                          # bot 1 stands on the spot: it claims it
        map_knowledge._claim(b, t, b.now)
        other = self.brain(w, w.spawn_points(Team.SEAL)[0])
        other.me.player_id = 2
        self.assertFalse(map_knowledge._free(other, 'theirs', 0, spot, other.now))
        self.assertTrue(map_knowledge._free(b, 'theirs', 0, spot, b.now))       # its own claim
        later = other.now + map_knowledge.CLAIM_S + 1.0
        self.assertTrue(map_knowledge._free(other, 'theirs', 0, spot, later))  # claims run out
        for _, k, p in map_knowledge.options(other):
            if k == 'spot':
                self.assertGreater(p.dist2d(spot), 1.0)
        map_knowledge.reset()

    def test_switch_off_adds_nothing_to_hunt(self):
        from brain.states.hunt import HuntState
        w = load_map('morocco-market', 'DEMOLITION')
        kinds = []
        for on in (True, False):
            switches._values['map_knowledge'] = on
            b = self.brain(w, w.spawn_points(Team.SEAL)[0])
            h = HuntState()
            h.enter(b)
            seen = set()
            for _ in range(60):
                h._pick_destination(b)
                seen.add(h.dest_kind)
            kinds.append(seen)
        self.assertNotIn('spot', kinds[1])


if __name__ == '__main__':
    unittest.main()
