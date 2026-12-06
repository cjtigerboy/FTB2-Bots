"""First FTB2 bot: join a human-hosted ad hoc game as a fake PSP.

  python bot_join.py [--index 1] [--name NAME] [--stage lobby|match] [--seconds 0]

Stage "lobby" (default): log in to the local ad hoc server as a fake PSP
(127.0.1.INDEX, random MAC), join group SOCOMPSP, find the host, replay the
client join handshake the real game uses, create the bot's Persona and Blather
objects on the Mercenaries side and sit in the game lobby. It does not ready up.
Stage "match": also ready up, follow the host into the match, create a SealObject
at the Mercenaries spawn and walk a slow circle around it.

Loopback only (127.0.0.1 server); never touches PS Rewired or any public server.
Ctrl+C (or a file named stop in the log folder) stops it. Every datagram is logged to work/re/capture/bot-<time>/bot.jsonl
(read it with python -m ftb2proto.timeline).
"""

import argparse
import math
import random
import struct
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))

from adhoc.fake_psp import FakePsp          # noqa: E402
from adhoc.addresses import format_mac      # noqa: E402
from ftb2proto import client as C           # noqa: E402
from ftb2proto.link import Link, GAME_PORT  # noqa: E402
from ftb2proto.messages import build_field_update  # noqa: E402
from ftb2proto.frames import build_reliable, build_unreliable  # noqa: E402

WORK = HERE.parents[1]
TEAM_MERCS = 0x80000100
MAX_PLAYERS = 16          # a full FTB2 room, host included
HOST_SILENT = 15.0        # s without a datagram from the host: it is gone
HELLO_RETRY = 6.0         # s in "hello" without ClientConnect before joining again
JOIN_SPACING = 2.0        # s between join starts of bots in one process: the host handles one
                          # join handshake at a time (live: 3 joins in one second, one ignored)
# lobby discovery broadcast of the captured client; its MAC is swapped for ours
DISCOVERY = bytes.fromhex(
    "00199a0001809400504f0000020000000100000046000b020400000000020202020200004a0e"
    "0000000000000100").ljust(156, b"\0")
CAPTURED_MAC = bytes.fromhex("000202020202")
# connection values one real client used together (first capture)
CONN_ID, REL_CONN, BCAST_CONN = 0x8F57, 0x076, 0x2AB
DISCOVERY_CONN = 0x1C3


def pick_name(rng):
    try:
        from brain.names import NameGenerator
        return NameGenerator(rng).name()
    except Exception:
        return rng.choice(["xXSniperXx", "ReaperKoS", "tylerrr12", "Ghost_14"])


