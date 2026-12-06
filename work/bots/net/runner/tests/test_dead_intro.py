"""FTB249 guards: a dead bot introduces its soldier to a newcomer dead (switch dead_intro).

Rig card, Market Day, respawn Off, 2026-11-17 (run-20261117-082044): a bot that had died sent each
late joiner its full soldier with field 30 = 1 (live) at the death spot and only then the dead
fields; seven joiner views saw it standing there.

* introduced while dead: the full soldier itself carries the dead flag, life 2 (3 once DEAD_TO_SPECTATE has passed), no item, and the
  dead fields follow as before; no record to the newcomer says life 1;
* introduced while alive: life 1 and no dead fields, as before;
* switch off: the old order (live object, then the dead fields).
"""
import os
import unittest

from runner import bot_runner as R
from runner import soldier_wire as SW
from runner.tests.test_replay import HUNT, run_replay
from runner.tests.test_revive import step
from ftb2proto.messages import parse_messages
from brain import switches

NEW = b'\x02\x11\x22\x33\x44\x55'


@unittest.skipUnless(os.path.isfile(HUNT), 'live hunt log not present')
class DeadIntroTests(unittest.TestCase):
    def setUp(self):
        self.old = switches._values
        switches._values = dict(switches.DEFAULTS, dead_intro=True)
        self.bot, self.sent = run_replay(HUNT, until=200)
        self.bot.phase = 3
        self.seal = self.bot.obj_base + 2

    def tearDown(self):
        switches._values = self.old

    def intro(self):
        msgs = []
        orig = self.bot.link.send_to
        self.bot.link.send_to = lambda mac, ms, *a, **k: msgs.extend(ms)
        try:
            self.bot.introduce(NEW)
        finally:
            self.bot.link.send_to = orig
        out = []
        for raw in msgs:
            for m in parse_messages(raw):
                if getattr(m.decoded, 'cls', None) == 0 and getattr(m.decoded, 'obj', None) == self.seal:
                    out.append((m.name, dict(m.decoded.fields)))
        return out

    def test_dead_in_the_object_itself(self):
        self.bot.die(1102, weapon=58)
        step(self.bot, 1.0)
        got = self.intro()
        objs = [f for n, f in got if n == 'ObjectUpdate']
        self.assertEqual(len(objs), 1)
        self.assertEqual(objs[0][30], 2)
        self.assertEqual(objs[0][6], SW.DEAD_FLAG)
        self.assertEqual(objs[0][8], SW.NOTHING)
        self.assertFalse([f for n, f in got if f.get(30) == 1])
        self.assertTrue([f for n, f in got if n == 'FieldUpdate' and f.get(30) == 2])

    def test_long_dead_is_introduced_gone(self):
        """Past DEAD_TO_SPECTATE the others hold net life 3; a newcomer gets 3 too, not 2
        (rig run-20261117-105302: newcomers kept 2 until the respawn)."""
        self.bot.die(1102, weapon=58)
        step(self.bot, 4.0)
        got = self.intro()
        objs = [f for n, f in got if n == 'ObjectUpdate']
        self.assertEqual(objs[0][30], 3)
        self.assertFalse([f for n, f in got if f.get(30) in (1, 2)])

    def test_alive_as_before(self):
        got = self.intro()
        objs = [f for n, f in got if n == 'ObjectUpdate']
        self.assertEqual(len(objs), 1)
        self.assertEqual(objs[0][30], 1)
        self.assertFalse([f for n, f in got if f.get(30) == 2])

    def test_switch_off(self):
        switches._values['dead_intro'] = False
        self.bot.die(1102, weapon=58)
        step(self.bot, 1.0)
        got = self.intro()
        self.assertEqual([f[30] for n, f in got if 30 in f], [1, 2])


if __name__ == '__main__':
    unittest.main()
