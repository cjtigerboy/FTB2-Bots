import socket
import time
import unittest

from support import ServerCase, wait_until
from adhoc import AdhocctlClient, AdhocStateError, FakePsp, LoopbackOnlyError, mac_match


class LoginAndGroups(ServerCase):
    def test_first_member_is_its_own_bssid(self):
        psp = self.psp(group=None)
        bssid = psp.join_group("SOCOMPSP")
        self.assertEqual(bssid, psp.mac)
        self.assertEqual(psp.peers(), [])
        self.assertEqual(self.server.users(),
                         [(psp.ip, psp.mac, psp.nickname, "UCUS98645", "SOCOMPSP")])

    def test_members_learn_each_other_and_founder_is_bssid(self):
        a = self.psp("Alpha")
        b = self.psp("Bravo", group=None)
        c3 = self.psp("Charlie", group=None)
        self.assertEqual(b.join_group(), a.mac)
        self.assertEqual(c3.join_group(), a.mac)
        self.settle(a, b, c3)
        seen = {p.nickname: p for p in c3.peers()}
        self.assertEqual(set(seen), {"Alpha", "Bravo"})
        self.assertEqual(seen["Alpha"].ip, a.ip)
        self.assertEqual(seen["Alpha"].mac, a.mac)
        self.assertEqual(a.ctl.resolve_ip(b.ip).mac, b.mac)
        self.assertEqual(a.ctl.resolve_mac(b"\xee" + c3.mac[1:]).ip, c3.ip)   # byte 0 ignored
        ev = a.ctl.get_event(1.0)
        self.assertEqual(ev.kind, "connected")

    def test_leave_notifies_the_rest(self):
        a = self.psp()
        b = self.psp()
        self.settle(a, b)
        b.leave_group()
        self.assertTrue(wait_until(lambda: a.peers() == []))
        self.assertEqual(b.peers(), [])
        self.assertEqual(self.server.group_members("SOCOMPSP"), [a.mac])
        b.join_group()      # can come back
        self.settle(a, b)

    def test_dropped_connection_counts_as_leaving(self):
        a = self.psp()
        b = self.psp()
        self.settle(a, b)
        b.close()
        self.assertTrue(wait_until(lambda: a.peers() == []))
        kinds = []
        while True:
            ev = a.ctl.get_event(0)
            if ev is None:
                break
            kinds.append(ev.kind)
        self.assertEqual(kinds, ["connected", "peer_joined", "peer_left"])

    def test_groups_and_products_are_separate(self):
        a = self.psp(group="ROOM1")
        b = self.psp(group="ROOM2")
        other_game = self.psp(group="ROOM1", product_code="ULUS10000")
        time.sleep(0.15)
        self.assertEqual(a.peers(), [])
        self.assertEqual(b.peers(), [])
        self.assertEqual(other_game.peers(), [])

    def test_crosslinked_product_code_shares_groups(self):
        us = self.psp()
        linked = self.psp(product_code="UCES00543")
        self.settle(us, linked)

    def test_scan_lists_groups_with_founders(self):
        a = self.psp(group="ROOM1")
        self.psp(group="ROOM1")
        b = self.psp(group="ROOM2")
        looker = self.psp(group=None)
        self.assertEqual(sorted(looker.scan()), sorted([("ROOM1", a.mac), ("ROOM2", b.mac)]))
        self.assertEqual(looker.scan(), looker.scan())

    def test_calls_that_would_get_us_kicked_are_refused_locally(self):
        psp = self.psp()
        with self.assertRaises(AdhocStateError):
            psp.scan()
        with self.assertRaises(AdhocStateError):
            psp.join_group("OTHER")
        psp.leave_group()
        psp.leave_group()           # second leave is a no-op, not a kick
        with self.assertRaises(AdhocStateError):
            psp.ctl.send_chat("hi")
        time.sleep(0.1)
        self.assertTrue(psp.ctl.online)

    def test_chat_is_relayed_to_the_group_only(self):
        a = self.psp("Alpha")
        b = self.psp("Bravo")
        outsider = self.psp(group="ELSE")
        self.settle(a, b)
        a.ctl.send_chat("ready up")
        deadline = time.monotonic() + 2
        got = None
        while time.monotonic() < deadline and got is None:
            ev = b.ctl.get_event(0.1)
            if ev is not None and ev.kind == "chat":
                got = ev.data
        self.assertEqual(got, ("Alpha", "ready up"))
        while True:
            ev = outsider.ctl.get_event(0.05)
            if ev is None:
                break
            self.assertNotEqual(ev.kind, "chat")


