import socket
import unittest

from support import OFFSET, ServerCase
from adhoc import AdhocError, constants as c


class Pdp(ServerCase):
    def test_socket_binds_psp_port_plus_offset_on_own_ip(self):
        psp = self.psp()
        sock = psp.pdp_open(3658)
        self.assertEqual(sock.port, 3658)
        self.assertEqual(sock.udp_port, 3658 + OFFSET)
        self.assertEqual(sock._sock.getsockname(), (psp.ip, 13658))

    def test_port_zero_picks_a_free_port(self):
        psp = self.psp()
        sock = psp.pdp_open(0)
        self.assertNotEqual(sock.udp_port, 0)
        self.assertEqual(sock.port, (sock.udp_port - OFFSET) & 0xFFFF)

    def test_same_port_twice_on_one_psp_fails(self):
        psp = self.psp()
        psp.pdp_open(4000)
        with self.assertRaises(OSError):
            psp.pdp_open(4000)
        self.psp().pdp_open(4000)       # a different PSP has its own address

    def test_unicast_both_ways(self):
        a, b = self.psp(), self.psp()
        self.settle(a, b)
        sa, sb = a.pdp_open(5000), b.pdp_open(6000)
        self.assertEqual(sa.send(b.mac, 6000, b"ping"), 1)
        self.assertEqual(sb.recv(2.0), (a.mac, 5000, b"ping"))
        sb.send(a.mac, 5000, b"pong")
        self.assertEqual(sa.recv(2.0), (b.mac, 6000, b"pong"))
        self.assertIsNone(sa.recv(0))
        self.assertIsNone(sa.recv(0.05))

    def test_broadcast_reaches_every_group_member(self):
        a, b, d = self.psp(), self.psp(), self.psp()
        outsider = self.psp(group="ELSE")
        self.settle(a, b, d)
        socks = [p.pdp_open(7000) for p in (a, b, d, outsider)]
        self.assertEqual(socks[0].broadcast(7000, b"hello all"), 2)
        self.assertEqual(socks[1].recv(2.0), (a.mac, 7000, b"hello all"))
        self.assertEqual(socks[2].recv(2.0), (a.mac, 7000, b"hello all"))
        self.assertIsNone(socks[0].recv(0.05))      # not looped back to the sender
        self.assertIsNone(socks[3].recv(0.05))

    def test_unknown_destination_is_silently_dropped(self):
        a = self.psp()
        sock = a.pdp_open(5000)
        self.assertEqual(sock.send(b"\x00\x11\x22\x33\x44\x55", 5000, b"x"), 0)
        with self.assertRaises(AdhocError):
            sock.send(b"\x00" * 6, 5000, b"x")
        with self.assertRaises(AdhocError):
            sock.send(a.mac, 0, b"x")

    def test_datagram_from_unknown_ip_is_discarded(self):
        a, b = self.psp(), self.psp()
        self.settle(a, b)
        sock = a.pdp_open(5000)
        stranger = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self._cleanup.append(stranger)
        stranger.bind(("127.0.3.3", 0))
        stranger.sendto(b"who am i", (a.ip, 5000 + OFFSET))
        b.pdp_open(5000).send(a.mac, 5000, b"known")
        self.assertEqual(sock.recv(2.0), (b.mac, 5000, b"known"))
        self.assertEqual(sock.dropped, 1)

    def test_large_and_empty_datagrams(self):
        a, b = self.psp(), self.psp()
        self.settle(a, b)
        sa, sb = a.pdp_open(5000), b.pdp_open(5000, rcvbuf=1 << 20)
        big = bytes(range(256)) * 32            # 8192 bytes
        sa.send(b.mac, 5000, big)
        self.assertEqual(sb.recv(2.0)[2], big)
        sa.send(b.mac, 5000, b"")
        self.assertEqual(sb.recv(2.0), (a.mac, 5000, b""))
        with self.assertRaises(AdhocError):
            sa.send(b.mac, 5000, b"x" * (c.PDP_MAX_DATAGRAM + 1))

    def test_wire_compatible_with_emulator_side_sockets(self):
        emu = self.emulator(instance=1)
        emu.read(7)
        psp = self.psp()
        emu.read(139)
        game = emu.udp(3658)                    # what PPSSPP binds for PDP port 3658
        sock = psp.pdp_open(3658)

        # Library -> emulator: PPSSPP sees the bot's IP and port 3658 + offset.
        sock.send(emu.mac, 3658, b"\x01\x02payload")
        data, addr = game.recvfrom(2048)
        self.assertEqual(data, b"\x01\x02payload")          # no header added
        self.assertEqual(addr, (psp.ip, 3658 + OFFSET))

        # Emulator -> library: resolved back to the emulator's MAC and PSP port.
        game.sendto(b"reply", (psp.ip, 3658 + OFFSET))
        self.assertEqual(sock.recv(2.0), (emu.mac, 3658, b"reply"))

        # Broadcast from the library is one unicast datagram per member.
        sock.broadcast(3658, b"bc")
        self.assertEqual(game.recvfrom(2048), (b"bc", (psp.ip, 3658 + OFFSET)))


