"""cqc_hold (FTB145): inside 6 m a gun on automatic is held down until it is dry or the enemy
is gone; past 8 m the bursts and pauses are what they were. Off: as before."""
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


def play(name, dist, feel=False, seed=3, secs=20.0, dist_at=None):
    """Round times; dist_at(now) overrides the distance."""
    t = trigger(name, 'objective', seed, feel)
    now, shots = 0.0, []
    while now < secs:
        if t.want_shot(now, True, dist if dist_at is None else dist_at(now)):
            shots.append(now)
        now += 0.01
    return shots, t


def longest_run(shots, t):
    """Most rounds fired back to back at the gun's own rate."""
    gap = 60.0 / t.rpm * 1.25
    best = cur = 1
    for a, b in zip(shots, shots[1:]):
        cur = cur + 1 if b - a <= gap else 1
        best = max(best, cur)
    return best


@unittest.skipUnless(weapons.get('M4A1'), 'weapons.json not present')
class CqcHoldTests(unittest.TestCase):
    def setUp(self):
        switches._values = dict(switches.DEFAULTS, cqc_hold=True)

    def tearDown(self):
        switches._values = None

    def test_lands_off_and_off_is_as_before(self):
        self.assertIs(switches.SHIPPED['cqc_hold'], True)  # FTB257: on
        switches._values = dict(switches.DEFAULTS)
        shots, t = play('M4A1', 4.0)
        self.assertLess(longest_run(shots, t), t.mag_size)

    def test_inside_five_metres_the_magazine_goes_in_one_hold(self):
        for name in ('M4A1', 'AK_47', '9MM_SUB', 'M60E3'):
            for feel in (False, True):
                if feel:
                    switches._values = dict(switches.DEFAULTS, cqc_hold=True, burst_discipline=True)
                shots, t = play(name, 4.0, feel=feel)
                self.assertGreaterEqual(longest_run(shots, t), t.mag_size - 1, (name, feel))
                self.setUp()

    def test_past_eight_metres_nothing_changes(self):
        for name in ('M4A1', '9MM_SUB'):
            on, _ = play(name, 10.0)
            switches._values = dict(switches.DEFAULTS)
            off, _ = play(name, 10.0)
            self.setUp()
            self.assertEqual(on, off, name)

    def test_the_hold_ends_when_he_gets_away(self):
        shots, t = play('M4A1', 4.0, dist_at=lambda now: 4.0 if now < 0.9 else 12.0, secs=3.0)
        first = [s for s in shots if s < 0.9]
        self.assertGreater(len(first), 5)
        later = [s for s in shots if s >= 0.9]
        self.assertTrue(later)
        self.assertGreaterEqual(later[0] - first[-1], fightfeel.CQC_RELEASE_S)
        self.assertLess(longest_run(later, t), t.mag_size / 2)       # bursts again

    def test_no_more_accurate(self):
        """The cone grows by the round as in any burst: the average round of a hold is no
        tighter than the average round of bursts."""
        for name in ('M4A1', 'AK_47', '9MM_SUB'):
            kicks = {}
            for on in (False, True):
                switches._values = dict(switches.DEFAULTS, cqc_hold=on)
                t = trigger(name, 'objective', 5, False)
                now, total, n = 0.0, 0.0, 0
                while now < 60.0:
                    if t.want_shot(now, True, 4.0):
                        total += t.recoil
                        n += 1
                    now += 0.01
                kicks[on] = total / n
            self.assertGreater(kicks[True], kicks[False], name)

    def test_not_for_single_shot_guns_or_snipers(self):
        for name in ('M40A1', 'SUPER90', 'VINTOREZ', 'M16A2'):
            on, _ = play(name, 4.0)
            switches._values = dict(switches.DEFAULTS)
            off, _ = play(name, 4.0)
            self.setUp()
            self.assertEqual(on, off, name)

    def test_the_bots_stream_runs_on_as_it_did_past_eight_metres(self):
        states = []
        for on in (False, True):
            switches._values = dict(switches.DEFAULTS, cqc_hold=on)
            _, t = play('M4A1', 10.0, secs=10.0)
            states.append(t.rng.getstate())
        self.assertEqual(states[0], states[1])


if __name__ == '__main__':
    unittest.main()
