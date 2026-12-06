"""FTB372 test_patrol: a named bot walks to the next point, turns round at it, never fires."""
import json
import os
import tempfile
import unittest
from types import SimpleNamespace

from runner import bot_runner as R
from runner import test_patrol as TP


class PatrolTests(unittest.TestCase):
    def setUp(self):
        fd, self.path = tempfile.mkstemp(suffix=".json")
        with os.fdopen(fd, "w") as f:
            json.dump({"map_id": 4, "bots": ["walker"], "points": [[0, 0, 0], [200, 0, 0]]}, f)
        self.old = os.environ.get("FTB2_TEST_PATROL")
        os.environ["FTB2_TEST_PATROL"] = self.path

    def tearDown(self):
        os.remove(self.path)
        if self.old is None:
            os.environ.pop("FTB2_TEST_PATROL", None)
        else:
            os.environ["FTB2_TEST_PATROL"] = self.old

    def bot(self, name, pos):
        b = SimpleNamespace(ident=SimpleNamespace(name=name), pos=pos)
        b.vec = lambda x, y, z: R.HuntBot.vec(b, x, y, z)
        return b

    def test_walks_and_turns(self):
        b = self.bot("walker", (100.0, 0.0, 0.0))
        a = TP.intent(b, 4)
        self.assertFalse(a.fire)
        self.assertIsNone(a.lock_target)
        b.pos = (5.0, 0.0, 0.0)                  # at point 0: next is point 1
        c = TP.intent(b, 4)
        self.assertEqual(b.patrol_i, 1)
        self.assertLess(a.move.x * c.move.x + a.move.y * c.move.y, 0)    # turned round

    def test_others_untouched(self):
        self.assertIsNone(TP.intent(self.bot("other", (0.0, 0.0, 0.0)), 4))
        self.assertIsNone(TP.intent(self.bot("walker", (0.0, 0.0, 0.0)), 5))


if __name__ == "__main__":
    unittest.main()
