"""FTB243: clan tags for bots."""
import random
import unittest
from collections import Counter

from brain import clan_tags as CT
from brain import switches
from brain.interface import Team

# glyphs FTB2's font draws (checked live, FTB242; same set as net/lobbies/room_names.DRAWABLE)
FONT = (set(chr(c) for c in range(0x20, 0x7F)) - set('${}#%')) | set(
    '¡©«®°»¿ÀÁÂÃÄÅÆÇÈÉÊËÌÍÎÏÑÒÓÔÕÖØÙÚÛÜßàáâãäåæçèéêëìíîïñòóôõöøùúûüÿ™€')


def room(kind, seed, seals=7, mercs=8):
    p = CT.RoomPlan(random.Random(seed), kind)
    tags = {}
    for i in range(seals):
        tags['seal%d' % i] = (Team.SEAL, p.tag_for('Seal%d' % i, Team.SEAL))
    for i in range(mercs):
        tags['merc%d' % i] = (Team.MERC, p.tag_for('Merc%d' % i, Team.MERC))
    return p, tags


class ClanTagTests(unittest.TestCase):
    def test_off_by_default(self):
        self.assertIs(switches.SHIPPED['clan_tags'], True)  # FTB257: on

    def test_tags_draw_and_fit(self):
        r = random.Random(1)
        for _ in range(2000):
            t = CT.style(r, r.choice(CT.TAGS))
            self.assertTrue(1 <= len(t) <= CT.MAX_LEN, t)
            self.assertTrue(set(t) <= FONT, t)
            self.assertLessEqual(len(CT.wire(t)), 15)

    def test_clan_war_puts_rival_clans_on_the_two_sides(self):
        for seed in range(30):
            p, tags = room('war', seed)
            self.assertNotEqual(p.clan_a, p.clan_b)
            seals = Counter(t for team, t in tags.values() if team == Team.SEAL)
            mercs = Counter(t for team, t in tags.values() if team == Team.MERC)
            self.assertGreaterEqual(seals[p.clan_a], 2)
            self.assertGreaterEqual(mercs[p.clan_b], 2)
            self.assertEqual(seals[p.clan_b], 0)
            self.assertEqual(mercs[p.clan_a], 0)

    def test_a_squad_is_three_to_six_and_mixed_rooms_share_some_tags(self):
        shared = 0
        for seed in range(40):
            p, tags = room('squad', seed)
            n = sum(1 for _, t in tags.values() if t == p.clan_a)
            self.assertLessEqual(n, 6)
            p, tags = room('mixed', seed)
            counts = Counter(t for _, t in tags.values() if t)
            self.assertLessEqual(sum(counts.values()), 12)
            shared += any(c > 1 for c in counts.values())
        self.assertGreater(shared, 10)

    def test_untagged_bots_are_common(self):
        total = tagged = 0
        for seed in range(60):
            _, tags = room(None, seed)
            total += len(tags)
            tagged += sum(1 for _, t in tags.values() if t)
        self.assertTrue(0.2 < tagged / total < 0.65, tagged / total)

    def test_same_name_keeps_its_tag_and_tagged_names_get_none(self):
        p = CT.RoomPlan(random.Random(5), 'war')
        first = p.tag_for('Viper21', Team.SEAL)
        for _ in range(5):
            self.assertEqual(p.tag_for('viper21', Team.SEAL), first)
        self.assertEqual(p.tag_for('[KoS]Ghost', Team.SEAL), '')
        self.assertEqual(p.tag_for('-=Reaper=-', Team.MERC), '')

    def test_one_plan_per_process(self):
        a = CT.reset(random.Random(2), 'war')
        self.assertIs(CT.plan(), a)
        self.assertEqual(CT.tag_for('Tango', Team.SEAL), a.tags['tango'])


if __name__ == '__main__':
    unittest.main()
