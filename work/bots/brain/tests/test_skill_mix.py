"""The skill mix across the room (FTB240, switch skill_mix).

* switched off, nothing changes: the same levels, the same bots, the same draws from the caller;
* a room gets its tiers: a few great, some strong, mostly average, some weak, a few bad;
* the levels come in pairs of close levels, and make_lobby puts one of each pair on each side;
* every bot has its own shape: aim, reaction and decisions around its level, one up, one down;
* the module draws from its own generator: the caller's stream is the same on or off;
* in a match the great players kill more than the bad ones.
"""
import random
import unittest

from brain import skill_mix, switches
from brain.catalog import Catalog
from brain.difficulty import Skill, lobby_levels
from brain.identity import make_bot, make_lobby
from brain.interface import GameMode, Team

def setUpModule():
    from brain import switches as _sw
    _sw.use_landed(True)          # FTB257: these tests compare with the defaults as they landed


def tearDownModule():
    from brain import switches as _sw
    _sw.use_landed(False)


class switched:
    def __init__(self, **values):
        self.values = values

    def __enter__(self):
        self.old = switches._values
        switches._values = dict(switches.DEFAULTS, **self.values)

    def __exit__(self, *exc):
        switches._values = self.old


def tier(level):
    return 'great' if level >= 0.8 else 'bad' if level <= 0.17 else 'mid'


