"""burst_discipline (FTB125): burst shapes by range, a trigger hand per bot, the first-shot
clock, and proof that a Trigger without a rhythm object fires exactly as before."""

import hashlib
import random
import statistics
import unittest

from runner import bot_runner  # noqa: F401  (puts the brain package on the path)
from runner.firing import Trigger
from runner import weapons, coords
from brain import fightfeel, switches
from brain.difficulty import Skill

def setUpModule():
    from brain import switches as _sw
    _sw.use_landed(True)          # FTB257: these tests compare with the defaults as they landed


def tearDownModule():
    from brain import switches as _sw
    _sw.use_landed(False)


def trigger(name, persona, seed, feel):
    w = weapons.get(name)
    rng = random.Random(seed)
    cls = w.get('class', 'assault_rifle')
    t = Trigger(cls, persona, rng, rhythm=fightfeel.Rhythm(persona, cls, rng) if feel else None)
    t.apply_profile(*weapons.fire_profile(name))
    t.effective_m = float(w.get('effective_range') or 450) / coords.UNITS
    t.max_m = float(w.get('max_range') or 800) / coords.UNITS
    return t


def shots(t, dist, secs=40.0):
    now, out = 0.0, []
    while now < secs:
        if t.want_shot(now, True, dist):
            out.append(round(now, 2))
        now += 0.01
    return out


def bursts(t, dist, secs=120.0):
    """Burst sizes and rounds per second of trigger time (reloads left out)."""
    now, sizes, n, last, live, total = 0.0, [], 0, None, 0.0, 0
    gap = 60.0 / t.rpm * 1.6
    while now < secs:
        if not t.reloading(now):
            live += 0.01
        if t.want_shot(now, True, dist):
            total += 1
            if last is not None and now - last > gap:
                sizes.append(n)
                n = 0
            n += 1
            last = now
        now += 0.01
    return sizes, total / live


def survey(name, dist, feel, persona='objective', seeds=range(10)):
    sizes, rates = [], []
    for s in seeds:
        b, r = bursts(trigger(name, persona, s, feel), dist)
        sizes += b
        rates.append(r)
    return sizes, statistics.fmean(rates)


@unittest.skipUnless(weapons.get('M4A1'), 'weapons.json not present')
class OffIsTodayTests(unittest.TestCase):
    # shot timelines of master fdc0b5f, before the hook: gun, persona, metres, seed, rounds, digest
    PINNED = (
        ('M4A1', 'rusher', 8.0, 5, 234, 'a388fab4be67cc24'),
        ('AK_47', 'objective', 22.0, 6, 173, 'c9efc5e041fee3ed'),
        ('M60E3', 'camper', 40.0, 7, 100, 'f6ff46a98ef135a7'),
        ('M16A2', 'tryhard', 15.0, 8, 129, '7e6d1cc65e4e7141'),
        ('L96A1', 'sniper', 60.0, 9, 8, '3f36f77b9c36d623'),
        ('9MM_SUB', 'newbie', 6.0, 10, 203, '13604cef1ac6b828'),
    )

    def test_no_rhythm_fires_as_before(self):
        for name, persona, dist, seed, n, digest in self.PINNED:
            s = shots(trigger(name, persona, seed, False), dist)
            self.assertEqual((len(s), hashlib.sha1(repr(s).encode()).hexdigest()[:16]), (n, digest), name)

    def test_switches_land_off(self):
        self.assertTrue(switches.SHIPPED['burst_discipline'])  # FTB257: on
        self.assertTrue(switches.SHIPPED['cover_reload'])  # FTB257: on
        switches._values = None
        try:
            self.assertIsNone(fightfeel.rhythm_for('rusher', 'assault_rifle', random.Random(1)))
            switches._values = dict(switches.DEFAULTS, burst_discipline=True)
            self.assertIsInstance(fightfeel.rhythm_for('rusher', 'assault_rifle', random.Random(1)), fightfeel.Rhythm)
        finally:
            switches._values = None


