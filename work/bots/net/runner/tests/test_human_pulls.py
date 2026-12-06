"""FTB280 guards: trigger pulls as long as the player's (switch human_pulls).

The player's own PC sessions (9, rounds a pull from the shot counter, a pull = rounds under 0.35 s
apart): auto p50 11, p90 22; a 2-round burst gun p50 5 and a 3-round one p50 8, by chaining
bursts; a gun with burst and auto on auto about half the time (SCAR-H 54 %, SCAR-L 55 %,
Vektor 31 %). Bots on aa36239 Market Day: auto p50 4, burst modes p50 2, never chained, burst guns
never on auto.
* a burst-and-auto gun goes to auto about half the time; an auto-only or burst-only gun keeps its mode;
* in range a burst-mode pull chains bursts (p50 4+ rounds on a 2-round gun), gaps between them
  under 0.35 s; past 30 m mostly one burst;
* an automatic rifle's pull at 5-30 m holds p50 8+ rounds, with or without burst_discipline;
* switch off: pulls as before (2-round gun 2 rounds; auto mid pulls shorter).
"""
import random
import statistics
import unittest

from runner import bot_runner as R  # noqa: F401  (sets the brain path)
from runner import weapons
from runner.firing import Trigger
from brain import fightfeel, switches


def pulls(gun, dist_m, on, rhythm=True, secs=60.0, seed=7):
    switches._values = dict(switches.DEFAULTS, human_pulls=on, steady_fire=False)   # FTB391 measured on its own
    rng = random.Random(seed)
    w = weapons.get(gun)
    t = Trigger(w.get("class", "assault_rifle"), "tryhard", rng,
                rhythm=fightfeel.rhythm_for("tryhard", w.get("class"), rng) if rhythm else None)
    t.pull_rng = random.Random("pulls:%d" % seed)
    t.apply_profile(*weapons.fire_profile(gun))
    t.effective_m, t.max_m = 60.0, 120.0
    times, sizes, now = [], [], 0.0
    while now < secs:
        fresh = t.burst_left <= 0
        if t.want_shot(now, True, dist_m):
            times.append(now)
            if fresh:
                sizes.append(t.burst_n)
        now += 0.005
    out, n, last = [], 0, None
    for x in times:
        if last is not None and x - last < 0.35:
            n += 1
        else:
            if n:
                out.append(n)
            n = 1
        last = x
    out.append(n)
    return out, sizes


class HumanPullTests(unittest.TestCase):
    def tearDown(self):
        switches._values = None

    def test_burst_and_auto_guns_go_auto_about_half_the_time(self):
        r = random.Random(3)
        n = sum(weapons.takes_auto("SCAR_L", r) for _ in range(2000))
        self.assertTrue(850 <= n <= 1150, n)
        for gun in ("AK_47", "M4A1", "M16A2", "SASR"):
            self.assertFalse(any(weapons.takes_auto(gun, r) for _ in range(200)), gun)

    def test_burst_mode_pulls_chain_bursts(self):
        p, times = pulls("SCAR_L", 20.0, True)
        self.assertGreaterEqual(statistics.median(p), 4, p[:20])
        far, _ = pulls("SCAR_L", 40.0, True)
        self.assertLessEqual(statistics.median(far), 2)

    def test_auto_rifle_holds_like_the_player(self):
        for rhythm in (True, False):
            for d in (8.0, 20.0):
                p, _ = pulls("AK_47", d, True, rhythm=rhythm)
                self.assertGreaterEqual(statistics.median(p), 8, (rhythm, d, p[:20]))

    def test_switch_off_as_before(self):
        p, _ = pulls("SCAR_L", 20.0, False)
        self.assertEqual(statistics.median(p), 2)
        _, off = pulls("AK_47", 20.0, False)        # rounds the trigger means to fire in one go
        _, on = pulls("AK_47", 20.0, True)
        self.assertLessEqual(statistics.median(off), 5, off[:20])
        self.assertGreaterEqual(statistics.median(on), 8, on[:20])

    def test_same_rounds_per_fight_second(self):
        """The player said of bot difficulty "dont change them": a longer pull is paid back
        with a longer pause, so rounds per second of shooting stay within 12 % of before."""
        for gun, d in (("AK_47", 8.0), ("AK_47", 20.0), ("SCAR_L", 20.0), ("UMP", 20.0)):
            for rhythm in (True, False):
                rates = []
                for on in (False, True):
                    n = 0
                    for seed in range(6):
                        p, _ = pulls(gun, d, on, rhythm=rhythm, secs=60.0, seed=seed)
                        n += sum(p)
                    rates.append(n / 360.0)
                self.assertLess(abs(rates[1] / rates[0] - 1.0), 0.12, (gun, d, rhythm, rates))

    def test_on_by_default(self):
        self.assertIs(switches.DEFAULTS["human_pulls"], True)


if __name__ == "__main__":
    unittest.main()
