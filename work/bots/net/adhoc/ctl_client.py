"""Client for the ad hoc control server (TCP 27312).

One AdhocctlClient is one fake PSP's presence on the server: it logs in with
a MAC, nickname and product code, joins a group, keeps the connection alive
with pings and tracks the other members of the group. PDP and PTP sockets
use its peer table to translate between MAC addresses and loopback IPs.
"""

import collections
import queue
import socket
import threading
import time

from . import constants as c
from . import wire
from .addresses import (format_mac, is_loopback, mac_key, mac_match, parse_mac,
                        require_loopback)


class AdhocError(Exception):
    pass


class AdhocStateError(AdhocError):
    """The call is not allowed in the current state (the server would kick us)."""


class AdhocTimeout(AdhocError):
    pass


class Peer:
    """Another member of our group, as announced by the server."""

    __slots__ = ("mac", "nickname", "ip", "port_offset")

    def __init__(self, mac, nickname, ip, port_offset):
        self.mac = mac
        self.nickname = nickname
        self.ip = ip
        self.port_offset = port_offset

    def __repr__(self):
        return "Peer(%s, %r, %s)" % (format_mac(self.mac), self.nickname, self.ip)


CtlEvent = collections.namedtuple("CtlEvent", "kind peer data")
# kind: "peer_joined" (peer), "peer_left" (peer), "connected" (data=bssid mac),
#       "chat" (data=(nickname, message)), "closed" (data=reason str)


