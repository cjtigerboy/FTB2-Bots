"""FTB522 veteran_all, FTB525 lane_focus, FTB527 medkit_common."""
import collections
import random
import unittest

from brain import lanes, switches
from brain.catalog import Catalog
from brain.difficulty import LEVELS
from brain.identity import make_lobby


class Realism(unittest.TestCase):
    def tearDown(self):
        switches._values = None
        lanes.reset()

    def lobby(self, **sw):
        switches._values = dict(switches.DEFAULTS, **sw)
        return make_lobby(random.Random(5), 7, 8, 'morocco-market', None, catalog=Catalog.load())

    def test_every_bot_is_a_veteran(self):
        bots = self.lobby(veteran_all=True)
        self.assertTrue(all(abs(b.skill.level - LEVELS['veteran']) < 1e-9 for b in bots))
        self.assertGreater(len({round(b.skill.level, 2) for b in self.lobby(veteran_all=False)}), 3)

    def test_most_kits_carry_a_medkit(self):
        on = sum('MEDKIT' in b.loadout.equipment for b in self.lobby(medkit_common=True))
        off = sum('MEDKIT' in b.loadout.equipment for b in self.lobby(medkit_common=False))
        self.assertGreaterEqual(on, 9)
        self.assertGreater(on, off)

    def test_each_round_leans_on_a_lane_and_every_lane_is_used(self):
        switches._values = dict(switches.DEFAULTS, lane_focus=True)
        f = {'length': [100.0, 90.0, 110.0], 'flank': [False, False, False]}
        ids = list(range(1, 9))
        focus = []
        for rnd in range(30):
            out = lanes.deal(ids, {}, f, 1000 + rnd * 7, map_key='m')
            load = collections.Counter(out.values())
            self.assertEqual(set(load), {0, 1, 2})
            top, n = load.most_common(1)[0]
            self.assertGreaterEqual(n, 4)
            focus.append(top)
        self.assertEqual(set(focus), {0, 1, 2})
        repeats = sum(a == b for a, b in zip(focus, focus[1:]))
        self.assertLess(repeats, 10)


if __name__ == '__main__':
    unittest.main()