@unittest.skipUnless(weapons.get('M4A1'), 'weapons.json not present')
class BurstShapeTests(unittest.TestCase):
    def sizes(self, name, dist):
        return survey(name, dist, True)[0]

    def inside(self, sizes, lo, hi, what, whole=0.85):
        # a burst cut short by the magazine running dry may be smaller; none may be larger
        self.assertLessEqual(max(sizes), hi, what)
        self.assertGreater(len([x for x in sizes if x >= lo]), whole * len(sizes), what)

    def test_rifle_close_mid_taps_single(self):
        # M4A1 13.5 rounds a second, hand 0.85-1.15: close 0.6-1.1 s, mid 0.25-0.55 s
        close, mid = self.sizes('M4A1', 8.0), self.sizes('M4A1', 20.0)
        self.inside(close, 7, 17, 'close', whole=0.7)     # 30 rounds: about one burst in four is cut short
        self.inside(mid, 3, 9, 'mid')
        self.assertTrue(8 <= statistics.median(close) <= 15, statistics.median(close))
        self.assertTrue(3 <= statistics.median(mid) <= 7, statistics.median(mid))
        self.assertGreater(statistics.median(close), statistics.median(mid) + 3)
        taps = self.sizes('M4A1', 40.0)
        self.assertTrue(set(taps) <= {1, 2, 3, 4} and statistics.median(taps) == 3, set(taps))
        self.assertEqual(set(self.sizes('M4A1', 60.0)), {1})

    def test_smg_bands(self):
        close, mid = self.sizes('F90', 5.0), self.sizes('F90', 12.0)
        self.assertGreater(statistics.median(close), statistics.median(mid) + 2)
        self.assertTrue(3 <= statistics.median(mid) <= 8, statistics.median(mid))
        self.assertEqual(set(self.sizes('F90', 25.0)), {1})          # past its effective range

    def test_machine_gun_longer_bursts_and_taps(self):
        # M60E3 9.2 rounds a second: 0.8-1.5 s holds; taps of 3-6
        near = self.sizes('M60E3', 15.0)
        self.inside(near, 6, 16, 'machine gun')
        self.assertTrue(7 <= statistics.median(near) <= 14, statistics.median(near))
        rifle = survey('AK_47', 15.0, True)[0]
        self.assertGreater(statistics.median(near), statistics.median(rifle) + 2)
        taps = self.sizes('M60E3', 40.0)
        self.assertTrue(set(taps) <= {1, 2, 3, 4, 5, 6} and 4 <= statistics.median(taps) <= 5, set(taps))
        # the M1918 has a 20-round magazine and fires like a rifle
        self.assertLess(statistics.median(self.sizes('BROWNING', 20.0)), 7)

    def test_other_guns_keep_their_pacing(self):
        self.assertEqual(set(self.sizes('M16A2', 20.0)), {3})          # the gun's own burst
        self.assertLessEqual(set(self.sizes('L96A1', 60.0)), {1, 2})    # one round (2 = a gap the survey read short)
        self.assertEqual(set(self.sizes('SUPER90', 10.0)), {1})

    def test_rounds_per_second_stay(self):
        """The pause follows the burst: trigger-time rounds per second within 5 % of the old
        rhythm for rifles and machine guns (8 % low for SMGs), and never more than 5 % above."""
        for name, dists, low in (('M4A1', (6.0, 20.0, 40.0, 60.0), 0.05), ('AK_47', (6.0, 20.0, 40.0), 0.05),
                                 ('M60E3', (10.0, 40.0), 0.05), ('RPK74', (10.0, 40.0), 0.05),
                                 ('9MM_SUB', (5.0, 12.0), 0.09), ('F90', (5.0, 12.0), 0.05),
                                 ('M16A2', (20.0,), 0.05), ('L96A1', (60.0,), 0.05), ('SUPER90', (10.0,), 0.05)):
            for d in dists:
                for persona in ('objective', 'rusher', 'sniper'):
                    old = survey(name, d, False, persona)[1]
                    new = survey(name, d, True, persona)[1]
                    self.assertLess(new, old * 1.05, '%s %s %.0f m: %.2f -> %.2f' % (name, persona, d, old, new))
                    self.assertGreater(new, old * (1.0 - low), '%s %s %.0f m: %.2f -> %.2f' % (name, persona, d, old, new))

    def test_hand_differs_between_bots_and_holds_for_one(self):
        hands = [fightfeel.Rhythm('objective', 'assault_rifle', random.Random(s)).hand for s in range(40)]
        self.assertGreater(max(hands) - min(hands), 0.2)
        self.assertTrue(all(0.85 <= h <= 1.15 for h in hands))
        rng = random.Random(3)
        a, b = fightfeel.Rhythm('objective', 'assault_rifle', rng), fightfeel.Rhythm('objective', 'assault_rifle', rng)
        self.assertEqual((a.hand, a.ratio), (b.hand, b.ratio))

    def first_and_later(self, dist):
        first, later = [], []
        for seed in range(60):
            t = trigger('M4A1', 'objective', seed, True)
            t.not_before = 0.5                         # a new sighting
            now, sizes, n, last = 0.0, [], 0, None
            while now < 6.0 and len(sizes) < 3:
                if t.want_shot(now, True, dist):
                    if last is not None and now - last > 0.12:
                        sizes.append(n)
                        n = 0
                    n += 1
                    last = now
                now += 0.01
            first.append(sizes[0])
            later += sizes[1:]
        return first, later

    def test_ranging_burst_is_short_at_mid_range_only(self):
        first, later = self.first_and_later(20.0)
        self.assertGreaterEqual(min(first), 2)
        self.assertLess(statistics.fmean(first), 0.8 * statistics.fmean(later))
        first, later = self.first_and_later(8.0)        # close in nobody ranges: the first burst is a full one
        self.assertGreater(statistics.fmean(first), 0.9 * statistics.fmean(later))

    def kick(self, name, dist, feel, persona):
        """Cone growth of the average round (Trigger.recoil as each round leaves)."""
        total, n = 0.0, 0
        for seed in range(10):
            t = trigger(name, persona, seed, feel)
            now = 0.0
            while now < 120.0:
                if t.want_shot(now, True, dist):
                    total += t.recoil
                    n += 1
                now += 0.01
        return total / n

    def test_bursts_of_any_length_are_as_accurate_as_before(self):
        """A burst starts as unsettled (short) or braced (long) as it takes for the average
        round to fly as wide as under the old rhythm: never more than 6 % tighter in any band,
        and at most 16 % wider (the small-magazine guns, whose old long bursts ran dry)."""
        for name, mid, close in (('M4A1', 20.0, 8.0), ('AK_47', 20.0, 8.0), ('F90', 12.0, 5.0), ('9MM_SUB', 12.0, 5.0),
                                 ('M60E3', 15.0, 8.0), ('RPK74', 15.0, 8.0)):
            for persona in ('objective', 'rusher', 'sniper', 'newbie', 'tryhard'):
                for dist in (mid, close):
                    old, new = self.kick(name, dist, False, persona), self.kick(name, dist, True, persona)
                    self.assertTrue(0.94 * old < new < 1.16 * old,
                                    '%s %s %.0f m: %.3f -> %.3f' % (name, persona, dist, old, new))
        t = trigger('M4A1', 'objective', 1, True)
        self.assertGreater(t.rhythm.settle(t, 3), 0.3)       # a short burst: unsettled
        self.assertLess(t.rhythm.settle(t, 14), 0.0)         # a long one: braced
        self.assertGreaterEqual(t.rhythm.settle(t, 60), fightfeel.BRACE_MAX)
        t = trigger('L96A1', 'sniper', 1, True)
        self.assertEqual(t.rhythm.settle(t, 1), 0.0)
        t = trigger('M16A2', 'objective', 1, True)           # burst-mode guns keep their own bursts
        self.assertEqual(t.rhythm.settle(t, 3), 0.0)


