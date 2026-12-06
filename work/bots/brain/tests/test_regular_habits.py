"""FTB487: a regular keeps his style, favorite gun and favorite lane across nights."""
import json
import os
import random
import tempfile
import unittest
from collections import Counter
from dataclasses import asdict
from unittest import mock

from brain import lanes, regular_habits as H, regulars as R, switches
from brain.catalog import Catalog
from brain.identity import make_bot
from brain.interface import Team
from brain.loadout import LoadoutRules, validate
from brain.personas import PERSONAS


def on(**extra):
    vals = dict(switches.DEFAULTS, **dict({'regulars': True, 'regular_habits': True, 'lane_focus': False}, **extra))   # FTB525 off: the even deal
    return mock.patch.object(switches, '_values', vals)


FACTS = {'length': [100.0, 120.0, 140.0, 90.0], 'side': [-1.0, 0.0, 1.0, 2.0],
         'sight': [30.0, 40.0, 50.0, 60.0], 'flank': [False, False, False, True]}


class HabitTests(unittest.TestCase):
    def setUp(self):
        self.cat = Catalog.load()

    def test_switch_listed_and_on(self):
        self.assertIn('regular_habits', switches.DEFAULTS)
        self.assertIs(switches.SHIPPED['regular_habits'], True)

    def test_habit_is_made_from_the_name(self):
        a = H.make('Sn1perKid', 'sniper', self.cat)
        b = H.make('sn1perkid', 'sniper', self.cat)
        self.assertEqual(a, b)
        self.assertIn(a['style'], H.STYLES)
        seal = H._primaries(self.cat, 'seal')
        terr = H._primaries(self.cat, 'terr')
        self.assertIn(a['guns']['seal'], seal)
        self.assertIn(a['guns']['terr'], terr)

    def test_merc_only_gun_gets_a_seal_fallback(self):
        seal, terr = H._primaries(self.cat, 'seal'), H._primaries(self.cat, 'terr')
        seen = 0
        for k in range(400):
            h = H.make('guy%d' % k, 'rusher', self.cat)
            if h['gun'] in terr and h['gun'] not in seal:
                seen += 1
                self.assertEqual(h['guns']['terr'], h['gun'])
                self.assertIn(h['guns']['seal'], seal)
        self.assertGreater(seen, 0)

    def test_old_file_loads_and_gets_habits_saved(self):
        with on():
            w = R.make_world(random.Random(3))
            d = w.to_dict()
            for r in d['regulars']:
                r.pop('habit', None)                 # a file from before FTB487
            with tempfile.TemporaryDirectory() as tmp:
                path = os.path.join(tmp, R.FILE_NAME)
                with open(path, 'w', encoding='utf-8') as fh:
                    json.dump(d, fh)
                w2 = R.load_world(path)
                self.assertFalse(os.path.exists(path + '.bad'))
                with open(path, encoding='utf-8') as fh:
                    saved = json.load(fh)
                self.assertTrue(all(H._valid(r['habit']) for r in saved['regulars']))
                w3 = R.load_world(path)
                self.assertEqual([asdict(g)['habit'] for g in w2.regulars], [g.habit for g in w3.regulars])
                g = w3.regulars[0]
                self.assertEqual(g.habit, H.make(g.name, g.persona, self.cat))

    def test_style_never_touches_skill(self):
        with on():
            w = R.reset(rng=random.Random(5)).world
            for g in w.regulars[:30]:
                base = PERSONAS[g.persona]
                p = H.style(base, g)
                self.assertEqual(p.key, base.key)
                self.assertEqual(p.skill_bias, base.skill_bias)
                for k in ('aggression', 'patience', 'strafe', 'crouch_fight', 'nade_love'):
                    self.assertTrue(0.0 <= getattr(p, k) <= 1.0)
                    self.assertLessEqual(abs(getattr(p, k) - getattr(base, k)), 0.16)

    def test_skill_is_the_seat_s_with_or_without(self):
        with on():
            w = R.reset(rng=random.Random(6)).world
            g = w.regulars[0]
            a = make_bot(random.Random(9), Team.SEAL, g.name, 0.5, catalog=self.cat, mode='DEMOLITION')
        with on(regular_habits=False):
            b = make_bot(random.Random(9), Team.SEAL, g.name, 0.5, catalog=self.cat, mode='DEMOLITION')
        self.assertEqual(a.skill.level, b.skill.level)
        self.assertEqual(a.skill.seat, b.skill.seat)

    def test_favorite_gun_most_of_the_time_and_legal(self):
        with on():
            w = R.reset(rng=random.Random(7)).world
            for g in w.regulars[:6]:
                for team in (Team.SEAL, Team.MERC):
                    fav = H.favorite_gun(g, team, self.cat)
                    c = Counter()
                    for s in range(200):
                        bot = make_bot(random.Random(s), team, g.name, 0.5, catalog=self.cat, mode='DEMOLITION')
                        self.assertEqual(validate(bot.loadout, team, self.cat, None, 'DEMOLITION'), [])
                        c[bot.loadout.primary == fav] += 1
                    self.assertGreater(c[True], 120, (g.name, team, fav))
                    self.assertGreater(c[False], 0, (g.name, team, fav))

    def test_banned_favorite_is_not_carried(self):
        with on():
            w = R.reset(rng=random.Random(8)).world
            g = w.regulars[0]
            fav = H.favorite_gun(g, Team.SEAL, self.cat)
            cls = self.cat.meta(fav).get('cls')
            rules = LoadoutRules(banned_classes=frozenset({cls}))
            for s in range(40):
                bot = make_bot(random.Random(s), Team.SEAL, g.name, 0.5, catalog=self.cat, mode='DEMOLITION',
                               rules=rules)
                self.assertNotEqual(bot.loadout.primary, fav)

    def test_stranger_unchanged(self):
        with on():
            R.reset(rng=random.Random(9))
            a = make_bot(random.Random(4), Team.MERC, 'nobodyhere123', 0.5, catalog=self.cat, mode='DEMOLITION')
        with on(regular_habits=False):
            b = make_bot(random.Random(4), Team.MERC, 'nobodyhere123', 0.5, catalog=self.cat, mode='DEMOLITION')
        self.assertEqual(a.persona, b.persona)
        self.assertEqual(a.loadout, b.loadout)


