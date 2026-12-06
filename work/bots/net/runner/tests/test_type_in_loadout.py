"""FTB256 guards: SealState field 34 bytes 8-9 name the look's character type (switch type_in_loadout).

Player report, 2026-11-17: "i swear I shot a female bot a few times and her hit noises were male".
The host builds a remote soldier's type from look[0] (field 35) once, at creation; every respawn
re-creates it from field 34 bytes 8-9 (u16, the type's index in the CHAR chunk). Bots sent the
captured template's 2 (seal_heavy_mp) / 5 (terr_light_mp), so after the first death every bot
had the team default's voice (memory probe, 982fbf1 Market Day: all parents 2 or 5).
* each look[0] maps to its type index; the captured soldiers' bytes are what the rule gives;
* the weapon bytes (0-7) and bytes 10-11 are kept;
* a bot's field 34 follows its own look, and again after its look is replaced;
* switch off: the template bytes as before.
"""
import os
import unittest

from ftb2proto import client as C
from runner import kit
from runner.tests import test_replay as T
from brain import switches


class TypeBytesTests(unittest.TestCase):
    def test_each_look_names_its_type(self):
        want = {0: 2, 1: 1, 2: 3, 3: 4, 4: 5, 5: 6, 6: 8, 7: 7}
        for look0, idx in want.items():
            look = bytes((look0,)) + bytes(17)
            out = kit.with_type(C.MERC_LOADOUT, look)
            self.assertEqual(int.from_bytes(out[8:10], "little"), idx, look0)
            self.assertEqual(out[:8], C.MERC_LOADOUT[:8])
            self.assertEqual(out[10:], C.MERC_LOADOUT[10:])
        self.assertEqual(len(kit.with_type(C.SEAL_LOADOUT, C.SEAL_LOOK)), 12)

    def test_the_captured_soldiers_agree(self):
        self.assertEqual(kit.with_type(C.SEAL_LOADOUT, C.SEAL_LOOK), C.SEAL_LOADOUT)
        self.assertEqual(kit.with_type(C.MERC_LOADOUT, C.MERC_LOOK), C.MERC_LOADOUT)

    def test_an_unknown_look_leaves_the_bytes(self):
        self.assertEqual(kit.with_type(C.MERC_LOADOUT, bytes((9,)) + bytes(17)), C.MERC_LOADOUT)
        self.assertEqual(kit.with_type(C.MERC_LOADOUT, b""), C.MERC_LOADOUT)


@unittest.skipUnless(os.path.isfile(T.HUNT), 'live hunt log not present')
class BotTypeTests(unittest.TestCase):
    def tearDown(self):
        switches._values = None

    def test_a_bot_sends_its_own_type(self):
        bot, _ = T.run_replay(T.HUNT, until=5)
        idx = kit.TYPE_INDEX[bot.look_bytes[0]]
        self.assertEqual(int.from_bytes(bot.loadout_bytes[8:10], "little"), idx)
        bot.look_bytes = bytes((6,)) + bytes(17)            # terr_female, as a set look would be
        bot.type_loadout()
        self.assertEqual(int.from_bytes(bot.loadout_bytes[8:10], "little"), 8)
        self.assertEqual(kit.table().decode(bot.loadout_bytes)['primary'], bot.ident.loadout.primary)

    def test_switch_off_sends_the_template(self):
        switches._values = dict(switches.DEFAULTS, type_in_loadout=False)
        bot, _ = T.run_replay(T.HUNT, until=5)
        self.assertIn(bot.loadout_bytes[8], (2, 5))
        bot.look_bytes = bytes((6,)) + bytes(17)
        bot.type_loadout()
        self.assertIn(bot.loadout_bytes[8], (2, 5))


if __name__ == "__main__":
    unittest.main()
