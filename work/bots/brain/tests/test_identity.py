"""Names, looks and loadouts: always valid, always varied."""
import random
import re
import unittest

from brain import appearance, loadout
from brain.catalog import Catalog
from brain.identity import make_lobby
from brain.interface import Team
from brain.loadout import LoadoutRules
from brain.names import MAX_LEN, NameGenerator
from brain.personas import PERSONAS


class NamesTest(unittest.TestCase):
    def test_unique_legal_and_never_bot(self):
        gen = NameGenerator(random.Random(11))
        names = [gen.name() for _ in range(3000)]
        self.assertEqual(len(names), len({n.lower() for n in names}))
        for n in names:
            self.assertTrue(3 <= len(n) <= MAX_LEN, n)
            self.assertRegex(n, r'^[A-Za-z0-9_\-.\[\]= ]+$')
            self.assertNotIn('bot', n.lower())

    def test_house_style_is_common(self):
        gen = NameGenerator(random.Random(5))
        names = [gen.name() for _ in range(1000)]
        wrapped = [n for n in names if re.match(r'^(x+|X+)[xX_]*.+[xX_]*(x+|X+)$', n)]
        self.assertGreater(len(wrapped), 120)       # the xXx look is the most common single style
        self.assertLess(len(wrapped), 500)          # but a lobby is not all one style

    def test_plain_mode_and_short_limit(self):
        gen = NameGenerator(random.Random(2), max_len=10, plain=True)
        for n in gen.lobby(32):
            self.assertRegex(n, r'^[A-Za-z0-9_\-]+$')
            self.assertLessEqual(len(n), 10)

    def test_lobby_shares_clan_tags_sometimes(self):
        shared = 0
        for seed in range(30):
            names = NameGenerator(random.Random(seed)).lobby(16)
            self.assertEqual(len(set(names)), 16)
            tags = re.findall(r'^\[(\w+)\]', '\n'.join(names), flags=re.M)
            shared += any(tags.count(t) > 1 for t in tags)
        self.assertGreater(shared, 3)

    def test_reserved_names_are_not_reused(self):
        gen = NameGenerator(random.Random(1))
        first = gen.name()
        again = NameGenerator(random.Random(1))
        again.reserve(first)
        self.assertNotEqual(again.name().lower(), first.lower())


class KitTest(unittest.TestCase):
    def setUp(self):
        self.cat = Catalog.load()

    def test_catalog_has_the_game_lists(self):
        self.assertEqual(len(self.cat.maps), 12)
        self.assertEqual(sorted(self.cat.modes.values()),
                         sorted(['SUPPRESSION', 'DEMOLITION', 'EXTRACTION', 'FREEFORALL', 'CAPTURETHEFLAG',
                                 'FREEZETAG', 'TARGET', 'CONTROL']))
        self.assertEqual(len(self.cat.chartypes['seal']), 4)
        self.assertEqual(len(self.cat.chartypes['terr']), 4)
        self.assertIn('M4A1', self.cat.armory(Team.SEAL, 'DAM_MP', 'DEMOLITION'))
        self.assertIn('AK_47', self.cat.armory(Team.MERC, 'DAM_MP', 'DEM'))
        self.assertNotIn('AK_47', self.cat.armory(Team.SEAL))
        for name, meta in self.cat.items.items():
            if meta['kind'] != 'empty':
                self.assertTrue(meta['display_checked'], name)

    def test_every_loadout_is_valid_everywhere(self):
        rng = random.Random(9)
        for map_name, modes in self.cat.maps.items():
            for stem in modes:
                for team in (Team.SEAL, Team.MERC):
                    for persona in PERSONAS.values():
                        for _ in range(3):
                            lo = loadout.pick_loadout(rng, persona, team, self.cat, map_name, stem)
                            self.assertEqual(loadout.validate(lo, team, self.cat, map_name, stem), [],
                                             (map_name, stem, team, persona.key, lo))

    def test_personas_carry_what_they_should(self):
        rng = random.Random(4)
        cls = lambda item: self.cat.meta(item)['cls']
        snipers = [loadout.pick_loadout(rng, PERSONAS['sniper'], Team.SEAL, self.cat, 'FORT_MP', 'SUP')
                   for _ in range(60)]
        self.assertGreater(sum(cls(l.primary) == 'sniper' for l in snipers), 45)
        tubers = [loadout.pick_loadout(rng, PERSONAS['noobtuber'], Team.MERC, self.cat, 'FORT_MP', 'SUP')
                  for _ in range(60)]
        # a launcher of any kind (under-barrel or tube): most noobtubers, about 1 bot in 10 overall
        with_tube = sum(any(x in loadout.LAUNCHERS for x in l.items()) for l in tubers)
        self.assertGreater(with_tube, 30)
        kits = {tuple(l.items()) for l in snipers}
        self.assertGreater(len(kits), 20)           # same persona, different kit

    def test_room_weapon_bans_are_respected(self):
        rng = random.Random(3)
        rules = LoadoutRules(banned_classes=frozenset({'sniper', 'grenade', 'launcher'}))
        for persona in PERSONAS.values():
            for _ in range(20):
                lo = loadout.pick_loadout(rng, persona, Team.SEAL, self.cat, 'VILLA_MP', 'FFA', rules)
                self.assertEqual(loadout.validate(lo, Team.SEAL, self.cat, 'VILLA_MP', 'FFA', rules), [])
                self.assertNotIn(self.cat.meta(lo.primary)['cls'], rules.banned_classes)

    def test_looks_are_valid_and_match_the_character(self):
        rng = random.Random(8)
        for team in (Team.SEAL, Team.MERC):
            seen = set()
            for persona in PERSONAS.values():
                for _ in range(30):
                    look = appearance.pick_appearance(rng, team, persona, self.cat)
                    self.assertEqual(appearance.validate(look, team, self.cat), [])
                    self.assertTrue(look.character_type.startswith(team.value))
                    if 'ghillie' in look.character_type:
                        self.assertIn('ghillie', look.torso.lower())
                    seen.add(tuple(look.as_dict().values()))
            self.assertGreater(len(seen), 40)

    def test_lobby_is_varied(self):
        from brain import switches
        was = switches._values
        switches._values = dict(switches._values or switches.DEFAULTS, veteran_all=False)   # FTB522: one level for all
        try:
            bots = make_lobby(random.Random(21), 8, 8, 'DAM_MP', 'SUPPRESSION')
        finally:
            switches._values = was
        self.assertEqual(len(bots), 16)
        self.assertEqual(sum(b.team == Team.SEAL for b in bots), 8)
        self.assertGreaterEqual(len({b.persona.key for b in bots}), 4)
        levels = [b.skill.level for b in bots]
        self.assertGreater(max(levels) - min(levels), 0.3)


if __name__ == '__main__':
    unittest.main()
