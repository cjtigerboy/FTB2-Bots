"""A stand-in FTB2 host for testing the manager without the game.

It is a fake PSP in the ad hoc group that answers each client the way the real
host answered the captured client (work/re/capture/pdp-2-join.jsonl): peer table,
ClientConnect, Game Signal, AcceptClient with its own object block (100, 200, ...),
GameState / host Persona / Blather objects. It records every client's Persona
(name, team, ready), and on start_match() sends the host SealObject that makes
the bots spawn. It can reset the round and land a Hit on a bot.

What it cannot tell: whether the real game accepts a given bot. Only a live
test against FTB2 shows that. Run it on test ports, never on 27312 / 13658
while a real game runs.
"""

import json
import struct
import threading
import time
from pathlib import Path

from . import netpath  # noqa: F401
from adhoc.fake_psp import FakePsp
from adhoc.mock_server import MockAdhocServer
from ftb2proto.frames import parse_frame, build_reliable, build_unreliable, FrameError
from runner import maps
from ftb2proto.messages import parse_messages, build_dme, build_field_update, MessageError
from ftb2proto.link import GAME_PORT

HOST_CONN = 0x320
H = bytes.fromhex
# host messages from a captured join (data/mock-host.json, made by tools/extract_mock_host.py)
_DATA = json.loads((Path(__file__).resolve().parent / "data" / "mock-host.json").read_text(encoding="utf-8"))
_M = {k: H(v) for k, v in _DATA["messages"].items()}
PEER_HEAD = _M["peer_head"]
UPDATE_STATUS = _M["update_status"]
GAME_SIGNAL = _M["game_signal"]
SMMIGRATE = _M["smmigrate"]
CLIENT_UPDATE_HOST = _M["client_update"]
GAMESTATE_OBJ = _M["gamestate"]
VALVE_OBJ = _M["valve"]
BLATHER_OBJ = _M["blather"]
APP34 = _M["app34"]
HOST_SEAL_OBJ = _M["seal"]
NAME_AT = 4 + 36 + 0x0E           # message header, object header, Persona field 4 (name) at 0x0E


def host_persona(name):
    """Host PersonaObject (obj 2, SEALs) as captured, with the given name."""
    base = bytearray(_M["persona"])
    base[NAME_AT:NAME_AT + 32] = name.encode("ascii")[:31].ljust(32, b"\0")
    return bytes(base)


def peer_record(mac, index, conn_id, host=False):
    """34-byte peer table record (type 0x00 body), laid out as the captured ones. The table
    lists the host first, then every client in join order; the u16 at 22 (0 host, 1 client in
    the capture) is copied as captured for index 1 and is not what the bots read."""
    if host:
        return (H("0000") + bytes(mac) + H("0000") + bytes(mac) + H("00004a0e4a0e") + struct.pack("<H", 0) +
                H("00000100000002000100"))
    return (H("0000") + bytes(mac) + bytes(10) + H("4a0e0000") + struct.pack("<H", index) +
            H("00000200") + struct.pack("<H", conn_id) + H("02000100"))


def message(typ, body):
    return bytes((len(body) + 2, typ)) + body


class Client:
    def __init__(self, mac, index, conn_id):
        self.mac = bytes(mac)
        self.index = index
        self.conn_id = conn_id
        self.block = 100 * index
        self.seq = 0x4000 + index * 0x100
        self.seen = set()
        self.stage = "joining"
        self.name = None
        self.team_mask = None
        self.ready_state = None
        self.game_phase = None
        self.seal = None                 # obj of its SealObject once spawned
        self.pos = None
        self.updates = 0                 # unreliable SealState updates received
        self.t_first = time.time()
        self.t_accept = None
        self.t_ready = None
        self.t_spawn = None
        self.hits_sent = 0               # Hit messages it sent
        self.limbs = None


