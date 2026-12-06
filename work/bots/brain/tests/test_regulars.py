"""FTB310: regulars and kept clans on a weekly schedule."""
import datetime as dt
import json
import os
import random
import tempfile
import unittest
from collections import Counter
from unittest import mock

from brain import regulars as R
from brain import clan_tags, switches
from brain.identity import make_bot
from brain.interface import Team
from brain.names import NameGenerator
from brain.personas import LOBBY_MIX

FONT = (set(chr(c) for c in range(0x20, 0x7F)) - set('${}#%')) | set(
    '¡©«®°»¿ÀÁÂÃÄÅÆÇÈÉÊËÌÍÎÏÑÒÓÔÕÖØÙÚÛÜßàáâãäåæçèéêëìíîïñòóôõöøùúûüÿ™€')
TUE_PRIME = dt.datetime(2026, 11, 17, 20, 30)
WED_4AM = dt.datetime(2026, 11, 18, 4, 0)


def on(*names):
    vals = dict(switches.DEFAULTS, **{n: True for n in names})
    return mock.patch.object(switches, '_values', vals)


def fill_room(seed=2, seats=14, humans=('host',)):
    gen = NameGenerator(random.Random(seed))
    for h in humans:
        gen.reserve(h)
    out = []
    for k in range(seats):
        team = R.SEAL if k % 2 == 0 else R.MERC
        name = R.seat(team, gen) or gen.name()
        out.append((team, name))
    return gen, out


class WorldTests(unittest.TestCase):
    def test_shipped_on(self):
        self.assertIs(switches.SHIPPED['regulars'], True)
        self.assertIs(switches.LANDED['regulars'], False)

    def test_a_dozen_clans_with_members_rivals_and_nights(self):
        w = R.make_world(random.Random(1))
        self.assertEqual(len(w.clans), R.CLAN_COUNT)
        tags = [c.tag.lower() for c in w.clans]
        self.assertEqual(len(set(tags)), len(tags))
        for c in w.clans:
            self.assertTrue(set(c.tag) <= FONT and len(c.tag) <= clan_tags.MAX_LEN, c.tag)
            self.assertGreaterEqual(len(c.members), R.CLAN_SIZE[0])
            self.assertTrue(1 <= len(c.rivals) <= 3 and w.clans.index(c) not in c.rivals)
            self.assertTrue(2 <= len(c.nights) <= 3 and c.hours[0] < c.hours[1])
            for i in c.rivals:
                self.assertIn(w.clans.index(c), w.clans[i].rivals)
        self.assertTrue(55 <= len(w.regulars) <= 110)
        names = [g.name.lower() for g in w.regulars]
        self.assertEqual(len(set(names)), len(names))

    def test_member_names_carry_no_tag_wrap(self):
        w = R.make_world(random.Random(2))
        for g in w.regulars:
            if g.clan:
                self.assertFalse(any(ch in g.name for ch in clan_tags.TAGGED_NAME), g.name)

    def test_styles_spread_like_any_bot(self):
        # the crowd's play styles come from the lobby mix, so a room is as hard as before
        c = Counter()
        for s in range(30):
            c.update(g.persona for g in R.make_world(random.Random(s)).regulars)
        total = sum(c.values())
        mix = sum(LOBBY_MIX.values())
        for k, w in LOBBY_MIX.items():
            self.assertAlmostEqual(c[k] / total, w / mix, delta=0.03, msg=k)

    def test_file_round_trip_and_bad_file(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, R.FILE_NAME)
            w = R.load_world(p, random.Random(3), '2026-11-17')
            self.assertTrue(os.path.isfile(p))
            w2 = R.load_world(p)
            self.assertEqual([g.name for g in w2.regulars], [g.name for g in w.regulars])
            self.assertEqual(w2.clans[0].tag, w.clans[0].tag)
            with open(p, 'w', encoding='utf-8') as fh:
                fh.write('{not json')
            w3 = R.load_world(p, random.Random(4))
            self.assertTrue(os.path.isfile(p + '.bad'))
            with open(p, encoding='utf-8') as fh:
                self.assertTrue(json.load(fh)['regulars'])
            self.assertNotEqual(w3.seed, w.seed)

    def test_small_file(self):
        w = R.make_world(random.Random(5))
        self.assertLess(len(json.dumps(w.to_dict(), indent=1)), 64 * 1024)

    def test_no_file_in_the_project_tree(self):
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop('FTB2_REGULARS', None)
            self.assertIsNone(R.state_path())
        with mock.patch.dict(os.environ, {'FTB2_REGULARS': 'memory'}):
            self.assertIsNone(R.state_path())


