"""FTB535 fight_sight."""
import types
import unittest

from runner import bot_runner as R  # noqa: F401  (puts the brain on the path)
from runner import fight_sight as FS
from brain.tests.roles_rig import switched


def setup(noticed=True, visible=True, contact=True, hit_t=-99.0, spotted=None):
    c = types.SimpleNamespace(noticed=noticed, visible=visible)
    per = types.SimpleNamespace(contacts={7: c} if contact else {})
    bot = types.SimpleNamespace(brain=types.SimpleNamespace(perception=per), spotted=spotted)
    r = types.SimpleNamespace(obj=7, hit_us_t=hit_t)
    return bot, r


class FightSightTests(unittest.TestCase):
    def test_only_noticed_men_are_new_targets(self):
        with switched(fight_sight=True):
            self.assertTrue(FS.takes(*setup(), 10.0))
            self.assertFalse(FS.takes(*setup(noticed=False), 10.0))     # still reacting / in grass
            self.assertFalse(FS.takes(*setup(visible=False), 10.0))     # behind him, out of the cone
            self.assertFalse(FS.takes(*setup(contact=False), 10.0))     # never seen by the brain

    def test_a_shooter_or_the_man_fought_stays_takeable(self):
        with switched(fight_sight=True):
            self.assertTrue(FS.takes(*setup(contact=False, hit_t=9.0), 10.0))
            self.assertTrue(FS.takes(*setup(contact=False, spotted=7), 10.0))
            bot, r = setup(contact=False)
            bot.brain = None
            self.assertTrue(FS.takes(bot, r, 10.0))

    def test_reaction_not_stacked(self):
        with switched(fight_sight=True):
            self.assertEqual(FS.react_scale(*setup()), FS.REACT_K)
            self.assertEqual(FS.react_scale(*setup(contact=False)), 1.0)
        with switched(fight_sight=False):
            self.assertTrue(FS.takes(*setup(contact=False), 10.0))
            self.assertEqual(FS.react_scale(*setup()), 1.0)


if __name__ == "__main__":
    unittest.main()