class AdhocctlClient:
    def __init__(self, mac, nickname, local_ip, product_code=c.FTB2_PRODUCT_CODE,
                 server=("127.0.0.1", c.SERVER_PORT), port_offset=c.DEFAULT_PORT_OFFSET,
                 ping_interval=c.PING_INTERVAL):
        self.mac = parse_mac(mac)
        self.nickname = nickname
        self.local_ip = require_loopback(local_ip)
        self.product_code = product_code
        self.server = (require_loopback(server[0]), int(server[1]))
        self.port_offset = int(port_offset)
        self.ping_interval = float(ping_interval)

        self.group = None           # group name while in a group
        self.bssid = None           # MAC the server reported as group founder
        self.events = queue.Queue()

        self._sock = None
        self._thread = None
        self._stop = threading.Event()
        self._lock = threading.RLock()
        self._send_lock = threading.Lock()
        self._peers = {}            # mac_key -> Peer
        self._connected = threading.Event()
        self._scan_done = threading.Event()
        self._scan_results = []
        self._scan_pending = None
        self._closed_reason = None

    # -- lifecycle ---------------------------------------------------------

    def login(self, timeout=5.0):
        """Open the TCP connection and send the login packet.

        The server sends no reply to a login. A bad login (duplicate source
        IP, bad product code, empty name) shows up as the connection closing.
        """
        if self._sock is not None:
            raise AdhocStateError("already logged in")
        packet = wire.pack_login(self.mac, self.nickname, self.product_code)
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_KEEPALIVE, 1)
            # The server tells users apart by source IP, so the source address
            # is this fake PSP's identity and must be bound explicitly.
            sock.bind((self.local_ip, 0))
            sock.settimeout(timeout)
            sock.connect(self.server)
            sock.sendall(packet)
        except OSError:
            sock.close()
            raise
        sock.settimeout(0.05)
        self._sock = sock
        self._stop.clear()
        self._closed_reason = None
        self._thread = threading.Thread(target=self._run, name="adhocctl-%s" % self.local_ip,
                                        daemon=True)
        self._thread.start()

    def close(self):
        """Drop the connection. The server then removes us from our group."""
        self._stop.set()
        sock = self._sock
        if sock is not None:
            try:
                sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
        thread = self._thread
        if thread is not None and thread is not threading.current_thread():
            thread.join(2.0)
        if sock is not None:
            sock.close()
        self._sock = None
        self._thread = None
        with self._lock:
            self._peers.clear()
            self.group = None
            self.bssid = None

    @property
    def online(self):
        return self._sock is not None and self._closed_reason is None

    # -- group membership --------------------------------------------------

    def join_group(self, group=c.FTB2_GROUP_NAME, timeout=5.0):
        """Create or join `group` (the server does not tell the two apart).

        Returns the BSSID MAC: the MAC of the member that founded the group,
        or our own MAC when we are first in.
        """
        self._require_online()
        with self._lock:
            if self.group is not None:
                raise AdhocStateError("already in group %r; leave it first" % self.group)
            packet = wire.pack_connect(group)
            self._connected.clear()
            self.group = wire.decode_group(packet[1:])
        self._send(packet)
        answered = self._connected.wait(timeout)
        if self.bssid is None:
            with self._lock:
                self.group = None
            if not self.online:
                raise AdhocStateError("logged out by the server (%s)" % self._closed_reason)
            if not answered:
                raise AdhocTimeout("no BSSID reply for group %r" % (group,))
        return self.bssid

    def leave_group(self):
        """Leave the current group. No-op when not in one."""
        with self._lock:
            if self.group is None:
                return
            self.group = None
            self.bssid = None
            self._peers.clear()
        if self.online:
            self._send(wire.pack_disconnect())

    def scan(self, timeout=5.0):
        """List this product's groups as [(group_name, founder_mac)].

        Only allowed while not in a group; the server logs out a user that
        scans from inside one.
        """
        self._require_online()
        with self._lock:
            if self.group is not None:
                raise AdhocStateError("cannot scan while in a group")
            self._scan_pending = []
            self._scan_done.clear()
        self._send(wire.pack_scan())
        answered = self._scan_done.wait(timeout)
        if not self.online:
            raise AdhocStateError("logged out by the server (%s)" % self._closed_reason)
        if not answered:
            raise AdhocTimeout("no scan reply")
        return list(self._scan_results)

    def send_chat(self, message):
        self._require_online()
        if self.group is None:
            raise AdhocStateError("cannot chat outside a group")
        self._send(wire.pack_chat(message))

    # -- peer table --------------------------------------------------------

    def peers(self):
        with self._lock:
            return list(self._peers.values())

    def resolve_mac(self, mac):
        """Peer for a MAC (compared on bytes 1..5), or None."""
        with self._lock:
            return self._peers.get(mac_key(mac))

    def resolve_ip(self, ip):
        """Peer whose server-visible address is `ip`, or None."""
        with self._lock:
            for peer in self._peers.values():
                if peer.ip == ip:
                    return peer
        return None

    def is_local_mac(self, mac):
        return mac_match(mac, self.mac)

    def wait_for_peer(self, mac=None, timeout=5.0):
        """Block until a peer (a specific MAC, or any) is in the table."""
        deadline = time.monotonic() + timeout
        while True:
            peer = self.resolve_mac(mac) if mac is not None else next(iter(self.peers()), None)
            if peer is not None:
                return peer
            if time.monotonic() >= deadline or not self.online:
                raise AdhocTimeout("peer did not appear")
            time.sleep(0.01)

    def get_event(self, timeout=None):
        """Next CtlEvent, or None on timeout (timeout=0 polls)."""
        try:
            if timeout == 0:
                return self.events.get_nowait()
            return self.events.get(timeout=timeout)
        except queue.Empty:
            return None

    # -- internals ---------------------------------------------------------

    def _require_online(self):
        if not self.online:
            raise AdhocStateError("not logged in (%s)" % (self._closed_reason or "never connected"))

    def _send(self, data):
        sock = self._sock
        if sock is None:
            raise AdhocStateError("not logged in")
        try:
            with self._send_lock:
                sock.sendall(data)
        except OSError as exc:
            raise AdhocStateError("connection to the server is gone: %s" % exc)

    def _run(self):
        sock = self._sock
        splitter = wire.StreamSplitter(wire.S2C_SIZES)
        last_ping = time.monotonic()
        reason = "closed locally"
        try:
            while not self._stop.is_set():
                now = time.monotonic()
                if now - last_ping >= self.ping_interval:
                    self._send(wire.pack_ping())
                    last_ping = now
                try:
                    data = sock.recv(4096)
                except socket.timeout:
                    continue
                if not data:
                    reason = "server closed the connection"
                    break
                for packet in splitter.feed(data):
                    self._handle(wire.unpack_s2c(packet))
        except (OSError, wire.ProtocolError, AdhocError, ValueError) as exc:
            if not self._stop.is_set():
                reason = "connection error: %s" % exc
        self._closed_reason = reason
        with self._lock:
            self._peers.clear()
            self.group = None
            self.bssid = None
        self._connected.set()       # wake anything waiting on a reply
        self._scan_done.set()
        self.events.put(CtlEvent("closed", None, reason))

    def _handle(self, msg):
        if isinstance(msg, wire.PeerConnect):
            if not is_loopback(msg.ip):
                return  # offline only: never learn an address outside this machine
            peer = Peer(bytes(msg.mac), msg.nickname, msg.ip, self.port_offset)
            with self._lock:
                self._peers[mac_key(peer.mac)] = peer
            self.events.put(CtlEvent("peer_joined", peer, None))
        elif isinstance(msg, wire.PeerDisconnect):
            with self._lock:
                gone = [k for k, p in self._peers.items() if p.ip == msg.ip]
                peers = [self._peers.pop(k) for k in gone]
            for peer in peers:
                self.events.put(CtlEvent("peer_left", peer, None))
        elif isinstance(msg, wire.Bssid):
            with self._lock:
                self.bssid = bytes(msg.mac)
            self._connected.set()
            self.events.put(CtlEvent("connected", None, bytes(msg.mac)))
        elif isinstance(msg, wire.ScanResult):
            if self._scan_pending is not None:
                self._scan_pending.append((msg.group, bytes(msg.host_mac)))
        elif isinstance(msg, wire.ScanComplete):
            self._scan_results = self._scan_pending or []
            self._scan_pending = None
            self._scan_done.set()
        elif isinstance(msg, wire.ChatMessage):
            self.events.put(CtlEvent("chat", None, (msg.nickname, msg.message)))