class ClockTests(unittest.TestCase):
    def test_window_runs_past_midnight(self):
        days, hours = [4], [22, 26]          # Friday 10 PM to 2 AM
        self.assertTrue(R._in_window(days, hours, dt.datetime(2026, 11, 20, 23, 0)))
        self.assertTrue(R._in_window(days, hours, dt.datetime(2026, 11, 21, 1, 30)))     # Saturday 1:30
        self.assertFalse(R._in_window(days, hours, dt.datetime(2026, 11, 21, 2, 30)))
        self.assertFalse(R._in_window(days, hours, dt.datetime(2026, 11, 19, 23, 0)))    # Thursday

    def test_on_their_nights_not_off_them(self):
        g = R.Regular('Viper21', '', 'rusher', 1, 2, 'any', 'weeknights', [0, 1, 2, 3], [19, 23])
        self.assertGreater(R.online_chance(g, TUE_PRIME), 0.6)
        self.assertLess(R.online_chance(g, dt.datetime(2026, 11, 22, 20, 30)), 0.1)      # Sunday
        self.assertLess(R.online_chance(g, WED_4AM), 0.1)

    def test_occasional_comes_back_after_a_while(self):
        g = R.Regular('Ghost07', '', 'sniper', 1, 2, 'any', 'occasional', [], [], last_seen='2026-11-16')
        soon = R.online_chance(g, TUE_PRIME)
        g.last_seen = '2026-10-20'
        later = R.online_chance(g, TUE_PRIME)
        self.assertLess(soon, 0.15)
        self.assertGreater(later, 0.4)

    def test_prime_time_busier_than_4am(self):
        w = R.make_world(random.Random(6))
        prime = sum(len(R.Session(w, TUE_PRIME, random.Random(s)).online) for s in range(20))
        late = sum(len(R.Session(w, WED_4AM, random.Random(s)).online) for s in range(20))
        self.assertGreater(prime, 2 * late)

    def test_clans_out_on_their_nights(self):
        w = R.make_world(random.Random(7))
        c = w.clans[0]
        night = c.nights[0]
        base = dt.datetime(2026, 11, 16)           # a Monday
        when = base + dt.timedelta(days=night, hours=c.hours[0] + 1)
        self.assertGreater(R.clan_out_chance(c, when), 0.8)
        off = [d for d in range(7) if d not in c.nights and (d - 1) % 7 not in c.nights][0]
        self.assertLess(R.clan_out_chance(c, base + dt.timedelta(days=off, hours=15)), 0.1)

    def test_session_marks_seen_and_saves(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, R.FILE_NAME)
            w = R.load_world(p, random.Random(8))
            s = R.Session(w, TUE_PRIME, random.Random(1))
            self.assertTrue(s.online)
            with open(p, encoding='utf-8') as fh:
                data = json.load(fh)
            seen = {g['name'] for g in data['regulars'] if g['last_seen'] == '2026-11-17'}
            self.assertEqual(seen, {g.name for g in s.online})


