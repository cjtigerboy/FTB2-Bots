"""Hand grenades (runner/grenades.py) against the real client's throw
(capture play-20261116-022802, three M67s at 592.8-595.5 s)."""
import math
import os
import struct
import unittest

from ftb2proto import client as C
from ftb2proto.frames import parse_frame
from ftb2proto.messages import parse_messages
from runner import grenades as GR
from runner.tests.test_replay import run_replay, HUNT

CAPTURED = bytes.fromhex(
    "43500004010300000226010067000000fdee0000000000004b50726f6a656374696c654f626a6500"
    "b80e4743784d35c01857a2c398bf0fc3fdc49042e3015e43016600")


class GrenadeMathTests(unittest.TestCase):
    def test_object_matches_capture(self):
        m = parse_messages(CAPTURED)[0]
        d = m.decoded
        f = dict(d.fields)
        mine = C.grenade_object(1, 103, f[0], f[1], 102, w0c=0xEEFD)
        self.assertEqual(mine, CAPTURED)

    def test_arc_lands_on_target(self):
        start, target = (0.0, 15.0, 0.0), (180.0, 0.0, 120.0)
        for lob in (False, True):
            v = GR.launch_velocity(start, target, 275.0, lob)
            g = GR.Grenade(200, start, v, target[1], 0.0)
            while g.bounces == 0 and g.t < 10:
                g.step(g.t + 0.02)
            self.assertLess(math.hypot(g.pos[0] - target[0], g.pos[2] - target[2]), 8.0, lob)
        self.assertIsNone(GR.launch_velocity(start, (5000.0, 0.0, 0.0), 275.0))

    def test_captured_flight_matches_gravity(self):
        # captured: vy 72.385 -> 62.182 between updates 0.091 s apart: g about 100-110
        v0, v1, dt = 72.385, 62.182, 592.88 - 592.789
        self.assertAlmostEqual((v0 - v1) / dt, GR.G, delta=20.0)


@unittest.skipUnless(os.path.isfile(HUNT), 'live hunt log not present')
class ThrowSequenceTests(unittest.TestCase):
    def test_throw_sequence(self):
        bot, _ = run_replay(HUNT, until=100)
        bot.thrower.count = 1
        n = len(bot.psp.pdp.sent)
        t = bot.clock()
        target = (bot.pos[0] + 150.0, bot.pos[1], bot.pos[2] + 50.0)
        self.assertTrue(bot.thrower.start(t, target))
        for i in range(600):
            bot.thrower.tick(t + 0.01 * i)
        seq = []
        for _, d in bot.psp.pdp.sent[n:]:
            f = parse_frame(d)
            payloads = [f.payload] if f.channel == 'unreliable' else [b.payload for b in f.blocks]
            for p in payloads:
                for m in parse_messages(p):
                    dd = m.decoded
                    if m.name == 'FieldUpdate' and dd.cls == 0 and 8 in dict(dd.fields):
                        seq.append(('item', dict(dd.fields)[8], dict(dd.fields).get(32)))
                    elif m.name == 'ObjectUpdate' and dd.cls == 3:
                        seq.append(('create', dd.obj, dict(dd.fields)[3]))
                    elif m.name == 'FieldUpdate' and dd.cls == 3 and 2 in dict(dd.fields):
                        seq.append(('detonate', dd.obj))
                    elif m.name == 'DeleteNetObject':
                        seq.append(('delete', struct.unpack_from('<H', m.body)[0]))
        kinds = [s[0] for s in seq]
        self.assertEqual(seq[0], ('item', 121, 1))
        self.assertIn('create', kinds)
        create = next(s for s in seq if s[0] == 'create')
        self.assertTrue(bot.obj_base + 3 <= create[1] < bot.obj_base + 100)
        self.assertEqual(create[2], bot.obj_base + 2)
        self.assertLess(kinds.index('create'), kinds.index('detonate'))
        self.assertLess(kinds.index('detonate'), kinds.index('delete'))
        back = [s for s in seq if s[0] == 'item' and s[1] != 121]
        self.assertTrue(back and back[0][1] == bot.item)
        self.assertEqual(bot.thrower.count, 0)


