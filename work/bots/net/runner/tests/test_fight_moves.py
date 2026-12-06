"""FTB534 fight_moves_keep."""
import types
import unittest

from runner import bot_runner as R  # noqa: F401  (puts the brain on the path)
from runner import fight_moves as FM
from brain.tests.roles_rig import switched


def it(state="engage", note="fighting"):
    return types.SimpleNamespace(state=state, note=note)


class FightMovesTests(unittest.TestCase):
    def test_ways_out_keep_the_brains_sticks(self):
        with switched(fight_moves_keep=True):
            for note in FM.KEEP_NOTES:
                self.assertTrue(FM.keeps(it(note=note), -127, 0), note)
            self.assertTrue(FM.keeps(it(state="objective", note="run it in"), 127, 0))

    def test_plain_fights_still_get_the_spells(self):
        with switched(fight_moves_keep=True):
            self.assertFalse(FM.keeps(it(), 127, 0))
            self.assertFalse(FM.keeps(it(note="backing off"), 0, 0))      # nowhere to go: spells
        with switched(fight_moves_keep=False):
            self.assertFalse(FM.keeps(it(note="backing off"), -127, 0))


if __name__ == "__main__":
    unittest.main()
