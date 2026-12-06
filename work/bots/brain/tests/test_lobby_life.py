"""FTB486 lobby_life: another kit between games now and then, the odd slow readier, friends ready together."""
import random
import types
import unittest

from brain import lobby_life as LL
from brain import switches
from brain.catalog import Catalog
from brain.identity import make_bot
from brain.interface import Team


class KitBetweenGames(unittest.TestCase):
    def test_rate_is_about_one_in_seven(self):
        n = 3000
        hits = sum(1 for i in range(n) if LL.Lobby("p%d" % i).between_games(""))
        self.assertTrue(0.12 < hits / float(n) < 0.18, hits)
        tryhard = sum(1 for i in range(n) if LL.Lobby("p%d" % i).between_games("tryhard"))
        newbie = sum(1 for i in range(n) if LL.Lobby("p%d" % i).between_games("newbie"))
        self.assertLess(tryhard, hits)
        self.assertGreater(newbie, hits)

    def test_new_kit_keeps_the_team_armory_and_changes_the_gun(self):
        cat = Catalog.load()
        for team in (Team.SEAL, Team.MERC):
            armory = set(cat.armory(team, None))
            changed = 0
            for i in range(40):
                ident = make_bot(random.Random(i), team, "bot%d" % i, 0.5, None, cat, None, None)
                lo = LL.Lobby(ident.name).pick(ident, cat)
                self.assertIn(lo.primary, armory)
                changed += lo.primary != ident.loadout.primary
            self.assertGreater(changed, 35)

    def test_its_own_stream(self):
        a, b = LL.Lobby("Bob"), LL.Lobby("Bob")
        random.seed(1)
        x = [a.between_games() for _ in range(20)]
        random.seed(2)
        self.assertEqual(x, [b.between_games() for _ in range(20)])


class ReadyUps(unittest.TestCase):
    def test_slow_share_and_cap(self):
        n = 3000
        out = [LL.ready_delay("p%d" % i, 15.0) for i in range(n)]
        slow = [d for d in out if d > 15.0]
        self.assertTrue(0.08 < len(slow) / float(n) < 0.14, len(slow))
        self.assertTrue(all(d <= LL.SLOW_CAP for d in out))
        self.assertTrue(all(d >= 15.0 + LL.SLOW_EXTRA[0] or d == LL.SLOW_CAP for d in slow))
        self.assertTrue(all(LL.ready_delay("p%d" % i, 200.0) == 200.0 for i in range(200)))   # never earlier

    def test_buddies(self):
        n = 2000
        b = [LL.buddy("p%d" % i, "q") for i in range(n)]
        share = sum(1 for x in b if x) / float(n)
        self.assertTrue(0.2 < share < 0.35, share)
        self.assertIsNone(LL.buddy("p1", None))
        slow = next("p%d" % i for i in range(n) if LL.is_slow("p%d" % i))
        self.assertIsNone(LL.buddy(slow, "q"))

    def bot(self, name, t_state, delay, ready_at=None):
        return types.SimpleNamespace(name=name, state="lobby", stage="lobby", t_state=t_state,
                                     ready_delay=delay, ready_at=ready_at)

    def test_follow_only_brings_start_earlier(self):
        mate = self.bot("a", 0.0, 8.0, ready_at=None)
        me = self.bot("b", 2.0, 20.0)
        self.assertFalse(LL.follow(me, mate, 9.0))      # buddy not ready yet
        mate.ready_at = 8.0
        self.assertTrue(LL.follow(me, mate, 9.0))
        self.assertTrue(5.0 <= me.ready_delay <= 8.0 + LL.BUDDY_LAG[1] - 2.0 + 1e-9)
        early = self.bot("c", 0.0, 6.0)
        self.assertFalse(LL.follow(early, mate, 9.0))    # was going to ready first anyway
        self.assertEqual(early.ready_delay, 6.0)
        fresh = self.bot("d", 7.5, 30.0)
        LL.follow(fresh, mate, 9.0)
        self.assertGreaterEqual(fresh.ready_delay, 5.0)  # the 5 s floor in the lobby

    def test_follow_all(self):
        mate = self.bot("a", 0.0, 8.0, ready_at=8.0)
        me = self.bot("b", 1.0, 40.0)
        slots = [types.SimpleNamespace(name="a", state="active", bot=mate, lobby_buddy=None),
                 types.SimpleNamespace(name="b", state="active", bot=me, lobby_buddy="a")]
        LL.follow_all(slots, 9.0)
        self.assertLess(me.ready_delay, 12.0)

    def test_switch_in_defaults(self):
        self.assertIn("lobby_life", switches.DEFAULTS)


if __name__ == "__main__":
    unittest.main()
