"""Object id allocation with a full room (FTB040).

A mock host hands out object blocks the way the real host does (next AcceptClient = highest id
in use or announced + 1) and checks every create it receives against every other client's ids.
Covers: 15 bots in the lobby, the host starting the match, a mid-match join, back to the lobby
and a second start. Before FTB040 the bots announced start 100 / size 100 whatever their block
was, the host gave out blocks 2 ids apart and a Seal landed on the next client's Persona.
"""
import random
import struct
import unittest

import bot_join as J
from ftb2proto import client as C
from ftb2proto.frames import parse_frame, build_reliable
from ftb2proto.messages import parse_messages, build_dme
from ftb2proto.objects import ObjectTable

HOST_MAC = bytes.fromhex("0002aa000001")
HOST_OBJECTS = {0: 1, 1: 2, 4: 0, 6: 4, 7: 5}      # Persona, Blather, Seal, Game, Bomb


class MockHost:
    def __init__(self):
        self.objects = {o: (0, c) for o, c in HOST_OBJECTS.items()}   # obj -> (client, class)
        self.blocks = {0: (0, 100)}
        self.problems = []
        self.bots = []
        self.seq = {}
        self.announced = []          # (client, sub, start, count)

    # bot -> host
    def pdp_for(self, bot_ref):
        host = self

        class Pdp:
            def send(self, mac, port, data):
                if bytes(mac) == HOST_MAC:
                    host.receive(bot_ref[0], data)
                return 1

            def recv(self, timeout=0.0):
                return None
        return Pdp()

    def receive(self, bot, data):
        f = parse_frame(data)
        if f.flags & 0x08:
            return                          # a join request, not object traffic
        for b in f.blocks:
            for m in parse_messages(b.payload):
                if m.kind != 0:
                    continue
                if m.id == 0x0F:
                    client, sub = m.body[0], m.body[1]
                    start, count = struct.unpack_from("<HH", m.body, 4)
                    self.announced.append((client, sub, start, count))
                    span = (start, start + count)
                    for other, s in self.blocks.items():
                        if other != client and s[0] < span[1] and span[0] < s[1]:
                            self.problems.append("client %d announced %s over client %d %s" % (client, span, other, s))
                    self.blocks[client] = span
                elif m.id == 0x04:
                    d = m.decoded
                    old = self.objects.get(d.obj)
                    if old is not None and old[0] != d.creator:
                        self.problems.append("client %d created %d over client %d's class %d"
                                             % (d.creator, d.obj, old[0], old[1]))
                    self.objects[d.obj] = (d.creator, d.cls)
                elif m.id == 0x0A:
                    self.objects.pop(struct.unpack_from("<H", m.body)[0], None)

    # host -> bot
    def send(self, bot, payload):
        n = self.seq[id(bot)] = self.seq.get(id(bot), 0) + 1
        for chan, m in bot.link.feed(HOST_MAC, build_reliable(0x1C2, [(6, n, payload)])):
            bot.on_message(chan, m)

    def next_block(self):
        top = max([e - 1 for s, e in self.blocks.values()] + list(self.objects))
        return top + 1

    def join(self, index, stage):
        rng = random.Random(index)
        ref = [None]

        class Psp:
            mac = bytes((0, 2, 0x7F, 0, 1, index))
            pdp = self.pdp_for(ref)
        bot = J.Bot(Psp(), HOST_MAC, "bot%02d" % index, None, stage, rng)
        ref[0] = bot
        bot.link._notes = []
        bot.link.note = bot.link._notes.append
        bot.client = index
        bot.state = "arbitrate"
        self.bots.append(bot)
        self.send(bot, build_dme(0, 0x09, struct.pack("<I", self.next_block())))
        return bot

    def start(self, bots):
        seal = C.seal_object(0, 4, (0.0, 1.0, 0.0), 0x40000001)
        for b in bots:
            b.stage = "match"
            self.send(b, seal)


