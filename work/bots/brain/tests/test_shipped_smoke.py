"""FTB542: fast brain sim smoke test under full SHIPPED defaults on real and sim maps.

Unlike test_sim.py (which pins switches.use_landed(True), turning off 74+ shipped features),
this runs the exact SHIPPED switch set on 4 real Demolition maps plus SimWorld matches and
fails on any brain fault, stall, or bot that never leaves spawn.
"""
import math
import random
import unittest

from brain import lanes, map_knowledge, switches, variety, worldmap
from brain.identity import make_lobby
from brain.interface import (
    GameMode, MatchState, PlayerView, RoundPhase, SelfState, Slot, Snapshot,
    Stance, Team, Vec3, WeaponState,
)
from brain.sim import maps as sim_maps
from brain.sim.world import SimWorld

REAL_MAPS = ('POPPY_FIELD_MP', 'MP_MOROCCO_MARKET', 'FORT_MP', 'MP_POLAND_WINTER')


class ShippedSmokeTest(unittest.TestCase):
    def setUp(self):
        switches.use_landed(False)
        lanes.reset()
        map_knowledge.reset()
        variety.reset()

    def tearDown(self):
        switches.use_landed(False)

    def _check_sim(self, label, sim, min_bot_m=8.0, min_mean_m=25.0):
        moved_total = 0.0
        for p in sim.players:
            self.assertTrue(
                math.isfinite(p.pos.x) and math.isfinite(p.pos.y) and math.isfinite(p.pos.z),
                f'{label} {p.name}: non-finite pos {p.pos}',
            )
            self.assertGreater(
                p.distance, min_bot_m,
                f'{label} {p.name} ({p.identity.persona.key}): stayed near spawn ({p.distance:.1f} m)',
            )
            moved_total += p.distance
        self.assertGreater(moved_total / len(sim.players), min_mean_m, f'{label}: fleet stalled ({moved_total:.1f} m)')

    def test_shipped_defaults_sim_maps(self):
        for seed, (mname, mode) in enumerate((('compound', GameMode.DEMOLITION), ('alleys', GameMode.SUPPRESSION)), 201):
            bots = make_lobby(random.Random(seed), 4, 4, 'DAM_MP', mode)
            sim = SimWorld(sim_maps.load(mname), bots, mode, seed=seed, respawn=True)
            sim.run(50.0)
            self._check_sim(f'{mname} {mode.value}', sim)

    @unittest.skipIf(worldmap.nav_folder() is None, 'navigation data not present')
    def test_shipped_defaults_on_real_maps(self):
        dt = 0.1
        for seed, mid in enumerate(REAL_MAPS, start=101):
            world = worldmap.load_map(mid, 'DEM')
            seals, mercs = world.spawn_points(Team.SEAL), world.spawn_points(Team.MERC)
            bots = make_lobby(random.Random(seed), 3, 3, mid, GameMode.DEMOLITION)
            si = mi = 0
            agents = []
            for idx, b in enumerate(bots, start=1):
                if b.team == Team.SEAL:
                    pos = seals[si % len(seals)]
                    si += 1
                else:
                    pos = mercs[mi % len(mercs)]
                    mi += 1
                agents.append([idx, b, b.make_brain(world), pos, 0.0, Stance.STAND, 0.0])
            t = 0.0
            for _ in range(int(35.0 / dt)):
                t += dt
                views = [
                    PlayerView(a[0], a[1].team, True, a[3], Vec3(), a[4], a[5], False, a[1].name, None)
                    for a in agents
                ]
                match = MatchState(GameMode.DEMOLITION, RoundPhase.LIVE, time_left=max(1.0, 180.0 - t))
                for a in agents:
                    idx, b, br, pos, yaw, stance, moved = a
                    gun = WeaponState(Slot.PRIMARY, b.loadout.primary, 30, 90, 30)
                    me = SelfState(idx, b.team, True, pos, Vec3(), yaw, 0.0, stance, 1.0, Slot.PRIMARY, {Slot.PRIMARY: gun})
                    others = [v for v in views if v.player_id != idx]
                    out = br.tick(Snapshot(t, me, others, match))
                    dx, dy = out.move.x * 4.6 * dt, out.move.y * 4.6 * dt
                    for cand in (Vec3(pos.x + dx, pos.y + dy, pos.z), Vec3(pos.x + dx, pos.y, pos.z),
                                 Vec3(pos.x, pos.y + dy, pos.z)):
                        ground = world.nearest_walkable(cand)
                        if ground.dist2d(cand) < 0.9:
                            moved += pos.dist2d(cand)
                            pos = Vec3(cand.x, cand.y, ground.z)
                            break
                    a[3], a[4], a[5], a[6] = pos, out.yaw, out.stance, moved
            mean_m = sum(a[6] for a in agents) / len(agents)
            for idx, b, _br, pos, _yaw, _st, moved in agents:
                self.assertTrue(math.isfinite(pos.x) and math.isfinite(pos.y), f'{mid} {b.name}: non-finite pos')
                self.assertGreater(moved, 8.0, f'{mid} {b.name} ({b.persona.key}): never left spawn ({moved:.1f} m)')
            self.assertGreater(mean_m, 25.0, f'{mid}: fleet stalled ({mean_m:.1f} m)')


if __name__ == '__main__':
    unittest.main()