class FullLobby(ServerCase):
    def test_fifteen_bots_and_one_emulator(self):
        emu = self.emulator(instance=1)
        game = emu.udp(3658)
        bots = [self.psp() for _ in range(15)]
        self.settle(*bots)
        self.assertEqual(len(self.server.group_members("SOCOMPSP")), 16)
        self.assertEqual(len({b.ip for b in bots} | {emu.ip}), 16)
        socks = [b.pdp_open(3658) for b in bots]
        for i, sock in enumerate(socks):
            self.assertEqual(sock.broadcast(3658, bytes([i])), 15)
        seen = {}
        for _ in range(15):
            data, addr = game.recvfrom(64)
            seen[addr[0]] = data
        self.assertEqual(seen, {b.ip: bytes([i]) for i, b in enumerate(bots)})
        # The emulator answers everyone, as its own broadcast would.
        for bot in bots:
            game.sendto(b"go", (bot.ip, 3658 + OFFSET))
        for i, sock in enumerate(socks):
            got = []
            while len(got) < 15:
                item = sock.recv(2.0)
                self.assertIsNotNone(item)
                got.append(item)
            self.assertEqual(sum(1 for g in got if g == (emu.mac, 3658, b"go")), 1)
            self.assertEqual({g[2] for g in got if g[0] != emu.mac},
                             {bytes([j]) for j in range(15) if j != i})


class Ptp(ServerCase):
    def test_connect_accept_and_stream(self):
        a, b = self.psp(), self.psp()
        self.settle(a, b)
        listener = b.ptp_listen(2000)
        self.assertEqual(listener.tcp_port, 2000 + OFFSET)
        client = a.ptp_connect(b.mac, 2000, src_port=1500)
        served = listener.accept(2.0)
        self._cleanup.append(served)
        self.assertEqual((served.peer_mac, served.peer_port, served.port), (a.mac, 1500, 2000))
        self.assertEqual((client.peer_mac, client.peer_port, client.port), (b.mac, 2000, 1500))
        client.send(b"abc")
        client.send(b"def")
        self.assertEqual(served.recv_exact(6, 2.0), b"abcdef")     # a stream, not messages
        served.send(b"x" * 100000)
        self.assertEqual(len(client.recv_exact(100000, 2.0)), 100000)
        self.assertIsNone(client.recv(16, 0.05))
        served.close()
        self.assertEqual(client.recv(16, 2.0), b"")

    def test_source_port_zero_is_ephemeral(self):
        a, b = self.psp(), self.psp()
        self.settle(a, b)
        listener = b.ptp_listen(2000)
        client = a.ptp_connect(b.mac, 2000)
        served = listener.accept(2.0)
        self._cleanup.append(served)
        self.assertEqual(served.peer_port, client.port)
        self.assertEqual(client.port, (client._sock.getsockname()[1] - OFFSET) & 0xFFFF)

    def test_listen_and_connect_can_share_a_port(self):
        a, b = self.psp(), self.psp()
        self.settle(a, b)
        la, lb = a.ptp_listen(2000), b.ptp_listen(2000)
        client = a.ptp_connect(b.mac, 2000, src_port=2000)
        served = lb.accept(2.0)
        self._cleanup.append(served)
        self.assertEqual(served.peer_port, 2000)
        client.send(b"hi")
        self.assertEqual(served.recv(16, 2.0), b"hi")
        self.assertIsNone(la.accept(0.05))

    def test_refused_and_unknown(self):
        a, b = self.psp(), self.psp()
        self.settle(a, b)
        with self.assertRaises(OSError):
            a.ptp_connect(b.mac, 2999)                      # nobody listening
        with self.assertRaises(AdhocError):
            a.ptp_connect(b"\x00\x11\x22\x33\x44\x55", 2000)
        with self.assertRaises(AdhocError):
            a.ptp_connect(b"\xff" * 6, 2000)

    def test_connection_from_unknown_ip_is_rejected(self):
        a, b = self.psp(), self.psp()
        self.settle(a, b)
        listener = a.ptp_listen(2000)
        stranger = socket.socket()
        self._cleanup.append(stranger)
        stranger.bind(("127.0.3.3", 0))
        stranger.connect((a.ip, 2000 + OFFSET))
        self.assertIsNone(listener.accept(0.2))
        self.assertEqual(listener.rejected, 1)

    def test_wire_compatible_with_emulator_side_sockets(self):
        emu = self.emulator(instance=1)
        emu.read(7)
        psp = self.psp()
        emu.read(139)

        # Library connects to a port the emulator listens on.
        game_listen = emu.tcp_listen(2100)
        client = psp.ptp_connect(emu.mac, 2100, src_port=2101)
        conn, addr = game_listen.accept()
        self._cleanup.append(conn)
        self.assertEqual(addr, (psp.ip, 2101 + OFFSET))     # PPSSPP derives MAC and port from this
        client.send(b"raw bytes")
        self.assertEqual(conn.recv(64), b"raw bytes")

        # Emulator connects to a port the library listens on, the way
        # sceNetAdhocPtpOpen does: bind own IP and sport + offset first.
        listener = psp.ptp_listen(2200)
        out = socket.socket()
        self._cleanup.append(out)
        out.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        out.bind((emu.ip, 2201 + OFFSET))
        out.connect((psp.ip, 2200 + OFFSET))
        served = listener.accept(2.0)
        self._cleanup.append(served)
        self.assertEqual((served.peer_mac, served.peer_port), (emu.mac, 2201))
        out.sendall(b"from game")
        self.assertEqual(served.recv(64, 2.0), b"from game")


if __name__ == "__main__":
    unittest.main()
