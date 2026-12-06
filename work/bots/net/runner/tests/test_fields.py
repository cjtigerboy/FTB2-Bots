"""SealState fields as FTB2's sender fills them (FTB042 cross-check): gun in the hands (8),
fire mode (32), unit id (9), character CRC (3), body state record counter and reload bits (36,
no state 13 on reload), turn stick scale (19), scoreboard (12-17) and the knock-down push."""
import os
import struct
import unittest
import zlib

from ftb2proto import client as C
from ftb2proto.frames import parse_frame
from ftb2proto.messages import parse_messages, build_field_update
from runner import soldier_wire as SW
from runner import bot_runner as R
from runner.tests.test_replay import run_replay, HUNT
from brain.interface import Vec3


def sent_fields(bot, start=0):
    """[(channel, [(field, value) ...])] of the bot's SealState FieldUpdates/ObjectUpdates."""
    out = []
    for _, d in bot.psp.pdp.sent[start:]:
        f = parse_frame(d)
        payloads = [f.payload] if f.channel == 'unreliable' else [b.payload for b in f.blocks]
        for p in payloads:
            for m in parse_messages(p):
                if m.name in ('FieldUpdate', 'ObjectUpdate') and m.decoded and m.decoded.cls == 0:
                    out.append((f.channel, m.name, list(m.decoded.fields)))
    return out


class WireValueTests(unittest.TestCase):
    def test_fire_modes(self):
        self.assertEqual(SW.fire_mode('AK_47'), 8)
        self.assertEqual(SW.fire_mode('M16A2'), 4)
        self.assertEqual(SW.fire_mode('M4A1'), 8)
        self.assertEqual(SW.fire_mode('SCAR_H'), 2)     # default order: 3-burst, 2-burst, auto, single
        self.assertEqual(SW.fire_mode('HK5'), 4)
        self.assertEqual(SW.item_id('M4A1'), 54)
        self.assertEqual(SW.item_id('AK_47'), 58)

    def test_record_counter_mod4_and_reload_bits(self):
        r = SW.Record()
        flags = [r.make(1)[2] for _ in range(6)]
        self.assertEqual(flags, [1, 2, 3, 0, 1, 2])
        r.reloading, r.variant = True, 1
        b = r.make(2)
        self.assertEqual((b[0], b[2] & 3, b[2] & 4, b[2] & 8), (2, 3, 4, 8))
        r.reloading = False
        self.assertEqual(r.make(1)[2] & 0xC, 0, 'variant only while reloading')

    def test_character_crc_and_unit_id(self):
        for t, name in enumerate(C.CHARACTER_TYPES):
            look = struct.pack('<H', t) + bytes(16)
            self.assertEqual(C.character_crc(look) & 0xFFFFFFFF, zlib.crc32(name.encode()))
        self.assertEqual(C.character_crc(bytes(18)), C.TEAM_SOLDIER[0x40000001]['id_word'])
        self.assertEqual(C.character_crc(C.MERC_LOOK), C.TEAM_SOLDIER[0x80000100]['id_word'])
        self.assertEqual((C.unit_id(4), C.unit_id(102)), (36, 134))

    def test_knockdown_direction(self):
        me = Vec3(0, 0, 0)
        yaw = 0.0                                   # facing +x
        front = SW.knockdown_arg(me, yaw, Vec3(10, 0, 0))
        behind = SW.knockdown_arg(me, yaw, Vec3(-10, 0, 0))
        self.assertEqual(front & 3, 2)
        self.assertEqual(behind & 3, 1)
        self.assertEqual(front >> 2, 32)            # straight on: lateral angle 0
        side = SW.knockdown_arg(me, yaw, Vec3(10, 10, 0)) >> 2
        self.assertNotEqual(side, 32)
        self.assertTrue(0 <= side <= 63)

    def test_death_codes_by_animation_index(self):
        import random
        rng = random.Random(3)
        want = {(0, 'crouch'): range(0, 4), (0, 'stand'): range(8, 11), (0, 'prone'): range(16, 19),
                (3, 'crouch'): range(72, 79), (3, 'stand'): range(80, 84), (3, 'prone'): range(88, 90),
                (4, 'crouch'): range(72, 79), (4, 'stand'): range(80, 84), (4, 'prone'): range(88, 90)}
        for (part, stance), codes in want.items():
            got = {R.death_index(0 if part == 0 else 3, stance, rng) for _ in range(200)}
            self.assertEqual(got, set(codes), (part, stance))
        self.assertEqual([SW.anim_index(s) for s in ('crouch', 'stand', 'prone')], [0, 1, 2])
        self.assertEqual(set(SW.BLAST_DEATH_CODES), {148, 149})

    def test_score(self):
        s = SW.Score()
        s.kill()
        s.death()
        s.new_round()
        s.kill()
        self.assertEqual(dict(s.fields()), {12: 0, 13: 1, 14: 2, 15: 1, 16: 2, 17: 4})