class ServerRules(ServerCase):
    def test_second_connection_from_same_ip_is_closed(self):
        first = self.psp()
        clone = FakePsp(local_ip=first.ip, nickname="Clone", server=self.server.address)
        self._cleanup.append(clone)
        clone.login()
        started = time.monotonic()
        with self.assertRaises(AdhocStateError):
            clone.join_group()
        self.assertLess(time.monotonic() - started, 2.0)    # fails fast, no 5 s wait
        self.assertTrue(wait_until(lambda: not clone.ctl.online))
        self.assertTrue(first.ctl.online)
        self.assertIn(("duplicate_ip", first.ip), self.server.log)

    def _raw(self, ip):
        sock = socket.socket()
        sock.bind((ip, 0))
        sock.settimeout(2.0)
        sock.connect(self.server.address)
        self._cleanup.append(sock)
        return sock

    def assertClosed(self, sock):
        try:
            self.assertEqual(sock.recv(16), b"")
        except ConnectionError:
            pass

    def test_request_before_login_is_kicked(self):
        sock = self._raw("127.0.2.1")
        sock.sendall(b"\x04")
        self.assertClosed(sock)

    def test_bad_logins_are_kicked(self):
        good_mac = b"\x00\x16\xfe\x01\x02\x03"
        name = b"Name".ljust(128, b"\x00")
        cases = [
            b"\x01" + good_mac + name + b"ucus98645",           # lower case product
            b"\x01" + b"\xff" * 6 + name + b"UCUS98645",        # broadcast MAC
            b"\x01" + b"\x00" * 6 + name + b"UCUS98645",        # zero MAC
            b"\x01" + good_mac + b"\x00" * 128 + b"UCUS98645",  # empty name
        ]
        for i, login in enumerate(cases):
            sock = self._raw("127.0.2.%d" % (10 + i))
            sock.sendall(login)
            self.assertClosed(sock)

    def test_unknown_opcode_is_kicked(self):
        emu = self.emulator(join=False)
        emu.tcp.sendall(b"\x09")
        self.assertClosed(emu.tcp)

    def test_raw_emulator_sees_library_peer_bytes(self):
        emu = self.emulator(instance=1)
        self.assertEqual(emu.read(7), b"\x06" + emu.mac)            # founder: own BSSID
        psp = self.psp("Viper")
        announce = emu.read(139)
        self.assertEqual(announce[0], 2)
        self.assertEqual(announce[1:6], b"Viper")
        self.assertEqual(announce[129:135], psp.mac)
        self.assertEqual(announce[135:139], bytes(int(x) for x in psp.ip.split(".")))
        self.assertEqual(psp.ctl.bssid, emu.mac)
        peer = psp.wait_for_peer()
        self.assertEqual((peer.ip, peer.mac, peer.nickname), ("127.0.0.1", emu.mac, "Player1"))
        psp.leave_group()
        self.assertEqual(emu.read(5), b"\x03" + announce[135:139])


class KeepAlive(ServerCase):
    user_timeout = 0.6

    def test_silent_user_is_dropped(self):
        emu = self.emulator()
        emu.read(7)
        time.sleep(1.0)
        self.assertEqual(emu.tcp.recv(16), b"")

    def test_pings_keep_a_client_logged_in(self):
        ctl = AdhocctlClient(b"\x00\x16\xfe\x0a\x0b\x0c", "Pinger", "127.0.1.50",
                             server=self.server.address, ping_interval=0.1)
        self._cleanup.append(ctl)
        ctl.login()
        ctl.join_group()
        time.sleep(1.2)
        self.assertTrue(ctl.online)
        self.assertEqual(len(self.server.users()), 1)

    def test_client_notices_server_going_away(self):
        ctl = AdhocctlClient(b"\x00\x16\xfe\x0a\x0b\x0d", "Lonely", "127.0.1.51",
                             server=self.server.address, ping_interval=5.0)
        self._cleanup.append(ctl)
        ctl.login()
        ctl.join_group()
        self.assertTrue(wait_until(lambda: not ctl.online, 3.0))    # never pinged: timed out
        self.assertIsNone(ctl.group)
        with self.assertRaises(AdhocStateError):
            ctl.join_group()


class OfflineGuard(unittest.TestCase):
    def test_non_loopback_server_is_refused(self):
        for host in ("socom.cc", "192.168.0.20", "8.8.8.8"):
            with self.assertRaises(LoopbackOnlyError):
                FakePsp(index=1, server=(host, 27312))

    def test_non_loopback_local_address_is_refused(self):
        with self.assertRaises(LoopbackOnlyError):
            FakePsp(local_ip="192.168.0.20")

    def test_peer_with_outside_address_is_ignored(self):
        from adhoc import wire
        ctl = AdhocctlClient(b"\x00\x16\xfe\x0a\x0b\x0e", "Guard", "127.0.1.60")
        ctl._handle(wire.PeerConnect("Stranger", b"\x00\x01\x02\x03\x04\x05", "203.0.113.9"))
        self.assertEqual(ctl.peers(), [])
        ctl._handle(wire.PeerConnect("Local", b"\x00\x01\x02\x03\x04\x05", "127.0.0.1"))
        self.assertTrue(mac_match(ctl.peers()[0].mac, b"\x00\x01\x02\x03\x04\x05"))


if __name__ == "__main__":
    unittest.main()