class MockHost:
    def __init__(self, server=("127.0.0.1", 27412), port_offset=20000, ip="127.0.0.250", name="host",
                 auto_match=None, log=None):
        self.psp = FakePsp(local_ip=ip, nickname=name, server=server, port_offset=port_offset)
        self.name = name
        self.clients = {}
        self.gone = []                    # clients that left
        self.mission = 101                # Silent Canyon Demolition (runner.maps mission number)
        self.mission_title = "SILENT CANYON DEMOLITION"
        self.match = False
        self.auto_match = auto_match      # start the match this many s after everyone is ready
        self.say = log or (lambda text: None)
        self.lock = threading.Lock()
        self.stop_event = threading.Event()
        self.thread = None
        self.t0 = time.time()

    # -- life ------------------------------------------------------------------------
    def start(self):
        self.psp.login()
        self.psp.join_group()
        self.pdp = self.psp.pdp_open(GAME_PORT)
        self.thread = threading.Thread(target=self._run, daemon=True, name="mock-host")
        self.thread.start()
        return self

    def stop(self):
        self.stop_event.set()
        if self.thread:
            self.thread.join(timeout=3)
        self.psp.close()

    def _run(self):
        t_all_ready = None
        while not self.stop_event.is_set():
            got = self.pdp.recv(0.02)
            while got is not None:
                with self.lock:
                    self._datagram(*got)
                got = self.pdp.recv(0)
            if self.auto_match is not None and not self.match:
                with self.lock:
                    ready = [c for c in self.clients.values() if c.stage == "lobby"]
                    all_ready = ready and all(c.game_phase == 2 for c in ready) and \
                        len(ready) == len(self.clients)
                if all_ready and t_all_ready is None:
                    t_all_ready = time.time()
                if all_ready and time.time() - t_all_ready >= self.auto_match:
                    self.start_match()

    # -- sending ------------------------------------------------------------------------
    def send(self, c, msgs, bflags=6):
        blocks = []
        for m in msgs:
            c.seq = (c.seq + 1) & 0xFFFF
            blocks.append((bflags, c.seq, m))
        self.pdp.send(c.mac, GAME_PORT, build_reliable(HOST_CONN, blocks))

    def send_all(self, msgs, bflags=6):
        for c in self.clients.values():
            if c.stage != "joining":
                self.send(c, msgs, bflags)

    # -- receiving -----------------------------------------------------------------------
    def _datagram(self, mac, port, data):
        mac = bytes(mac)
        try:
            f = parse_frame(data)
        except FrameError:
            return
        c = self.clients.get(mac)
        if f.cookie == 0x1C3 and not f.flags & 0x08:
            # lobby discovery query: answer with the game record (map rotation, rules), as the
            # real host does for anyone in the Ad Hoc Lobby
            record = maps.build_lobby_info([self.mission], text=(self.name + "'s Game", self.mission_title))
            self.pdp.send(mac, GAME_PORT, build_unreliable(HOST_CONN, record))
            return
        if f.channel == "reliable" and f.flags & 0x08 and f.blocks and c is None:
            body = f.blocks[0].payload
            if len(body) >= 10 and body[:6] == H("05000b020200"):
                conn_id = struct.unpack_from("<H", body, 6)[0]
                gone = [m for m, o in self.clients.items() if o.stage == "left"]
                for m in gone:                   # a client that left frees its seat and index
                    self.gone.append(self.clients.pop(m))
                used = {o.index for o in self.clients.values()}
                c = Client(mac, min(i for i in range(1, 64) if i not in used), conn_id)
                self.clients[mac] = c
                self.say("client %d %s asks to join" % (c.index, mac.hex()))
        if c is None:
            return
        acks = []
        for b in f.blocks:
            if b.seq is not None:
                acks.append(b.seq)
                if b.seq in c.seen:
                    continue
                c.seen.add(b.seq)
            if f.flags & 0x08:
                if c.stage == "joining" and len(c.seen) == 1:
                    self.send(c, [PEER_HEAD], 7)
                    table = [message(0x00, peer_record(self.psp.mac, 0, 0, host=True))]
                    for o in sorted(self.clients.values(), key=lambda o: o.index):
                        table.append(message(0x00, peer_record(o.mac, o.index, o.conn_id)))
                    self.send(c, table, 7)
                continue
            try:
                msgs = parse_messages(b.payload)
            except MessageError:
                continue
            for m in msgs:
                self._message(c, f.channel, m)
        if acks:
            self.pdp.send(mac, GAME_PORT, build_reliable(HOST_CONN, acks=acks))

    def _message(self, c, chan, m):
        d = m.decoded
        if m.name in ("Type10", "Type08") and c.stage == "joining":
            body = bytes((0, 0, 0, 0)) + bytes(self.psp.mac)
            self.send(c, [build_dme(0, 0x10, body.ljust(76, b"\0")), UPDATE_STATUS])
            c.stage = "hello"
        elif m.name == "ClientConnect" and c.stage == "hello":
            self.send(c, [UPDATE_STATUS])
            self.send(c, [GAME_SIGNAL], 4)
            c.stage = "signalled"
        elif m.name == "ArbitrateJoin" and c.stage == "signalled":
            self.send(c, [UPDATE_STATUS, build_dme(0, 0x09, struct.pack("<I", c.block)), SMMIGRATE])
            self.send(c, [CLIENT_UPDATE_HOST])
            self.send(c, [GAMESTATE_OBJ])
            self.send(c, [VALVE_OBJ])
            self.send(c, [host_persona(self.name)])
            self.send(c, [BLATHER_OBJ])
            if self.match:                   # joined during a round: phase 3 and the host soldier
                self.send(c, [build_field_update(4, 0, [(6, 3)])])
                self.send(c, [HOST_SEAL_OBJ])
            c.stage = "lobby"
            c.t_accept = time.time()
            self.say("client %d accepted, object block %d" % (c.index, c.block))
        elif m.name == "ObjectUpdate" and d is not None and d.cls == 1:
            f = dict(d.fields)
            c.name, c.team_mask = f.get(4), f.get(0, 0) & 0xFFFFFFFF
        elif m.name == "ObjectUpdate" and d is not None and d.cls == 0:
            c.seal = d.obj
            c.t_spawn = time.time()
            f = dict(d.fields)
            c.pos = (f.get(0), f.get(1), f.get(2))
        elif m.name == "FieldUpdate" and d is not None and d.cls == 1:
            f = dict(d.fields)
            if 7 in f:
                c.ready_state = f[7]
            if 8 in f:
                c.game_phase = f[8]
                if f[8] == 2 and c.t_ready is None and not self.match:
                    c.t_ready = time.time()
        elif m.name == "FieldUpdate" and d is not None and d.cls == 0:
            f = dict(d.fields)
            if chan == "unreliable":
                c.updates += 1
            if 0 in f or 2 in f:
                c.pos = (f.get(0, c.pos[0] if c.pos else 0), f.get(1, c.pos[1] if c.pos else 0),
                         f.get(2, c.pos[2] if c.pos else 0))
            if 25 in f:
                c.limbs = [f.get(25 + i) for i in range(5)]
        elif m.name == "Clock" and d is not None and len(d.times) == 1:
            # the host answers every clock ping with the client's time and its own (capture)
            self.send(c, [bytes((10, 0x78)) + struct.pack("<II", d.times[0], self.clock_ms())], 7)
        elif m.name == "Hit":
            c.hits_sent += 1
        elif m.kind == 0 and m.id == 0x12:
            c.stage = "left"                 # ClientLeaves (best-effort leave, HuntBot.leave)

    # -- match control --------------------------------------------------------------------
    def start_match(self):
        """What the host sent when the match started (pdp-2-join 72-86 s), to every client."""
        with self.lock:
            if self.match:
                return
            self.match = True
            self.send_all([build_field_update(1, 2, [(8, 2)])])
            self.send_all([build_field_update(4, 0, [(6, 2)]), build_field_update(1, 2, [(7, 2)])])
            self.send_all([APP34, APP34])
            self.send_all([build_field_update(4, 0, [(0, 360)]), build_field_update(1, 2, [(8, 1)])])
            self.send_all([build_field_update(1, 2, [(8, 2)]), HOST_SEAL_OBJ])
            self.send_all([build_field_update(4, 0, [(1, self.clock_ms()), (6, 3)]),
                           build_field_update(1, 2, [(7, 3)])])
        self.say("match started")

    def round_reset(self):
        """A new round as the live capture showed it: GameState round seconds, a new round start
        clock and phase 3, then the host soldier back to life at its spawn."""
        with self.lock:
            # round over (phase 4), then the new round: fresh clock with the phase stepping back
            # into 3. A clock restamp with the phase staying 3 is a bomb plant, not a new round.
            self.send_all([build_field_update(4, 0, [(6, 4)])])
            self.send_all([build_field_update(4, 0, [(0, 360), (1, self.clock_ms()), (6, 3)])])
            self.send_all([build_field_update(0, 4, [(0, 366.74), (1, -16.093), (2, 248.928), (25, 255),
                                                     (26, 255), (27, 255), (28, 255), (29, 255), (30, 1)])])

    def clock_ms(self):
        return int((time.time() - self.t0) * 1000) + 200000

    def kill_host_soldier(self):
        with self.lock:
            self.send_all([build_field_update(0, 4, [(25, 0), (26, 0), (27, 0), (28, 0), (29, 0), (30, 2)])])

    def hit(self, c, part=0, damage=20):
        """A Hit from the host soldier on a client's soldier. part: low nibble of the part byte
        (0 head, 3 torso, others limbs); loss on the victim = damage x 14 health units."""
        with self.lock:
            self.send(c, [build_dme(2, 1, struct.pack("<HHBBBB", 4, c.seal, 0x25, damage, 0x14,
                                                      0x10 | (part & 0x0F)))])

    def report(self):
        with self.lock:
            return [dict(left=c.stage == "left", index=c.index, name=c.name, team={0x40000001: "seal", 0x80000100: "terr"}.get(c.team_mask),
                         stage=c.stage, block=c.block, ready=c.game_phase == 2 or c.t_ready is not None,
                         seal=c.seal, updates=c.updates, pos=c.pos, limbs=c.limbs,
                         accept_s=round(c.t_accept - c.t_first, 2) if c.t_accept else None,
                         in_match_s=round(time.time() - c.t_spawn, 1) if c.t_spawn else None)
                    for c in sorted(list(self.clients.values()) + self.gone, key=lambda c: c.index)]