@unittest.skipUnless(weapons.get('M4A1'), 'weapons.json not present')
class FirstShotClockTests(unittest.TestCase):
    def test_no_round_before_the_clock(self):
        for feel in (False, True):
            t = trigger('M4A1', 'objective', 4, feel)
            t.not_before = 0.37
            s = shots(t, 10.0, secs=2.0)
            self.assertTrue(s and s[0] >= 0.37, s[:3])

    def test_empty_gun_still_reloads_before_the_clock(self):
        t = trigger('M4A1', 'objective', 4, True)
        t.mag = 0
        t.not_before = 5.0
        self.assertFalse(t.want_shot(1.0, True, 10.0))
        self.assertTrue(t.reloading(1.1))

    def test_floors_and_cap(self):
        rng = random.Random(1)
        for level in (0.02, 0.2, 0.45, 0.7, 0.9, 0.99):
            sk = Skill.from_level(level, random.Random(2))
            for alert in (False, True):
                for off in (0.0, 0.5, 1.0):
                    new = [fightfeel.first_shot_delay(sk, rng, alert, off, False, 'assault_rifle') for _ in range(400)]
                    back = [fightfeel.first_shot_delay(sk, rng, alert, off, True, 'assault_rifle') for _ in range(400)]
                    self.assertGreaterEqual(min(new), 0.20)
                    self.assertGreaterEqual(min(back), 0.15)
                    self.assertLessEqual(max(new), 1.5)
        self.assertGreaterEqual(fightfeel.first_shot_delay(None, None, True, 0.0, False, 'smg'), 0.20)

    def test_grows_with_the_turn_and_shrinks_when_alert(self):
        sk = Skill.from_level(0.45, random.Random(2))
        rng = random.Random(5)

        def mean(alert, off, again=False, gun='assault_rifle'):
            return statistics.fmean(fightfeel.first_shot_delay(sk, rng, alert, off, again, gun) for _ in range(3000))

        self.assertGreater(mean(False, 1.0), mean(False, 0.0) * 1.3)
        self.assertLess(mean(True, 0.0), mean(False, 0.0))
        self.assertLess(mean(False, 0.0, again=True), mean(False, 0.0))
        self.assertGreater(mean(False, 0.0, gun='machine_gun'), mean(False, 0.0) + 0.15)

    def test_sharp_and_slow_bots_differ(self):
        rng = random.Random(6)
        slow = statistics.fmean(fightfeel.first_shot_delay(Skill.from_level(0.1), rng, False, 0.2, False, 'smg')
                                for _ in range(2000))
        sharp = statistics.fmean(fightfeel.first_shot_delay(Skill.from_level(0.9), rng, False, 0.2, False, 'smg')
                                 for _ in range(2000))
        self.assertGreater(slow, sharp + 0.2)


