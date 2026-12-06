"""FTB368 host_next_spawn: bots keep clear of where the player's game puts him next."""
import json
import os
import random
import tempfile
import unittest

from runner import bot_runner as R
from runner import next_spawn as NEXT
from brain.tests.roles_rig import switched


class NextSpawnTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.file = os.path.join(self.dir.name, "next-spawn.json")
        os.environ["FTB2_NEXT_SPAWN"] = self.file

    def tearDown(self):
        os.environ.pop("FTB2_NEXT_SPAWN", None)
        self.dir.cleanup()

    def write(self, data):
        with open(self.file, "w", encoding="utf-8") as fh:
            json.dump(data, fh)
        st = os.stat(self.file)
        os.utime(self.file, (st.st_atime, st.st_mtime + 1))   # a new mtime each write

    def test_spots_for_this_map(self):
        self.write({"t": 1, "map": "morocco-market", "spots": [
            {"set": 0, "x": 811.2, "z": 1356.8}, {"set": 1, "x": None, "z": None}]})
        with switched(host_next_spawn=True):
            self.assertEqual(NEXT.spots(R.BOTS, "morocco-market"), [(811.2, 0.0, 1356.8)])
            self.assertEqual(NEXT.spots(R.BOTS, "water-rig"), [])
        with switched(host_next_spawn=False):
            self.assertEqual(NEXT.spots(R.BOTS, "morocco-market"), [])

    def test_no_file_or_old_file_nothing(self):
        with switched(host_next_spawn=True):
            self.assertEqual(NEXT.spots(R.BOTS, "morocco-market"), [])
            self.write({"t": 1, "map": "morocco-market", "spots": [{"set": 0, "x": 1.0, "z": 2.0}]})
            self.assertEqual(NEXT.spots(R.BOTS, "morocco-market", now=os.stat(self.file).st_mtime + 2000), [])

    def test_free_spawn_keeps_off_his_next_spot(self):
        spots = [{"x": 800.0 + 10 * i, "y": 0.0, "z": 1356.8, "group": 0, "slot": i + 2, "alt": 0} for i in range(6)]
        his = (spots[2]["x"], 0.0, spots[2]["z"])
        for seed in range(30):
            s = R.free_spawn(spots, spots[0], [his], random.Random(seed))
            self.assertGreaterEqual(abs(s["x"] - his[0]), 12.0)


if __name__ == "__main__":
    unittest.main()
