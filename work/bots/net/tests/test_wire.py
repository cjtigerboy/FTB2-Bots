import unittest

import support  # noqa: F401
from adhoc import constants as c
from adhoc import wire
from adhoc.addresses import (LoopbackOnlyError, bot_ip, mac_match, parse_mac,
                             ppsspp_instance_ip, ppsspp_instance_mac, random_mac,
                             require_loopback)

MAC = bytes.fromhex("0016fe112233")


class AdhocctlLayouts(unittest.TestCase):
    def test_login_layout(self):
        pkt = wire.pack_login(MAC, "Viper", "UCUS98645")
        self.assertEqual(len(pkt), 144)
        self.assertEqual(pkt[0], 1)
        self.assertEqual(pkt[1:7], MAC)
        self.assertEqual(pkt[7:12], b"Viper")
        self.assertEqual(pkt[12:135], b"\x00" * 123)
        self.assertEqual(pkt[135:144], b"UCUS98645")

    def test_login_rejects_bad_fields(self):
        with self.assertRaises(ValueError):
            wire.pack_login(MAC, "", "UCUS98645")
        with self.assertRaises(ValueError):
            wire.pack_login(MAC, "Viper", "ucus98645")
        with self.assertRaises(ValueError):
            wire.pack_login(MAC, "Viper", "UCUS9864")

    def test_nickname_is_always_terminated(self):
        pkt = wire.pack_login(MAC, "x" * 200, "UCUS98645")
        self.assertEqual(pkt[7:134], b"x" * 127)
        self.assertEqual(pkt[134], 0)

    def test_connect_layout(self):
        self.assertEqual(wire.pack_connect("SOCOMPSP"), b"\x02SOCOMPSP")
        self.assertEqual(wire.pack_connect("abc"), b"\x02abc\x00\x00\x00\x00\x00")
        with self.assertRaises(ValueError):
            wire.pack_connect("NINECHARS")
        with self.assertRaises(ValueError):
            wire.pack_connect("bad name")

    def test_single_byte_requests(self):
        self.assertEqual(wire.pack_ping(), b"\x00")
        self.assertEqual(wire.pack_disconnect(), b"\x03")
        self.assertEqual(wire.pack_scan(), b"\x04")

    def test_chat_layout(self):
        pkt = wire.pack_chat("hello")
        self.assertEqual(len(pkt), 65)
        self.assertEqual(pkt[:6], b"\x07hello")
        self.assertEqual(len(wire.pack_chat("y" * 100).rstrip(b"\x00")), 61)

    def test_server_packets_round_trip(self):
        nick = b"Host".ljust(128, b"\x00")
        pkt = wire.pack_peer_connect(nick, MAC, "127.0.1.5")
        self.assertEqual(len(pkt), 139)
        self.assertEqual(pkt[135:139], bytes([127, 0, 1, 5]))
        msg = wire.unpack_s2c(pkt)
        self.assertEqual((msg.nickname, msg.mac, msg.ip), ("Host", MAC, "127.0.1.5"))

        self.assertEqual(wire.pack_peer_disconnect("127.0.0.2"), b"\x03\x7f\x00\x00\x02")
        self.assertEqual(wire.unpack_s2c(b"\x03\x7f\x00\x00\x02").ip, "127.0.0.2")

        scan = wire.pack_scan_result(b"SOCOMPSP", MAC)
        self.assertEqual(scan, b"\x04SOCOMPSP" + MAC)
        self.assertEqual(wire.unpack_s2c(scan), wire.ScanResult("SOCOMPSP", MAC))

        self.assertEqual(wire.pack_bssid(MAC), b"\x06" + MAC)
        self.assertEqual(wire.unpack_s2c(b"\x06" + MAC).mac, MAC)
        self.assertEqual(wire.unpack_s2c(b"\x05"), wire.ScanComplete())

        chat = wire.pack_chat_s2c(b"gg", nick)
        self.assertEqual(len(chat), 193)
        self.assertEqual(wire.unpack_s2c(chat), wire.ChatMessage("gg", "Host"))

    def test_stream_splitter_handles_fragments_and_runs(self):
        nick = b"A".ljust(128, b"\x00")
        stream = (wire.pack_peer_connect(nick, MAC, "127.0.0.1") + wire.pack_bssid(MAC)
                  + wire.pack_scan_complete() + wire.pack_peer_disconnect("127.0.0.1"))
        splitter = wire.StreamSplitter(wire.S2C_SIZES)
        out = []
        for i in range(0, len(stream), 7):
            out += splitter.feed(stream[i:i + 7])
        self.assertEqual([p[0] for p in out], [2, 6, 5, 3])
        self.assertEqual(splitter.pending(), 0)
        with self.assertRaises(wire.ProtocolError):
            splitter.feed(b"\x63")