class LaterHooksTests(unittest.TestCase):
    """Names the runner hooks will call before their behaviour is built."""

    def test_attention_delay_inside_its_range(self):
        rng = random.Random(3)
        for level in (0.02, 0.45, 0.99):
            sk = Skill.from_level(level, random.Random(1))
            got = [fightfeel.attention_delay(sk, rng) for _ in range(500)]
            self.assertGreaterEqual(min(got), 0.20)
            self.assertLessEqual(max(got), 0.45)

    def test_landed_hits_are_counted_per_enemy_and_forgotten(self):
        class Ctx:
            pass
        ctx = Ctx()
        for t in (10.0, 10.5, 11.0):
            fightfeel.hit_landed(ctx, 202, 3, 12.0, t)
        fightfeel.hit_landed(ctx, 203, 3, 12.0, 11.0)
        self.assertEqual(fightfeel.hits_on(ctx, 202, 11.2), 3)
        self.assertEqual(fightfeel.hits_on(ctx, 202, 13.8), 1)
        self.assertEqual(fightfeel.hits_on(ctx, 203, 11.2), 1)
        self.assertEqual(fightfeel.hits_on(ctx, 999, 11.2), 0)


class OwnRandomTests(unittest.TestCase):
    def test_nothing_is_drawn_from_the_bots_stream(self):
        rng = random.Random(11)
        before = rng.getstate()
        r = fightfeel.Rhythm('rusher', 'assault_rifle', rng)
        fightfeel.first_shot_delay(Skill.from_level(0.5), rng, False, 0.3, False, 'machine_gun')
        fightfeel.reload_threshold('tryhard', rng)
        self.assertEqual(rng.getstate(), before)
        if weapons.get('M4A1'):
            t = trigger('M4A1', 'rusher', 12, True)
            state = t.rng.getstate()
            for dist in (8.0, 20.0):                 # the bands the rhythm owns: no draw from the bot
                t.rhythm.burst(t, dist, False)
                t.rhythm.pause(t, dist, 6)
            self.assertEqual(t.rng.getstate(), state)
        self.assertIs(r.rng, fightfeel.own_rng(rng, 'rhythm:assault_rifle'))

    def test_same_bot_same_numbers_other_bot_other_numbers(self):
        a = fightfeel.own_rng(random.Random(1), 'x').random()
        b = fightfeel.own_rng(random.Random(1), 'x').random()
        c = fightfeel.own_rng(random.Random(2), 'x').random()
        d = fightfeel.own_rng(random.Random(1), 'y').random()
        self.assertEqual(a, b)
        self.assertNotEqual(a, c)
        self.assertNotEqual(a, d)
        self.assertEqual(fightfeel.own_rng(7, 'x').random(), fightfeel.own_rng(7, 'x').random())


if __name__ == '__main__':
    unittest.main()