class LaneTests(unittest.TestCase):
    def test_favorite_lane_is_a_main_lane_and_steady(self):
        with on():
            w = R.reset(rng=random.Random(11)).world
            for g in w.regulars[:20]:
                a = H.favorite_lane(g, FACTS, 'MAP_A')
                self.assertIn(a, (0, 1, 2))
                self.assertEqual(a, H.favorite_lane(g, FACTS, 'MAP_A'))
            spread = {H.favorite_lane(g, FACTS, 'MAP_A') for g in w.regulars}
            self.assertEqual(spread, {0, 1, 2})

    def test_deal_gives_it_about_two_thirds_of_rounds(self):
        with on():
            w = R.reset(rng=random.Random(12)).world
            g = w.regulars[0]
            fav = H.favorite_lane(g, FACTS, 'MAP_A')
            roster = [1, 2, 3, 4, 5, 6]
            H.note_player(1, g.name)
            got = 0
            rounds = 400
            for k in range(rounds):
                if lanes.deal(roster, {}, FACTS, 1000 + k, map_key='MAP_A')[1] == fav:
                    got += 1
            share = got / float(rounds)
            self.assertTrue(0.55 <= share <= 0.9, share)      # ~65 % asked, plus the plain deal's share
            self.assertLess(share, 1.0)
        with on(regular_habits=False):
            base = sum(1 for k in range(rounds) if lanes.deal(roster, {}, FACTS, 1000 + k, map_key='MAP_A')[1] == fav)
        self.assertLess(base / float(rounds), 0.45)

    def test_deal_off_and_strangers_unchanged(self):
        roster = [21, 22, 23, 24, 25]
        with on():
            R.reset(rng=random.Random(13))
            H.note_player(21, 'nobodyhere123')
            a = [lanes.deal(roster, {21: 'flanker', 22: 'rusher'}, FACTS, s, map_key='M') for s in range(50)]
        with on(regular_habits=False):
            b = [lanes.deal(roster, {21: 'flanker', 22: 'rusher'}, FACTS, s, map_key='M') for s in range(50)]
        self.assertEqual(a, b)

    def test_deal_keeps_caps(self):
        with on():
            w = R.reset(rng=random.Random(14)).world
            regs = w.regulars[:6]
            for i, g in enumerate(regs):
                H.note_player(100 + i, g.name)
            roster = list(range(100, 106))
            for s in range(100):
                d = lanes.deal(roster, {}, FACTS, s, map_key='MAP_B')
                load = Counter(d.values())
                self.assertLessEqual(max(load.values()), lanes.cap_for(6, 3))
                self.assertEqual({0, 1, 2} - set(load), set())     # every main lane walked


if __name__ == '__main__':
    unittest.main()