class Bot:
    last_join_start = -99.0     # shared by every bot in this process (join gate)
    def __init__(self, psp, host_mac, name, log_path, stage, rng):
        self.psp = psp
        self.name = name
        self.clan = b""          # PersonaState field 5 (FTB243 clan_tags sets it before the join)
        self.wire_name = name    # PersonaState field 4 as sent (FTB352 bot_name_colors may color it)
        self.stage = stage
        self.rng = rng
        self.client = 1
        self.team_mask = TEAM_MERCS
        self.obj_base = None
        self.link = Link(psp.pdp, host_mac, REL_CONN, BCAST_CONN, log_path, rng)
        self.link.on_new_peer = self.introduce
        self.state = "connect"
        self.t_state = time.time()
        self.t_clock = 0
        self.t_keep = 0
        self.t_ucast = 0
        self.got_signal = False
        self.host_phase = {}
        self.spawned = False
        self.walk_t0 = None
        self.last_send = {}
        self.room = set()         # MACs of the other clients in the host's peer table

    def say(self, text):
        print("%s %s" % (time.strftime("%H:%M:%S"), text), flush=True)
        self.link.note(text)

    def ms(self):
        return int((time.time() - self.link.t0) * 1000) + 100000

    # -- outgoing steps --------------------------------------------------------
    def send_connect(self):
        self.link.send_reliable([C.join_request(CONN_ID, BCAST_CONN)], bflags=4, connect=True)

    def join_gate(self, now):
        """True when this bot may start (or restart) its join: at least JOIN_SPACING after the
        last join start of any bot in this process. The same address and client index are kept
        on a retry (no new client appears on the host)."""
        if now - Bot.last_join_start < JOIN_SPACING:
            return False
        Bot.last_join_start = now
        self.join_attempts = getattr(self, "join_attempts", 0) + 1
        return True

    def on_message(self, chan, m):
        n = m.name
        if n == "Type00" and len(m.body) >= 26 and m.body[2:8] == bytes(self.psp.mac):
            # peer-table record for us: u32 at record offset +24 (body +22) is our client index
            self.client = struct.unpack_from("<I", m.body, 22)[0] or self.client
            self.link.note("client index %d" % self.client)
        elif n == "Type00" and len(m.body) >= 26 and struct.unpack_from("<I", m.body, 22)[0] != 0:
            # another client in the room: open our own reliable channel to it (the host does not
            # relay object traffic or Hits between clients)
            self.room.add(bytes(m.body[2:8]))
            self.link.connect_peer(m.body[2:8])
        if n == "Type10" and self.state == "connect" and len(m.body) >= 2:
            # for the record only: 01 09 from a room in its lobby, 01 3c / 01 3f / 01 00 while a
            # game starts or runs, and all of them accept the join (FTB216b: this byte says
            # nothing about being turned away; the host's close is link.host_closed)
            self.link.note("host hello Type10 %s" % m.body[:2].hex())
        if n in ("Type00", "Type10") and self.state == "connect":
            self.link.pending.clear()          # the join request is answered
            self.link.send_reliable([C.hello()[0]], bflags=7)
            self.link.send_reliable([C.hello()[1]], bflags=7)
            self.set_state("hello")
        elif n == "ClientConnect" and self.state == "hello":
            self.link.send_reliable([C.client_connect(self.client, self.psp.mac) +
                                     C.update_client_status(2, self.client)])
            self.set_state("connected")
        elif n == "Game Signal":
            self.got_signal = True
        elif n == "AcceptClient":
            self.obj_base = struct.unpack("<I", m.body[:4])[0]
            # the objects this client creates: Persona, Blather, Seal (exact ids, no range guess;
            # live, blocks were 200 and 400 and another client's soldier sat at 205)
            self.my_objects = {self.obj_base, self.obj_base + 1, self.obj_base + 2}
            self.link.objects.accept(self.obj_base, self.client)
            self.say("host accepted us: object block %d" % self.obj_base)
            msgs = C.after_accept(self.client, self.obj_base)
            for i, msg in enumerate(msgs):
                self.link.send_reliable([msg], bflags=7 if i == 1 else 6)
            self.link.send_reliable([C.persona_object(self.client, self.obj_base, self.wire_name, self.team_mask,
                                                      self.obj_base + 1, clan=self.clan)])
            self.link.send_reliable([C.blather_object(self.client, self.obj_base + 1)])
            self.link.send_reliable([C.persona_fields(self.obj_base, ready_state=1, game_phase=1, rank=-1)])
            self.set_state("lobby")
            self.link.note("join attempts %d" % getattr(self, "join_attempts", 1))
            self.say("in the game lobby as %r (%s)" % (self.name, "SEALs" if self.team_mask == 0x40000001 else "Mercenaries"))
        elif n == "FieldUpdate" and m.decoded and m.decoded.cls == 1 and m.decoded.obj < 100:
            # host persona: follow its ready/phase changes once we are in the match stage
            for idx, v in m.decoded.fields:
                self.host_phase[idx] = v
            if self.stage == "match" and self.state in ("ready", "match"):
                fields = {k: v for k, v in m.decoded.fields if k in (7, 8)}
                if fields:
                    self.link.send_reliable([build_field_update(1, self.obj_base, sorted(fields.items()))])
        elif n == "ObjectUpdate" and m.decoded and m.decoded.cls == 0 and m.decoded.obj < 100:
            if self.stage == "match" and not self.spawned and self.obj_base is not None:
                f = dict(m.decoded.fields)
                # FTB251: the host's soldier, whose full update starts our spawn, stands where it
                # was put: its place is read before ours is picked (one rig match start had a bot
                # on the host's own spot)
                self.spawn_hint = [(f[0], f.get(1, 0.0), f[2])] if 0 in f and 2 in f else None
                self.spawn()
                self.spawn_hint = None

    def introduce(self, mac):
        """A new peer link: send it the objects we own so far (Persona, Blather)."""
        if self.obj_base is None:
            return
        self.link.send_to(mac, [
            C.persona_object(self.client, self.obj_base, self.wire_name, self.team_mask, self.obj_base + 1, clan=self.clan),
            C.blather_object(self.client, self.obj_base + 1)])

    def room_players(self):
        """Players already in the room: the host plus the other clients in its peer table."""
        return 1 + len(self.room - {bytes(self.psp.mac)})

    def host_gone(self):
        """No datagram from the host for HOST_SILENT seconds (after we heard it once)."""
        seen = getattr(self.link, "host_seen", None)
        return seen is not None and time.time() - seen > HOST_SILENT

    def set_state(self, s):
        self.state = s
        self.t_state = time.time()
        self.link.note("state " + s)

    def spawn(self):
        seal = self.obj_base + 2
        self.link.send_reliable([C.client_update(self.client, 0x2F, seal, start=self.obj_base)])
        self.link.send_reliable([C.seal_object(self.client, seal, C.MERC_SPAWN, self.team_mask)])
        self.spawned = True
        self.walk_t0 = time.time()
        self.set_state("match")
        self.say("spawned soldier object %d at %s" % (seal, C.MERC_SPAWN))

    # -- periodic --------------------------------------------------------------
    def tick(self):
        now = time.time()
        if self.state == "connect" and now - self.t_state > 1.0:
            if not getattr(self, "join_started", False):
                if not self.join_gate(now):
                    return                    # another bot of ours is mid-handshake
                self.join_started = True
            self.send_connect()
            self.t_state = now
        if self.state == "hello" and now - self.t_state > HELLO_RETRY and getattr(self, "hello_tries", 0) < 4:
            # the host answered our join but never sent ClientConnect (live, run-20261116-055957:
            # three clients joining in the same second, one waited 40 s and was dropped): ask again
            self.hello_tries = getattr(self, "hello_tries", 0) + 1
            self.link.note("no ClientConnect after %.0f s: joining again (%d)" % (HELLO_RETRY, self.hello_tries))
            self.join_started = False             # through the join gate again
            self.set_state("connect")
        if self.state in ("connected", "lobby", "ready", "match") and now - self.t_clock >= 3.0:
            self.link.send_reliable([C.clock(self.ms())], bflags=7)
            self.t_clock = now
        if self.state == "connected" and self.got_signal and now - self.t_state > 5.0:
            if self.room_players() >= MAX_PLAYERS:
                # never take a 17th seat: the room is full without us
                self.say("room full (%d players with the host): not joining" % self.room_players())
                self.set_state("refused")
                return
            self.link.send_reliable([C.arbitrate_join(self.client, 0x64)])
            self.set_state("arbitrate")
        elif self.state == "arbitrate" and now - self.t_state > 5.0:
            # the host answers ArbitrateJoin only when it can take us (live: no AcceptClient while
            # a round was ending); ask again every 5 s until AcceptClient arrives
            self.link.send_reliable([C.arbitrate_join(self.client, 0x64)])
            self.t_state = now
            self.link.note("ArbitrateJoin again")
        if now - self.t_keep >= 3.0:
            self.link.keepalive()
            self.t_keep = now
        if self.state != "match" and now - self.t_ucast >= 0.5:
            self.link.send_unreliable(b"\x02\x20")
            self.t_ucast = now
        if self.stage == "match" and self.state == "lobby" and now - self.t_state > 5.0:
            self.link.send_reliable([C.persona_fields(self.obj_base, game_phase=2)])
            self.set_state("ready")
            self.say("ready (START)")
        if self.state == "match":
            self.walk(now)
        self.link.resend_due()

    def walk(self, now):
        """Slow circle (radius 30 units = 3 m) around the spawn point, about 10 s per lap."""
        seal = self.obj_base + 2
        t = now - self.walk_t0
        r, w = 30.0, 2 * math.pi / 10.0
        cx, cy, cz = C.MERC_SPAWN
        x = cx + r * math.cos(w * t) - r
        z = cz + r * math.sin(w * t)
        dx, dz = -r * w * math.sin(w * t), r * w * math.cos(w * t)
        heading = int(round(math.atan2(-dx, -dz) * 32768 / math.pi))
        heading = (heading + 32768) % 65536 - 32768
        msgs = []
        if now - self.last_send.get("pos", 0) >= 0.2:
            msgs.append(build_field_update(0, seal, [(0, x), (2, z)]))
            self.last_send["pos"] = now
        if now - self.last_send.get("head", 0) >= 0.1:
            msgs.append(build_field_update(0, seal, [(11, heading), (19, -10)]))
            self.last_send["head"] = now
        if now - self.last_send.get("sticks", 0) >= 1.5:
            msgs.append(build_field_update(0, seal, [(18, 60), (19, -10), (20, 0)]))
            self.last_send["sticks"] = now
        if now - self.last_send.get("y", 0) >= 5.0:
            msgs.append(build_field_update(0, seal, [(1, cy)]))
            self.last_send["y"] = now
        if msgs:
            self.link.send_unreliable(b"".join(msgs))


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--index", type=int, default=1, help="fake PSP address 127.0.1.INDEX")
    ap.add_argument("--name")
    ap.add_argument("--stage", choices=("lobby", "match"), default="lobby")
    ap.add_argument("--seconds", type=float, default=0, help="stop after N s (0 = Ctrl+C)")
    ap.add_argument("--seed", type=int)
    a = ap.parse_args(argv)
    rng = random.Random(a.seed)
    name = a.name or pick_name(rng)
    out = WORK / "re" / "capture" / ("bot-" + time.strftime("%Y%m%d-%H%M%S"))
    out.mkdir(parents=True, exist_ok=True)

    psp = FakePsp(index=a.index, nickname=name, rng=rng)
    psp.login()
    psp.join_group()
    print("%s at %s joined SOCOMPSP as %r; log %s" % (format_mac(psp.mac), psp.ip, name, out), flush=True)
    psp.pdp = psp.pdp_open(GAME_PORT)
    host = None
    end = time.time() + 20
    while host is None and time.time() < end:
        peers = psp.peers()
        if peers:
            host = peers[0]
        else:
            time.sleep(0.2)
    if host is None:
        print("no host in the group", flush=True)
        psp.close()
        return 2
    print("host %s %r at %s" % (format_mac(host.mac), host.nickname, host.ip), flush=True)
    bot = Bot(psp, host.mac, name, out / "bot.jsonl", a.stage, rng)
    disc = DISCOVERY.replace(CAPTURED_MAC, bytes(psp.mac))
    bot.link._send_raw(b"\xff" * 6, build_unreliable(DISCOVERY_CONN, disc).replace(b"\x80", b"\x80", 1))
    t_end = time.time() + a.seconds if a.seconds else None
    try:
        stop = out / "stop"
        while (t_end is None or time.time() < t_end) and not stop.exists():
            for chan, m in bot.link.poll():
                bot.on_message(chan, m)
            bot.tick()
            time.sleep(0.01)
    except KeyboardInterrupt:
        pass
    finally:
        bot.say("stopping")
        bot.link.close()
        psp.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
