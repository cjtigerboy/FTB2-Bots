"""A stand-in for the PPSSPP debugger for plugin tests: a WebSocket server on 127.0.0.1 that
answers game.status, memory.read and memory.write on a 1 MB bytearray at 0x08800000."""
import base64
import hashlib
import json
import socket
import struct
import threading

BASE = 0x08800000
GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"


class FakePPSSPP:
    def __init__(self, game_id="UCUS98645"):
        self.mem = bytearray(0x100000)
        self.game_id = game_id
        self.calls = []
        self.srv = socket.socket()
        self.srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.srv.bind(("127.0.0.1", 0))
        self.srv.listen(4)
        self.port = self.srv.getsockname()[1]
        self.conns = []
        threading.Thread(target=self._accept, daemon=True).start()

    def _accept(self):
        while True:
            try:
                c, _ = self.srv.accept()
            except OSError:
                return
            self.conns.append(c)
            threading.Thread(target=self._serve, args=(c,), daemon=True).start()

    def _recv(self, c, n, buf):
        while len(buf[0]) < n:
            d = c.recv(65536)
            if not d:
                raise OSError("closed")
            buf[0] += d
        out, buf[0] = buf[0][:n], buf[0][n:]
        return out

    def _serve(self, c):
        try:
            head = b""
            while b"\r\n\r\n" not in head:
                head += c.recv(4096)
            key = [l.split(b":", 1)[1].strip() for l in head.split(b"\r\n") if l.lower().startswith(b"sec-websocket-key")][0]
            acc = base64.b64encode(hashlib.sha1(key + GUID.encode()).digest())
            c.sendall(b"HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                      b"Sec-WebSocket-Accept: " + acc + b"\r\n\r\n")
            buf = [head.split(b"\r\n\r\n", 1)[1]]
            c.sendall(self._frame(json.dumps({"event": "log", "message": "hello"}).encode(), ping=True))
            while True:
                b0, b1 = self._recv(c, 2, buf)
                n = b1 & 0x7F
                if n == 126:
                    n = struct.unpack(">H", self._recv(c, 2, buf))[0]
                elif n == 127:
                    n = struct.unpack(">Q", self._recv(c, 8, buf))[0]
                mask = self._recv(c, 4, buf)
                data = bytes(x ^ mask[i & 3] for i, x in enumerate(self._recv(c, n, buf)))
                if b0 & 0x0F == 8:
                    return
                if b0 & 0x0F != 1:
                    continue
                c.sendall(self._frame(json.dumps(self.answer(json.loads(data))).encode()))
        except (OSError, IndexError):
            pass
        finally:
            c.close()

    @staticmethod
    def _frame(data, ping=False):
        n = len(data)
        head = b"\x81" + (bytes([n]) if n < 126 else (b"\x7e" + struct.pack(">H", n) if n < 65536 else b"\x7f" + struct.pack(">Q", n)))
        return (b"\x89\x00" if ping else b"") + head + data

    def answer(self, m):
        ev, tk = m["event"], m.get("ticket")
        self.calls.append(ev)
        if ev == "game.status":
            return {"event": ev, "ticket": tk, "game": {"id": self.game_id}}
        if ev == "memory.read":
            o = m["address"] - BASE
            if o < 0 or o + m["size"] > len(self.mem):
                return {"event": "error", "ticket": tk, "message": "Invalid address"}
            return {"event": ev, "ticket": tk, "base64": base64.b64encode(bytes(self.mem[o:o + m["size"]])).decode()}
        if ev == "memory.write":
            o = m["address"] - BASE
            d = base64.b64decode(m["base64"])
            self.mem[o:o + len(d)] = d
            return {"event": ev, "ticket": tk}
        return {"event": "error", "ticket": tk, "message": "unknown"}

    def drop_all(self):
        for c in self.conns:
            try:
                c.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
        self.conns = []

    def close(self):
        self.drop_all()
        try:
            self.srv.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        self.srv.close()
