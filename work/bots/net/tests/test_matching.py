import time
import unittest

from support import OFFSET, ServerCase, u32, wait_until
from adhoc import MatchingError, constants as c

PORT = 555
FAST = dict(hello_interval=0.05, keepalive_interval=0.1, init_count=2, rexmt_interval=0.1)


class MatchingCase(ServerCase):
    def start(self, psp, mode, **kwargs):
        opts = dict(FAST)
        opts.update(kwargs)
        ctx = psp.matching(mode, PORT, **opts)
        ctx.start()
        return ctx

    def room(self, children=1, **kwargs):
        """A parent with `children` established children."""
        psps = [self.psp() for _ in range(children + 1)]
        self.settle(*psps)
        parent = self.start(psps[0], c.MATCHING_MODE_PARENT, hello_data=b"ROOM", **kwargs)
        kids = []
        for psp in psps[1:]:
            kid = self.start(psp, c.MATCHING_MODE_CHILD)
            self.join(parent, psps[0], kid, psp)
            kids.append(kid)
        return psps, parent, kids

    def join(self, parent, parent_psp, kid, kid_psp):
        hello = kid.wait_event(c.MATCHING_EVENT_HELLO, 2.0)
        self.assertEqual((hello.mac, hello.data), (parent_psp.mac, b"ROOM"))
        kid.select_target(parent_psp.mac, b"please")
        req = parent.wait_event(c.MATCHING_EVENT_REQUEST, 2.0)
        self.assertEqual((req.mac, req.data), (kid_psp.mac, b"please"))
        parent.select_target(kid_psp.mac, b"welcome")
        self.assertEqual(parent.wait_event(c.MATCHING_EVENT_ESTABLISHED, 2.0).mac, kid_psp.mac)
        acc = kid.wait_event(c.MATCHING_EVENT_ACCEPT, 2.0)
        self.assertEqual((acc.mac, acc.data), (parent_psp.mac, b"welcome"))
        self.assertEqual(kid.get_event(1.0).event, c.MATCHING_EVENT_ESTABLISHED)


