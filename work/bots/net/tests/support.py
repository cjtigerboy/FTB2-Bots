"""Shared test helpers.

RawEmulator plays the part of a real PPSSPP instance using nothing from the
library's client code: it builds the login bytes by hand and uses bare
sockets bound the way PPSSPP binds them (127.0.0.N, port + offset). Tests
that pair it with a FakePsp check the bytes on the wire, not just that the
library agrees with itself.
"""

import os
import socket
import struct
import sys
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from adhoc import FakePsp  # noqa: E402
from adhoc.mock_server import MockAdhocServer  # noqa: E402

OFFSET = 10000


def wait_until(predicate, timeout=3.0, step=0.01):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(step)
    return predicate()


class RawEmulator:
    def __init__(self, server_addr, instance=1, mac=None, nickname=b"Player1",
                 product=b"UCUS98645"):
        self.ip = "127.0.0.%d" % instance
        self.mac = mac or bytes([0x00, 0x16, 0xFE, 0x10, 0x20, 0x30 + instance])
        self.tcp = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.tcp.bind((self.ip, 0))
        self.tcp.settimeout(3.0)
        self.tcp.connect(server_addr)
        login = b"\x01" + self.mac + nickname.ljust(128, b"\x00") + product
        assert len(login) == 144
        self.tcp.sendall(login)
        self.socks = []

    def join(self, group=b"SOCOMPSP"):
        self.tcp.sendall(b"\x02" + group.ljust(8, b"\x00"))

    def read(self, size):
        buf = b""
        while len(buf) < size:
            chunk = self.tcp.recv(size - len(buf))
            if not chunk:
                break
            buf += chunk
        return buf

    def udp(self, psp_port):
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.bind((self.ip, psp_port + OFFSET))
        sock.settimeout(3.0)
        self.socks.append(sock)
        return sock

    def tcp_listen(self, psp_port):
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind((self.ip, psp_port + OFFSET))
        sock.listen(4)
        sock.settimeout(3.0)
        self.socks.append(sock)
        return sock

    def close(self):
        for sock in self.socks:
            sock.close()
        self.tcp.close()


class ServerCase(unittest.TestCase):
    """Starts a mock server on a free port and cleans up everything made."""

    user_timeout = 15.0

    def setUp(self):
        self.server = MockAdhocServer(port=0, user_timeout=self.user_timeout).start()
        self._cleanup = []
        self._next_index = 1

    def tearDown(self):
        for item in reversed(self._cleanup):
            try:
                item.close()
            except OSError:
                pass
        self.server.stop()

    def psp(self, nickname=None, login=True, group="SOCOMPSP", **kwargs):
        index = self._next_index
        self._next_index += 1
        psp = FakePsp(index=index, nickname=nickname or "Bot%d" % index,
                      server=self.server.address, **kwargs)
        self._cleanup.append(psp)
        if login:
            psp.login()
            if group:
                psp.join_group(group)
        return psp

    def emulator(self, instance=1, join=True, **kwargs):
        emu = RawEmulator(self.server.address, instance, **kwargs)
        self._cleanup.append(emu)
        if join:
            emu.join()
        return emu

    def settle(self, *psps):
        """Wait until every given PSP sees all the others as peers."""
        want = len(psps) - 1
        ok = wait_until(lambda: all(len(p.peers()) >= want for p in psps))
        self.assertTrue(ok, "peers did not appear")


def u32(value):
    return struct.pack("<i", value)
