"""Reliable/unreliable links from one FTB2 client to the host and to the other clients.

Each peer (the host and every other client in the host's peer table) gets its own reliable
channel: our sequence numbers, our unacked blocks (re-sent every second until acked), and the
peer's sequence numbers already delivered. Received blocks are acked at once to whoever sent
them and delivered once.

The host does not relay one client's reliable traffic to the others (live 3-bot test), so the
messages other clients must see are sent to every peer as well as to the host: object creates
and updates (DME 3 FieldUpdate, 4 ObjectUpdate, 0x0A DeleteNetObject) and game messages (DME
kind 2: Hit, Bomb, Chat ...). Join and session messages (connect, ClientConnect, ArbitrateJoin,
clock ...) go to the host only. Unreliable updates are broadcast to the whole group already.

Every datagram in and out is written to a JSON lines log in the same shape as the rig's
pdp_capture, so `python -m ftb2proto.timeline` reads it.

Object ids: `self.objects` (ftb2proto.objects.ObjectTable) learns every block and object in the
room from what we receive; an ObjectUpdate we try to send over an id outside our own block, or
over another client's object, is dropped and logged ("refused create") instead of sent.
"""

import json
import random
import time

from .frames import parse_frame, build_reliable, build_unreliable, FrameError
from .messages import parse_messages, MessageError, Message
from .objects import ObjectTable

GAME_PORT = 3658
BROADCAST = b"\xff" * 6
SHARED_DME = {3, 4, 0x0A}       # kind 0 ids every peer must see
PEER_GIVE_UP = 15.0             # seconds a block to another client is re-sent before giving up


def shared(payload):
    """True for a block other clients need (object traffic and game messages)."""
    return len(payload) >= 4 and payload[1] == 0x50 and (payload[2] == 2 or (payload[2] == 0 and payload[3] in SHARED_DME))


class _Channel:
    def __init__(self, mac, rng):
        self.mac = bytes(mac)
        self.seq = rng.randrange(0x10000)
        self.pending = {}            # seq -> [block flags, payload, last send time, connect]
        self.seen = set()


