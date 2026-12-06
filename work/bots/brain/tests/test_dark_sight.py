"""FTB433 (dark_sight): shorter spotting range and slower notice of still, low men far off on the
snowy and dark maps; nothing changes elsewhere, for a man firing, or with the switch off."""
import random
import unittest

from brain import dark_sight, switches
from brain.difficulty import Skill
from brain.interface import MatchState, PlayerView, SelfState, Snapshot, Stance, Team, Vec3
from brain.perception import Perception
from brain.worldmap import OpenField

DT = 0.05


class Field(OpenField):
    def __init__(self, map_id):
        super().__init__(400.0, 400.0)
        self.map_id = map_id


def me():
    return SelfState(1, Team.SEAL, True, Vec3(0.0, 0.0, 0.0), Vec3(), 0.0)


def seen_after(map_id, dist, stance=Stance.STAND, firing=False, seed=1, seconds=4.0, level=0.5):
    sk = Skill.from_level(level)
    per = Perception(sk, random.Random(seed), Field(map_id))
    enemy = PlayerView(2, Team.MERC, True, Vec3(dist, 0.0, 0.0), stance=stance, firing=firing)
    t = 0.0
    for _ in range(int(seconds / DT)):
        t += DT
        per.update(Snapshot(t, me(), [enemy], MatchState(), []))
        if per.visible_enemies():
            return t
    return None


class DarkSightTest(unittest.TestCase):
    def setUp(self):
        self.old = switches._values
        switches._values = dict(switches.DEFAULTS, dark_sight=True)

    def tearDown(self):
        switches._values = self.old

    def test_switch_off_leaves_sight_alone(self):
        d = Skill.from_level(0.5).view_distance * 0.9
        switches._values['dark_sight'] = False
        self.assertIsNotNone(seen_after('soviet-base', d))

    def test_table_only_takes_sight_away(self):
        for k in dark_sight.DARK.values():
            self.assertLess(k, 1.0)
            self.assertGreater(k, 0.5)
        self.assertEqual(dark_sight.kept(Field('morocco-market')), 1.0)
        self.assertEqual(dark_sight.kept(OpenField()), 1.0)

    def test_shorter_range_on_a_dark_map(self):
        d = Skill.from_level(0.5).view_distance * 0.9
        self.assertIsNotNone(seen_after('morocco-market', d))
        self.assertIsNone(seen_after('soviet-base', d))
        self.assertIsNone(seen_after('poland-winter', d))

    def test_a_man_firing_is_seen_as_before(self):
        d = Skill.from_level(0.5).view_distance * 0.9
        self.assertIsNotNone(seen_after('soviet-base', d, firing=True))

    def test_still_low_man_far_off_noticed_later(self):
        d = 40.0
        day = [seen_after('morocco-market', d, Stance.CROUCH, seed=s) for s in range(30)]
        night = [seen_after('soviet-base', d, Stance.CROUCH, seed=s) for s in range(30)]
        self.assertTrue(all(x is not None for x in day + night))
        self.assertGreater(sum(night) / 30.0, sum(day) / 30.0 + 0.1)
        for a, b in zip(day, night):
            self.assertGreaterEqual(b + 1e-9, a)             # never sooner

    def test_close_men_unchanged(self):
        for s in range(10):
            self.assertEqual(seen_after('morocco-market', 10.0, Stance.CROUCH, seed=s),
                             seen_after('soviet-base', 10.0, Stance.CROUCH, seed=s))


if __name__ == '__main__':
    unittest.main()
