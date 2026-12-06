"""fire_mix (FTB125): long holds, taps, double bursts and runs of quick pulls mixed into the
bursts of burst_discipline by the bot's own style and the moment, with the rounds per second and the
width of the average round left where they were."""
import collections
import math
import random
import statistics
import unittest

from runner import bot_runner  # noqa: F401  (puts the brain package on the path)
from runner import weapons
from brain import fightfeel, switches
from runner.tests.test_feel_bursts import trigger

def setUpModule():
    from brain import switches as _sw
    _sw.use_landed(True)          # FTB257: these tests compare with the defaults as they landed


def tearDownModule():
    from brain import switches as _sw
    _sw.use_landed(False)


def play(name, persona, dist, seeds=range(10), secs=120.0, sighting_every=None):
    """Burst sizes, rounds per second of trigger time, cone growth of the average round, and
    the count of each burst shape."""
    sizes, rates, kick, n, shapes, gaps = [], [], 0.0, 0, collections.Counter(), []
    for s in seeds:
        t = trigger(name, persona, s, True)
        now, last, cur, live, total = 0.0, None, 0, 0.0, 0
        gap = 60.0 / t.rpm * 1.6
        while now < secs:
            if sighting_every and int(now / sighting_every) != int((now - 0.01) / sighting_every):
                t.not_before = now                       # a new enemy
            if not t.reloading(now):
                live += 0.01
            left = t.burst_left
            if t.want_shot(now, True, dist):
                if left <= 0:
                    shapes[t.rhythm.shape] += 1
                    if t.rhythm.shape == 'double-2' and last is not None:
                        gaps.append(now - last)
                total += 1
                kick += t.recoil
                n += 1
                if last is not None and now - last > gap:
                    sizes.append(cur)
                    cur = 0
                cur += 1
                last = now
            now += 0.01
        rates.append(total / live)
    return {'sizes': sizes, 'rate': statistics.fmean(rates), 'kick': kick / n, 'shapes': shapes, 'gaps': gaps}


def share(shapes, key):
    return shapes[key] / max(1, sum(shapes.values()))


