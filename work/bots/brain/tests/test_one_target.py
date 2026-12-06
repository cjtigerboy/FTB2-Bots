"""FTB536 one_target."""
import types
import unittest

from brain import one_target as OT
from brain.tests.roles_rig import switched


def ctx(contacts, fight=None):
    return types.SimpleNamespace(fight_target=fight, perception=types.SimpleNamespace(contacts=contacts))


def c(pid, noticed=True, visible=True):
    return types.SimpleNamespace(player_id=pid, noticed=noticed, visible=visible)


class OneTargetTests(unittest.TestCase):
    def test_the_gun_target_wins(self):
        a, b = c(1), c(2)
        with switched(one_target=True):
            self.assertIs(OT.pick(ctx({1: a, 2: b}, fight=2), a), b)
            self.assertIs(OT.pick(ctx({1: a, 2: b}, fight=None), a), a)
            self.assertIs(OT.pick(ctx({1: a}, fight=2), a), a)                       # brain has not placed him
            self.assertIs(OT.pick(ctx({1: a, 2: c(2, visible=False)}, fight=2), a), a)
            self.assertIs(OT.pick(ctx({2: b}, fight=2), None), b)
        with switched(one_target=False):
            self.assertIs(OT.pick(ctx({1: a, 2: b}, fight=2), a), a)


if __name__ == "__main__":
    unittest.main()