@unittest.skipUnless(os.path.isfile(HUNT), 'live hunt log not present')
class LauncherTests(unittest.TestCase):
    def test_launcher_round_bursts_on_impact(self):
        bot, _ = run_replay(HUNT, until=100)
        bot.tube = 168
        bot.launcher.count = 1
        n = len(bot.psp.pdp.sent)
        t = bot.clock()
        target = (bot.pos[0] + 300.0, bot.pos[1], bot.pos[2])
        self.assertTrue(bot.launcher.start(t, target, item=168))
        made = det = None
        modes = []
        for i in range(300):
            bot.launcher.tick(t + 0.01 * i)
        for _, d in bot.psp.pdp.sent[n:]:
            f = parse_frame(d)
            payloads = [f.payload] if f.channel == 'unreliable' else [b.payload for b in f.blocks]
            for p in payloads:
                for m in parse_messages(p):
                    dd = m.decoded
                    if m.name == 'FieldUpdate' and dd.cls == 0 and 8 in dict(dd.fields):
                        modes.append((dict(dd.fields)[8], dict(dd.fields).get(32)))
                    elif m.name == 'ObjectUpdate' and dd.cls == 3 and made is None:
                        made = d
                    elif m.name == 'FieldUpdate' and dd.cls == 3 and 2 in dict(dd.fields):
                        det = True
        self.assertEqual(modes[0], (168, 17))
        self.assertIsNotNone(made)
        self.assertTrue(det, 'a launcher round bursts on landing, well before a hand grenade fuse')
        self.assertEqual(modes[-1], (bot.item, bot.mode))


@unittest.skipUnless(os.path.isfile(HUNT), 'live hunt log not present')
class BotVsBotGrenadeTests(unittest.TestCase):
    def test_grenade_kills_a_peer_with_the_right_feed_fields(self):
        from runner.tests.test_mesh import MeshTests
        net, bots, clock = MeshTests('test_each_learns_the_others').make_room()
        a, b, c = bots
        # the room is live while it fills: a bot may already have a grenade in the hand (with
        # grabber_goes, FTB210, this one does). The throw under test starts from empty hands.
        for bot in bots:
            bot.thrower.abort()
            # ... and a frag may have burst already, its delete still a second away: the peers'
            # records of it go with the hands (the number is used again below; seen with lanes on)
            bot.grenades.clear()
        a.thrower.count = 1
        t = clock[0]
        self.assertTrue(a.thrower.start(t, (b.pos[0], b.pos[1], b.pos[2])), 'the throw starts')
        seen = False
        for i in range(500):
            clock[0] = t + 0.01 * i
            a.thrower.tick(clock[0])
            net.pump()
            if b.grenades:
                # he stands where the frag he was told about is (its throw scatter is random): the
                # blast that hurts him must come through the peer link
                seen = True
                g = next(iter(b.grenades.values()))
                b.pos = tuple(g["pos"])
        self.assertTrue(seen, 'the grenade object reached him through the peer link')
        self.assertLess(b.health, 1.0, 'the frag reached him through the peer link and hurt him')
        # at his feet it kills, with the thrower and the grenade's id for the kill feed
        c.grenades[999] = {"pos": c.pos, "thrower": a.obj_base + 2, "state": 2, "done": False, "weapon": 121}
        c.explode(999)                       # the room is a fixed scene on open floor (FTB164)
        self.assertFalse(c.alive)
        self.assertEqual((c.death_killer, c.death_weapon), (a.obj_base + 2, 121))


@unittest.skipUnless(os.path.isfile(HUNT), 'live hunt log not present')
class DodgeTests(unittest.TestCase):
    def test_runs_away_from_a_live_grenade(self):
        import math as _m
        bot, _ = run_replay(HUNT, until=100)
        x, y, z = bot.pos
        bot.grenades[777] = {"pos": (x + 30.0, y, z), "thrower": None, "state": 1, "done": False}
        t = bot.clock() + 1.0
        self.assertIsNone(bot.dodge_sticks(t, 0.0), 'a moment to react first')
        sticks = bot.dodge_sticks(t + 1.5, 0.0)
        self.assertIsNotNone(sticks)
        # facing the grenade's side (+x in game = +x in brain): running away means stick back
        me = bot.vec(x, y, z)
        g = bot.vec(x + 30.0, y, z)
        face = _m.atan2(g.y - me.y, g.x - me.x)
        fwd, side = bot.dodge_sticks(t + 1.6, face)
        self.assertEqual(fwd, -127)
        bot.grenades[777]["state"] = 2
        self.assertIsNone(bot.dodge_sticks(t + 2.0, face))