class RoomTests(unittest.TestCase):
    def tearDown(self):
        R._session = R._world = None

    def test_off_means_nothing(self):
        with mock.patch.object(switches, '_values', dict(switches.DEFAULTS, regulars=False)):
            R.reset(R.make_world(random.Random(1)), TUE_PRIME, random.Random(1))
            gen = NameGenerator(random.Random(1))
            self.assertIsNone(R.seat(R.SEAL, gen))
            self.assertIsNone(R.find(R.world().regulars[0].name))
            self.assertIsNone(R.tag_for(R.world().regulars[0].name, Team.SEAL))

    def test_clan_war_one_clan_a_side(self):
        with on('regulars'):
            wars = 0
            for seed in range(40):
                s = R.reset(R.make_world(random.Random(seed)), TUE_PRIME, random.Random(seed))
                _, seats = fill_room(seed)
                if s.room.kind != 'war':
                    continue
                wars += 1
                a, b = (s.world.clans[i].tag for i in (s.room.clan_a, s.room.clan_b))
                side_tags = {R.SEAL: Counter(), R.MERC: Counter()}
                for team, name in seats:
                    side_tags[team][clan_tags.tag_for(name, team)] += 1
                self.assertEqual(side_tags[R.MERC][a], 0)
                self.assertEqual(side_tags[R.SEAL][b], 0)
                self.assertGreaterEqual(side_tags[R.SEAL][a] + side_tags[R.MERC][b], 4)
            self.assertGreater(wars, 5)

    def test_regular_keeps_name_tag_style_look_and_usual_kit(self):
        with on('regulars'):
            w = R.make_world(random.Random(9))
            g = next(x for x in w.regulars if x.clan)
            R.reset(w, TUE_PRIME, random.Random(1))
            looks, kits = set(), Counter()
            for seed in range(30):
                b = make_bot(random.Random(seed), Team.SEAL, g.name, 0.45, map_name=None, mode='DEMOLITION')
                self.assertEqual(b.persona.key, g.persona)
                looks.add(repr(b.appearance))
                kits[b.loadout.primary] += 1
                self.assertEqual(clan_tags.tag_for(g.name, Team.SEAL), g.clan)
            self.assertEqual(len(looks), 1)
            self.assertGreaterEqual(kits.most_common(1)[0][1], 18)
            merc = make_bot(random.Random(1), Team.MERC, g.name, 0.45)
            self.assertIn(merc.appearance.character_type.split('_')[0], ('terr',))

    def test_level_is_the_seats_not_the_regulars(self):
        with on('regulars'), mock.patch.dict(switches._values or switches.DEFAULTS, veteran_all=False):   # FTB522: one level for all
            w = R.make_world(random.Random(10))
            g = w.regulars[0]
            R.reset(w, TUE_PRIME, random.Random(1))
            lo = make_bot(random.Random(1), Team.SEAL, g.name, 0.2)
            hi = make_bot(random.Random(1), Team.SEAL, g.name, 0.8)
            self.assertLess(lo.skill.level, hi.skill.level)

    def test_human_names_and_repeats_never_seated(self):
        with on('regulars'):
            w = R.make_world(random.Random(11))
            s = R.reset(w, TUE_PRIME, random.Random(2))
            human = s.online[0].name
            _, seats = fill_room(3, seats=15, humans=(human,))
            names = [n.lower() for _, n in seats]
            self.assertNotIn(human.lower(), names)
            self.assertEqual(len(set(names)), len(names))

    def test_strangers_never_wear_a_kept_tag(self):
        with on('regulars', 'clan_tags'):
            for seed in range(15):
                s = R.reset(R.make_world(random.Random(seed)), TUE_PRIME, random.Random(seed))
                clan_tags.reset(random.Random(seed))
                _, seats = fill_room(seed)
                for team, name in seats:
                    tag = clan_tags.tag_for(name, team)
                    if R.find(name) is None:
                        self.assertNotIn(tag.lower(), s.world.by_tag, name)

    def test_new_room_some_stay(self):
        with on('regulars'):
            w = R.make_world(random.Random(12))
            s = R.reset(w, TUE_PRIME, random.Random(3))
            _, first = fill_room(4)
            regs1 = {n for _, n in first if R.find(n)}
            _, second = fill_room(5)
            regs2 = {n for _, n in second if R.find(n)}
            self.assertEqual(s.rooms, 2)
            self.assertTrue(regs1 and regs2)

    def test_regulars_share_of_room(self):
        with on('regulars'):
            shares = []
            for seed in range(30):
                R.reset(R.make_world(random.Random(seed)), TUE_PRIME, random.Random(seed))
                _, seats = fill_room(seed)
                shares.append(sum(1 for _, n in seats if R.find(n)) / len(seats))
            avg = sum(shares) / len(shares)
            self.assertTrue(0.2 < avg < 0.75, avg)


if __name__ == '__main__':
    unittest.main()
