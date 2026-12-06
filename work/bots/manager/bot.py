"""One managed bot: the network thread's HuntBot plus what a full room needs.

HuntBot (work/bots/net/runner/bot_runner.py) is used as a library, unchanged.
This subclass only adds per-bot values that must differ when many bots share a
room, and the manager's timing:
  * its own connection values (join request conn id, reliable and broadcast
    values) instead of the one set a captured client used;
  * the client index the host gives it: u32 at offset 24 of our MAC's record in the
    host's peer table (host 0, first joiner 1, next 2; network thread, FTB020;
    only index 1 has been seen live);
  * its own team mask, from its identity;
  * a ready-up time chosen by the manager (Bot readies 5 s after the lobby);
  * optional timed respawn (Respawn Style on), otherwise the round reset;
  * a bot that joins while a round is being played waits for the next round;
  * the Persona objects it sees, so the manager learns who else is in the room.
"""

import struct
import time

from . import netpath  # noqa: F401  (puts work/bots/net and work/bots on sys.path)
from runner import bot_runner as R
from runner import coords
from ftb2proto import client as C

CAPTURED_CONN = (0x8F57, 0x076, 0x2AB)
DISCOVERY_CONN = 0x1C3
LATE_GRACE = 30.0               # joining within this many seconds of a round start still spawns
MAX_WAIT = 420                  # a waiting late joiner spawns anyway after this many seconds
RESERVED_CONN = {DISCOVERY_CONN, 0x076, 0x2AB, 0x320, 0x3D0, 0x112, 0x3CC}


def random_conn(rng, taken=()):
    """(conn id u16, reliable 10-bit, broadcast 10-bit), unlike any value in `taken`."""
    used = set(RESERVED_CONN)
    for t in taken:
        used.update(t[1:])
    ids = {t[0] for t in taken}
    while True:
        cid = rng.randrange(0x1000, 0xFFFF)
        rel, bc = rng.randrange(1, 0x400), rng.randrange(1, 0x400)
        if cid not in ids and rel not in used and bc not in used and rel != bc:
            return cid, rel, bc


def shown_name(name, clan=""):
    """A Persona's name as people read it: color codes ({*N}) dropped, the clan tag in front
    ("[TAG] name"), so a tag in the clan field counts like one typed into the name (FTB312)."""
    import re
    def text(v):
        v = v.split(b"\0", 1)[0].decode("utf-8", "replace") if isinstance(v, (bytes, bytearray)) else str(v or "")
        return re.sub(r"\{\*.\}", "", v).strip()
    n, c = text(name), text(clan)
    return "[%s] %s" % (c, n) if c else n


