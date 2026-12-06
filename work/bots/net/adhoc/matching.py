"""sceNetAdhocMatching, as PPSSPP v1.20.4 speaks it.

Matching packets are PDP datagrams on the matching port. This module follows
the packet handlers in Core/HLE/sceNetAdhocMatching.cpp so that a fake PSP
can host (parent), join (child) or pair (P2P) with a real PPSSPP instance.

Where PPSSPP leaves a stale entry in its member list (peers marked with
lastping = 0 and never freed), this module simply removes the member; the
bytes on the wire are the same.
"""

import collections
import queue
import threading
import time

from . import constants as c
from . import wire
from .addresses import mac_key, parse_mac
from .ctl_client import AdhocError
from .pdp import PdpSocket

MatchingEvent = collections.namedtuple("MatchingEvent", "event mac data")

_ESTABLISHED = (c.MATCHING_PEER_PARENT, c.MATCHING_PEER_CHILD, c.MATCHING_PEER_P2P)


class MatchingError(AdhocError):
    pass


class _Member:
    __slots__ = ("mac", "state", "last_ping")

    def __init__(self, mac, state, now):
        self.mac = mac
        self.state = state
        self.last_ping = now


class MatchingContext:
    def __init__(self, ctl, mode, port, max_peers=16, hello_interval=1.0,
                 keepalive_interval=2.0, init_count=3, rexmt_interval=1.0, hello_data=b""):
        """Arguments mirror sceNetAdhocMatchingCreate, with times in seconds."""
        if mode not in (c.MATCHING_MODE_PARENT, c.MATCHING_MODE_CHILD, c.MATCHING_MODE_P2P):
            raise ValueError("bad matching mode %r" % (mode,))
        self._ctl = ctl
        self.mode = mode
        self.port = port
        self.max_peers = max_peers
        self.hello_interval = hello_interval
        self.keepalive_interval = keepalive_interval if keepalive_interval > 0 else c.PING_INTERVAL
        # PPSSPP: (keepalive_int + rexmt_int) * init_count + 500 ms
        self.timeout = (keepalive_interval + rexmt_interval) * init_count + 0.5
        self.hello_data = bytes(hello_data)
        self.events = queue.Queue()

        self._lock = threading.RLock()
        self._members = []          # newest first, like PPSSPP's linked list
        self._peer_port = {}        # mac_key -> matching port the peer sends from
        self._sock = None
        self._thread = None
        self._stop = threading.Event()

    # -- lifecycle ---------------------------------------------------------

    def start(self):
        if self._sock is not None:
            raise MatchingError("already running")
        self._sock = PdpSocket(self._ctl, self.port)
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="matching-%d" % self.port, daemon=True)
        self._thread.start()

    def stop(self):
        """Say BYE to established members and close the matching socket."""
        if self._sock is None:
            return
        self._stop.set()
        self._thread.join(2.0)
        with self._lock:
            for m in self._members:
                if m.state in _ESTABLISHED or m.state == c.MATCHING_PEER_CANCEL_IN_PROGRESS:
                    self._send(m.mac, wire.pack_matching_bye())
            self._members = []
            self._peer_port.clear()
        self._sock.close()
        self._sock = None
        self._thread = None

    def get_event(self, timeout=None):
        """Next MatchingEvent, or None on timeout (timeout=0 polls)."""
        try:
            if timeout == 0:
                return self.events.get_nowait()
            return self.events.get(timeout=timeout)
        except queue.Empty:
            return None

    def wait_event(self, event, timeout=5.0):
        """Discard events until one of type `event` arrives; None on timeout."""
        deadline = time.monotonic() + timeout
        while True:
            left = deadline - time.monotonic()
            if left <= 0:
                return None
            ev = self.get_event(left)
            if ev is not None and ev.event == event:
                return ev

    # -- game-facing calls -------------------------------------------------

    def set_hello_data(self, data):
        self.hello_data = bytes(data)

    def select_target(self, mac, opt=b""):
        """sceNetAdhocMatchingSelectTarget: join an offer, or accept a request."""
        mac = parse_mac(mac)
        with self._lock:
            self._require_running()
            peer = self._find(mac)
            if peer is None:
                raise MatchingError("unknown target")
            if self.mode == c.MATCHING_MODE_PARENT:
                if peer.state == c.MATCHING_PEER_CHILD:
                    raise MatchingError("already established")
                if self._count_children() >= self.max_peers - 1:
                    raise MatchingError("room is full")
                if peer.state == c.MATCHING_PEER_INCOMING_REQUEST:
                    peer.state = c.MATCHING_PEER_CHILD
                    peer.last_ping = time.monotonic()
                    siblings = [m.mac for m in self._members
                                if m is not peer and m.state == c.MATCHING_PEER_CHILD]
                    self._send(peer.mac, wire.pack_matching_accept(opt, siblings))
                    self._emit(c.MATCHING_EVENT_ESTABLISHED, peer.mac)
                    for sib in siblings:
                        self._send(sib, wire.pack_matching_birth(peer.mac))
                    return
            else:
                partner = self._find_state(c.MATCHING_PEER_PARENT if self.mode == c.MATCHING_MODE_CHILD
                                           else c.MATCHING_PEER_P2P)
                if partner is not None:
                    raise MatchingError("already established")
                if self._find_state(c.MATCHING_PEER_OUTGOING_REQUEST) is not None:
                    raise MatchingError("request in progress")
                if peer.state == c.MATCHING_PEER_OFFER:
                    peer.state = c.MATCHING_PEER_OUTGOING_REQUEST
                    peer.last_ping = time.monotonic()
                    self._send(peer.mac, wire.pack_matching_join(opt))
                    return
                if self.mode == c.MATCHING_MODE_P2P and peer.state == c.MATCHING_PEER_INCOMING_REQUEST:
                    peer.state = c.MATCHING_PEER_P2P
                    peer.last_ping = time.monotonic()
                    self._send(peer.mac, wire.pack_matching_accept(opt, ()))
                    self._emit(c.MATCHING_EVENT_ESTABLISHED, peer.mac)
                    return
            raise MatchingError("target not ready")

    def cancel_target(self, mac, opt=b""):
        """sceNetAdhocMatchingCancelTarget[WithOpt]: leave, deny or kick."""
        mac = parse_mac(mac)
        with self._lock:
            self._require_running()
            peer = self._find(mac)
            if peer is None:
                return
            st = peer.state
            if self.mode == c.MATCHING_MODE_CHILD:
                if st in (c.MATCHING_PEER_PARENT, c.MATCHING_PEER_OUTGOING_REQUEST):
                    self._send(peer.mac, wire.pack_matching_cancel(opt))
                    self._members = []
            elif self.mode == c.MATCHING_MODE_PARENT:
                if st in (c.MATCHING_PEER_CHILD, c.MATCHING_PEER_INCOMING_REQUEST):
                    self._send(peer.mac, wire.pack_matching_cancel(opt))
                    if st == c.MATCHING_PEER_CHILD:
                        self._bury_child(peer, say_bye=True)
                    else:
                        self._remove(peer)
            else:
                if st in (c.MATCHING_PEER_P2P, c.MATCHING_PEER_INCOMING_REQUEST):
                    self._send(peer.mac, wire.pack_matching_cancel(opt))
                    self._remove(peer)

    def send_data(self, mac, data):
        """sceNetAdhocMatchingSendData to one established member."""
        mac = parse_mac(mac)
        with self._lock:
            self._require_running()
            peer = self._find(mac)
            if peer is None:
                raise MatchingError("unknown target")
            if peer.state not in _ESTABLISHED:
                raise MatchingError("not established")
            self._send(peer.mac, wire.pack_matching_bulk(data))
            self._emit(c.MATCHING_EVENT_DATA_ACK, peer.mac)

    def members(self):
        """MACs of the session: ourselves first, then established members."""
        with self._lock:
            return [self._ctl.mac] + [m.mac for m in self._members if m.state in _ESTABLISHED]

    def member_state(self, mac):
        with self._lock:
            peer = self._find(parse_mac(mac))
            return peer.state if peer is not None else None

    def offers(self):
        """MACs currently advertising a room to us (child and P2P modes)."""
        with self._lock:
            return [m.mac for m in self._members if m.state == c.MATCHING_PEER_OFFER]

    # -- helpers -----------------------------------------------------------

    def _require_running(self):
        if self._sock is None:
            raise MatchingError("not running")

    def _find(self, mac):
        key = mac_key(mac)
        for m in self._members:
            if mac_key(m.mac) == key:
                return m
        return None

    def _find_state(self, state):
        for m in self._members:
            if m.state == state:
                return m
        return None

    def _count_children(self):
        return sum(1 for m in self._members if m.state == c.MATCHING_PEER_CHILD)

    def _add(self, mac, state):
        m = _Member(bytes(mac), state, time.monotonic())
        self._members.insert(0, m)
        return m

    def _remove(self, peer):
        if peer in self._members:
            self._members.remove(peer)

    def _emit(self, event, mac, data=b""):
        self.events.put(MatchingEvent(event, bytes(mac), bytes(data)))

    def _send(self, mac, packet):
        port = self._peer_port.get(mac_key(mac), self.port)
        self._sock.send(mac, port, packet)

    def _send_all_ctl_peers(self, packet):
        # PPSSPP sends HELLO and PING to every adhocctl group member, not just
        # to matching members.
        for peer in self._ctl.peers():
            self._send(peer.mac, packet)

    def _bury_child(self, peer, say_bye):
        """Parent only: tell the other children a child is gone, then drop it."""
        for m in self._members:
            if m is not peer and m.state == c.MATCHING_PEER_CHILD:
                self._send(m.mac, wire.pack_matching_death(peer.mac))
        if say_bye:
            self._send(peer.mac, wire.pack_matching_bye())
        self._remove(peer)

    # -- worker thread -----------------------------------------------------

    def _run(self):
        last_hello = 0.0
        last_ping = 0.0
        while not self._stop.is_set():
            now = time.monotonic()
            with self._lock:
                if self._wants_members() and self.hello_interval > 0 \
                        and now - last_hello >= self.hello_interval:
                    self._send_all_ctl_peers(wire.pack_matching_hello(self.hello_data))
                    last_hello = now
                if now - last_ping >= self.keepalive_interval:
                    self._handle_timeouts(now)
                    self._send_all_ctl_peers(wire.pack_matching_ping())
                    last_ping = now
            got = self._sock.recv(0.01)
            while got is not None:
                with self._lock:
                    self._on_datagram(*got)
                got = self._sock.recv(0)

    def _wants_members(self):
        if self.mode == c.MATCHING_MODE_PARENT:
            return self._count_children() < self.max_peers - 1
        if self.mode == c.MATCHING_MODE_P2P:
            return self._find_state(c.MATCHING_PEER_P2P) is None
        return False

    def _handle_timeouts(self, now):
        for m in list(self._members):
            if now - m.last_ping <= self.timeout:
                continue
            if self.mode == c.MATCHING_MODE_PARENT:
                if m.state == c.MATCHING_PEER_CHILD:
                    self._emit(c.MATCHING_EVENT_TIMEOUT, m.mac)
                    self._bury_child(m, say_bye=True)
                elif m.state == c.MATCHING_PEER_INCOMING_REQUEST:
                    self._remove(m)
            elif self.mode == c.MATCHING_MODE_CHILD:
                if m.state == c.MATCHING_PEER_PARENT:
                    self._emit(c.MATCHING_EVENT_TIMEOUT, m.mac)
                    self._send(m.mac, wire.pack_matching_cancel())
                    self._members = []
                    return
                if m.state in (c.MATCHING_PEER_OFFER, c.MATCHING_PEER_OUTGOING_REQUEST):
                    self._remove(m)
            else:
                self._emit(c.MATCHING_EVENT_TIMEOUT, m.mac)
                self._send(m.mac, wire.pack_matching_cancel())
                self._remove(m)

    def _on_datagram(self, src_mac, src_port, data):
        pkt = wire.unpack_matching(data)
        self._peer_port[mac_key(src_mac)] = src_port
        if pkt is None:
            if data and data[0] == c.MATCHING_PACKET_JOIN and self.mode != c.MATCHING_MODE_CHILD:
                self._send(src_mac, wire.pack_matching_cancel())    # malformed join is refused
            return
        op = pkt.opcode
        if op == c.MATCHING_PACKET_PING:
            peer = self._find(src_mac)
            if peer is not None:
                peer.last_ping = time.monotonic()
        elif op == c.MATCHING_PACKET_HELLO:
            self._on_hello(src_mac, pkt)
        elif op == c.MATCHING_PACKET_JOIN:
            self._on_join(src_mac, pkt)
        elif op == c.MATCHING_PACKET_ACCEPT:
            self._on_accept(src_mac, pkt)
        elif op == c.MATCHING_PACKET_CANCEL:
            self._on_cancel(src_mac, pkt)
        elif op == c.MATCHING_PACKET_BULK:
            self._on_bulk(src_mac, pkt)
        elif op == c.MATCHING_PACKET_BIRTH:
            self._on_birth(src_mac, pkt)
        elif op == c.MATCHING_PACKET_DEATH:
            self._on_death(src_mac, pkt)
        elif op == c.MATCHING_PACKET_BYE:
            self._on_bye(src_mac)

    def _unpaired(self):
        if self.mode == c.MATCHING_MODE_CHILD:
            return self._find_state(c.MATCHING_PEER_PARENT) is None
        if self.mode == c.MATCHING_MODE_P2P:
            return self._find_state(c.MATCHING_PEER_P2P) is None
        return False

    def _on_hello(self, src, pkt):
        if not self._unpaired():
            return
        peer = self._find(src)
        if peer is None:
            peer = self._add(src, c.MATCHING_PEER_OFFER)
        else:
            peer.last_ping = time.monotonic()
        if peer.state not in (c.MATCHING_PEER_OUTGOING_REQUEST, c.MATCHING_PEER_INCOMING_REQUEST):
            self._emit(c.MATCHING_EVENT_HELLO, src, pkt.opt)

    def _on_join(self, src, pkt):
        if self.mode == c.MATCHING_MODE_CHILD:
            return
        if self._wants_members():
            peer = self._find(src)
            if peer is not None and self.mode == c.MATCHING_MODE_PARENT \
                    and peer.state in (c.MATCHING_PEER_CHILD, c.MATCHING_PEER_INCOMING_REQUEST):
                return      # duplicate request from a member we already know
            if peer is None:
                peer = self._add(src, c.MATCHING_PEER_INCOMING_REQUEST)
            else:
                peer.state = c.MATCHING_PEER_INCOMING_REQUEST
                peer.last_ping = time.monotonic()
            self._emit(c.MATCHING_EVENT_REQUEST, src, pkt.opt)
            return
        self._send(src, wire.pack_matching_cancel())     # room full: refuse

    def _on_accept(self, src, pkt):
        if self.mode == c.MATCHING_MODE_PARENT or not self._unpaired():
            return
        request = self._find_state(c.MATCHING_PEER_OUTGOING_REQUEST)
        peer = self._find(src)
        if request is None or request is not peer:
            return
        now = time.monotonic()
        peer.last_ping = now
        if self.mode == c.MATCHING_MODE_CHILD:
            peer.state = c.MATCHING_PEER_PARENT
            self._members = [peer]
            for mac in reversed(pkt.siblings):
                if self._ctl.is_local_mac(mac):
                    continue
                self._add(mac, c.MATCHING_PEER_CHILD)
        else:
            peer.state = c.MATCHING_PEER_P2P
            self._members = [peer]
        # PPSSPP queues ESTABLISHED then ACCEPT on a last-in-first-out stack,
        # so the game sees ACCEPT first.
        self._emit(c.MATCHING_EVENT_ACCEPT, src, pkt.opt)
        self._emit(c.MATCHING_EVENT_ESTABLISHED, src)

    def _on_cancel(self, src, pkt):
        peer = self._find(src)
        if peer is None:
            return
        st = peer.state
        if self.mode == c.MATCHING_MODE_CHILD:
            if st == c.MATCHING_PEER_OUTGOING_REQUEST:
                self._emit(c.MATCHING_EVENT_DENY, src, pkt.opt)
                self._remove(peer)
            elif st == c.MATCHING_PEER_PARENT:
                for m in self._members:
                    if m.state in (c.MATCHING_PEER_CHILD, c.MATCHING_PEER_PARENT):
                        self._emit(c.MATCHING_EVENT_LEAVE, m.mac, pkt.opt)
                self._members = []
        elif self.mode == c.MATCHING_MODE_PARENT:
            if st == c.MATCHING_PEER_INCOMING_REQUEST:
                self._emit(c.MATCHING_EVENT_CANCEL, src, pkt.opt)
                self._remove(peer)
            elif st == c.MATCHING_PEER_CHILD:
                self._emit(c.MATCHING_EVENT_LEAVE, src, pkt.opt)
                self._bury_child(peer, say_bye=False)
        else:
            if st == c.MATCHING_PEER_OUTGOING_REQUEST:
                self._emit(c.MATCHING_EVENT_DENY, src, pkt.opt)
            elif st == c.MATCHING_PEER_P2P:
                self._emit(c.MATCHING_EVENT_LEAVE, src, pkt.opt)
            elif st == c.MATCHING_PEER_INCOMING_REQUEST:
                self._emit(c.MATCHING_EVENT_CANCEL, src, pkt.opt)
            else:
                return
            self._remove(peer)

    def _on_bulk(self, src, pkt):
        peer = self._find(src)
        if peer is None:
            return
        ok = ((self.mode == c.MATCHING_MODE_PARENT and peer.state == c.MATCHING_PEER_CHILD)
              or (self.mode == c.MATCHING_MODE_CHILD
                  and peer.state in (c.MATCHING_PEER_CHILD, c.MATCHING_PEER_PARENT))
              or (self.mode == c.MATCHING_MODE_P2P and peer.state == c.MATCHING_PEER_P2P))
        if ok:
            self._emit(c.MATCHING_EVENT_DATA, src, pkt.opt)

    def _from_parent(self, src):
        peer = self._find(src)
        return (self.mode == c.MATCHING_MODE_CHILD and peer is not None
                and peer.state == c.MATCHING_PEER_PARENT)

    def _on_birth(self, src, pkt):
        if not self._from_parent(src) or self._ctl.is_local_mac(pkt.mac):
            return
        sibling = self._find(pkt.mac)
        if sibling is None:
            self._add(pkt.mac, c.MATCHING_PEER_CHILD)
        else:
            sibling.state = c.MATCHING_PEER_CHILD
            sibling.last_ping = time.monotonic()

    def _on_death(self, src, pkt):
        if not self._from_parent(src):
            return
        dead = self._find(pkt.mac)
        if dead is None or dead.state != c.MATCHING_PEER_CHILD:
            return
        self._emit(c.MATCHING_EVENT_LEAVE, pkt.mac)
        self._remove(dead)

    def _on_bye(self, src):
        peer = self._find(src)
        if peer is None:
            return
        st = peer.state
        if self.mode == c.MATCHING_MODE_PARENT:
            if st == c.MATCHING_PEER_CHILD:
                self._emit(c.MATCHING_EVENT_BYE, src)
                self._bury_child(peer, say_bye=False)
        elif self.mode == c.MATCHING_MODE_CHILD:
            if st == c.MATCHING_PEER_CHILD:
                self._remove(peer)
            elif st == c.MATCHING_PEER_PARENT:
                self._emit(c.MATCHING_EVENT_BYE, src)
                self._members = []
        else:
            self._emit(c.MATCHING_EVENT_BYE, src)
            self._remove(peer)
