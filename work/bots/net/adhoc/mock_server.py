"""A stand-in for PPSSPP's built-in ad hoc server, for tests and local use.

It follows Core/HLE/proAdhocServer.cpp (v1.20.4) rule for rule: users are
told apart by source IP, a second connection from the same IP is closed at
once, and any out-of-state request logs the user out. Tests run the fake PSP
library against it with no emulator. It can also serve real PPSSPP
instances: run `python -m adhoc.mock_server` and PPSSPP skips starting its
own server when it finds port 27312 already answering.

It listens on loopback only.
"""

import selectors
import socket
import threading
import time

from . import constants as c
from . import wire
from .addresses import require_loopback

SHUTDOWN_MESSAGE = b"ADHOC SERVER HUB IS SHUTTING DOWN!"

# Product codes the real server folds together (default_crosslinks). Only the
# entry that maps onto UCUS98645 is carried here; pass more through `crosslinks`.
DEFAULT_CROSSLINKS = {b"UCES00543": b"UCUS98645"}


class _User:
    def __init__(self, sock, ip):
        self.sock = sock
        self.ip = ip
        self.splitter = wire.StreamSplitter(wire.C2S_SIZES)
        self.last_recv = time.monotonic()
        self.mac = None
        self.name = None
        self.product = None         # set once logged in
        self.group = None           # group name bytes (8) while in a group


