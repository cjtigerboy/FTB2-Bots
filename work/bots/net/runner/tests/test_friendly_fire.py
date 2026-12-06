"""Friendly fire off spares team mates (FTB227, runner/friendly.py).

Player report, 2026-11-16: with friendly fire off the player's grenades and explosives killed bot
team mates. Here: the room's rule from the rotation slot (word 1 bit 16), a team mate's frag,
40 mm, claymore, flash, gas and Hit spared with it off, taken with it on; your own flash and gas
spared with it off, your own frag not; an enemy's frag and a thrower of unknown team as before; an unknown room counts as off; the switch off brings back
today's damage.
"""
import os
import struct
import unittest

from ftb2proto.messages import Hit
from runner import bot_runner as R
from runner import friendly as FF
from runner import grenades as GR
from runner import maps as MAPS
from runner.tests.test_replay import HUNT, run_replay
from brain import switches

FF_OFF_WORD1 = 0x000EFE06    # seen live: respawn Off, friendly fire off
FF_ON_WORD1 = 0x000FFF06     # seen live: Captive, friendly fire on


def slot(number, word1):
    raw = struct.pack("<II", (number & 0xFF) | 11 << 8, word1) + bytes(4)
    return MAPS.Slot(number & 0xFF, 11, word1 & 0x1F, (word1 >> 7) & 3, raw)


def room(bot, word1):
    number = bot.match.current().number
    bot.match.lobby = MAPS.LobbyInfo(number, 0, [slot(number, word1)], ["room"])


class SlotTests(unittest.TestCase):
    def test_bit_16_of_the_live_words(self):
        self.assertFalse(FF.slot_friendly_fire(slot(101, FF_OFF_WORD1)))
        self.assertTrue(FF.slot_friendly_fire(slot(101, FF_ON_WORD1)))
        self.assertIsNone(FF.slot_friendly_fire(MAPS.Slot(101, 11, 6, 0)), "no raw bytes: unknown")
        self.assertIsNone(FF.slot_friendly_fire(None))

    def test_the_lobby_record_carries_it(self):
        body = bytearray(MAPS.build_lobby_info([101, 108]))
        struct.pack_into("<I", body, MAPS.LOBBY_SLOTS + 4, FF_ON_WORD1)
        info = MAPS.parse_lobby_info(bytes(body))
        self.assertTrue(FF.slot_friendly_fire(info.slots[0]))
        self.assertFalse(FF.slot_friendly_fire(info.slots[1]))


@unittest.skipUnless(os.path.isfile(HUNT), "live hunt log not present")
class BlastTests(unittest.TestCase):
    def setUp(self):
        self.old = switches._values
        switches._values = dict(switches.DEFAULTS)
        self.bot, _ = run_replay(HUNT, until=100)
        self.bot.phase = 3
        self.bot.reset_t = -99.0
        mine = self.bot.team_mask
        other = 0x40000001 if mine == 0x80000100 else 0x80000100
        self.mate = self.remote(4001, mine)
        self.foe = self.remote(4002, other)
        self.stranger = self.remote(4003, 0)

    def tearDown(self):
        switches._values = self.old

    def remote(self, obj, mask):
        r = R.Remote(obj)
        r.team_mask = mask
        self.bot.remotes[obj] = r
        return obj

    def blast(self, thrower, weapon=GR.FRAG, at=2.0, obj=950):
        b = self.bot
        b.grenades[obj] = {"pos": (b.pos[0] + at, b.pos[1], b.pos[2]), "thrower": thrower, "state": 2,
                           "done": False, "weapon": weapon}
        b.explode(obj)

    def test_switch_default_on(self):
        self.assertTrue(switches.DEFAULTS["friendly_fire_rule"])

    def test_team_mates_frag_spared_with_friendly_fire_off(self):
        room(self.bot, FF_OFF_WORD1)
        self.blast(self.mate)
        self.assertTrue(self.bot.alive)
        self.assertEqual(self.bot.health, 1.0)

    def test_every_explosive_spared(self):
        room(self.bot, FF_OFF_WORD1)
        for i, weapon in enumerate([GR.FRAG, 168, 153, 158] + sorted(GR.PLACED_BLAST)):
            self.blast(self.mate, weapon=weapon, obj=960 + i)
        self.assertEqual(self.bot.health, 1.0)

    def test_unknown_room_counts_as_off(self):
        self.bot.match.lobby = None
        self.blast(self.mate)
        self.assertEqual(self.bot.health, 1.0)

    def test_team_mates_frag_kills_with_friendly_fire_on(self):
        room(self.bot, FF_ON_WORD1)
        self.blast(self.mate)
        self.assertFalse(self.bot.alive)
        self.assertEqual(self.bot.death_killer, self.mate)

    def test_enemy_frag_still_kills(self):
        room(self.bot, FF_OFF_WORD1)
        self.blast(self.foe)
        self.assertFalse(self.bot.alive)

    def test_own_frag_still_hurts(self):
        room(self.bot, FF_OFF_WORD1)
        self.blast(self.bot.obj_base + 2)
        self.assertFalse(self.bot.alive)

    def test_thrower_of_unknown_team_as_before(self):
        room(self.bot, FF_OFF_WORD1)
        self.blast(self.stranger)
        self.assertFalse(self.bot.alive)

    def test_switch_off_brings_back_the_damage(self):
        switches._values = dict(switches.DEFAULTS, friendly_fire_rule=False)
        room(self.bot, FF_OFF_WORD1)
        self.blast(self.mate)
        self.assertFalse(self.bot.alive)

    def test_flash_and_gas_touch_no_one_on_the_side_with_friendly_fire_off(self):
        room(self.bot, FF_OFF_WORD1)
        for i, (thrower, weapon) in enumerate([(self.mate, GR.FLASH), (self.mate, GR.GAS),
                                               (self.bot.obj_base + 2, GR.FLASH), (self.bot.obj_base + 2, GR.GAS)]):
            self.blast(thrower, weapon=weapon, obj=970 + i)
        self.assertLess(self.bot.dazed_until, self.bot.clock())
        self.blast(self.foe, weapon=GR.FLASH, obj=975)
        self.assertGreater(self.bot.dazed_until, self.bot.clock(), "an enemy's flash still blinds")

    def test_flash_of_a_team_mate_or_your_own_with_friendly_fire_on(self):
        room(self.bot, FF_ON_WORD1)
        self.blast(self.mate, weapon=GR.FLASH, obj=980)
        self.assertGreater(self.bot.dazed_until, self.bot.clock())
        self.bot.dazed_until = -1.0
        self.blast(self.bot.obj_base + 2, weapon=GR.GAS, obj=981, at=1.0)
        self.assertGreater(self.bot.dazed_until, self.bot.clock())

    def test_team_mates_hit_spared_with_friendly_fire_off(self):
        room(self.bot, FF_OFF_WORD1)
        self.bot.take_hit(Hit(self.mate, self.bot.obj_base + 2, 0x3A, 6, 200, 0x13))
        self.assertEqual(self.bot.health, 1.0)
        room(self.bot, FF_ON_WORD1)
        self.bot.take_hit(Hit(self.mate, self.bot.obj_base + 2, 0x3A, 6, 200, 0x13))
        self.assertLess(self.bot.health, 1.0)

    def test_enemy_hit_still_counts(self):
        room(self.bot, FF_OFF_WORD1)
        self.bot.take_hit(Hit(self.foe, self.bot.obj_base + 2, 0x3A, 6, 200, 0x13))
        self.assertLess(self.bot.health, 1.0)


if __name__ == "__main__":
    unittest.main()
