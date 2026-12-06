"""Whole matches in the headless simulator, and the real nav maps when present."""
import math
import random
import unittest

from brain import worldmap
from brain.identity import make_lobby
from brain.interface import GameMode, MatchState, RoundPhase, SelfState, Slot, Snapshot, Stance, Team, Vec3, \
    WeaponState
from brain.sim import maps
from brain.sim.world import SimWorld

def setUpModule():
    from brain import switches as _sw
    _sw.use_landed(True)          # FTB257: these tests compare with the defaults as they landed


def tearDownModule():
    from brain import switches as _sw
    _sw.use_landed(False)


def match(mode, seed, seals=6, mercs=6, seconds=120.0, map_name='compound', **kw):
    mode = GameMode(mode)
    bots = make_lobby(random.Random(seed), seals, mercs, 'DAM_MP', mode,
                      free_for_all=mode == GameMode.FREE_FOR_ALL)
    world = SimWorld(maps.load(map_name), bots, mode, seed=seed, **kw)
    world.run(seconds)
    return world


class SimTest(unittest.TestCase):
    def test_team_match_plays_out(self):
        w = match('SUPPRESSION', 2)
        kills = {t: sum(p.kills for p in w.players if p.team == t) for t in (Team.SEAL, Team.MERC)}
        self.assertGreater(kills[Team.SEAL], 2)
        self.assertGreater(kills[Team.MERC], 2)
        for p in w.players:
            self.assertGreater(p.distance, 20.0, p.name)                     # everybody moves
            self.assertLess(math.degrees(p.max_turn_rate), 400.0, p.name)    # nobody spins like a machine
        share = w.state_share()
        for state in ('engage', 'hunt', 'investigate', 'respawn'):
            self.assertIn(state, share)

    def test_skill_shows_on_the_scoreboard(self):
        strong = weak = 0
        for seed in (1, 2, 3):
            w = match('SUPPRESSION', seed, seconds=150.0)
            ranked = sorted(w.players, key=lambda p: p.identity.skill.level)
            half = len(ranked) // 2
            weak += sum(p.kills for p in ranked[:half])
            strong += sum(p.kills for p in ranked[half:])
        self.assertGreater(strong, weak)

    def test_same_seed_same_match(self):
        a, b = match('SUPPRESSION', 5, seconds=60.0), match('SUPPRESSION', 5, seconds=60.0)
        self.assertEqual(a.scoreboard(), b.scoreboard())
        self.assertEqual(a.feed, b.feed)
        self.assertNotEqual(a.scoreboard(), match('SUPPRESSION', 6, seconds=60.0).scoreboard())

    def test_free_for_all(self):
        w = match('FREEFORALL', 3, seals=8, mercs=0, map_name='alleys')
        self.assertGreater(sum(p.kills for p in w.players), 5)

    def test_demolition_gets_played(self):
        w = match('DEMOLITION', 2, seals=3, mercs=3, seconds=400.0)
        text = '\n'.join(w.feed)
        self.assertIn('picked up the bomb', text)
        self.assertIn('planted the bomb', text)
        self.assertGreater(w.state_share().get('objective', 0.0), 0.1)

    def test_control_points_get_taken(self):
        w = match('CONTROL', 2, seconds=200.0)
        self.assertIn('secured', '\n'.join(w.feed))
        self.assertTrue(any(p.objective_points for p in w.players))

    def test_round_based_play_and_chat(self):
        w = match('SUPPRESSION', 6, seals=8, mercs=8, seconds=200.0, respawn=False)
        self.assertTrue(any(k.startswith('rounds_') for k in w.scores))
        for p in w.players:
            self.assertLess(math.degrees(p.max_turn_rate), 400.0, p.name)   # no snap when a round restarts
        self.assertTrue(w.chat_log)
        for _time, _name, text, _team in w.chat_log:
            self.assertTrue(0 < len(text) <= 48, text)
        talkers = {name for _t, name, _x, _y in w.chat_log}
        self.assertLess(len(talkers), len(w.players))       # plenty of players never type


class RealMapTest(unittest.TestCase):
    @unittest.skipIf(worldmap.nav_folder() is None, 'navigation data not present')
    def test_brain_walks_the_real_maps(self):
        for name, mode in (('FORT_MP', 'SUPPRESSION'), ('DAM_MP', 'DEMOLITION')):
            world = worldmap.load_map(name, mode)
            seals, mercs = world.spawn_points(Team.SEAL), world.spawn_points(Team.MERC)
            self.assertTrue(seals and mercs)
            bot = make_lobby(random.Random(1), 1, 0, name, mode)[0]
            brain = bot.make_brain(world)
            start = pos = seals[0]
            yaw, t, moved = 0.0, 0.0, 0.0
            for _ in range(int(60 / 0.05)):
                t += 0.05
                gun = WeaponState(Slot.PRIMARY, bot.loadout.primary, 30, 90, 30)
                me = SelfState(1, Team.SEAL, True, pos, Vec3(), yaw, 0.0, Stance.STAND, 1.0, Slot.PRIMARY,
                               {Slot.PRIMARY: gun})
                out = brain.tick(Snapshot(t, me, [], MatchState(GameMode(mode), RoundPhase.LIVE)))
                yaw = out.yaw
                want = Vec3(pos.x + out.move.x * 4.6 * 0.05, pos.y + out.move.y * 4.6 * 0.05, pos.z)
                ground = world.nearest_walkable(want)
                if ground.dist2d(want) < 0.8:
                    moved += pos.dist2d(want)
                    pos = Vec3(want.x, want.y, ground.z)
            self.assertGreater(moved, 100.0, name)
            self.assertGreater(pos.dist2d(start), 5.0, name)


if __name__ == '__main__':
    unittest.main()
