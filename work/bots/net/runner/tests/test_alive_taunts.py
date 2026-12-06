"""FTB265 guards: a kill credited while the bot is dead starts no kill taunt (switch alive_taunts).

Player report, 2026-11-17: "if Im dead and I get a martydom grenade kill i shouldnt be able to hear
or do a taunt, same for bots, if youre dead shouldnt be able to taunt". The voice box already drops
a taunt that falls due while dead; a kill credited while dead queued one that a revive or a
respawn within the delay could still let out.
"""
import os
import unittest

from runner import bot_runner as R
from runner.tests import test_replay as T
from brain import switches


@unittest.skipUnless(os.path.isfile(T.HUNT), 'live hunt log not present')
class AliveTauntTests(unittest.TestCase):
    def tearDown(self):
        switches._values = None

    def dead_kill(self, on):
        switches._values = dict(switches.DEFAULTS, alive_taunts=on)
        bot, _ = T.run_replay(T.HUNT, until=100)
        bot.link.send_reliable = lambda *a, **k: None
        bot.link.send_unreliable = lambda *a, **k: None
        enemy = next(r for r in bot.remotes.values() if r.team_mask and bot.enemy(r))
        bot.die(enemy.obj, weapon=58)
        called = []
        bot.voice.kill = lambda *a, **k: called.append(a)
        enemy.killer, enemy.kill_weapon, enemy.life, enemy.credited = bot.obj_base + 2, 0x30, 2, False
        bot.credit_kill(enemy)
        return bot, called, enemy

    def test_a_kill_while_dead_counts_but_starts_no_taunt(self):
        bot, called, enemy = self.dead_kill(True)
        self.assertTrue(enemy.credited)
        self.assertEqual(called, [])

    def test_switch_off_as_before(self):
        bot, called, enemy = self.dead_kill(False)
        self.assertEqual(len(called), 1)


if __name__ == "__main__":
    unittest.main()