class MockAdhocServer:
    def __init__(self, host="127.0.0.1", port=c.SERVER_PORT, user_timeout=c.SERVER_USER_TIMEOUT,
                 crosslinks=None):
        self.host = require_loopback(host)
        self.port = port
        self.user_timeout = user_timeout
        self.crosslinks = dict(DEFAULT_CROSSLINKS if crosslinks is None else crosslinks)
        self.log = []               # (event, detail) tuples, for tests and debugging
        self._listener = None
        self._sel = None
        self._thread = None
        self._stop = threading.Event()
        self._lock = threading.RLock()
        self._users = []            # newest first
        self._groups = {}           # (product, group) -> [users], newest first

    # -- lifecycle ---------------------------------------------------------

    def start(self):
        listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            # Windows: refuse to share the port with a server that is already
            # there (SO_REUSEADDR would let both bind and split the logins).
            listener.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        else:
            listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            listener.bind((self.host, self.port))
        except OSError:
            listener.close()
            raise
        listener.listen(128)
        listener.setblocking(False)
        self.port = listener.getsockname()[1]
        self._listener = listener
        self._sel = selectors.DefaultSelector()
        self._sel.register(listener, selectors.EVENT_READ, None)
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="adhoc-server", daemon=True)
        self._thread.start()
        return self

    def stop(self):
        if self._thread is None:
            return
        self._stop.set()
        self._thread.join(2.0)
        with self._lock:
            for user in list(self._users):
                if user.group is not None:
                    self._send(user, wire.pack_chat_s2c(SHUTDOWN_MESSAGE, b""))
            for user in list(self._users):
                self._logout(user, "server shutdown")
        self._sel.unregister(self._listener)
        self._listener.close()
        self._sel.close()
        self._thread = None

    def __enter__(self):
        return self.start()

    def __exit__(self, *exc):
        self.stop()

    @property
    def address(self):
        return (self.host, self.port)

    # -- inspection (thread safe snapshots) --------------------------------

    def users(self):
        """[(ip, mac, nickname, product, group)] for logged-in users."""
        with self._lock:
            return [(u.ip, u.mac, wire.decode_nickname(u.name), u.product.decode("ascii"),
                     wire.decode_group(u.group) if u.group else None)
                    for u in self._users if u.product is not None]

    def group_members(self, group, product=c.FTB2_PRODUCT_CODE):
        key = (product.encode("ascii"), wire.encode_group(group))
        with self._lock:
            return [u.mac for u in self._groups.get(key, [])]

    # -- main loop ---------------------------------------------------------

    def _run(self):
        while not self._stop.is_set():
            for key, _ in self._sel.select(0.02):
                with self._lock:
                    if key.data is None:
                        self._accept()
                    else:
                        self._read(key.data)
            now = time.monotonic()
            with self._lock:
                for user in list(self._users):
                    if now - user.last_recv >= self.user_timeout:
                        self._logout(user, "timed out")

    def _accept(self):
        while True:
            try:
                sock, (ip, _port) = self._listener.accept()
            except (BlockingIOError, OSError):
                return
            if any(u.ip == ip for u in self._users):
                self.log.append(("duplicate_ip", ip))
                sock.close()
                continue
            sock.setblocking(False)
            sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            user = _User(sock, ip)
            self._users.insert(0, user)
            self._sel.register(sock, selectors.EVENT_READ, user)
            self.log.append(("connected", ip))

    def _read(self, user):
        if user not in self._users:
            return
        try:
            data = user.sock.recv(4096)
        except BlockingIOError:
            return
        except OSError:
            data = b""
        if not data:
            self._logout(user, "connection closed")
            return
        user.last_recv = time.monotonic()
        try:
            packets = user.splitter.feed(data)
        except wire.ProtocolError:
            self._logout(user, "invalid opcode")
            return
        for packet in packets:
            if user not in self._users:
                return
            self._dispatch(user, packet)

    def _dispatch(self, user, packet):
        op = packet[0]
        if user.product is None:
            if op != c.OPCODE_LOGIN:
                self._logout(user, "opcode %d before login" % op)
                return
            self._login(user, wire.unpack_login(packet))
        elif op == c.OPCODE_PING:
            pass
        elif op == c.OPCODE_CONNECT:
            self._connect(user, wire.unpack_connect(packet).group)
        elif op == c.OPCODE_DISCONNECT:
            self._disconnect(user)
        elif op == c.OPCODE_SCAN:
            self._scan(user)
        elif op == c.OPCODE_CHAT:
            self._chat(user, wire.unpack_chat_c2s(packet).message)
        else:
            self._logout(user, "opcode %d while logged in" % op)

    # -- request handlers --------------------------------------------------

    def _login(self, user, login):
        ok = (wire.valid_product(login.product)
              and login.mac not in (c.BROADCAST_MAC, c.ZERO_MAC)
              and login.nickname[0] != 0)
        if not ok:
            self._logout(user, "invalid login")
            return
        if any(u.mac == login.mac for u in self._users if u is not user):
            self.log.append(("duplicate_mac", login.mac))   # the real server only warns
        user.mac = bytes(login.mac)
        user.name = bytes(login.nickname)
        user.product = self.crosslinks.get(bytes(login.product), bytes(login.product))
        self.log.append(("login", (user.ip, user.mac)))

    def _connect(self, user, group):
        if not wire.valid_group(group) or user.group is not None:
            self._logout(user, "bad group join")
            return
        key = (user.product, bytes(group))
        members = self._groups.setdefault(key, [])
        bssid = user.mac
        for peer in members:                # newest first; the last one founded the group
            self._send(peer, wire.pack_peer_connect(user.name, user.mac, user.ip))
            self._send(user, wire.pack_peer_connect(peer.name, peer.mac, peer.ip))
            bssid = peer.mac
        members.insert(0, user)
        user.group = bytes(group)
        self._send(user, wire.pack_bssid(bssid))
        self.log.append(("join", (user.ip, wire.decode_group(group))))

    def _disconnect(self, user, logout_if_not_in_group=True):
        if user.group is None:
            if logout_if_not_in_group:
                self._logout(user, "left a group without being in one")
            return
        key = (user.product, user.group)
        members = self._groups.get(key, [])
        if user in members:
            members.remove(user)
        for peer in members:
            self._send(peer, wire.pack_peer_disconnect(user.ip))
        if not members:
            self._groups.pop(key, None)
        self.log.append(("leave", (user.ip, wire.decode_group(user.group))))
        user.group = None

    def _scan(self, user):
        if user.group is not None:
            self._logout(user, "scan from inside a group")
            return
        for (product, group), members in reversed(list(self._groups.items())):
            if product == user.product and members:
                self._send(user, wire.pack_scan_result(group, members[-1].mac))
        self._send(user, wire.pack_scan_complete())

    def _chat(self, user, message):
        if user.group is None:
            self._logout(user, "chat outside a group")
            return
        text = message[:63].split(b"\x00", 1)[0]
        for peer in self._groups.get((user.product, user.group), []):
            if peer is not user:
                self._send(peer, wire.pack_chat_s2c(text, user.name))

    def _logout(self, user, reason):
        if user not in self._users:
            return
        if user.group is not None:
            self._disconnect(user, logout_if_not_in_group=False)
        self._users.remove(user)
        try:
            self._sel.unregister(user.sock)
        except (KeyError, ValueError):
            pass
        user.sock.close()
        self.log.append(("logout", (user.ip, reason)))

    def _send(self, user, data):
        try:
            user.sock.sendall(data)
        except OSError:
            pass


def main(argv=None):
    import argparse

    parser = argparse.ArgumentParser(description="Local ad hoc server (loopback only).")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=c.SERVER_PORT)
    args = parser.parse_args(argv)
    server = MockAdhocServer(args.host, args.port).start()
    print("ad hoc server listening on %s:%d" % server.address)
    try:
        while True:
            time.sleep(1.0)
    except KeyboardInterrupt:
        pass
    finally:
        server.stop()


if __name__ == "__main__":
    main()
