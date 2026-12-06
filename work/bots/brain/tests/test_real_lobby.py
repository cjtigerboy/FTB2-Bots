"""FTB334 human_mistakes (runs into the open, wasted reloads) and FTB333 loadout_swaps (the choice)."""
import random
import types
import unittest

from brain import kit_swap as KS
from brain import mistakes as MIS
from brain import switches
from brain.catalog import Catalog
from brain.identity import make_bot
from brain.interface import Slot, Team, WeaponState
from brain.tests.roles_rig import switched


def ctx(mistake_rate, seed=1, health=1.0, carrying=None):
    return types.SimpleNamespace(rng=random.Random(seed), lives=0,
                                 skill=types.SimpleNamespace(mistake_rate=mistake_rate),
                                 me=types.SimpleNamespace(health=health, carrying=carrying))


def gun(rounds, size=30, reserve=90):
    return WeaponState(Slot.PRIMARY, 'M4A1', rounds, reserve, size)


class MistakeTests(unittest.TestCase):
    def tearDown(self):
        switches._values = None

    def rate(self, fn, n=4000):
        return sum(1 for _ in range(n) if fn()) / float(n)

    @staticmethod
    def new_life(c):
        c.lives += 1
        return c

    def test_worse_players_slip_more_and_all_slips_are_rare(self):
        with switched(human_mistakes=True):
            bad, good = ctx(0.14, 1), ctx(0.015, 2)
            rush_bad = self.rate(lambda: MIS.rush(self.new_life(bad), 20.0, 7) > 0.0)
            rush_good = self.rate(lambda: MIS.rush(self.new_life(good), 20.0, 7) > 0.0)
            self.assertLess(rush_good, rush_bad)
            self.assertLessEqual(rush_bad, MIS.RUSH_MAX + 0.02)
            self.assertLess(rush_good, 0.03)
            w_bad = self.rate(lambda: MIS.waste_reload(bad, gun(20)))
            w_good = self.rate(lambda: MIS.waste_reload(good, gun(20)))
            self.assertLess(w_good, w_bad)
            self.assertLessEqual(w_bad, MIS.RELOAD_MAX + 0.02)

    def test_rush_only_at_mid_range_healthy_and_without_the_bomb(self):
        with switched(human_mistakes=True):
            for c, d in ((ctx(1.0), 3.0), (ctx(1.0), 60.0), (ctx(1.0, health=0.3), 20.0),
                         (ctx(1.0, carrying='bomb'), 20.0)):
                self.assertFalse(any(MIS.rush(self.new_life(c), d, 7) for _ in range(200)))
            c = ctx(1.0)
            secs = [MIS.rush(self.new_life(c), 20.0, 7) for _ in range(500)]
            self.assertTrue(all(s == 0.0 or MIS.RUSH_S[0] <= s <= MIS.RUSH_S[1] for s in secs))

    def test_one_chance_per_man_and_one_run_a_life(self):
        with switched(human_mistakes=True):
            c = ctx(1.0)                                  # chance capped at RUSH_MAX
            runs = 0
            for life in range(400):
                c.lives = life
                got = [MIS.rush(c, 20.0, e) for e in (1, 1, 1, 2, 3, 4, 5, 6)]
                self.assertLessEqual(sum(1 for g in got if g > 0.0), 1)
                runs += any(got)
            self.assertGreater(runs, 0)
            c.lives = 999
            first = [MIS.rush(c, 20.0, 1) for _ in range(50)]
            self.assertLessEqual(sum(1 for g in first if g > 0.0), 1)

    def test_wasted_reload_only_with_a_half_full_magazine_and_rounds_left(self):
        with switched(human_mistakes=True):
            c = ctx(1.0)
            self.assertFalse(any(MIS.waste_reload(c, gun(10)) for _ in range(300)))      # under half: a real reload
            self.assertFalse(any(MIS.waste_reload(c, gun(30)) for _ in range(300)))      # full
            self.assertFalse(any(MIS.waste_reload(c, gun(20, reserve=0)) for _ in range(300)))
            self.assertTrue(any(MIS.waste_reload(c, gun(20)) for _ in range(300)))

    def test_off_never_and_draws_nothing_from_the_bot(self):
        with switched(human_mistakes=False):
            c = ctx(1.0)
            state = c.rng.getstate()
            self.assertEqual(MIS.rush(c, 20.0), 0.0)
            self.assertFalse(MIS.waste_reload(c, gun(20)))
            self.assertEqual(c.rng.getstate(), state)


class KitSwapTests(unittest.TestCase):
    def tearDown(self):
        switches._values = None

    def test_chance_grows_with_deaths_and_a_good_run_cuts_it(self):
        self.assertEqual(KS.chance(1, 0), 0.0)
        self.assertAlmostEqual(KS.chance(2, 0), KS.BASE)
        self.assertGreater(KS.chance(5, 0), KS.chance(3, 0))
        self.assertLessEqual(KS.chance(40, 0), KS.TOP)
        self.assertLess(KS.chance(6, 3), KS.chance(6, 2))
        self.assertLess(KS.chance(6, 0, "tryhard"), KS.chance(6, 0, "newbie"))

    def test_counted_from_the_last_kit_and_capped_per_game(self):
        with switched(loadout_swaps=True):
            s = KS.KitSwaps("Someone")
            picks, d = 0, 0
            for _ in range(200):
                d += 1
                if s.on_death(d, 0):
                    picks += 1
                    s.taken(d, 0)
            self.assertEqual(picks, KS.MAX_SWAPS)
            s.new_game()
            self.assertEqual(s.swaps, 0)
            self.assertFalse(s.on_death(1, 0))          # one death into a new game: too soon

    def test_a_new_kit_has_another_primary(self):
        cat = Catalog.load()
        ident = make_bot(random.Random(5), Team.MERC, "Kit", 0.5, None, cat, None, "DEMOLITION")
        s = KS.KitSwaps("Kit")
        other = sum(1 for _ in range(20) if s.pick(ident, cat).primary != ident.loadout.primary)
        self.assertGreaterEqual(other, 18)

    def test_off_never(self):
        with switched(loadout_swaps=False):
            s = KS.KitSwaps("Someone")
            self.assertFalse(any(s.on_death(d, 0) for d in range(1, 100)))


if __name__ == '__main__':
    unittest.main()