class Link:
    def __init__(self, pdp, peer_mac, rel_conn, bcast_conn, log_path=None, rng=None):
        self.rng = rng or random.Random()
        self.pdp = pdp
        self.peer = bytes(peer_mac)                  # the host
        self.rel_conn = rel_conn
        self.bcast_conn = bcast_conn
        self.host = _Channel(peer_mac, self.rng)
        self.host_closed = None                      # when the host closed our connection (frame flag 0x20)
        self.peers = {}                              # other clients: mac -> _Channel
        self.on_new_peer = None                      # callback(mac): send our objects to a new peer
        self.objects = ObjectTable()                 # ids in use; guards our creates
        self.t0 = time.time()
        self.log = open(log_path, "a", encoding="utf-8") if log_path else None
        if self.log:
            self._write({"t": 0, "ev": "start", "epoch": self.t0, "port": GAME_PORT})

    # compatibility: the host channel's state
    @property
    def pending(self):
        return self.host.pending

    @property
    def seq(self):
        return self.host.seq

    # -- logging --------------------------------------------------------------
    def _write(self, rec):
        self.log.write(json.dumps(rec) + "\n")
        self.log.flush()

    def _log(self, direction, mac, data):
        if self.log:
            key = "dmac" if direction == "send" else "smac"
            ev = "send.call" if direction == "send" else "recv.ret"
            self._write({"t": round(time.time() - self.t0, 4), "ev": ev, key: mac.hex(),
                         "dport" if direction == "send" else "sport": GAME_PORT,
                         "len": len(data), "data": data.hex()})

    def note(self, text):
        if self.log:
            self._write({"t": round(time.time() - self.t0, 4), "ev": "note", "text": text})

    # -- sending --------------------------------------------------------------
    def _send_raw(self, mac, data):
        self._log("send", mac, data)
        self.pdp.send(mac, GAME_PORT, data)

    def _send_on(self, ch, payloads, bflags, connect=False):
        blocks = []
        now = time.time()
        for p in payloads:
            ch.seq = (ch.seq + 1) & 0xFFFF
            ch.pending[ch.seq] = [bflags, p, now, connect, now]
            blocks.append((bflags, ch.seq, p))
        self._send_raw(ch.mac, build_reliable(self.rel_conn, blocks, connect=connect))

    def _guard(self, payloads):
        keep = []
        for p in payloads:
            why = self.objects.check_send(p)
            if why:
                self.note("refused create: " + why)
            else:
                keep.append(p)
        return keep

    def send_reliable(self, payloads, bflags=6, connect=False):
        """To the host; blocks other clients need are also sent to every connected peer."""
        payloads = self._guard(list(payloads))
        if not payloads:
            return
        if connect:
            self.host_closed = None                  # a new join request: a new connection
        self._send_on(self.host, payloads, bflags, connect)
        out = [p for p in payloads if shared(p)]
        if out and not connect:
            for ch in self.peers.values():
                self._send_on(ch, out, bflags)

    def send_host(self, payloads, bflags=4):
        """Reliable to the host only (Bomb, pickups and Game Signal never go to peers)."""
        payloads = self._guard(list(payloads))
        if payloads:
            self._send_on(self.host, payloads, bflags)

    def connect_peer(self, mac, join_payload=None):
        """Open a reliable channel to another client (from the host's peer table)."""
        mac = bytes(mac)
        if mac == self.host.mac or mac in self.peers:
            return False
        ch = self.peers[mac] = _Channel(mac, self.rng)
        if join_payload is not None:
            self._send_on(ch, [join_payload], 4, connect=True)
        self.note("peer link %s" % mac.hex())
        if self.on_new_peer:
            self.on_new_peer(mac)
        return True

    def send_to(self, mac, payloads, bflags=6):
        ch = self.peers.get(bytes(mac))
        payloads = [p for p in payloads if not self.objects.refuse_quiet(p)] if payloads else []
        if ch is not None and payloads:
            self._send_on(ch, list(payloads), bflags)

    def send_unreliable(self, payload, mac=BROADCAST):
        self._send_raw(mac, build_unreliable(self.bcast_conn, payload))

    def keepalive(self):
        for ch in [self.host] + list(self.peers.values()):
            self._send_raw(ch.mac, build_reliable(self.rel_conn))

    def resend_due(self, every=1.0):
        now = time.time()
        for ch in [self.host] + list(self.peers.values()):
            for seq, item in sorted(ch.pending.items()):
                if ch is not self.host and now - item[4] > PEER_GIVE_UP:
                    del ch.pending[seq]          # a peer that never answers (left, or a ghost entry)
                    continue
                if now - item[2] >= every:
                    item[2] = now
                    self._send_raw(ch.mac, build_reliable(self.rel_conn, [(item[0], seq, item[1])],
                                                          connect=item[3]))

    # -- receiving ------------------------------------------------------------
    def poll(self):
        """Return a list of (channel, Message) received since the last call, from any peer."""
        out = []
        while True:
            got = self.pdp.recv(0)
            if got is None:
                return out
            mac, port, data = got
            out.extend(self.feed(bytes(mac), data))

    def feed(self, mac, data):
        self._log("recv", mac, data)
        if mac == self.host.mac:
            self.host_seen = time.time()
        try:
            f = parse_frame(data)
        except FrameError:
            return []
        if mac == self.host.mac:
            if f.flags & 0x20 and self.host_closed is None:
                # the host ends a connection with flag 0x20 on its reliable frames and never
                # answers on it again (live, session-20261116-203702: a room 9 s old)
                self.host_closed = time.time()
                self.note("host closed the connection (frame flag 0x20)")
            ch = self.host
        else:
            ch = self.peers.get(mac)
            if ch is None and f.blocks and any(b.seq is not None for b in f.blocks):
                ch = self.peers[mac] = _Channel(mac, self.rng)     # a peer that connected to us
                self.note("peer link %s (incoming)" % mac.hex())
                if self.on_new_peer:
                    self.on_new_peer(mac)
        out = []
        if ch is not None:
            for s in f.acks:
                ch.pending.pop(s, None)
        acks = []
        for b in f.blocks:
            if b.seq is not None and ch is not None:
                acks.append(b.seq)
                if b.seq in ch.seen:
                    continue
                ch.seen.add(b.seq)
            if f.flags & 0x08:
                out.append((f.channel, Message(0, b.payload, name="ConnectRequest")))
                continue
            try:
                msgs = parse_messages(b.payload)
            except MessageError:
                msgs = [Message(0, b.payload, name="Raw")]
            for m in msgs:
                m.src = mac                          # who sent it (a soldier's owner sends its updates itself)
                n = len(self.objects.collisions)
                self.objects.learn(m)
                for obj, why in self.objects.collisions[n:]:
                    self.note("object id collision: " + why)
                out.append((f.channel, m))
        if acks and ch is not None:
            self._send_raw(ch.mac, build_reliable(self.rel_conn, acks=acks))
        return out

    def close(self):
        if self.log:
            self.log.close()
            self.log = None