class ParentChild(MatchingCase):
    def test_handshake_and_member_lists(self):
        psps, parent, kids = self.room(children=3)
        macs = {p.mac for p in psps}
        self.assertEqual(set(parent.members()), macs)
        for kid in kids:
            self.assertTrue(wait_until(lambda: set(kid.members()) == macs), kid.members())
        self.assertEqual(kids[0].member_state(psps[0].mac), c.MATCHING_PEER_PARENT)
        self.assertEqual(kids[0].member_state(psps[2].mac), c.MATCHING_PEER_CHILD)   # via BIRTH
        self.assertEqual(kids[2].member_state(psps[1].mac), c.MATCHING_PEER_CHILD)   # via ACCEPT

    def test_data_in_every_direction(self):
        psps, parent, kids = self.room(children=2)
        self.assertTrue(wait_until(lambda: len(kids[0].members()) == 3))
        parent.send_data(psps[1].mac, b"to kid")
        self.assertEqual(parent.wait_event(c.MATCHING_EVENT_DATA_ACK, 1.0).mac, psps[1].mac)
        ev = kids[0].wait_event(c.MATCHING_EVENT_DATA, 2.0)
        self.assertEqual((ev.mac, ev.data), (psps[0].mac, b"to kid"))
        kids[0].send_data(psps[0].mac, b"to parent")
        self.assertEqual(parent.wait_event(c.MATCHING_EVENT_DATA, 2.0).data, b"to parent")
        kids[0].send_data(psps[2].mac, b"to sibling")
        self.assertEqual(kids[1].wait_event(c.MATCHING_EVENT_DATA, 2.0).data, b"to sibling")
        with self.assertRaises(ValueError):
            parent.send_data(psps[1].mac, b"")

    def test_child_leaves(self):
        psps, parent, kids = self.room(children=2)
        self.assertTrue(wait_until(lambda: len(kids[1].members()) == 3))
        kids[0].cancel_target(psps[0].mac, b"bye")
        ev = parent.wait_event(c.MATCHING_EVENT_LEAVE, 2.0)
        self.assertEqual((ev.mac, ev.data), (psps[1].mac, b"bye"))
        self.assertEqual(kids[1].wait_event(c.MATCHING_EVENT_LEAVE, 2.0).mac, psps[1].mac)
        self.assertEqual(set(parent.members()), {psps[0].mac, psps[2].mac})
        self.assertEqual(kids[0].members(), [psps[1].mac])
        # The room has space again, so the one who left hears hellos and can rejoin.
        self.join(parent, psps[0], kids[0], psps[1])

    def test_parent_kicks_a_child(self):
        psps, parent, kids = self.room(children=2)
        parent.cancel_target(psps[1].mac, b"kicked")
        ev = kids[0].wait_event(c.MATCHING_EVENT_LEAVE, 2.0)
        self.assertEqual(ev.data, b"kicked")
        self.assertEqual(kids[1].wait_event(c.MATCHING_EVENT_LEAVE, 2.0).mac, psps[1].mac)
        self.assertEqual(kids[0].members(), [psps[1].mac])

    def test_parent_stops(self):
        psps, parent, kids = self.room(children=2)
        parent.stop()
        for kid in kids:
            self.assertEqual(kid.wait_event(c.MATCHING_EVENT_BYE, 2.0).mac, psps[0].mac)
            self.assertEqual(len(kid.members()), 1)

    def test_child_stops(self):
        psps, parent, kids = self.room(children=2)
        self.assertTrue(wait_until(lambda: len(kids[1].members()) == 3))
        kids[0].stop()
        self.assertEqual(parent.wait_event(c.MATCHING_EVENT_BYE, 2.0).mac, psps[1].mac)
        # A sibling gets the BYE directly and drops the member without an
        # event, exactly as PPSSPP's child mode does.
        self.assertTrue(wait_until(lambda: set(kids[1].members()) == {psps[0].mac, psps[2].mac}))
        self.assertEqual(set(parent.members()), {psps[0].mac, psps[2].mac})

    def test_parent_denies_a_request(self):
        a, b = self.psp(), self.psp()
        self.settle(a, b)
        parent = self.start(a, c.MATCHING_MODE_PARENT)
        kid = self.start(b, c.MATCHING_MODE_CHILD)
        kid.wait_event(c.MATCHING_EVENT_HELLO, 2.0)
        kid.select_target(a.mac)
        parent.wait_event(c.MATCHING_EVENT_REQUEST, 2.0)
        parent.cancel_target(b.mac, b"no")
        self.assertEqual(kid.wait_event(c.MATCHING_EVENT_DENY, 2.0).data, b"no")
        self.assertEqual(parent.members(), [a.mac])

    def test_child_withdraws_a_request(self):
        a, b = self.psp(), self.psp()
        self.settle(a, b)
        parent = self.start(a, c.MATCHING_MODE_PARENT)
        kid = self.start(b, c.MATCHING_MODE_CHILD)
        kid.wait_event(c.MATCHING_EVENT_HELLO, 2.0)
        kid.select_target(a.mac)
        parent.wait_event(c.MATCHING_EVENT_REQUEST, 2.0)
        kid.cancel_target(a.mac)
        self.assertEqual(parent.wait_event(c.MATCHING_EVENT_CANCEL, 2.0).mac, b.mac)
        with self.assertRaises(MatchingError):
            parent.select_target(b.mac)

    def test_full_room_stops_advertising_and_refuses(self):
        psps, parent, kids = self.room(children=1, max_peers=2)
        late = self.psp()
        self.settle(late, *psps)
        kid = self.start(late, c.MATCHING_MODE_CHILD)
        self.assertIsNone(kid.wait_event(c.MATCHING_EVENT_HELLO, 0.3))      # no hello when full
        raw = late.pdp_open(PORT + 1)
        raw.send(psps[0].mac, PORT, b"\x02" + u32(0))                        # JOIN anyway
        self.assertEqual(raw.recv(2.0), (psps[0].mac, PORT, b"\x04" + u32(0)))

    def test_select_target_errors(self):
        a, b = self.psp(), self.psp()
        self.settle(a, b)
        parent = self.start(a, c.MATCHING_MODE_PARENT)
        kid = self.start(b, c.MATCHING_MODE_CHILD)
        with self.assertRaises(MatchingError):
            kid.select_target(a.mac)            # no hello seen yet
        kid.wait_event(c.MATCHING_EVENT_HELLO, 2.0)
        with self.assertRaises(MatchingError):
            parent.select_target(b.mac)         # child has not asked
        kid.select_target(a.mac)
        with self.assertRaises(MatchingError):
            kid.select_target(a.mac)            # request already in progress

    def test_dead_child_times_out(self):
        psps, parent, kids = self.room(children=2)
        kids[0]._stop.set()                     # freeze without saying goodbye
        kids[0]._thread.join(1.0)
        ev = parent.wait_event(c.MATCHING_EVENT_TIMEOUT, 3.0)
        self.assertEqual(ev.mac, psps[1].mac)
        self.assertEqual(kids[1].wait_event(c.MATCHING_EVENT_LEAVE, 2.0).mac, psps[1].mac)
        self.assertEqual(set(parent.members()), {psps[0].mac, psps[2].mac})

    def test_dead_parent_times_out(self):
        psps, parent, kids = self.room(children=1)
        parent._stop.set()
        parent._thread.join(1.0)
        self.assertEqual(kids[0].wait_event(c.MATCHING_EVENT_TIMEOUT, 3.0).mac, psps[0].mac)
        self.assertEqual(kids[0].members(), [psps[1].mac])