@unittest.skipUnless(os.path.isfile(HUNT), 'live hunt log not present')
class DeathWithGrenadeTests(unittest.TestCase):
    def test_no_gun_back_after_death(self):
        """Regression (state_watch, run-20261116-054633): killed during the windup, the bot
        sent field 8 = its rifle 0.2 s after the death message."""
        from ftb2proto.messages import Hit
        bot, _ = run_replay(HUNT, until=100)
        bot.thrower.count = 1
        t = bot.clock()
        bot.thrower.start(t, (bot.pos[0] + 150.0, bot.pos[1], bot.pos[2]))
        for _ in range(20):
            bot.take_hit(Hit(4, bot.obj_base + 2, 0x3A, 6, 200, 0x13))
        self.assertFalse(bot.alive)
        n = len(bot.psp.pdp.sent)
        for i in range(300):
            bot.walk(t + 0.01 * i)
        items = []
        for _, d in bot.psp.pdp.sent[n:]:
            f = parse_frame(d)
            payloads = [f.payload] if f.channel == 'unreliable' else [b.payload for b in f.blocks]
            for p in payloads:
                for m in parse_messages(p):
                    if m.name == 'FieldUpdate' and m.decoded.cls == 0 and 8 in dict(m.decoded.fields):
                        items.append(dict(m.decoded.fields)[8])
        self.assertEqual(set(items), {255})


@unittest.skipUnless(os.path.isfile(HUNT), 'live hunt log not present')
class CookTests(unittest.TestCase):
    def test_cooked_frag_bursts_sooner_but_not_short(self):
        bot, _ = run_replay(HUNT, until=100)
        bot.thrower.count = 2
        t = bot.clock()
        target = (bot.pos[0] + 150.0, bot.pos[1], bot.pos[2])
        bot.thrower.start(t, target, cook=1.2)
        for i in range(400):                         # windup is random (plus the cook): until thrown
            bot.thrower.tick(t + 0.01 * i)
            if bot.thrower.flying:
                break
        g = bot.thrower.flying[0] if bot.thrower.flying else None
        self.assertIsNotNone(g)
        self.assertLess(g.fuse_at - g.t0, GR.FUSE)
        flight = 150.0 / max(1.0, math.hypot(g.vel[0], g.vel[2]) or 275.0)
        self.assertGreater(g.fuse_at - g.t0, 0.15)


@unittest.skipUnless(os.path.isfile(HUNT), 'live hunt log not present')
class UtilityTests(unittest.TestCase):
    def test_fuses_by_item(self):
        self.assertEqual([GR.FUSES[i] for i in (121, 122, 123, 125, 126)], [2.5, 5.0, 2.0, 4.0, 5.0])

    def test_smoke_blocks_sight(self):
        bot, _ = run_replay(HUNT, until=100)
        me = bot.vec(*bot.pos)
        far = bot.vec(bot.pos[0] + 300.0, bot.pos[1], bot.pos[2])
        mid = bot.vec(bot.pos[0] + 150.0, bot.pos[1], bot.pos[2])
        now = bot.clock()
        self.assertFalse(bot.smoke_between(me, far, now))
        bot.clouds.append((mid, now + 20.0))
        self.assertTrue(bot.smoke_between(me, far, now))
        self.assertFalse(bot.smoke_between(me, far, now + 21.0), 'the cloud clears')

    def test_flash_dazes_and_does_no_damage(self):
        bot, _ = run_replay(HUNT, until=100)
        bot.grenades[901] = {"pos": (bot.pos[0] + 5.0, bot.pos[1], bot.pos[2]), "thrower": None, "state": 2,
                             "done": False, "weapon": GR.FLASH}
        bot.explode(901)
        self.assertEqual(bot.health, 1.0)
        self.assertGreater(bot.dazed_until, bot.clock())

    def test_human_claymore_kills_with_its_feed_id(self):
        bot, _ = run_replay(HUNT, until=100)
        bot.grenades[902] = {"pos": (bot.pos[0] + 5.0, bot.pos[1], bot.pos[2]), "thrower": 4, "state": 2,
                             "done": False, "weapon": 153}
        bot.explode(902)
        self.assertFalse(bot.alive)
        self.assertEqual((bot.death_killer, bot.death_weapon), (4, 153))

    def test_pmn_outside_its_radius_is_harmless(self):
        bot, _ = run_replay(HUNT, until=100)
        bot.grenades[903] = {"pos": (bot.pos[0] + 60.0, bot.pos[1], bot.pos[2]), "thrower": 4, "state": 2,
                             "done": False, "weapon": 158}
        bot.explode(903)
        self.assertEqual(bot.health, 1.0)


if __name__ == '__main__':
    unittest.main()
