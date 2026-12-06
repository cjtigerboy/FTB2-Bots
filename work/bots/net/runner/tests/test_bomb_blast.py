"""FTB369 bomb_blast: the Demolition bomb going off kills bots near it, both sides."""
import os
import unittest

from runner import bot_runner as R
from runner import objectives as OBJ
from runner.tests.test_replay import HUNT, run_replay
from brain import switches


@unittest.skipUnless(os.path.isfile(HUNT), "live hunt log not present")
class BombBlastTests(unittest.TestCase):
    def setUp(self):
        self.old = switches._values
        switches._values = dict(switches.DEFAULTS)
        self.bot, _ = run_replay(HUNT, until=100)
        self.bot.phase = 3
        self.bot.world.line_of_sight = lambda a, b: True
        self.bot.world.mesh = None

    def tearDown(self):
        switches._values = self.old

    def blow(self, dx):
        x, y, z = self.bot.pos
        self.bot.demo.state = OBJ.PLANTED
        self.bot.demo.on_bomb_state({0: (x + dx, y, z), 1: OBJ.EXPLODED}, self.bot.clock())
        self.bot.bomb_blast()

    def test_near_the_bomb_dies(self):
        self.blow(50.0)                              # 5 m
        self.assertFalse(self.bot.alive)

    def test_outside_15_m_lives(self):
        self.blow(160.0)
        self.assertTrue(self.bot.alive)

    def test_switch_off_as_before(self):
        switches._values = dict(switches.DEFAULTS, bomb_blast=False)
        self.blow(10.0)
        self.assertTrue(self.bot.alive)

    def test_the_wire_path_calls_it(self):
        called = []
        self.bot.bomb_blast = lambda: called.append(1)
        was = self.bot.demo.state
        self.bot.demo.state = OBJ.PLANTED
        import types
        m = types.SimpleNamespace(name="FieldUpdate", decoded=types.SimpleNamespace(cls=5, obj=0, fields=[(1, OBJ.EXPLODED)]), body=b"", src=None)
        self.bot.on_message(0, m)
        self.assertEqual(called, [1])


if __name__ == "__main__":
    unittest.main()
