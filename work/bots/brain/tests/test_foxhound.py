"""FTB312: FOXHOUND [!FXH!], the player's own clan, always one of the dozen and on his side."""
import json
import os
import random
import datetime as dt
import tempfile
import unittest
from unittest import mock

from brain import regulars as R
from brain import switches
from brain.names import NameGenerator

TUE_PRIME = dt.datetime(2026, 11, 17, 20, 30)


def on():
    return mock.patch.object(switches, '_values', dict(switches.DEFAULTS, regulars=True))


class FoxhoundTests(unittest.TestCase):
    def test_foxhound_always_a_clan(self):
        for seed in range(5):
            w = R.make_world(random.Random(seed))
            self.assertEqual(len(w.clans), R.CLAN_COUNT)
            c = w.clans[w.by_tag['!fxh!']]
            self.assertEqual((c.tag, c.name), ('!FXH!', 'FOXHOUND'))
            self.assertTrue(c.members and all(w.by_name[n.lower()].clan == '!FXH!' for n in c.members))

    def test_old_crowd_gets_foxhound(self):
        w = R.make_world(random.Random(1))
        i = w.by_tag['!fxh!']
        w.clans[i].tag = 'OLD'
        for g in w.regulars:
            if g.clan == '!FXH!':
                g.clan = 'OLD'
        w.reindex()
        self.assertTrue(R.ensure_house_clan(w))
        self.assertIn('!fxh!', w.by_tag)
        self.assertFalse(R.ensure_house_clan(w))

    def test_house_clan_sides_with_the_player(self):
        with on():
            sided = 0
            for seed in range(40):
                w = R.make_world(random.Random(seed))
                s = R.reset(w, TUE_PRIME, random.Random(seed))
                fxh = w.by_tag['!fxh!']
                if fxh not in s.clans_out:
                    continue
                gen = NameGenerator(random.Random(seed))
                gen.reserve('[!FXH!]Hound')
                out = []
                for k in range(15):
                    team = R.SEAL if k % 2 == 0 else R.MERC
                    if k == 1:
                        R.humans_seen([('[!FXH!]Hound', R.MERC)])
                    n = R.seat(team, gen) or gen.name()
                    out.append((team, n))
                for team, n in out[2:]:
                    g = R.find(n)
                    if g is not None and g.clan == '!FXH!':
                        self.assertEqual(team, R.MERC, n)
                        sided += 1
            self.assertGreater(sided, 3)

    def test_old_trial_keys_are_dropped(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, R.FILE_NAME)
            w = R.load_world(p, random.Random(4))
            data = w.to_dict()
            data['clans'][1]['ladder'] = {'points': 1200}
            data.update(board={'x': {}}, clan_wars={}, folded=[])
            with open(p, 'w', encoding='utf-8') as fh:
                json.dump(data, fh)
            w2 = R.load_world(p)
            self.assertEqual([c.tag for c in w2.clans], [c.tag for c in w.clans])
            self.assertNotIn('board', w2.to_dict())
            self.assertFalse(os.path.exists(p + '.bad'))


if __name__ == '__main__':
    unittest.main()
