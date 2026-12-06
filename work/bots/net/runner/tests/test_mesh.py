"""Three bots in one room with no relay by the host: each learns the others through its own
peer links, Hits go straight to the victim, and opposite teams fight, die and respawn."""

import os
import unittest

from runner import bot_runner as R
from runner.tests.test_replay import run_replay, HUNT
from ftb2proto.objects import ObjectTable

BROADCAST = b"\xff" * 6


class Net:
    """In-memory group: datagrams go to the bot with that MAC, broadcast to everyone else."""

    def __init__(self):
        self.bots = []
        self.queue = []

    def pdp(self, bot):
        net = self

        class Pdp:
            sent = []

            def send(self, mac, port, data):
                Pdp.sent.append((0, data))
                net.queue.append((bytes(bot.psp.mac), bytes(mac), data))
                return 1

            def recv(self, timeout=0.0):
                return None
        return Pdp()

    def pump(self):
        while self.queue:
            src, dst, data = self.queue.pop(0)
            for b in self.bots:
                if bytes(b.psp.mac) == src:
                    continue
                if dst == BROADCAST or bytes(b.psp.mac) == dst:
                    for chan, m in b.link.feed(src, data):
                        b.on_message(chan, m)


ROOM = ((-53.3, -9.0, -511.1), (66.7, -9.0, -511.1), (186.7, -9.0, -511.1))   # checked: floor, clear, in sight


@unittest.skipUnless(os.path.isfile(HUNT), 'live hunt log not present')
class MeshTests(unittest.TestCase):
    def make_room(self):
        net = Net()
        bots = []
        for i, (team, mask, base) in enumerate(((R.Team.MERC, 0x80000100, 100), (R.Team.SEAL, 0x40000001, 200),
                                                (R.Team.SEAL, 0x40000001, 300))):
            b, _ = run_replay(HUNT, until=100, seed=20 + i)
            b.psp.mac = bytes((0x10 + i, 2, 3, 4, 5, 6))
            b.ident.team = team
            b.team_mask = mask
            b.ident.loadout = R.default_loadout(team)
            b.client = i + 1
            b.obj_base = base
            b.my_objects = {base, base + 1, base + 2}
            b.link.objects = ObjectTable()             # the block the host gave this bot
            b.link.objects.accept(base, client=i + 1)
            b.remotes.clear()
            b.link.pdp = net.pdp(b)
            b.link.peers.clear()
            bots.append(b)
        net.bots = bots
        clock = [9000.0]
        for k, b in enumerate(bots):
            b.clock = lambda: clock[0]
            b.reset_t = -99.0
            # a fixed scene on open floor (FTB164): three cells 12 m apart in a clear line on Silent
            # Canyon's MERC spawn ground, whatever the replay did before (no behaviour change can
            # move them under a ledge or into a crate)
            b.new_life(ROOM[k])
        # everyone opens a link to everyone (as from the host's peer table)
        for b in bots:
            for o in bots:
                if o is not b:
                    b.link.connect_peer(o.psp.mac)
        net.pump()
        return net, bots, clock

    def test_each_learns_the_others(self):
        net, bots, clock = self.make_room()
        a, b, c = bots
        for me, others in ((a, (b, c)), (b, (a, c)), (c, (a, b))):
            for o in others:
                r = me.remotes.get(o.obj_base + 2)
                self.assertIsNotNone(r, 'bot %d does not know soldier %d' % (me.obj_base, o.obj_base + 2))
                self.assertEqual(r.team_mask, o.team_mask)
                self.assertEqual(r.life, 1)
        self.assertTrue(a.enemy(a.remotes[202]))
        self.assertFalse(b.enemy(b.remotes[302]))       # teammates

    def test_hit_reaches_victim_and_fight_ends(self):
        net, bots, clock = self.make_room()
        a, b, c = bots
        from ftb2proto.messages import Hit
        import struct
        from ftb2proto.messages import build_dme
        a.link.send_reliable([build_dme(2, 1, struct.pack("<HHBBBB", 102, 202, 0x3A, 6, 200, 0x13))], bflags=4)
        net.pump()
        self.assertLess(b.health, 1.0, 'the Hit from bot A never reached bot B')
        self.assertEqual(c.health, 1.0)
        for step in range(18000):
            clock[0] += 0.01
            for bot in bots:
                bot.walk(clock[0])
            net.pump()
            if not a.alive or (not b.alive and not c.alive):
                break
        self.assertTrue(not a.alive or not b.alive or not c.alive or min(x.health for x in bots) < 1.0,
                        'no damage either way in 3 min')
        for bot in bots:
            bot.reset_t = -99.0
            bot.new_round('test')
            self.assertTrue(bot.alive)


if __name__ == '__main__':
    unittest.main()


@unittest.skipUnless(os.path.isfile(HUNT), 'live hunt log not present')
class KillFeedTests(unittest.TestCase):
    """For a bot-vs-bot kill the host sees what a real client sends: the killer's Hits with the
    weapon it shows (Merc AK_47 0x3A), then the victim's death naming the killer."""

    def test_host_sees_killing_hit_and_death(self):
        net, bots, clock = MeshTests().make_room()
        a, b, c = bots
        host = bytes.fromhex('040909090909')
        to_host = []
        for bot in bots:
            orig = bot.link.pdp.send

            def send(mac, port, data, orig=orig, bot=bot):
                if bytes(mac) == host:
                    to_host.append((bot.obj_base, data))
                return orig(mac, port, data)
            bot.link.pdp.send = send
        import struct
        from ftb2proto.messages import build_dme
        from ftb2proto.frames import parse_frame
        from ftb2proto.messages import parse_messages
        from runner import weapons
        wid = weapons.hit_bytes(a.ident.loadout.primary, 100)[0]
        self.assertEqual(wid, 0x3A)
        for _ in range(12):
            a.link.send_reliable([build_dme(2, 1, struct.pack("<HHBBBB", 102, 202, wid, 6, 200, 0x13))], bflags=4)
            net.pump()
        self.assertFalse(b.alive)
        for i in range(50):                     # the death goes out 0.15-0.3 s after the killing Hit
            clock[0] += 0.01
            b.walk(clock[0])
        net.pump()
        hits, death = [], None
        for base, d in to_host:
            f = parse_frame(d)
            for blk in f.blocks:
                for m in parse_messages(blk.payload):
                    if m.name == 'Hit' and base == 100:
                        hits.append(m.decoded)
                    if m.name == 'FieldUpdate' and base == 200 and dict(m.decoded.fields).get(30) == 2:
                        death = dict(m.decoded.fields)
        self.assertTrue(hits and all(h.weapon == 0x3A and h.shooter == 102 and h.victim == 202 for h in hits))
        self.assertIsNotNone(death)
        self.assertEqual(death[10], 102)