@unittest.skipUnless(weapons.get('M4A1'), 'weapons.json not present')
class FireMixTests(unittest.TestCase):
    def setUp(self):
        switches._values = dict(switches.DEFAULTS, burst_discipline=True, fire_mix=True)

    def tearDown(self):
        switches._values = None

    def plain(self):
        switches._values = dict(switches.DEFAULTS, burst_discipline=True)

    def test_lands_off_and_off_is_burst_discipline_alone(self):
        self.assertIs(switches.SHIPPED['fire_mix'], True)  # FTB257: on
        self.plain()
        t = trigger('M4A1', 'rusher', 3, True)
        before = t.rhythm.mix_rng.getstate()
        seen = set()
        now = 0.0
        while now < 60.0:
            if t.want_shot(now, True, 20.0):
                seen.add(t.rhythm.shape)
            now += 0.01
        self.assertEqual(seen, {'plain'})
        self.assertEqual(t.rhythm.mix_rng.getstate(), before)       # not one draw

    def test_every_shape_shows_and_most_bursts_stay_plain(self):
        for persona in ('objective', 'rusher', 'sniper', 'newbie', 'camper', 'tryhard'):
            for dist in (8.0, 20.0):
                s = play('M4A1', persona, dist)['shapes']
                starts = sum(v for k, v in s.items() if not k.endswith('-2'))      # a series counts once
                self.assertGreaterEqual(s['plain'] / max(1, starts), 0.37, (persona, dist, s))
                other = (s['long'] + s['tap'] + s['double'] + s['pulls']) / max(1, starts)
                self.assertGreater(other, 0.10, (persona, dist, s))
                self.assertLessEqual(other, fightfeel.MIX_MAX + 0.08, (persona, dist, s))
        s = play('M4A1', 'objective', 20.0)['shapes']
        self.assertTrue(all(s[k] > 0 for k in ('long', 'tap', 'double', 'double-2')), s)
        s = play('M4A1', 'objective', 8.0)['shapes']
        self.assertTrue(all(s[k] > 0 for k in ('long', 'pulls', 'pulls-2', 'double', 'double-2')), s)

    def test_style_follows_the_persona_and_the_range(self):
        mid = {p: play('M4A1', p, 20.0)['shapes'] for p in ('rusher', 'newbie', 'sniper', 'camper')}
        self.assertGreater(share(mid['rusher'], 'long'), 2.0 * share(mid['sniper'], 'long'))    # sprayers hold it down
        self.assertGreater(share(mid['newbie'], 'long'), 2.0 * share(mid['sniper'], 'long'))
        self.assertGreater(share(mid['sniper'], 'tap'), 2.0 * share(mid['rusher'], 'tap'))      # careful bots tap
        close = play('M4A1', 'camper', 8.0)['shapes']
        self.assertEqual(close['tap'], 0)                           # close in nobody pokes: a tap is a run of pulls
        self.assertGreater(close['pulls'], 0)
        self.assertEqual(mid['camper']['pulls'], 0)
        self.assertGreater(share(close, 'long'), share(mid['camper'], 'long'))

    def test_two_bots_of_one_persona_do_not_fire_alike(self):
        styles = [fightfeel.Rhythm('rusher', 'assault_rifle', random.Random(s)).style for s in range(30)]
        for k in fightfeel.MIX_SHARE:
            v = [st[k] for st in styles]
            self.assertTrue(all(fightfeel.MIX_OWN[0] <= x <= fightfeel.MIX_OWN[1] for x in v))
            self.assertGreater(max(v) - min(v), 0.6)
        rng = random.Random(4)
        self.assertEqual(fightfeel.Rhythm('rusher', 'assault_rifle', rng).style,
                         fightfeel.Rhythm('rusher', 'smg', rng).style)                 # the bot's, whatever the gun

    def test_bursts_vary_more(self):
        for name, dist in (('M4A1', 20.0), ('M4A1', 8.0), ('AK_47', 20.0), ('9MM_SUB', 12.0)):
            for persona in ('objective', 'rusher', 'camper'):
                mixed = play(name, persona, dist)['sizes']
                self.plain()
                plain = play(name, persona, dist)['sizes']
                self.setUp()
                # a sprayer's bursts close in, or from a 20-round magazine, already run the gun dry
                least = 1.15 if dist > 10.0 and not (persona == 'rusher' and name == '9MM_SUB') else 0.9
                self.assertGreater(statistics.pstdev(mixed), least * statistics.pstdev(plain), (name, persona, dist))
                self.assertGreaterEqual(len(set(mixed)), len(set(plain)), (name, persona, dist))

    def test_no_faster_and_no_more_accurate(self):
        """Rounds per second of trigger time never more than 5 % over burst_discipline alone
        (and at most 7 % under: a run of pulls takes its breaths); the cone growth of the
        average round never more than 6 % under it (and at most 12 % over)."""
        for name, dists in (('M4A1', (8.0, 20.0)), ('AK_47', (8.0, 20.0)), ('9MM_SUB', (5.0, 12.0)),
                            ('F90', (5.0, 12.0)), ('M60E3', (15.0,)), ('RPK74', (15.0,))):
            for persona in ('objective', 'rusher', 'sniper', 'newbie', 'tryhard', 'camper'):
                for d in dists:
                    mixed = play(name, persona, d)
                    self.plain()
                    plain = play(name, persona, d)
                    self.setUp()
                    what = '%s %s %.0f m: rate %.2f -> %.2f, kick %.3f -> %.3f' % (
                        name, persona, d, plain['rate'], mixed['rate'], plain['kick'], mixed['kick'])
                    self.assertTrue(0.93 * plain['rate'] < mixed['rate'] < 1.05 * plain['rate'], what)
                    self.assertTrue(0.94 * plain['kick'] < mixed['kick'] < 1.12 * plain['kick'], what)

    def test_double_burst_is_two_halves_a_breath_apart(self):
        got = play('M4A1', 'tryhard', 20.0)
        self.assertGreater(len(got['gaps']), 20)
        shot = 60.0 / 811.0
        lo, hi = fightfeel.MIX_DOUBLE_GAP_S
        self.assertGreaterEqual(min(got['gaps']), lo + 0.9 * shot)
        clean = [g for g in got['gaps'] if g <= hi + 1.2 * shot + 0.02]      # the rest: a reload fell between
        self.assertGreater(len(clean), 0.8 * len(got["gaps"]), (len(clean), len(got["gaps"])))
        self.assertAlmostEqual(got['shapes']['double'], got['shapes']['double-2'], delta=12)

    def test_a_run_of_pulls_close_in(self):
        """Close in a tap is a run of 4-8 pulls of 1-2 rounds, a short breath apart; a new
        enemy ends the run."""
        lo, hi = fightfeel.MIX_PULL_GAP_S
        for name in ('M4A1', 'AK_47'):
            runs, gaps = [], []
            for seed in range(6):
                t = trigger(name, 'tryhard', seed, True)
                shot = 60.0 / t.rpm
                now, last = 0.0, None
                while now < 120.0:
                    left = t.burst_left
                    was_loading = t.reloading(now)
                    if t.want_shot(now, True, 6.0):
                        if left <= 0 and t.rhythm.shape == 'pulls':
                            runs.append([t.burst_n])
                        elif left <= 0 and t.rhythm.shape == 'pulls-2':
                            runs[-1].append(t.burst_n)
                            if not was_loading:
                                gaps.append(now - last)
                        last = now
                    now += 0.01
            self.assertGreater(len(runs), 10, name)
            self.assertTrue(all(n in (1, 2) for r in runs for n in r), name)
            self.assertTrue(all(len(r) <= fightfeel.MIX_PULLS[1] for r in runs), name)
            whole = [r for r in runs[:-1] if len(r) >= fightfeel.MIX_PULLS[0]]
            self.assertGreater(len(whole), 0.9 * (len(runs) - 1), name)
            clean = [g for g in gaps if lo + 0.9 * shot <= g <= hi + 1.2 * shot + 0.02]   # the rest: a reload between
            self.assertGreater(len(clean), 0.8 * len(gaps), (name, len(clean), len(gaps)))
        t = trigger('M4A1', 'tryhard', 1, True)
        now = 0.0
        while now < 200.0:
            left = t.burst_left
            if t.want_shot(now, True, 6.0) and left <= 0 and t.rhythm.shape == 'pulls':
                t.not_before = now + 0.5                 # another enemy steps out mid-run
                while t.burst_left > 0 or not t.want_shot(now, True, 6.0):
                    if t.burst_left > 0:
                        t.want_shot(now, True, 6.0)
                    now += 0.01
                self.assertEqual(t.rhythm.shape, 'plain')
                self.assertEqual(t.rhythm.series, [])
                break
            now += 0.01
        else:
            self.fail('no run of pulls in 200 s')

    def test_long_hold_leaves_some_of_the_magazine(self):
        for name in ('M4A1', '9MM_SUB', 'AK_47'):
            t = trigger(name, 'newbie', 5, True)
            cap = math.ceil(max(fightfeel.MIX_LONG_MAG * t.mag_size, 1.0 * t.rpm / 60.0 * t.burst_k * 1.15)) + 1
            now, longs = 0.0, []
            while now < 240.0:
                left = t.burst_left
                if t.want_shot(now, True, 8.0) and left <= 0 and t.rhythm.shape == 'long':
                    longs.append(t.burst_n)
                now += 0.01
            self.assertGreater(len(longs), 10, name)
            self.assertLessEqual(max(longs), cap, name)

    def test_first_burst_on_a_new_enemy_keeps_its_shape(self):
        first = collections.Counter()
        for seed in range(40):
            t = trigger('M4A1', 'newbie', seed, True)
            for k in range(1, 6):
                t.not_before = k * 10.0
                now = k * 10.0
                while not t.want_shot(now, True, 20.0):
                    now += 0.01
                first[t.rhythm.shape] += 1
        self.assertEqual(set(first), {'plain'})

    def test_nothing_is_drawn_from_the_bots_stream(self):
        from runner.firing import Trigger
        source = random.Random(11)                    # the bot's generator, as the rhythm is given it
        before = source.getstate()
        w = weapons.get('M4A1')
        t = Trigger(w.get('class'), 'rusher', random.Random(5), rhythm=fightfeel.Rhythm('rusher', w.get('class'), source))
        t.apply_profile(*weapons.fire_profile('M4A1'))
        shapes, now = set(), 0.0
        while now < 60.0:
            if t.want_shot(now, True, 20.0):
                shapes.add(t.rhythm.shape)
            now += 0.01
        self.assertGreater(len(shapes), 3)
        self.assertEqual(source.getstate(), before)


if __name__ == '__main__':
    unittest.main()
