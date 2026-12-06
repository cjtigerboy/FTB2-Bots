"""FTB178: one loaded map per map and mode for the whole process.

Cloud run run-20261117-013224 (Bad Habit Suppression): every bot logged "the fallback was wrong,
switching", loaded its own copy of the map and masked it again (2.4 s each, on the one thread
that runs every bot); the first bot needed 5.4 s before its first hello and was dropped by the
join timer. Own scene: the mission table and the loader only, no replay."""
import unittest

from runner import bot_runner as R   # noqa: F401  (puts work/bots on the path for the brain)
from runner import maps as M
from brain import switches


def with_switch(value, fn):
    switches.on("shared_worlds")
    old = switches._values.get("shared_worlds", True)
    switches._values["shared_worlds"] = value
    try:
        return fn()
    finally:
        switches._values["shared_worlds"] = old


class SharedWorldTests(unittest.TestCase):
    def setUp(self):
        M.forget_worlds()
        self.table = M.MissionTable.load()

    def tearDown(self):
        M.forget_worlds()

    def test_the_same_mission_gives_the_same_world(self):
        ms = self.table.find('morocco-market', 'SUPPRESSION')
        a = with_switch(True, lambda: M.load_world(ms))
        b = with_switch(True, lambda: M.load_world(ms))
        self.assertIs(a[0], b[0])
        self.assertIs(a[1], b[1])
        self.assertIs(a[0].nav, a[1])

    def test_another_mode_is_another_world(self):
        sup = with_switch(True, lambda: M.load_world(self.table.find('morocco-market', 'SUPPRESSION')))
        dem = with_switch(True, lambda: M.load_world(self.table.find('morocco-market', 'DEMOLITION')))
        self.assertIsNot(sup[0], dem[0])
        self.assertIsNot(sup[1], dem[1])

    def test_only_the_two_last_maps_are_kept(self):
        first = with_switch(True, lambda: M.load_world(self.table.find('morocco-market', 'DEMOLITION')))
        with_switch(True, lambda: M.load_world(self.table.find('poppy-field', 'DEMOLITION')))
        with_switch(True, lambda: M.load_world(self.table.find('poland-winter', 'DEMOLITION')))
        self.assertEqual(len(M._worlds), M.WORLDS_KEPT)
        again = with_switch(True, lambda: M.load_world(self.table.find('morocco-market', 'DEMOLITION')))
        self.assertIsNot(first[0], again[0])          # it had been dropped and was loaded anew

    def test_switch_off_loads_a_copy_each_time(self):
        ms = self.table.find('morocco-market', 'SUPPRESSION')
        a = with_switch(False, lambda: M.load_world(ms))
        b = with_switch(False, lambda: M.load_world(ms))
        self.assertIsNot(a[0], b[0])
        self.assertEqual(len(M._worlds), 0)


if __name__ == '__main__':
    unittest.main()