class PeerToPeer(MatchingCase):
    def test_pairing_data_and_leave(self):
        a, b = self.psp(), self.psp()
        self.settle(a, b)
        ma = self.start(a, c.MATCHING_MODE_P2P, hello_data=b"A")
        mb = self.start(b, c.MATCHING_MODE_P2P, hello_data=b"B")
        self.assertEqual(mb.wait_event(c.MATCHING_EVENT_HELLO, 2.0).data, b"A")
        mb.select_target(a.mac, b"duel?")
        self.assertEqual(ma.wait_event(c.MATCHING_EVENT_REQUEST, 2.0).data, b"duel?")
        ma.select_target(b.mac, b"ok")
        self.assertEqual(ma.wait_event(c.MATCHING_EVENT_ESTABLISHED, 2.0).mac, b.mac)
        self.assertEqual(mb.wait_event(c.MATCHING_EVENT_ACCEPT, 2.0).data, b"ok")
        self.assertEqual(ma.members(), [a.mac, b.mac])
        self.assertEqual(mb.members(), [b.mac, a.mac])
        ma.send_data(b.mac, b"fight")
        self.assertEqual(mb.wait_event(c.MATCHING_EVENT_DATA, 2.0).data, b"fight")
        mb.cancel_target(a.mac)
        self.assertEqual(ma.wait_event(c.MATCHING_EVENT_LEAVE, 2.0).mac, b.mac)


