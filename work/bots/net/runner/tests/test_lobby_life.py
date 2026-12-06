"""FTB486 lobby_life on the runner: a kit picked back in the lobby goes on at the next game's first spawn."""
import os
import unittest

from runner import bot_runner as R  # noqa: F401  (puts the brain on the path)
from runner import kit_change as KITS
from runner.tests import duel_harness as D
from brain.tests.roles_rig import switched


@unittest.skipUnless(os.path.isfile(D.HUNT), 'live hunt log not present')
class LobbyKitTests(unittest.TestCase):
    def setUp(self):
        self.bot = D.spawned_bot(3, 0.5)

    def tearDown(self):
        D.switches._values = None

    def games(self, n):
        picks = 0
        for _ in range(n):
            KITS.new_game(self.bot)
            pending = self.bot.lobby_life.pending
            picks += pending
            old = self.bot.ident.loadout.primary
            changed = KITS.at_spawn(self.bot)
            self.assertEqual(changed, pending)
            if changed:
                self.assertNotEqual(self.bot.ident.loadout.primary, old)
                self.assertEqual(self.bot.item, R.SW.item_id(self.bot.ident.loadout.primary, default=58))
                self.assertIs(self.bot.guns["primary"][3], self.bot.trigger)
            self.assertFalse(self.bot.lobby_life.pending)
        return picks

    def test_some_games_bring_another_kit(self):
        with switched(lobby_life=True):
            picks = self.games(60)
        self.assertTrue(3 <= picks <= 20, picks)

    def test_goes_on_at_the_next_round_start(self):
        bot = self.bot
        with switched(lobby_life=True):
            KITS.new_game(bot)
            bot.lobby_life.pending = True
            old, old_bytes = bot.ident.loadout.primary, bot.loadout_bytes
            bot.round_reset()
        self.assertNotEqual(bot.ident.loadout.primary, old)
        self.assertNotEqual(bot.loadout_bytes, old_bytes)
        self.assertFalse(bot.lobby_life.pending)

    def test_switch_off(self):
        bot = self.bot
        old = bot.ident.loadout.primary
        with switched(lobby_life=False):
            for _ in range(40):
                KITS.new_game(bot)
                bot.round_reset()
        self.assertIsNone(getattr(bot, "lobby_life", None))
        self.assertEqual(bot.ident.loadout.primary, old)


if __name__ == "__main__":
    unittest.main()
