"""sniper_pace (FTB125): sniper rifles fire at their own pace. A bolt gun every 1.5-2.6 s, a
self-loader (M1, SR-25, SAS-R) in aimed single shots that are quick close in and slower with
range, the automatic one in a few rounds at a time. Never a spray. Off: as before."""
import random
import statistics
import unittest

from runner import bot_runner  # noqa: F401  (puts the brain package on the path)
from runner import weapons
from brain import fightfeel, switches
from runner.tests.test_feel_bursts import trigger

BOLT = ('M40A1', 'L96A1', 'M87ELR')
SEMI = ('M1_GARAND', 'SR_25', 'SASR')

def setUpModule():
    from brain import switches as _sw
    _sw.use_landed(True)          # FTB257: these tests compare with the defaults as they landed


def tearDownModule():
    from brain import switches as _sw
    _sw.use_landed(False)


def gaps(name, persona, dist, feel=False, seeds=range(6), secs=150.0):
    """Seconds from each round to the next (a reload in between left out), and the trigger."""
    out, t = [], None
    for s in seeds:
        t = trigger(name, persona, s, feel)
        now, last, loading = 0.0, None, False
        while now < secs:
            loading = loading or t.reloading(now)
            if t.want_shot(now, True, dist):
                if last is not None and not loading:
                    out.append(now - last)
                last, loading = now, False
            now += 0.01
    return out, t


@unittest.skipUnless(weapons.get('M40A1'), 'weapons.json not present')
class SniperPaceTests(unittest.TestCase):
    def setUp(self):
        switches._values = dict(switches.DEFAULTS, sniper_pace=True)

    def tearDown(self):
        switches._values = None

    def off(self):
        switches._values = dict(switches.DEFAULTS)

    def test_lands_off_and_off_is_as_before(self):
        self.assertIs(switches.SHIPPED['sniper_pace'], True)  # FTB257: on
        self.off()
        for name in BOLT + SEMI:
            g, t = gaps(name, 'objective', 60.0)
            cycle = 60.0 / t.rpm
            self.assertGreaterEqual(min(g), 0.95 * cycle + 1.0 - 0.02, name)       # the old 1.0-3.0 s wait
            self.assertGreater(statistics.fmean(g), cycle + 1.8, name)

    def test_bolt_guns_fire_every_one_and_a_half_to_two_and_a_half_seconds(self):
        for name in BOLT:
            for persona in ('sniper', 'objective', 'rusher'):
                for dist in (8.0, 25.0, 70.0):
                    g, t = gaps(name, persona, dist)
                    cycle = 60.0 / t.rpm
                    self.assertGreater(len(g), 50, name)
                    self.assertGreaterEqual(min(g), 0.95 * cycle + 0.04, (name, persona, dist))    # the bolt is worked
                    self.assertLessEqual(max(g), fightfeel.SNIPER_BOLT_MAX_S + 0.1 * cycle + 0.03, (name, persona, dist))
                    self.assertGreaterEqual(min(g), 1.45, (name, persona, dist))
                    self.assertLessEqual(statistics.median(g), 2.6, (name, persona, dist))

    def test_self_loaders_fire_aimed_single_shots_not_a_spray(self):
        for name in SEMI:
            for persona in ('sniper', 'objective', 'rusher', 'newbie'):
                close, t = gaps(name, persona, 6.0)
                mid, _ = gaps(name, persona, 20.0)
                far, _ = gaps(name, persona, 70.0)
                cycle = 60.0 / t.rpm
                what = (name, persona)
                self.assertGreaterEqual(min(close), 0.95 * cycle + fightfeel.SNIPER_SEMI_SNAP_S - 0.02, what)
                self.assertGreaterEqual(min(close), 0.44, what)                 # never at the gun's own rate
                self.assertGreaterEqual(min(mid), 0.6, what)
                self.assertGreaterEqual(min(far), 0.78, what)
                self.assertLess(statistics.median(close), statistics.median(mid) + 0.02, what)
                self.assertLess(statistics.median(mid), statistics.median(far) + 0.02, what)
                self.assertLessEqual(max(far), 2.6, what)
                self.assertLessEqual(statistics.median(close), 1.1, what)       # close in the gun is worked fast

    def test_the_m1_is_the_slow_one(self):
        for dist in (6.0, 20.0):
            m1, _ = gaps('M1_GARAND', 'rusher', dist)
            sr, _ = gaps('SR_25', 'rusher', dist)
            self.assertGreater(statistics.median(m1), statistics.median(sr), dist)
            self.assertGreaterEqual(min(m1), 0.57 if dist < 12.0 else 0.97)

    def test_the_automatic_one_fires_a_few_rounds(self):
        for persona in ('sniper', 'rusher'):
            for dist, most in ((6.0, 4), (20.0, 3), (70.0, 2)):
                t = trigger('VINTOREZ', persona, 3, False)
                self.assertTrue(t.auto)
                now, sizes, pauses, last = 0.0, [], [], None
                while now < 120.0:
                    left = t.burst_left
                    loading = t.reloading(now)
                    if t.want_shot(now, True, dist):
                        if left <= 0:
                            sizes.append(t.burst_n)
                            if last is not None and not loading and now - last < 5.0:
                                pauses.append(now - last)
                        last = now
                    now += 0.01
                self.assertGreater(len(sizes), 30)
                self.assertLessEqual(max(sizes), most, (persona, dist))
                self.assertGreaterEqual(min(p for p in pauses if p > 0.2), 0.4, (persona, dist))

    def test_faster_than_before_at_every_range(self):
        for name in BOLT + SEMI:
            for dist in (6.0, 70.0):
                on, _ = gaps(name, 'sniper', dist)
                self.off()
                off, _ = gaps(name, 'sniper', dist)
                self.setUp()
                self.assertLess(statistics.fmean(on), 0.75 * statistics.fmean(off), (name, dist))

    def test_works_under_burst_discipline_too(self):
        switches._values = dict(switches.DEFAULTS, sniper_pace=True, burst_discipline=True)
        g, t = gaps('M40A1', 'sniper', 60.0, feel=True)
        self.assertIsNotNone(t.rhythm)
        self.assertGreaterEqual(min(g), 1.4)
        self.assertLessEqual(max(g), 3.0)
        g, _ = gaps('SR_25', 'rusher', 6.0, feel=True)
        self.assertGreaterEqual(min(g), 0.4)
        self.assertLessEqual(statistics.median(g), 0.9)

    def test_the_bots_stream_runs_on_as_it_did(self):
        # single-shot guns: draw for draw. (The automatic one fires another number of rounds,
        # and each round draws its own cycle time as always.)
        states = []
        for on in (False, True):
            switches._values = dict(switches.DEFAULTS, sniper_pace=on)
            for name in ('M40A1', 'SR_25', 'M1_GARAND'):
                t = trigger(name, 'objective', 9, False)
                t.mag = t.mag_size = 100000                      # no reload: its draw depends on the shot times
                n, now = 0, 0.0
                while n < 40:
                    if t.want_shot(now, True, 20.0):
                        n += 1
                    now += 0.01
                states.append(t.rng.getstate())
        self.assertEqual(states[:3], states[3:])

    def test_other_classes_are_not_touched(self):
        for name in ('M4A1', 'SUPER90', 'AK_47'):
            on, _ = gaps(name, 'objective', 20.0, seeds=range(2), secs=60.0)
            self.off()
            off, _ = gaps(name, 'objective', 20.0, seeds=range(2), secs=60.0)
            self.setUp()
            self.assertEqual(on, off, name)


if __name__ == '__main__':
    unittest.main()
