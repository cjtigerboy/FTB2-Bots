"""FTB371 look_mix: few ghillie suits (at most two a team), every top the game has, showy pieces
picked more, a regular keeps his outfit."""
import random
import struct
import unittest
from types import SimpleNamespace

from runner import bot_runner as R
from runner import looks
from brain import switches
from brain.appearance import pick_appearance
from brain.catalog import Catalog
from brain.interface import Team

SEAL, MERC = 0x40000001, 0x80000100


def torso(lk):
    w = struct.unpack("<9H", lk)
    t = looks._type(w[0])
    for s, tx in t["textures"].items():
        if tx["slot"] == "torso":
            return looks._name(tx["options"][w[6 + int(s)]])


class LookMixTests(unittest.TestCase):
    def setUp(self):
        self.old = switches._values

    def tearDown(self):
        switches._values = self.old

    def sample(self, on, team, mask, n=3000):
        switches._values = dict(switches.DEFAULTS, look_mix=on)
        cat = Catalog.load()
        out = []
        for i in range(n):
            r = random.Random(i)
            out.append(looks.make_look(mask, r, pick_appearance(r, team, None, cat), dress_seed="b%d" % i))
        return out

    def test_ghillie_rare_both_sides(self):
        for team, mask in ((Team.SEAL, SEAL), (Team.MERC, MERC)):
            off = sum(map(looks.is_ghillie, self.sample(False, team, mask))) / 3000
            on = sum(map(looks.is_ghillie, self.sample(True, team, mask))) / 3000
            self.assertGreater(off, 0.2)
            self.assertLess(on, 0.11, team)

    def test_hawaiian_shows_up_and_all_legal(self):
        lks = self.sample(True, Team.SEAL, SEAL)
        self.assertTrue(all(looks.legal(lk, SEAL) for lk in lks))
        self.assertGreater(sum(torso(lk) == "Hawaiian" for lk in lks) / 3000, 0.08)
        off = self.sample(False, Team.SEAL, SEAL)
        self.assertEqual(sum(torso(lk) == "Hawaiian" for lk in off), 0)    # what the player saw

    def test_regular_keeps_outfit(self):
        switches._values = dict(switches.DEFAULTS, look_mix=True)
        ap = pick_appearance(random.Random(5), Team.MERC, None, Catalog.load())
        a = looks.make_look(MERC, random.Random(1), ap, dress_seed="Regular")
        b = looks.make_look(MERC, random.Random(2), ap, dress_seed="Regular")
        self.assertEqual(torso(a), torso(b))

    def test_cap_two_a_team(self):
        switches._values = dict(switches.DEFAULTS, look_mix=True)
        g = looks.without_ghillie(SEAL, random.Random(0))
        gh = struct.pack("<9H", 3, *([0] * 8))
        notes = []

        def bot(name, lk, mask=SEAL):
            return SimpleNamespace(spawned=True, team_mask=mask, look_bytes=lk, ident=SimpleNamespace(name=name),
                                   link=SimpleNamespace(note=notes.append), type_loadout=lambda: None)
        mates = [bot("a", gh), bot("b", gh), bot("m", struct.pack("<9H", 7, *([0] * 8)), MERC)]
        me = bot("c", gh)
        old = R.match_mates
        R.match_mates = lambda b: mates + [b]
        try:
            R.HuntBot.ghillie_cap(me)
            self.assertFalse(looks.is_ghillie(me.look_bytes))
            self.assertTrue(looks.legal(me.look_bytes, SEAL))
            two = bot("d", gh)
            mates[:] = mates[1:]
            R.HuntBot.ghillie_cap(two)
            self.assertTrue(looks.is_ghillie(two.look_bytes))        # second one on the team stays
        finally:
            R.match_mates = old
        self.assertFalse(looks.is_ghillie(g))


if __name__ == "__main__":
    unittest.main()