class LobbyIdTests(unittest.TestCase):
    def check_room(self, host):
        self.assertEqual(host.problems, [])
        owners = {}
        for b in host.bots:
            for o in b.my_objects:
                self.assertNotIn(o, owners, "object %d owned by %s and %s" % (o, owners.get(o), b.name))
                owners[o] = b.name
                self.assertEqual(host.objects.get(o, (b.client,))[0], b.client)
            self.assertEqual(b.link.objects.collisions, [])

    def test_fifteen_bots_lobby_start_midjoin_second_game(self):
        host = MockHost()
        bots = [host.join(i, "lobby") for i in range(1, 15)]
        self.assertEqual([b.obj_base for b in bots], [100 * i for i in range(1, 15)])
        for client, sub, start, count in host.announced:
            self.assertEqual((start, count), (100 * client, 100), (client, sub))
        host.start(bots)
        self.assertTrue(all(b.spawned for b in bots))
        self.check_room(host)
        seals = {b.obj_base + 2 for b in bots}
        self.assertEqual({o for o, (c, cls) in host.objects.items() if cls == 0 and c}, seals)

        late = host.join(15, "match")              # mid-match join
        self.assertEqual(late.obj_base, 1500)
        host.start([late])
        self.assertTrue(late.spawned)
        self.check_room(host)
        self.assertEqual(len(host.bots), 15)

        # back to the lobby: every soldier deleted; second start re-creates the same ids
        for b in host.bots:
            seal = b.obj_base + 2
            b.link.send_reliable([build_dme(0, 0x0A, struct.pack("<H", seal))])
            b.spawned = False
        host.start(host.bots)
        self.assertTrue(all(b.spawned for b in host.bots))
        self.check_room(host)
        for b in host.bots:
            self.assertEqual([n for n in self.notes(b) if "refused" in n or "collision" in n], [])
            self.assertTrue(any("state lobby" in n for n in self.notes(b)))

    def notes(self, bot):
        return getattr(bot.link, "_notes", [])


class RoomTests(unittest.TestCase):
    def bot(self, others):
        host = MockHost()
        rng = random.Random(1)

        class Psp:
            mac = bytes((0, 2, 0x7F, 0, 1, 99))
            pdp = host.pdp_for([None])
        b = J.Bot(Psp(), HOST_MAC, "late", None, "match", rng)
        b.link.note = lambda text: None
        b.room = {bytes((0, 2, 0x7F, 0, 1, i)) for i in range(1, others + 1)}
        b.state, b.got_signal, b.t_state = "connected", True, 0.0
        return b

    def test_refuses_a_full_room(self):
        b = self.bot(15)                         # host + 15 clients = 16: full
        self.assertEqual(b.room_players(), 16)
        b.tick()
        self.assertEqual(b.state, "refused")

    def test_joins_with_a_free_seat(self):
        b = self.bot(14)
        b.tick()
        self.assertEqual(b.state, "arbitrate")

    def test_join_again_without_client_connect(self):
        b = self.bot(3)
        b.state, b.t_state = "hello", 0.0
        b.tick()
        self.assertEqual(b.state, "connect")
        self.assertEqual(b.hello_tries, 1)

    def test_join_gate_spaces_joins(self):
        J.Bot.last_join_start = -99.0
        a, b = self.bot(1), self.bot(1)
        a.state = b.state = "connect"
        a.t_state = b.t_state = 0.0
        a.tick()
        b.tick()
        self.assertTrue(a.join_started)
        self.assertFalse(getattr(b, "join_started", False), 'the second bot waits its turn')
        J.Bot.last_join_start -= J.JOIN_SPACING
        b.tick()
        self.assertTrue(b.join_started)
        self.assertEqual((a.join_attempts, b.join_attempts), (1, 1))

    def test_host_gone_after_silence(self):
        import time as _t
        b = self.bot(1)
        self.assertFalse(b.host_gone())
        b.link.host_seen = _t.time() - 20.0
        self.assertTrue(b.host_gone())


class GuardTests(unittest.TestCase):
    def table(self):
        t = ObjectTable()
        t.accept(200, client=2)
        t.announce(1, 100, 100)
        t.announce(3, 300, 100)
        return t

    def test_refuses_before_accept(self):
        self.assertIsNotNone(ObjectTable().refuse(102, 0))

    def test_own_block_ok_foreign_refused(self):
        t = self.table()
        self.assertIsNone(t.refuse(202, 0))
        self.assertIn("outside", t.refuse(302, 0))
        self.assertIn("outside", t.refuse(4, 0))

    def test_class_change_refused(self):
        t = self.table()
        t.created(2, 201, 2)
        self.assertIn("class", t.refuse(201, 0))
        self.assertIsNone(t.refuse(201, 2))

    def test_overlap_announcement_recorded(self):
        t = self.table()
        t.announce(4, 100, 100)          # the pre-FTB040 bot announcement
        self.assertTrue(t.collisions)

    def test_link_drops_create_over_foreign_id(self):
        sent = []

        class Pdp:
            def send(self, mac, port, data):
                sent.append(data)
                return 1
        from ftb2proto.link import Link
        link = Link(Pdp(), HOST_MAC, 0x1C2, 0x1C3)
        link.objects.accept(200, client=2)
        link.objects.announce(3, 300, 100)
        link.send_reliable([C.seal_object(2, 302, (0.0, 0.0, 0.0), 0x40000001)])
        self.assertEqual(sent, [])
        link.send_reliable([C.seal_object(2, 202, (0.0, 0.0, 0.0), 0x40000001)])
        self.assertEqual(len(sent), 1)


if __name__ == "__main__":
    unittest.main()
