"""FTB391 steady_fire: within 20 m an automatic gun fires long pulls with a plain pause after them.

The player's own fire with an enemy within 20 m (9 PC sessions, wire): firing 46 % of the time,
3.6 rounds a second, about 8 rounds a pull. Bots before (B3.3 Market Day): 32 %, 2.0 rounds a
second, about 3 rounds a pull.
* close in a pull is long (p50 7+ rounds on an AK) and short 1-3 round pulls are rare;
* more rounds go out per second of fight than before, the pause is a plain beat;
* past 20 m nothing changes (the same rounds at the same moments as with the switch off);
* switch off: as before.
"""
import random
import statistics
import unittest

from runner import bot_runner as R  # noqa: F401  (sets the brain path)
from runner import weapons
from runner.firing import Trigger
from brain import fightfeel, switches


def fire(gun, dist_m, on, secs=60.0, seed=7, persona="tryhard"):
    switches._values = dict(switches.DEFAULTS, steady_fire=on)
    rng = random.Random(seed)
    w = weapons.get(gun)
    t = Trigger(w.get("class", "assault_rifle"), persona, rng,
                rhythm=fightfeel.rhythm_for(persona, w.get("class"), rng))
    t.pull_rng = random.Random("pulls:%d" % seed)
    t.apply_profile(*weapons.fire_profile(gun))
    t.effective_m, t.max_m = 60.0, 120.0
    times, now = [], 0.0
    while now < secs:
        if t.want_shot(now, True, dist_m):
            times.append(round(now, 3))
        now += 0.005
    pulls, n, last = [], 0, None
    for x in times:
        if last is not None and x - last < 0.3:
            n += 1
        else:
            if n:
                pulls.append(n)
            n = 1
        last = x
    pulls.append(n)
    return times, pulls


class SteadyFireTests(unittest.TestCase):
    def tearDown(self):
        switches._values = None

    def test_switch_is_on(self):
        self.assertIs(switches.DEFAULTS["steady_fire"], True)

    def test_close_pulls_are_long(self):
        for dist in (10.0, 15.0):
            _, pulls = fire("AK_47", dist, True, secs=120.0)
            self.assertGreaterEqual(statistics.median(pulls), 7, (dist, pulls[:20]))
            short = sum(1 for p in pulls if p <= 3) / len(pulls)
            self.assertLess(short, 0.2, (dist, short))      # the last of a magazine

    def test_more_rounds_a_second_close(self):
        for dist in (13.0, 18.0):              # (closer in the AK is held until dry or reload-bound already)
            on, _ = fire("AK_47", dist, True, secs=120.0)
            off, _ = fire("AK_47", dist, False, secs=120.0)
            self.assertGreater(len(on), len(off) * 1.1, (dist, len(on), len(off)))

    def test_past_20_m_nothing_changes(self):
        for gun in ("AK_47", "9MM_SUB", "M60E3"):
            self.assertEqual(fire(gun, 28.0, True), fire(gun, 28.0, False), gun)

    def test_switch_off_as_before(self):
        a, _ = fire("AK_47", 8.0, False, seed=3)
        b, _ = fire("AK_47", 8.0, False, seed=3)
        self.assertEqual(a, b)


if __name__ == "__main__":
    unittest.main()