@unittest.skipUnless(os.path.isfile(HUNT), 'live hunt log not present')
class BotFieldTests(unittest.TestCase):
    def test_spawn_object_fields(self):
        bot, _ = run_replay(HUNT, until=100)
        objs = [f for c, n, f in sent_fields(bot) if n == 'ObjectUpdate']
        self.assertTrue(objs)
        f = dict(objs[0])
        self.assertEqual(f[8], SW.item_id(bot.ident.loadout.primary))
        self.assertEqual(f[32], SW.fire_mode(bot.ident.loadout.primary))
        self.assertEqual(f[9], bot.obj_base + 2 + 32)
        self.assertEqual(f[3], C.character_crc(bytes(f[35])))
        self.assertEqual(bytes(f[36]), SW.SPAWN_RECORD, 'spawn record as the real clients sent it')

    def test_whole_life_has_no_state_13_and_records_spaced(self):
        bot, sent = run_replay(HUNT)
        recs = [(c, dict(f)[36]) for c, n, f in sent_fields(bot) if 36 in dict(f)]
        self.assertTrue(recs)
        self.assertNotIn(SW.FALLING, [bytes(r)[0] for c, r in recs])
        for c, n, f in sent_fields(bot):
            d = dict(f)
            if 19 in d:
                self.assertLessEqual(abs(d[19]), 37)       # /31 scale; the real client sent -37
            if n == 'FieldUpdate' and 32 in d:
                # the fire mode of the gun in the hands (the bot may switch to its secondary)
                modes = {0} | {g[2] for g in bot.guns.values()}
                self.assertIn(d[32], modes, 'field 32 is the fire mode')

    def test_reload_sets_bit2_on_stance_state(self):
        bot, _ = run_replay(HUNT, until=100)
        n = len(bot.psp.pdp.sent)
        t = bot.clock() + 1.0
        bot.trigger.reload_until = t + 2.0
        bot.send_state(t)
        bot.send_state(t + 3.0)
        recs = []
        for c, nm, f in sent_fields(bot, n):          # host and peer copies of one record
            if 36 in dict(f) and bytes(dict(f)[36]) not in recs:
                recs.append(bytes(dict(f)[36]))
        self.assertEqual(len(recs), 2, recs)
        self.assertEqual(recs[0][0], SW.STANCE_STATE[bot.stance])
        self.assertTrue(recs[0][2] & 4)
        self.assertFalse(recs[1][2] & 4)
        self.assertEqual(recs[0][2] & 3, recs[1][2] & 3, 'reload toggles bit 2 without a counter step')

    def test_hit_part_shares(self):
        bot, _ = run_replay(HUNT, until=100)
        bot.aim_err0 = 0.0
        bot.stance = 'stand'
        bot.move = Vec3()
        parts = [bot.hit_part(None, 20.0) & 0x0F for _ in range(4000)]
        head = parts.count(0) / 4000.0
        limb = sum(parts.count(p) for p in (1, 2, 4, 5)) / 4000.0
        self.assertAlmostEqual(head, 0.18 * 1.1 * R.HEAD_SCALE, delta=0.02)
        self.assertAlmostEqual(limb, 0.15 * 1.3, delta=0.03)
        bot.move = Vec3(1.0, 0.0, 0.0)
        self.assertEqual({bot.hit_part(None, 20.0) for _ in range(500)}, {0x13}, 'moving shooter: torso only')
        bot.move = Vec3()
        bot.aim_err0, bot.spotted_t = 0.3, bot.clock()
        self.assertNotIn(0x10, {bot.hit_part(None, 20.0) for _ in range(500)}, 'no head with an unsettled aim')

    def test_gunfire_and_teammate_down_events(self):
        from brain.interface import EventKind
        bot, _ = run_replay(HUNT, until=100)
        mate = bot.team_mask
        bot.on_message('reliable', parse_messages(C.seal_object(9, 902, (bot.pos[0] + 200, bot.pos[1], bot.pos[2]), mate))[0])
        bot.events = []
        bot.on_message('unreliable', parse_messages(build_field_update(0, 902, [(33, 5)]))[0])
        bot.on_message('unreliable', parse_messages(build_field_update(0, 902, [(33, 6)]))[0])
        self.assertIn(EventKind.SHOT_HEARD, [e.kind for e in bot.events])
        bot.on_message('reliable', parse_messages(build_field_update(0, 902, [(30, 2)]))[0])
        self.assertIn(EventKind.TEAMMATE_DOWN, [e.kind for e in bot.events])

    def test_long_fight_fires_several_magazines(self):
        from runner.tests.test_mesh import MeshTests
        net, bots, clock = MeshTests('test_each_learns_the_others').make_room()
        for b in bots:
            b.stats = {}
            # a bot holding the trigger the whole minute (the magazine has to refill)
            orig = b.decide

            def decide(it, now, b=b, orig=orig):
                orig(it, now)
                b.wants_fire = True
            b.decide = decide
            for g in b.guns.values():
                g[3].max_m = 1e4                 # this test is about the magazine, not the range gate
            b.sight_to_fire = lambda now: True   # nor the wall rules (the room's bots are not in sight)
        t0 = clock[0]
        while clock[0] - t0 < 60:
            clock[0] += 0.02
            for b in bots:
                b.walk(clock[0])
            net.pump()
        fired = max(b.stats.get('rounds', 0) for b in bots)
        mag = max(b.trigger.mag_size for b in bots)
        self.assertGreater(fired, 2 * mag, 'a bot in a long fight must reload and keep firing')

    def test_secondary_switch_and_back(self):
        bot, _ = run_replay(HUNT, until=100)
        if 'secondary' not in bot.guns:
            self.skipTest('no secondary in this loadout')
        n = len(bot.psp.pdp.sent)
        t = bot.clock() + 1.0
        bot.trigger.mag = 0
        bot.spotted, bot.target_distance = 999, (lambda: 9.0)
        bot.maybe_switch(t)
        sec = bot.guns['secondary']
        self.assertEqual((bot.slot, bot.item, bot.mode, bot.weapon_name), ('secondary', sec[1], sec[2], sec[0]))
        items = [dict(f).get(8) for c, nm, f in sent_fields(bot, n) if 8 in dict(f)]
        self.assertIn(sec[1], items)
        bot.spotted, bot.lost_t = None, t
        bot.maybe_switch(t + 4.0)
        self.assertEqual(bot.slot, 'primary')
        self.assertEqual(bot.item, SW.item_id(bot.ident.loadout.primary))

    def test_body_settles_like_a_real_one(self):
        """A running soldier shot dead keeps sending its body position for about 2.5 s, easing
        out to rest about 12 units along its last motion (real client), then nothing."""
        from ftb2proto.messages import Hit
        bot, _ = run_replay(HUNT, until=100)
        t = bot.clock()
        bot.speed, bot.stick = 58.0, (127, 0)
        start = bot.pos
        n = len(bot.psp.pdp.sent)
        for _ in range(20):
            bot.take_hit(Hit(4, bot.obj_base + 2, 0x3A, 6, 200, 0x13))
        times = []
        for i in range(400):
            bot.walk(t + 0.01 * i)
            for _, d in bot.psp.pdp.sent[n:]:
                pass
        pts = []
        for _, d in bot.psp.pdp.sent[n:]:
            f = parse_frame(d)
            if f.channel == 'unreliable':
                for m in parse_messages(f.payload):
                    if m.name == 'FieldUpdate' and m.decoded.cls == 0 and set(dict(m.decoded.fields)) == {0, 2}:
                        pts.append(dict(m.decoded.fields))
        if bot.settle is None and len(pts) <= 5:
            self.skipTest('the body met a wall at this spot (%d updates)' % len(pts))
        self.assertGreater(len(pts), 5)
        last = pts[-1]
        moved = ((last[0] - start[0]) ** 2 + (last[2] - start[2]) ** 2) ** 0.5
        self.assertLess(moved, 15.0)
        self.assertIsNone(bot.settle, 'settled and stopped')

    def test_kill_credit_once_and_not_for_teammates(self):
        bot, _ = run_replay(HUNT, until=100)
        seal = bot.obj_base + 2
        enemy_mask = 0x40000001 if bot.team_mask == 0x80000100 else 0x80000100

        def victim(obj, mask):
            bot.on_message('reliable', parse_messages(C.seal_object(9, obj, (0.0, 0.0, 0.0), mask))[0])
            m = parse_messages(build_field_update(0, obj, [(30, 2), (31, 58), (10, seal)]))[0]
            bot.on_message('reliable', m)
            bot.on_message('reliable', m)

        victim(902, enemy_mask)
        self.assertEqual(bot.score.game[1:], [1, 2])
        victim(1002, bot.team_mask)
        self.assertEqual(bot.score.game[1:], [1, 2])
        # the enemy respawns and dies again: a second kill
        bot.on_message('reliable', parse_messages(build_field_update(0, 902, [(10, 65535), (30, 1), (31, 255)]))[0])
        bot.on_message('reliable', parse_messages(build_field_update(0, 902, [(30, 2), (31, 58), (10, seal)]))[0])
        self.assertEqual(bot.score.game[1:], [2, 4])


if __name__ == '__main__':
    unittest.main()
