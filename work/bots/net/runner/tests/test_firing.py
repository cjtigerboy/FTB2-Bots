"""Every weapon class fires at a target it wants to shoot, with bursts and reloads."""

import random
import unittest

from runner import firing


class FiringTests(unittest.TestCase):
    def test_every_class_fires(self):
        for cls in firing.CLASS:
            for dist in (5.0, 20.0, 60.0):
                t = firing.Trigger(cls, 'rusher', random.Random(1))
                shots, now = 0, 0.0
                while now < 6.0:
                    shots += t.want_shot(now, True, dist)
                    now += 0.01
                self.assertGreater(shots, 1, '%s at %s m' % (cls, dist))

    def test_long_range_taps(self):
        """Past TAP_M automatic weapons fire 2-4 round taps (inside effective range, longer bursts)."""
        t = firing.Trigger('assault_rifle', 'tryhard', random.Random(2))
        t.effective_m = 60.0
        far = [t.burst_length(35.0) for _ in range(50)]
        near = [t.burst_length(15.0) for _ in range(50)]
        self.assertTrue(all(2 <= b <= 4 for b in far), far)
        self.assertGreater(sum(near) / len(near), sum(far) / len(far))

    def test_reload_stops_fire(self):
        t = firing.Trigger('assault_rifle', 'rusher', random.Random(2))
        now = 0.0
        while t.mag > 0:
            t.want_shot(now, True, 5.0)
            now += 0.01
        t.want_shot(now, True, 5.0)          # starts the reload
        self.assertTrue(t.reloading(now))
        self.assertFalse(t.want_shot(now + 0.5, True, 5.0))

    def test_bursts_vary(self):
        t = firing.Trigger('assault_rifle', 'soldier', random.Random(3))
        lengths = {t.burst_length(20.0) for _ in range(50)}
        self.assertGreater(len(lengths), 2)


class ReloadRefillTests(unittest.TestCase):
    def test_magazine_refills_after_reload(self):
        import random as _r
        from runner.firing import Trigger
        t = Trigger("assault_rifle", "tryhard", _r.Random(1))
        now, fired = 0.0, 0
        while now < 30.0:
            if t.want_shot(now, True, 15.0):
                fired += 1
            now += 0.01
        self.assertGreater(fired, 3 * t.mag_size, "only one magazine fired in 30 s: reload never refilled")


if __name__ == '__main__':
    unittest.main()