class ManagedBot(R.HuntBot):
    def __init__(self, psp, host_mac, identity, world, nav, log_path, rng, catalog,
                 conn, ready_delay, respawn_seconds=0.0, late_join_waits=True):
        super().__init__(psp, host_mac, identity, world, nav, log_path, rng, catalog)
        self.conn_id, rel, bcast = conn
        self.link.rel_conn = rel
        self.link.bcast_conn = bcast
        self.team_mask = coords.mask_of(identity.team)
        self.ready_delay = max(5.0, ready_delay)
        self.respawn_seconds = respawn_seconds
        self.stage = "lobby"            # becomes "match" when this bot presses START
        self.personas = {}              # obj -> (name, team mask) of every Persona seen
        self.client_from_host = None
        self.peer_table = []
        self.dead_since = None
        self.joined_at = None           # time the host accepted us
        self.ready_at = None
        self.spawned_at = None
        self.deaths = 0
        self.rewrap = None              # set by the manager: wraps a world in the fleet's shared sight
        self.on_shot = None             # set by the manager: statistics callbacks
        self.on_kill = None
        self.late_join_waits = late_join_waits
        self.game_phase = None          # GameState field 6: 1 lobby, 2 loading, 3 in play, 4 round over
        self.waiting_since = None
        self.released = False
        self.host_clock = None          # (host ms, our time) from the last Clock reply
        self.round_start_ms = None      # GameState field 1
        self.last_host_t = time.time()  # last Clock reply from the host (every 3 s while it lives)

    # -- join -------------------------------------------------------------------
    def send_connect(self):
        self.link.send_reliable([C.join_request(self.conn_id, self.link.bcast_conn)], bflags=4, connect=True)

    def send_discovery(self):
        disc = R.bot_join.DISCOVERY.replace(R.bot_join.CAPTURED_MAC, bytes(self.psp.mac))
        self.link._send_raw(b"\xff" * 6, R.bot_join.build_unreliable(DISCOVERY_CONN, disc))

    def read_peer_record(self, body):
        """Host peer table record (type 0x00 body; MAC at body offset 2). The client index is
        the u32 at message offset 24 = body offset 22 (host 0, first joiner 1; network thread,
        FTB020). If that does not give 1..15, our record's position in the table is used."""
        position = len(self.peer_table)
        self.peer_table.append(bytes(body[2:8]))
        if len(body) < 26 or body[2:8] != bytes(self.psp.mac):
            return
        index = struct.unpack_from("<I", body, 22)[0]
        how = "record"
        if not 1 <= index <= 15:
            index, how = position, "position"
        if 1 <= index <= 15:
            self.client_from_host = index
            self.client = index
            self.link.note("client index %d from the host peer table (%s)" % (index, how))

    def on_message(self, chan, m):
        d = m.decoded
        if m.name == "Clock" and d is not None and len(d.times) == 2:
            self.host_clock = (d.times[1], time.time())      # host ms at this moment
            self.last_host_t = time.time()
        if m.name == "Type10" and self.state in ("connect", "hello"):
            self.peer_table = []                 # a new table starts
        elif m.name == "Type00" and self.state in ("connect", "hello"):
            self.read_peer_record(m.body)
        elif m.name == "ObjectUpdate" and d is not None and d.cls == 1:
            f = dict(d.fields)
            self.personas[d.obj] = (shown_name(f.get(4, ""), f.get(5, "")), int(f.get(0, 0)) & 0xFFFFFFFF)
            self.raw_names = getattr(self, "raw_names", {})
            self.raw_names[d.obj] = (f.get(4, ""), f.get(5, ""))
        elif m.name == "FieldUpdate" and d is not None and d.cls == 1 and d.obj in self.personas \
                and any(i in (4, 5) for i, _ in d.fields):
            # a name or tag changed (FTB353: the player's own colored / animated name and tag)
            f = dict(d.fields)
            old = self.personas[d.obj]
            self.raw_names = getattr(self, "raw_names", {})
            raw = self.raw_names.get(d.obj, ("", ""))
            raw = (f.get(4, raw[0]), f.get(5, raw[1]))
            self.raw_names[d.obj] = raw
            mask = int(f[0]) & 0xFFFFFFFF if 0 in f else old[1]
            self.personas[d.obj] = (shown_name(*raw), mask)
        elif m.name == "FieldUpdate" and d is not None and d.cls == 1 and d.obj in self.personas                 and any(i == 0 for i, _ in d.fields):
            # somebody switched sides in the lobby (Persona field 0 = team mask): the manager
            # balances the next arrivals against where people are now, not where they started
            mask = int(dict(d.fields)[0]) & 0xFFFFFFFF
            self.personas[d.obj] = (self.personas[d.obj][0], mask)
        elif m.name in ("Team Switch", "All Switch"):
            self.link.note("team switch message %s: %s" % (m.name, m.body.hex()))
        elif m.name == "ObjectUpdate" and d is not None and d.cls == 0 and d.obj < 100 \
                and self.obj_base is not None and not self.spawned and self.stage != "match":
            self.stage = "match"        # the match started before we pressed START: play anyway
        elif m.name == "AcceptClient":
            self.joined_at = time.time()
        elif d is not None and m.name in ("FieldUpdate", "ObjectUpdate") and d.cls == 4:
            f = dict(d.fields)
            before = self.game_phase
            if 6 in f:
                self.game_phase = f[6]
            if 1 in f:
                self.round_start_ms = f[1]
            # a new round: the round start clock is sent again, or play resumes after a round end
            if self.waiting_since and m.name == "FieldUpdate" and (1 in f or (f.get(6) == 3 and before != 3)):
                self.release_spawn("new round")
        elif self.waiting_since and m.name == "ObjectUpdate" and d is not None and d.cls == 5:
            self.release_spawn("new bomb")
        super().on_message(chan, m)
        if self.spawned and self.spawned_at is None:
            self.spawned_at = time.time()

    # -- lobby / match ------------------------------------------------------------
    def tick(self):
        now = time.time()
        if self.state == "lobby" and self.stage == "lobby" and now - self.t_state >= self.ready_delay:
            self.stage = "match"        # Bot.tick sends START (game_phase 2) on this pass
            self.t_state = now - 5.1
        if self.waiting_since and now - self.waiting_since > MAX_WAIT:
            self.release_spawn("waited %d s" % MAX_WAIT)
        was = self.state
        super().tick()
        if was == "lobby" and self.state == "ready":
            self.ready_at = now
        if self.respawn_seconds > 0 and not self.alive and self.dead_since \
                and now - self.dead_since >= self.respawn_seconds:
            self.dead_since = None
            self.round_reset()

    def spawn(self, *args, **kwargs):
        """Someone who joins while a round is being played watches until the next round, as
        in the game with Respawn Style off. In the lobby, between rounds, or in the first
        LATE_GRACE seconds of a round (still loading in with everyone else), spawn at once."""
        timed = getattr(self, "respawn_rule", None)
        if self.late_join_waits and self.game_phase == 3 and not self.released \
                and self.round_elapsed() > LATE_GRACE and not (timed is not None and timed()):   # FTB226: Classic rooms spawn a joiner
            if not self.waiting_since:
                self.waiting_since = time.time()
                self.say("round in progress: waiting for the next round")
            return
        super().spawn(*args, **kwargs)

    def round_elapsed(self):
        """Seconds the current round has been running, from the host clock (Clock replies) and
        the round start clock (GameState field 1); a large number when either is unknown."""
        if self.host_clock is None or self.round_start_ms is None:
            return 1e9
        host_now = self.host_clock[0] + (time.time() - self.host_clock[1]) * 1000.0
        return max(0.0, (host_now - self.round_start_ms) / 1000.0)

    def release_spawn(self, why):
        self.released = True
        self.waiting_since = None
        self.link.note("spawn released (%s)" % why)
        if not self.spawned and self.obj_base is not None:
            self.stage = "match"
            super().spawn()

    def mission_changed(self, *args, **kwargs):
        """The library reloads nav and sight when the host moves to another map; put the fleet's
        shared line of sight back around the new world."""
        before = self.world
        out = super().mission_changed(*args, **kwargs)
        if self.world is not before and self.rewrap is not None:
            self.world = self.rewrap(self.world)
        return out

    def shoot_round(self, *args, **kwargs):
        if self.on_shot:
            self.on_shot()
        return super().shoot_round(*args, **kwargs)

    def credit_kill(self, r, *args, **kwargs):
        before = getattr(r, "credited", False)
        out = super().credit_kill(r, *args, **kwargs)
        if self.on_kill and getattr(r, "credited", False) and not before and self.enemy(r):
            self.on_kill(r.obj)
        return out

    def die(self, killer, *args, **kwargs):
        super().die(killer, *args, **kwargs)
        self.deaths += 1
        self.dead_since = time.time()

    def round_reset(self, *args, **kwargs):
        self.dead_since = None
        super().round_reset(*args, **kwargs)

    def status(self):
        return {"name": self.name, "team": coords.TEAM_MASKS.get(self.team_mask, "?"),
                "state": self.state, "client": self.client, "obj_base": self.obj_base,
                "alive": self.alive, "deaths": self.deaths}