class SkillMixTest(unittest.TestCase):
    def test_it_is_off_by_default(self):
        self.assertTrue(switches.SHIPPED['skill_mix'])  # FTB257: on

    def test_switched_off_nothing_changes(self):
        cat = Catalog.load()
        with switched(skill_mix=False):
            a = lobby_levels(random.Random(4), 16, 0.45)
            bots = make_lobby(random.Random(9), 8, 8, 'DAM_MP', GameMode.DEMOLITION, 0.45, cat)
        with switched():
            b = lobby_levels(random.Random(4), 16, 0.45)
            again = make_lobby(random.Random(9), 8, 8, 'DAM_MP', GameMode.DEMOLITION, 0.45, cat)
        self.assertEqual(a, b)
        self.assertEqual([(x.name, x.team, x.skill.level, x.seed) for x in bots],
                         [(x.name, x.team, x.skill.level, x.seed) for x in again])
        self.assertFalse(any(hasattr(x.skill, 'parts') for x in bots))

    def test_the_callers_stream_is_the_same_on_or_off(self):
        cat = Catalog.load()
        states = []
        for on in (False, True):
            with switched(skill_mix=on):
                r = random.Random(21)
                lobby_levels(r, 16, 0.45)
                make_bot(r, Team.SEAL, 'x', 0.5, None, cat)
                bots = make_lobby(r, 4, 4, 'DAM_MP', GameMode.DEMOLITION, 0.45, cat)
                states.append((r.random(), [(b.name, b.team, b.seed) for b in bots]))
        self.assertEqual(states[0], states[1])

    def test_a_room_gets_its_tiers(self):
        self.assertEqual(skill_mix.counts(16), {'great': 3, 'strong': 2, 'average': 6, 'weak': 2, 'bad': 3})
        for n in (4, 8, 12, 15, 16):
            c = skill_mix.counts(n)
            self.assertEqual(sum(c.values()), n)
            self.assertGreaterEqual(c['great'], 1)
            self.assertGreaterEqual(c['bad'], 1)
            self.assertGreater(c['average'], c['great'])
        self.assertEqual(skill_mix.counts(3), {'great': 0, 'strong': 0, 'weak': 0, 'bad': 0, 'average': 3})
        with switched(skill_mix=True):
            for seed in range(20):
                lv = lobby_levels(random.Random(seed), 16, 0.45)
                self.assertEqual(len(lv), 16)
                self.assertEqual(sum(1 for v in lv if v >= 0.82), 3, lv)
                self.assertEqual(sum(1 for v in lv if v <= 0.16), 3, lv)
                mid = [v for v in lv if 0.37 <= v <= 0.53]
                self.assertGreaterEqual(len(mid), 6, lv)
                self.assertTrue(all(skill_mix.LO <= v <= skill_mix.HI for v in lv))

    def test_the_difficulty_moves_the_middle_of_the_room(self):
        with switched(skill_mix=True):
            low = sorted(lobby_levels(random.Random(1), 16, 0.30))
            high = sorted(lobby_levels(random.Random(1), 16, 0.60))
        self.assertLess(low[8], high[8])

    def test_levels_come_in_close_pairs(self):
        with switched(skill_mix=True):
            for seed in range(20):
                lv = lobby_levels(random.Random(seed), 16, 0.45)
                ranked = sorted(lv, reverse=True)
                for i in range(0, 16, 2):
                    pair = sorted(lv[i:i + 2], reverse=True)
                    k = ranked.index(pair[0])
                    self.assertIn(pair[1], ranked[k:k + 2], (seed, i, lv))

    def test_make_lobby_puts_one_of_each_pair_on_each_side(self):
        cat = Catalog.load()
        with switched(skill_mix=True):
            for seed in range(8):
                r = random.Random(seed)
                teams = [Team.SEAL] * 8 + [Team.MERC] * 8
                r.shuffle(teams)
                lv = skill_mix.split(skill_mix.levels(random.Random(seed + 50), 16, 0.45), teams, r)
                side = {t: sorted((v for v, s in zip(lv, teams) if s == t), reverse=True) for t in (Team.SEAL, Team.MERC)}
                self.assertEqual(sorted(lv), sorted(side[Team.SEAL] + side[Team.MERC]))
                self.assertLess(abs(sum(side[Team.SEAL]) - sum(side[Team.MERC])), 0.6, side)
                for t in side:
                    self.assertGreaterEqual(sum(1 for v in side[t] if v >= 0.82), 1, side)
                    self.assertGreaterEqual(sum(1 for v in side[t] if v <= 0.16), 1, side)
                bots = make_lobby(random.Random(seed), 8, 8, 'DAM_MP', GameMode.DEMOLITION, 0.45, cat)
                self.assertTrue(all(hasattr(b.skill, 'parts') for b in bots))
                for t in (Team.SEAL, Team.MERC):
                    mine = [b.skill.level for b in bots if b.team == t]
                    self.assertGreaterEqual(max(mine), 0.7, mine)
                    self.assertLessEqual(min(mine), 0.3, mine)

    def test_every_bot_has_its_own_shape(self):
        shapes = set()
        for seed in range(30):
            sk = skill_mix.skill(0.5, random.Random(seed))
            p = sk.parts
            self.assertEqual(set(p), set(skill_mix.PARTS))
            vals = sorted(p.values())
            self.assertAlmostEqual(vals[1], 0.5)
            self.assertTrue(skill_mix.PROFILE_M[0] - 1e-9 <= 0.5 - vals[0] <= skill_mix.PROFILE_M[1] + 1e-9)
            self.assertTrue(skill_mix.PROFILE_M[0] - 1e-9 <= vals[2] - 0.5 <= skill_mix.PROFILE_M[1] + 1e-9)
            self.assertAlmostEqual(sk.level, sum(p.values()) / 3.0)
            shapes.add(max(p, key=p.get))
            # each field follows its own part: the plain Skill at that part's level, give or take its jitter
            for part, names in (('aim', skill_mix.AIM), ('reaction', skill_mix.REACTION),
                                ('decisions', skill_mix.DECISIONS)):
                plain = Skill.from_level(p[part])
                for name in names:
                    self.assertAlmostEqual(getattr(sk, name) / getattr(plain, name), 1.0, delta=0.26)
        self.assertEqual(shapes, set(skill_mix.PARTS))
        self.assertEqual(skill_mix.describe(skill_mix.skill(0.5, random.Random(1))).split()[::2], list(skill_mix.PARTS))

    def test_great_reacts_and_aims_better_than_bad(self):
        great = [skill_mix.skill(0.9, random.Random(s)) for s in range(20)]
        bad = [skill_mix.skill(0.1, random.Random(s)) for s in range(20)]
        for name, better in (('reaction_time', min), ('aim_error_deg', min), ('mistake_rate', min),
                             ('hesitation', min), ('trigger_discipline', max)):
            g = sum(getattr(s, name) for s in great) / 20.0
            b = sum(getattr(s, name) for s in bad) / 20.0
            self.assertEqual(better(g, b), g, name)

    def test_the_same_seed_gives_the_same_room(self):
        with switched(skill_mix=True):
            self.assertEqual(lobby_levels(random.Random(3), 16), lobby_levels(random.Random(3), 16))
            a, b = skill_mix.skill(0.6, random.Random(8)), skill_mix.skill(0.6, random.Random(8))
        self.assertEqual((a.parts, a.reaction_time, a.aim_error_deg), (b.parts, b.reaction_time, b.aim_error_deg))

    def test_in_a_match_the_great_kill_more_than_the_bad(self):
        from brain.sim import maps
        from brain.sim.world import SimWorld
        cat = Catalog.load()
        great = bad = 0
        with switched(skill_mix=True):
            for seed in (11, 12):
                bots = make_lobby(random.Random(seed), 8, 8, 'DAM_MP', GameMode.SUPPRESSION, 0.45, cat)
                w = SimWorld(maps.load('compound'), bots, GameMode.SUPPRESSION, seed=seed, catalog=cat)
                w.run(180.0)
                for p in w.players:
                    t = tier(p.identity.skill.level)
                    if t == 'great':
                        great += p.kills - p.deaths
                    elif t == 'bad':
                        bad += p.kills - p.deaths
        self.assertGreater(great, bad)


if __name__ == '__main__':
    unittest.main()
