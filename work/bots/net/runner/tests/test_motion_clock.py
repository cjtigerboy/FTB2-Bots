"""The steady send clock: an even beat, one current update after a late pass, never a burst."""
import random
import unittest

from runner.sendclock import SendClock, position_due, PERIOD_S


def run(clock, passes):
    return [t for t in passes if clock.due(t)]


class SendClockTests(unittest.TestCase):
    def test_even_beat_on_a_steady_loop(self):
        c = SendClock()
        c.reset(0.0)
        sends = run(c, [i * 0.02 for i in range(1500)])
        gaps = [b - a for a, b in zip(sends, sends[1:])]
        self.assertTrue(all(0.099 < g < 0.141 for g in gaps), (min(gaps), max(gaps)))
        # the beat does not drift: 30 s give 250 slots
        self.assertAlmostEqual(len(sends), 30.0 / PERIOD_S, delta=2)

    def test_late_passes_give_no_burst(self):
        rng = random.Random(7)
        for _ in range(20):
            c = SendClock()
            t, passes = 0.0, []
            while t < 60.0:
                t += 0.02 + (rng.uniform(0.0, 0.15) if rng.random() < 0.3 else 0.0)
                passes.append(t)
            c.reset(passes[0])
            sends = run(c, passes)
            gaps = [b - a for a, b in zip(sends, sends[1:])]
            self.assertGreaterEqual(min(gaps), PERIOD_S * 0.5 - 1e-9, 'two updates closer than half a slot')
            # a slot is never later than one late pass after its time
            self.assertLess(max(gaps), PERIOD_S + 0.17 + 0.02 + PERIOD_S * 0.5)
            self.assertLessEqual(len(sends), 60.0 / PERIOD_S + 1, 'missed slots were made up')

    def test_one_update_after_a_stall(self):
        c = SendClock()
        c.reset(0.0)
        passes = [i * 0.02 for i in range(50)] + [5.7 + i * 0.02 for i in range(50)]
        sends = run(c, passes)
        after = [t for t in sends if t >= 5.7]
        self.assertEqual(after[0], 5.7, 'the first pass after the stall sends')
        self.assertGreaterEqual(after[1] - after[0], PERIOD_S - 0.021, 'and the next one a full slot later')
        self.assertGreater(c.stats["skipped"], 30, 'the missed slots are dropped, and counted')
        self.assertEqual(c.stats["restarted"], 1)

    def test_reset_sends_at_once(self):
        c = SendClock()
        c.reset(0.0)
        self.assertTrue(c.due(0.0))
        self.assertFalse(c.due(0.05))
        c.reset(0.06)
        self.assertTrue(c.due(0.06))


class PositionDueTests(unittest.TestCase):
    def test_first_and_unchanged(self):
        self.assertTrue(position_due(None, (1.0, 2.0), False))
        self.assertTrue(position_due((None, None), (1.0, 2.0), True))
        self.assertFalse(position_due((1.0, 2.0), (1.0, 2.0), False))
        self.assertFalse(position_due((1.0, 2.0), (1.0, 2.0), True))

    def test_slow_movement_goes_out_every_slot(self):
        # prone: 11.6 units/s is 1.4 units a slot, under the old 2-unit rule
        self.assertTrue(position_due((0.0, 0.0), (1.4, 0.0), True))
        self.assertTrue(position_due((0.0, 0.0), (0.0, -0.3), True))
        self.assertFalse(position_due((0.0, 0.0), (0.01, 0.0), True))

    def test_rest_position_goes_out_once(self):
        self.assertTrue(position_due((0.0, 0.0), (0.01, 0.0), False))


if __name__ == '__main__':
    unittest.main()
