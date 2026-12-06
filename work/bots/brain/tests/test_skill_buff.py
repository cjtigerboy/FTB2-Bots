"""FTB349 skill_buff and FTB351 fewer_bad (brain/skill_mix.py).

* buffed, every part of a bot is about 10 % better, a bad bot as much as a great one;
* the floors hold: no reaction under REACTION_FLOOR, no aim wobble under AIM_FLOOR;
* fewer_bad: rooms of 10+ lose one bad seat to the average tier, small rooms keep their one;
* off, as before.
"""
import random
import unittest

from brain import skill_mix, switches


class switched:
    def __init__(self, **values):
        self.values = values

    def __enter__(self):
        self.old = switches._values
        switches._values = dict(switches.DEFAULTS, **self.values)

    def __exit__(self, *exc):
        switches._values = self.old


class SkillBuffTest(unittest.TestCase):
    def pair(self, level, seed=5):
        with switched(skill_buff=False):
            off = skill_mix.skill(level, random.Random(seed))
        with switched(skill_buff=True):
            on = skill_mix.skill(level, random.Random(seed))
        return off, on

    def test_every_tier_gets_better_by_the_same_share(self):
        for level in (0.1, 0.3, 0.45, 0.6):
            off, on = self.pair(level)
            self.assertAlmostEqual(on.reaction_time, off.reaction_time * 0.9, places=6)
            self.assertAlmostEqual(on.mistake_rate, off.mistake_rate * 0.9, places=6)
            self.assertAlmostEqual(on.turn_speed_deg, off.turn_speed_deg * 1.1, places=6)
            self.assertAlmostEqual(on.level, off.level)          # the tier is the same

    def test_floors_keep_it_human(self):
        for seed in range(40):
            _, on = self.pair(0.98, seed)
            self.assertGreaterEqual(on.reaction_time, skill_mix.REACTION_FLOOR - 1e-9)
            self.assertGreaterEqual(on.aim_error_deg, skill_mix.AIM_FLOOR - 1e-9)

    def test_off_as_before(self):
        off, _ = self.pair(0.5)
        self.assertIsNone(getattr(off, 'buffed', None))


class FewerBadTest(unittest.TestCase):
    def test_one_bad_seat_fewer_in_big_rooms(self):
        for n in (10, 13, 14, 16):
            with switched(fewer_bad=False):
                before = skill_mix.counts(n)
            with switched(fewer_bad=True):
                after = skill_mix.counts(n)
            self.assertEqual(after['bad'], max(1, before['bad'] - 1))
            self.assertEqual(after['average'], before['average'] + before['bad'] - after['bad'])
            self.assertEqual(sum(after.values()), n)

    def test_small_rooms_keep_their_bad_player(self):
        for n in (4, 6, 8):
            with switched(fewer_bad=True):
                self.assertEqual(skill_mix.counts(n)['bad'], 1)


if __name__ == '__main__':
    unittest.main()
