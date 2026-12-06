"""Standard-library client for the PPSSPP debugger (ws://127.0.0.1:<port>/debugger), FTB355.

The package's Python has no site-packages, so the WebSocket is done here by hand: the opening
handshake, masked text frames out, text/ping/close frames in. Calls are synchronous: send one
request with a ticket, read until the reply with that ticket comes back (events in between are
dropped). Only 127.0.0.1 is ever contacted.
"""
import base64
import json
import os
import socket
import struct

HOST = "127.0.0.1"


class DebuggerGone(Exception):
    """The socket closed or timed out: PPSSPP quit, restarted or is not up yet."""


class Debugger:
    def __init__(self, port, timeout=3.0):
        self.port = port
        self.ticket = 0
        try:
            self.sock = socket.create_connection((HOST, port), timeout=timeout)
            key = base64.b64encode(os.urandom(16)).decode()
            req = ("GET /debugger HTTP/1.1\r\nHost: %s:%d\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                   "Sec-WebSocket-Key: %s\r\nSec-WebSocket-Version: 13\r\n\r\n" % (HOST, port, key))
            self.sock.sendall(req.encode())
            head = b""
            while b"\r\n\r\n" not in head:
                chunk = self.sock.recv(4096)
                if not chunk:
                    raise DebuggerGone("handshake closed")
                head += chunk
            if b" 101 " not in head.split(b"\r\n", 1)[0]:
                raise DebuggerGone("handshake refused")
            self.buf = head.split(b"\r\n\r\n", 1)[1]
        except OSError as e:
            raise DebuggerGone(str(e))

    # -- frames --------------------------------------------------------------------------
    def _send(self, opcode, data):
        n = len(data)
        head = bytes([0x80 | opcode])
        if n < 126:
            head += bytes([0x80 | n])
        elif n < 65536:
            head += bytes([0x80 | 126]) + struct.pack(">H", n)
        else:
            head += bytes([0x80 | 127]) + struct.pack(">Q", n)
        mask = os.urandom(4)
        body = bytes(b ^ mask[i & 3] for i, b in enumerate(data)) if n < 4096 else _xor(data, mask)
        try:
            self.sock.sendall(head + mask + body)
        except OSError as e:
            raise DebuggerGone(str(e))

    def _need(self, n):
        while len(self.buf) < n:
            try:
                chunk = self.sock.recv(65536)
            except OSError as e:
                raise DebuggerGone(str(e))
            if not chunk:
                raise DebuggerGone("closed")
            self.buf += chunk
        out, self.buf = self.buf[:n], self.buf[n:]
        return out

    def _frame(self):
        """One whole message (fragments joined): (opcode, bytes)."""
        parts, first = [], None
        while True:
            b0, b1 = self._need(2)
            op, fin = b0 & 0x0F, b0 & 0x80
            n = b1 & 0x7F
            if n == 126:
                n = struct.unpack(">H", self._need(2))[0]
            elif n == 127:
                n = struct.unpack(">Q", self._need(8))[0]
            mask = self._need(4) if b1 & 0x80 else None
            data = self._need(n)
            if mask:
                data = _xor(data, mask)
            if op == 9:                                  # ping
                self._send(10, data)
                continue
            if op == 10:
                continue
            if op == 8:
                raise DebuggerGone("closed by PPSSPP")
            if op != 0:
                first = op
            parts.append(data)
            if fin:
                return first, b"".join(parts)

    # -- calls ---------------------------------------------------------------------------
    def call(self, event, **params):
        self.ticket += 1
        tk = self.ticket
        self._send(1, json.dumps(dict(event=event, ticket=tk, **params)).encode())
        while True:
            op, data = self._frame()
            if op != 1:
                continue
            try:
                msg = json.loads(data)
            except ValueError:
                continue
            if msg.get("ticket") != tk:
                continue
            if msg.get("event") == "error":
                raise RuntimeError("%s: %s" % (event, msg.get("message")))
            return msg

    def read(self, addr, size):
        return base64.b64decode(self.call("memory.read", address=int(addr), size=int(size))["base64"])

    def write(self, addr, data):
        self.call("memory.write", address=int(addr), base64=base64.b64encode(bytes(data)).decode())

    def read_u32(self, addr):
        return struct.unpack("<I", self.read(addr, 4))[0]

    def read_f32(self, addr, n=1):
        return struct.unpack("<%df" % n, self.read(addr, 4 * n))

    def game_id(self):
        g = self.call("game.status").get("game") or {}
        return g.get("id")

    def close(self):
        try:
            self._send(8, b"")
        except DebuggerGone:
            pass
        try:
            self.sock.close()
        except OSError:
            pass


def _xor(data, mask):
    m = (mask * (len(data) // 4 + 1))[:len(data)]
    return (int.from_bytes(data, "little") ^ int.from_bytes(m, "little")).to_bytes(len(data), "little")