class WireCompatibility(MatchingCase):
    """A hand-driven UDP socket stands in for PPSSPP's matching thread."""

    def setUp(self):
        super().setUp()
        self.emu = self.emulator(instance=1)
        self.emu.read(7)
        self.bot = self.psp()
        self.emu.read(139)
        self.game = self.emu.udp(PORT)
        self.bot_addr = (self.bot.ip, PORT + OFFSET)

    def expect(self, wanted_opcode, timeout=3.0):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            data, addr = self.game.recvfrom(4096)
            self.assertEqual(addr, self.bot_addr)
            if data[0] == wanted_opcode:
                return data
        self.fail("no packet with opcode %d" % wanted_opcode)

    def test_bot_as_child_of_emulator_host(self):
        kid = self.start(self.bot, c.MATCHING_MODE_CHILD)
        self.game.sendto(b"\x01" + u32(4) + b"ROOM", self.bot_addr)             # HELLO
        hello = kid.wait_event(c.MATCHING_EVENT_HELLO, 2.0)
        self.assertEqual((hello.mac, hello.data), (self.emu.mac, b"ROOM"))
        kid.select_target(self.emu.mac, b"let me in")
        self.assertEqual(self.expect(2), b"\x02" + u32(9) + b"let me in")       # JOIN
        sibling = b"\x00\x16\xfe\xaa\xbb\xcc"
        self.game.sendto(b"\x03" + u32(2) + u32(1) + b"ok" + sibling, self.bot_addr)   # ACCEPT
        self.assertEqual(kid.wait_event(c.MATCHING_EVENT_ACCEPT, 2.0).data, b"ok")
        self.assertEqual(kid.members(), [self.bot.mac, sibling, self.emu.mac])
        self.assertEqual(self.expect(0), b"\x00")                               # PING keeps coming
        newborn = b"\x00\x16\xfe\xdd\xee\xff"
        self.game.sendto(b"\x07" + newborn, self.bot_addr)                      # BIRTH
        self.assertTrue(wait_until(lambda: newborn in kid.members()))
        self.game.sendto(b"\x08" + sibling, self.bot_addr)                      # DEATH
        self.assertEqual(kid.wait_event(c.MATCHING_EVENT_LEAVE, 2.0).mac, sibling)
        self.game.sendto(b"\x05" + u32(3) + b"abc", self.bot_addr)              # BULK
        self.assertEqual(kid.wait_event(c.MATCHING_EVENT_DATA, 2.0).data, b"abc")
        kid.send_data(self.emu.mac, b"xyz")
        self.assertEqual(self.expect(5), b"\x05" + u32(3) + b"xyz")
        kid.stop()
        self.assertEqual(self.expect(9), b"\x09")                               # BYE

    def test_bot_as_host_for_emulator_child(self):
        parent = self.start(self.bot, c.MATCHING_MODE_PARENT, hello_data=b"BOTROOM")
        self.assertEqual(self.expect(1), b"\x01" + u32(7) + b"BOTROOM")         # HELLO
        self.game.sendto(b"\x02" + u32(2) + b"hi", self.bot_addr)               # JOIN
        req = parent.wait_event(c.MATCHING_EVENT_REQUEST, 2.0)
        self.assertEqual((req.mac, req.data), (self.emu.mac, b"hi"))
        parent.select_target(self.emu.mac, b"yo")
        self.assertEqual(self.expect(3), b"\x03" + u32(2) + u32(0) + b"yo")     # ACCEPT, no siblings
        self.game.sendto(b"\x04" + u32(0), self.bot_addr)                       # CANCEL = leave
        self.assertEqual(parent.wait_event(c.MATCHING_EVENT_LEAVE, 2.0).mac, self.emu.mac)

    def test_replies_go_to_the_port_the_peer_sent_from(self):
        parent = self.start(self.bot, c.MATCHING_MODE_PARENT)
        other = self.emu.udp(PORT + 7)          # peer talks from a different PDP port
        other.sendto(b"\x02" + u32(0), self.bot_addr)
        parent.wait_event(c.MATCHING_EVENT_REQUEST, 2.0)
        parent.select_target(self.emu.mac)
        deadline = time.monotonic() + 2.0
        while time.monotonic() < deadline:
            data, _ = other.recvfrom(4096)
            if data[0] == 3:
                return
        self.fail("ACCEPT did not follow the peer's source port")


if __name__ == "__main__":
    unittest.main()