class MockRoom:
    """Mock ad hoc server + mock FTB2 host on test ports, as a context manager."""

    def __init__(self, port=27412, port_offset=20000, host_name="host", auto_match=3.0, log=None):
        self.server = MockAdhocServer("127.0.0.1", port)
        self.port, self.port_offset = port, port_offset
        self.host_name = host_name
        self.auto_match = auto_match
        self.log = log
        self.host = None

    def __enter__(self):
        self.server.start()
        self.host = MockHost(("127.0.0.1", self.port), self.port_offset, name=self.host_name,
                             auto_match=self.auto_match, log=self.log).start()
        return self

    def __exit__(self, *exc):
        self.host.stop()
        self.server.stop()


def main(argv=None):
    """python -m manager.mock_host [--port 27412] [--match-after 3] [--report report.json]
    Serves until Ctrl+C or a file named mock-stop appears next to --report."""
    import argparse
    import json as _json
    ap = argparse.ArgumentParser(prog="python -m manager.mock_host")
    ap.add_argument("--port", type=int, default=27412)
    ap.add_argument("--port-offset", type=int, default=20000)
    ap.add_argument("--match-after", type=float, default=3.0)
    ap.add_argument("--name", default="host")
    ap.add_argument("--report")
    a = ap.parse_args(argv)
    say = lambda text: print(time.strftime("%H:%M:%S ") + "host " + text, flush=True)  # noqa: E731
    report = Path(a.report) if a.report else None
    stop = report.parent / "mock-stop" if report else None
    t0 = time.time()
    with MockRoom(a.port, a.port_offset, a.name, a.match_after, say) as room:
        try:
            while not (stop and stop.exists()):
                time.sleep(0.5)
                if report:
                    rows = room.host.report()
                    report.write_text(_json.dumps({"elapsed": round(time.time() - t0, 1),
                                                   "match_started": room.host.match, "clients": rows}),
                                      encoding="utf-8")
        except KeyboardInterrupt:
            pass
    return 0


if __name__ == "__main__":
    import sys
    sys.exit(main())
