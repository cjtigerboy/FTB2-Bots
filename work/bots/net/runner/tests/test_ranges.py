"""Weapon ranges from the game's own table (Clayton, 2026-11-16: "make sure the weapon they carry
helps them judge their max range"): weapons.json effective_range (full damage) and max_range
(damage falls to zero there), world units, 10 per metre.

* no round past ENGAGE_SHARE of the weapon's max range, for every class;
* past the effective range: single shots or short taps with longer pauses;
* inside the effective range: normal bursts.
"""
import random
import unittest

from runner import firing
from runner import weapons

CASES = {"M4A1": "assault_rifle", "HK5": "smg", "SPAS15": "shotgun", "M40A1": "sniper", "M60E3": "machine_gun"}


def trigger_for(name):
    w = weapons.get(name)
    t = firing.Trigger(w.get("class", "assault_rifle"), "tryhard", random.Random(1))
    prof = weapons.fire_profile(name)
    if prof:
        t.apply_profile(*prof)
    t.effective_m = float(w["effective_range"]) / 10.0
    t.max_m = float(w["max_range"]) / 10.0
    return t


def rounds(t, dist, seconds=2.0):
    n, now = 0, 0.0
    while now < seconds:
        n += t.want_shot(now, True, dist)
        now += 0.01
    return n


class RangeTests(unittest.TestCase):
    def test_no_rounds_past_max(self):
        for name in CASES:
            t = trigger_for(name)
            self.assertEqual(rounds(t, t.max_engage() + 2.0, 10.0), 0, name)
            self.assertGreater(rounds(trigger_for(name), min(10.0, t.effective_m * 0.8)), 0, name)

    def test_slower_between_effective_and_max(self):
        for name in ("M4A1", "HK5", "M60E3"):
            near = rounds(trigger_for(name), trigger_for(name).effective_m * 0.7)
            t = trigger_for(name)
            mid = (t.effective_m + t.max_engage()) / 2.0
            far = rounds(t, mid)
            self.assertLess(far, near * 0.7, '%s: %d rounds far, %d near' % (name, far, near))

    def test_sniper_reaches_far(self):
        t = trigger_for("M40A1")
        self.assertGreater(t.max_engage(), 80.0)
        self.assertGreater(rounds(t, 80.0), 0)


if __name__ == '__main__':
    unittest.main()