class MatchingLayouts(unittest.TestCase):
    def test_golden_bytes(self):
        self.assertEqual(wire.pack_matching_ping(), b"\x00")
        self.assertEqual(wire.pack_matching_hello(b"room"), b"\x01\x04\x00\x00\x00room")
        self.assertEqual(wire.pack_matching_hello(), b"\x01\x00\x00\x00\x00")
        self.assertEqual(wire.pack_matching_join(b"hi"), b"\x02\x02\x00\x00\x00hi")
        self.assertEqual(wire.pack_matching_cancel(), b"\x04\x00\x00\x00\x00")
        self.assertEqual(wire.pack_matching_bulk(b"abc"), b"\x05\x03\x00\x00\x00abc")
        self.assertEqual(wire.pack_matching_birth(MAC), b"\x07" + MAC)
        self.assertEqual(wire.pack_matching_death(MAC), b"\x08" + MAC)
        self.assertEqual(wire.pack_matching_bye(), b"\x09")
        other = bytes.fromhex("0016fe445566")
        self.assertEqual(wire.pack_matching_accept(b"ok", [MAC, other]),
                         b"\x03\x02\x00\x00\x00\x02\x00\x00\x00ok" + MAC + other)

    def test_unpack(self):
        pkt = wire.unpack_matching(wire.pack_matching_accept(b"ok", [MAC]))
        self.assertEqual((pkt.opcode, pkt.opt, pkt.siblings), (3, b"ok", (MAC,)))
        self.assertEqual(wire.unpack_matching(wire.pack_matching_birth(MAC)).mac, MAC)
        self.assertEqual(wire.unpack_matching(b"\x05\x03\x00\x00\x00abcEXTRA").opt, b"abc")

    def test_unpack_rejects_short_or_bad(self):
        for bad in (b"", b"\x01\x04\x00\x00", b"\x01\x05\x00\x00\x00abcd", b"\x02\xff\xff\xff\xffx",
                    b"\x03\x00\x00\x00\x00\x01\x00\x00\x00abc", b"\x07abc", b"\x05\x00\x00\x00\x00",
                    b"\x63"):
            self.assertIsNone(wire.unpack_matching(bad), bad)


class Addresses(unittest.TestCase):
    def test_mac_helpers(self):
        self.assertEqual(parse_mac("00:16:fe:11:22:33"), MAC)
        self.assertEqual(parse_mac(MAC), MAC)
        self.assertTrue(mac_match(MAC, b"\xff" + MAC[1:]))   # byte 0 is ignored
        self.assertFalse(mac_match(MAC, MAC[:5] + b"\x00"))
        with self.assertRaises(ValueError):
            parse_mac("00:16:fe")

    def test_random_mac(self):
        taken = []
        for _ in range(200):
            mac = random_mac(taken=taken)
            self.assertEqual(mac[0] & 3, 0)
            self.assertFalse(any(mac_match(mac, t) for t in taken))
            self.assertGreater(len(set(mac[1:])), 1)
            taken.append(mac)

    def test_addresses(self):
        self.assertEqual(bot_ip(7), "127.0.1.7")
        self.assertEqual(ppsspp_instance_ip(1), "127.0.0.1")
        self.assertEqual(ppsspp_instance_ip(3), "127.0.0.3")
        self.assertEqual(ppsspp_instance_mac(2), b"\x00\x02\x02\x02\x02\x02")
        self.assertEqual(ppsspp_instance_mac(7), b"\x04\x07\x07\x07\x07\x07")
        with self.assertRaises(ValueError):
            bot_ip(0)

    def test_loopback_guard(self):
        self.assertEqual(require_loopback("localhost"), "127.0.0.1")
        self.assertEqual(require_loopback("127.0.1.9"), "127.0.1.9")
        for bad in ("192.168.1.10", "8.8.8.8", "0.0.0.0", "example.com", "socom.cc"):
            with self.assertRaises(LoopbackOnlyError):
                require_loopback(bad)

    def test_constants(self):
        self.assertEqual(c.SERVER_PORT, 27312)
        self.assertEqual(c.DEFAULT_PORT_OFFSET, 10000)


if __name__ == "__main__":
    unittest.main()
