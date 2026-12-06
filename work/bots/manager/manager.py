"""FTB2-Bots — Created by Clayton Collins (@cjtigerboy), MIT License.

Bot manager: one process that fills a human-hosted FTB2 ad hoc room with bots.

    mgr = BotManager(settings.load(fill_to=8))
    mgr.run(stop_event)          # blocking; joins bots over time, plays, leaves cleanly

Every bot is a fake PSP on its own loopback address (127.0.1.x) with its own
MAC, name, look and loadout from the brain's generators. Bots arrive one by one
(arrivals.py), take the smaller side (roster.py), ready up at their own pace and
play through HuntBot. One thread runs every bot's network and brain; the slow
ad hoc login of an arriving bot runs in a short helper thread so nobody stalls.
The map, nav data and catalog are loaded once and shared.

Offline only: the ad hoc server must be a loopback address (adhoc library rule).
"""

import json
import os
import random
import struct
import threading
import time
import traceback
from pathlib import Path

from . import netpath  # noqa: F401
from . import arrivals
from .bot import ManagedBot, CAPTURED_CONN, random_conn
from .metrics import LoopStats, free_ram_gb
from .roster import Roster, SEAL, MERC
from .settings import MAX_PLAYERS
from .stats import FleetStats
from .churn import Churn
from .mid_drop import MidDrop
from .fastpath import SharedSight, SightCache, LazyLog, CappedLog, SplitLog, install_parse_cache

from adhoc.fake_psp import FakePsp
from adhoc.addresses import random_mac, format_mac, require_loopback, is_loopback
from ftb2proto.link import GAME_PORT
from runner import coords
from runner import maps
import bot_join
from bot_join import DISCOVERY_CONN
from ftb2proto.frames import parse_frame, build_unreliable
from adhoc.constants import BROADCAST_MAC
from runner.bot_runner import Remote
from ftb2proto.messages import parse_messages, MessageError
from brain.catalog import Catalog
from brain.identity import make_bot
from brain.interface import Team
from brain.names import NameGenerator
from brain import regulars
from brain.difficulty import lobby_levels

TICK = 0.01
MAX_FAILURES = 3
RAM_FLOOR_GB = 1.0
# FTB484 ram_pace: a bot costs about 5 MB, a full room under 0.1 GB. On a PC that sits under 1 GB
# free (player report 2026-11-19: only 1 bot joined) the room still fills: under RAM_SOFT_GB the
# arrivals only slow down; they stop under RAM_HARD_GB.
RAM_SOFT_GB = 1.0
RAM_HARD_GB = 0.3
RAM_SLOW_S = 4.0                 # least gap between arrivals while under RAM_SOFT_GB
REUSE_AFTER = 600.0              # seconds before a used bot address is handed out again
HIT_MARK = bytes((0x50, 2, 1))   # message type 0x50, kind 2 (app), id 1 (Hit)
HUMAN_OBJ = 4                    # the player's soldier (the host)
ANCHORS = 2                      # bots that stay in the room while the next fleet takes over
MAX_JOINING = 3                  # bots in the join handshake at the same time
RESTART_MAX_WAIT = 480.0         # a requested restart happens by then even without a round break
HOST_SILENT = 20.0               # seconds without a datagram from the host before the room counts as gone
EARLY_RETRY = 3             # seconds until the next try when the host is not taking players yet
ARBITRATE_PATIENCE = 15.0    # seconds in "arbitrate" without an accept before the join starts over
SCOUT_PATIENCE = 3           # times join_timeout for the first bot, while the host has accepted nobody yet
LOBBY_TICK = 0.1             # seconds per pass while every bot sits in the lobby or none is in yet
EXIT_STOP, EXIT_RESTART, EXIT_HOST_GONE = 0, 3, 4
SEAT_RETRY = 10.0                # seconds before a seat that just opened is taken again
FAKE_ROOMS = "127.0.3."              # FTB242 fake Join-list rooms (net/lobbies): never a host, never a player
ERROR_STREAK_S = 15.0            # a bot raising on every pass for this long is dropped (its seat opens again)
SLOW_TICK = 0.03                 # one bot's pass over 30 ms is logged


RESPAWN_STYLES = {0: "Off", 1: "Classic", 2: "Captive"}     # rotation slot word 1, bits 7-8: Classic = timed
                                                            # respawn, Captive = revives; no style 3 is known


def slot_rules(slot):
    """(Respawn Style, friendly fire, word 1) of a room's rotation slot, read from its bits.
    Seen live 2026-11-16: 0x000EFE06 = Off, friendly fire off (the default); 0x000FFF06 =
    Captive, friendly fire on. (None, None, None) fields print as "?"."""
    if slot is None:
        return "?", None, None
    style = RESPAWN_STYLES.get(slot.respawn, "style %d" % slot.respawn)
    if len(slot.raw) < 8:
        return style, None, None
    word1 = struct.unpack_from("<I", slot.raw, 4)[0]
    return style, bool(word1 >> 16 & 1), word1


class Slot:
    """One seat a bot takes: identity and addresses, then its live objects."""

    def __init__(self, number, index, team, identity, mac, conn, ready_delay):
        self.number = number
        self.index = index
        self.team = team
        self.identity = identity
        self.mac = mac
        self.conn = conn
        self.ready_delay = ready_delay
        self.state = "starting"       # starting -> active -> left | failed
        self.started = time.time()
        self.adopted = None           # when the room was found and the bot began to talk to the host
        self.join_state = None        # the join's state as last seen, and when it last really changed
        self.join_state_t = 0.0
        self.psp = None
        self.host = None
        self.bot = None
        self.error = None
        self.helper = None
        self.room = None              # the host's lobby record (runner.maps.LobbyInfo)
        self.errors = 0
        self.first_error_t = 0.0
        self.last_error_t = 0.0

    @property
    def name(self):
        return self.identity.name


class BotManager:
    def __init__(self, settings, on_log=None):
        self.s = settings
        require_loopback(settings.server_host)
        self.rng = random.Random(settings.seed)
        self.say = on_log or (lambda text: print(time.strftime("%H:%M:%S ") + text, flush=True))
        self.roster = Roster(settings, self.rng)
        self.slots = []
        self.failures = 0
        self.names = NameGenerator(self.rng)
        for n in settings.human_names:
            self.names.reserve(n)
        self.levels = lobby_levels(self.rng, 16, centre=settings.difficulty)
        self.side_seats = {SEAL: 0, MERC: 0}   # new players placed on each side so far (pair_seats)
        self.catalog = Catalog.load()
        from brain.worldmap import load_map
        from navmap import NavMap
        self.world = load_map(settings.map_id, "SUPPRESSION")
        self.nav = NavMap.load(settings.map_id)
        self.run_dir = settings.log_root() / time.strftime("run-%Y%m%d-%H%M%S")
        self.run_dir.mkdir(parents=True, exist_ok=True)
        self.stats = LoopStats()
        self.window = LoopStats()
        self.samples = []
        self.next_arrival = time.time() + arrivals.first_arrival(self.rng, settings)
        self.humans_seen = None
        self.stopping = False
        self.lock = threading.Lock()
        self._bad_indexes = set()
        self.slow = []
        self.pending_hits = []
        self.mission_number = None     # set once a host's room has been read
        self.worlds = {}
        self.play = FleetStats(settings.map_id)
        self.sight_cache = SightCache()
        if settings.fast:
            install_parse_cache()
        self.exit_code = None
        self.errors = 0
        self.restart_at = None
        self.handover_at = None
        self.was_in_play = False
        self.held = None                # (identity, team) of the bot that stepped out of a full lobby
        self.handed_over = False
        self.ever_accepted = False
        self.speed_mark = None              # (host ms, our time) at the last status line, for game_speed
        self.loading_seen = 0.0             # last time a seated bot reported the host loading a game
        self.server_drops = 0
        self.addr_file = settings.log_root() / "addresses.json"
        self.recent_indexes = self.load_recent()
        self.churn = Churn(settings.seed)     # FTB331 (switch coming_going)
        self.mid_drop = MidDrop(settings.seed)  # FTB408 (switch mid_drop)

    # -- seats ----------------------------------------------------------------------
    def our_macs(self):
        return {bytes(s.mac) for s in self.slots}

    def used_indexes(self):
        """Addresses not to hand out: every address this run used (a bot that rejoins on the
        same address within seconds gets no answer from the host, which keeps a ghost entry;
        FTB020), plus the ones earlier runs used in the last REUSE_AFTER seconds."""
        return {s.index for s in self.slots} | self.recent_indexes

    def ip_of(self, index):
        return "%s.%d" % (self.s.subnet, index)

    def free_index(self):
        used = self.used_indexes()
        for i in range(self.s.first_index, 255):
            if i not in used and i not in self._bad_indexes:
                return i
        raise RuntimeError("no free loopback address")

    def load_recent(self):
        """Addresses used by runs that ended less than REUSE_AFTER seconds ago (logs/addresses.json)."""
        try:
            data = json.loads(self.addr_file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return set()
        now = time.time()
        prefix = self.s.subnet + "."
        return {int(ip[len(prefix):]) for ip, t in data.items() if ip.startswith(prefix) and now - t < REUSE_AFTER}

    def save_recent(self):
        try:
            data = json.loads(self.addr_file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            data = {}
        now = time.time()
        data = {i: t for i, t in data.items() if now - t < REUSE_AFTER}
        for s in self.slots:
            data[self.ip_of(s.index)] = now
        self.addr_file.write_text(json.dumps(data), encoding="utf-8")

    def level_for(self, team, number):
        """The skill level of a new player on `team`. The room's levels come in pairs of close
        levels (levels[2k], levels[2k + 1]; skill_mix). With pair_seats on, the k-th new player
        on a side (from 0) takes pair k, SEAL the first of the pair and MERC the second when k
        is even, the other way round when k is odd (snake), so the two of every pair play on
        opposite sides whatever order the bots join in and wherever the human players sit.
        Off: the level by join number, as before. A player who comes back keeps his level
        (add_bot passes his identity and does not ask)."""
        from brain import switches
        if not switches.on("pair_seats") or team not in self.side_seats:
            return self.levels[(number - 1) % len(self.levels)]
        k = self.side_seats[team]
        self.side_seats[team] = k + 1
        pairs = max(1, len(self.levels) // 2)
        first = (team == SEAL) == (k % 2 == 0)
        i = 2 * (k % pairs) + (0 if first else 1)
        return self.levels[i % len(self.levels)]

    def add_bot(self, team, identity=None):
        """A new bot on `team`. identity: bring back the same player (name, persona, skill, look
        and loadout seed) on a fresh address, as when the seat held open in the lobby is taken
        again after START."""
        number = len(self.slots) + 1
        if identity is not None:
            ident, name = identity, identity.name
        else:
            level = self.level_for(team, number)
            name = regulars.seat(team, self.names) or self.names.name()   # FTB310: tonight's regulars
            ident = make_bot(self.rng, Team(team), name, level, None, self.catalog, None, self.s.mode)
        mac = random_mac(self.rng, self.our_macs())
        taken = [s.conn for s in self.slots]
        conn = CAPTURED_CONN if self.s.conn == "captured" else random_conn(self.rng, taken)
        ready = arrivals.ready_delay(self.rng, self.s, ident.persona.key)
        from brain import switches, lobby_life as LL
        if switches.on("lobby_life"):               # FTB486: the odd slow readier, friends ready together
            ready = LL.ready_delay(name, ready)
        slot = Slot(number, self.free_index(), team, ident, mac, conn, ready)
        if switches.on("lobby_life"):
            slot.lobby_buddy = LL.buddy(name, self.slots[-1].name if self.slots else None)
        self.roster.take(team)
        self.slots.append(slot)
        slot.helper = threading.Thread(target=self._connect, args=(slot,), daemon=True,
                                       name="join-%02d" % number)
        slot.helper.start()
        self.say("bot %02d %-16s joining %s from %s (%s, %s, skill %.2f, %s)" % (
            number, name, "SEALs" if team == SEAL else "Mercs", self.ip_of(slot.index), format_mac(mac),
            ident.persona.key, ident.skill.level, ident.loadout.primary))
        return slot

    def _connect(self, slot):
        """Helper thread: ad hoc login, group, PDP socket, find the host."""
        try:
            for attempt in range(3):
                psp = FakePsp(local_ip=self.ip_of(slot.index), nickname=slot.name, mac=slot.mac, rng=self.rng,
                              server=(self.s.server_host, self.s.server_port), port_offset=self.s.port_offset)
                try:
                    psp.login()
                    psp.join_group()
                    psp.pdp = psp.pdp_open(GAME_PORT)
                    break
                except OSError as e:
                    psp.close()
                    if getattr(e, "winerror", None) in (10048, 10049) or getattr(e, "errno", None) in (98, 99, 48):
                        with self.lock:
                            self._bad_indexes.add(slot.index)
                            slot.index = self.free_index()
                        continue
                    raise
            else:
                raise RuntimeError("no usable loopback address")
            slot.psp = psp
            end = time.time() + max(20.0, self.s.room_wait)
            host = None
            while not self.stopping and time.time() < end and host is None:
                host = self.pick_host(psp.peers())
                if host is None:
                    time.sleep(0.2)
            if host is None:
                slot.error = "no host in the group"
                return
            # what is the host running? Ask like a PSP sitting in the Ad Hoc Lobby does (the
            # discovery query) and read its game record: map, mode, rules. No game hosted yet
            # means no answer: keep asking (nothing has been sent to the game itself, so
            # waiting here costs the host nothing).
            while not self.stopping and time.time() < end:
                room = self.probe_room(psp, host)
                if room is not None and not self.ever_accepted and self.s.room_settle > 0:
                    # the first bot into a room that may have appeared this second: the game is
                    # still setting it up and drops a client that arrives now. Give it a moment,
                    # then read the room again (its rules may just have been set too).
                    time.sleep(self.s.room_settle)
                    room = self.probe_room(psp, host) or room
                if room is not None or not self.s.follow_room:
                    slot.room = room
                    slot.host = host
                    return
                if self.pick_host(psp.peers()) is None:
                    break
            slot.error = "no game hosted yet" if not self.stopping else "stopping"
        except Exception as e:                  # noqa: BLE001  (reported, the slot fails)
            slot.error = "%s: %s" % (type(e).__name__, e)

    def probe_room(self, psp, host, wait=2.5):
        """The host's lobby record (runner.maps.LobbyInfo) or None if it does not answer."""
        disc = bot_join.DISCOVERY.replace(bot_join.CAPTURED_MAC, bytes(psp.mac))
        try:
            psp.pdp.send(BROADCAST_MAC, GAME_PORT, build_unreliable(DISCOVERY_CONN, disc))
        except Exception:                       # noqa: BLE001
            return None
        end = time.time() + wait
        while time.time() < end and not self.stopping:
            got = psp.pdp.recv(0.2)
            if not got or bytes(got[0]) != bytes(host.mac):
                continue
            try:
                frame = parse_frame(got[2])
            except Exception:                   # noqa: BLE001
                continue
            for block in frame.blocks:
                if maps.is_lobby_record(block.payload):
                    return maps.parse_lobby_info(block.payload)
        return None

    def use_room(self, room):
        """Load the map and mode the host is running (once per mission) and take its rules."""
        if room is None:
            return
        mission = maps.table().by_number(room.mission)
        if mission is None:
            self.say("room: unknown mission %s %s; staying on %s" % (room.mission, room.text, self.s.map_id))
            return
        if mission.number == self.mission_number:
            return
        try:
            world, nav = self.worlds.get(mission.number) or maps.load_world(mission)
        except Exception as e:                  # noqa: BLE001
            self.say("room: no map data for %s (%s); staying on %s" % (mission.label, e, self.s.map_id))
            return
        self.worlds[mission.number] = (world, nav)
        behind = sum(1 for s in self.slots if s.state == "active")
        self.world, self.nav = world, nav
        self.mission_number = mission.number
        self.s.map_id, self.s.mode = mission.nav_id, mission.mode
        self.sight_cache.clear(time.monotonic())
        self.play.map_id = mission.nav_id
        # Timed respawn is never switched on from the room record. Its text fields move about
        # (live, 2026-11-16: field 3 held the host's taunt line, not "Off"), which once turned
        # respawn on in a Demolition room: bots came back 10 s after dying while the host stayed
        # dead. Respawn follows the game's own round reset unless respawn_seconds is set by hand.
        # What is printed comes from the rotation slot's own bits, never from the text: rounds,
        # minutes, Respawn Style (word 1, bits 7-8) and friendly fire (word 1, bit 16).
        slot = next((x for x in room.slots if x.mission == room.mission), room.slots[0] if room.slots else None)
        style, friendly, word1 = slot_rules(slot)
        self.say("room: %s is %s (%s; respawn %s, %s rounds, %s minutes, rotation %s, friendly fire %s, "
                 "slot word 1 %s)%s" % (
                     room.game_name or "the host's game", mission.label, room.mode_title, style,
                     slot.max_rounds if slot else "?", slot.round_minutes if slot else "?", room.rotation,
                     "?" if friendly is None else "on" if friendly else "off",
                     "?" if word1 is None else "0x%08X" % word1,
                     "; %d bots are still on the old map" % behind if behind else ""))

    def pick_host(self, peers):
        """The host is a group member that is not one of our bots; a PPSSPP instance
        (127.0.0.N) is preferred over any other address."""
        ours = self.our_macs()
        others = [p for p in peers if bytes(p.mac) not in ours and not p.ip.startswith(FAKE_ROOMS)]
        if not others:
            return None
        others.sort(key=lambda p: (not p.ip.startswith("127.0.0."), p.ip))
        return others[0]

    def adopt(self, slot):
        self.use_room(slot.room)
        mode = self.s.bot_log or ("full" if self.s.wire_log else "off")
        log = (self.run_dir / ("bot-%02d.jsonl" % slot.number)) if mode != "off" else None
        bot = ManagedBot(slot.psp, slot.host.mac, slot.identity, self.world, self.nav, log,
                         random.Random(slot.identity.seed), self.catalog, slot.conn, slot.ready_delay,
                         self.s.respawn_seconds, self.s.late_join_waits)
        if self.s.fast:
            bot.world = SharedSight(bot.world, self.sight_cache)
            bot.rewrap = self.rewrap_world
            if bot.link.log is not None:
                if mode == "notes+raw":
                    raw = CappedLog(bot.link.log, log, self.s.bot_log_mb * 2 ** 20)
                    notes = open(log.with_name(log.stem + ".notes.jsonl"), "a", encoding="utf-8")
                    bot.link.log = SplitLog(raw, notes)
                elif self.s.bot_log_mb or mode == "notes":
                    bot.link.log = CappedLog(bot.link.log, log, self.s.bot_log_mb * 2 ** 20, mode == "notes")
                else:
                    bot.link.log = LazyLog(bot.link.log)
        bot.say = lambda text, _slot=slot: self._bot_say(bot, _slot, text)
        bot.on_shot = lambda _slot=slot: self.play.on_shot(_slot)
        bot.on_kill = lambda victim, _slot=slot: self.play.on_kill(_slot, victim)
        if self.s.share_in_process:
            send = bot.link.send_reliable

            def send_and_share(payloads, *args, _slot=slot, **kwargs):
                send(payloads, *args, **kwargs)
                if not kwargs.get("connect"):
                    self.share_hits(_slot, payloads)
            bot.link.send_reliable = send_and_share
        slot.bot = bot
        slot.state = "active"
        slot.adopted = time.time()
        bot.send_discovery()

    # -- bots among themselves ------------------------------------------------------------
    # Live finding (2026-11-16, 3 bots in Clayton's match): the host does not pass one client's
    # reliable messages on to the other clients, so a bot never learned another bot's team or
    # life state and never received a Hit another bot scored on it. Since FTB033 the bots keep
    # their own reliable link to every other client, which is the real answer. The in-process
    # hand-over below (team, life and posture every pass, Hits as they are sent) is kept only as
    # a fallback, off unless share_in_process is set; with both on, Hits would count twice.
    def share_hits(self, sender, payloads):
        for p in payloads:
            if HIT_MARK not in p:               # DME app message 1 = Hit
                continue
            try:
                msgs = parse_messages(p)
            except MessageError:
                continue
            for m in msgs:
                if m.name != "Hit" or m.decoded is None:
                    continue
                for other in self.slots:
                    b = other.bot
                    if other is not sender and other.state == "active" and b is not None                             and b.obj_base is not None and m.decoded.victim == b.obj_base + 2:
                        self.pending_hits.append((b, m))

    def sync_fleet(self):
        """Give every spawned bot the team, life state and posture of every other spawned bot."""
        hits, self.pending_hits = self.pending_hits, []
        for b, m in hits:
            b.on_message("reliable", m)
        live = [s.bot for s in self.slots if s.state == "active" and s.bot is not None and s.bot.spawned]
        for a in live:
            for b in live:
                if a is b:
                    continue
                seal = b.obj_base + 2
                r = a.remotes.get(seal)
                if r is None:
                    r = a.remotes[seal] = Remote(seal)
                r.team_mask = b.team_mask
                r.life = 1 if b.alive else 2
                r.posture = coords.STANCE_FIELDS.get(b.stance, (8, 58))[0]

    def note_positions(self):
        """Once a second, one note per spawned bot: where it is, what its brain is doing and
        where it is heading (metres: x = game x / 10, y = game z / 10, z = height):
        "pos <x> <y> <z> <brain state> <alive|dead> goal <x> <y>" (goal "-" when it has none)."""
        for slot in self.slots:
            bot = slot.bot
            if slot.state != "active" or bot is None or not bot.spawned or bot.pos is None \
                    or bot.link.log is None:
                continue
            try:
                brain = bot.brain
                goal = getattr(getattr(brain, "nav", None), "goal", None)
                state = getattr(getattr(brain, "state", None), "name", "?")
                bot.link.note("pos %.1f %.1f %.1f %s %s goal %s" % (
                    bot.pos[0] / 10.0, bot.pos[2] / 10.0, bot.pos[1] / 10.0, state,
                    "alive" if bot.alive else "dead",
                    "%.1f %.1f" % (goal.x, goal.y) if goal is not None else "-"))
            except Exception:                       # noqa: BLE001  never let a log line hurt a bot
                pass
        self.note_human()

    def note_human(self):
        """FTB326 (switch player_track): once a second, bot 01's view of the player (soldier 4,
        the host) in bot 01's notes, so learning from his play (rig/mine_routes.py,
        rig/player_habits.py) needs no raw log: "human pos <x> <y> <z> <stance> <alive|dead>
        shots <n>" (metres as the pos notes; n: rounds he fired since the last line, from the
        shot counter, field 33). The lowest-numbered active bot writes it when bot 01 has left."""
        try:
            from brain import switches
            if not switches.on("player_track"):
                return
            slot = min((s for s in self.slots if s.state == "active" and s.bot is not None and s.bot.spawned
                        and s.bot.link.log is not None), key=lambda s: s.number, default=None)
            if slot is None:
                return
            r = getattr(slot.bot, "remotes", {}).get(HUMAN_OBJ)
            if r is None or (r.x == 0.0 and r.z == 0.0):
                return
            last = getattr(self, "_human_shots", None)
            n = (r.shots - last) % 256 if r.shots is not None and last is not None else 0
            self._human_shots = r.shots
            slot.bot.link.note("human pos %.1f %.1f %.1f %s %s shots %d" % (
                r.x / 10.0, r.z / 10.0, r.y / 10.0, r.stance, "alive" if r.life == 1 else "dead",
                n if n < 128 else 0))
        except Exception:                           # noqa: BLE001  never let a log line hurt a bot
            pass

    def rewrap_world(self, world):
        """A bot loaded another map by itself (rotation): its answers must not mix with the old
        map's, so the shared cache starts over."""
        self.sight_cache.clear(time.monotonic())
        return SharedSight(world, self.sight_cache)

    def _bot_say(self, bot, slot, text):
        """Every bot line goes to its wire log; the console gets all but the per-bullet ones."""
        bot.link.note(text)
        self.play.on_say(slot, bot, text)
        if not text.startswith(("hit ", "hit by ")):
            self.say("bot %02d %s" % (slot.number, text))

    def drop(self, slot, why, failed=False):
        if slot.state in ("left", "failed"):
            return
        try:
            if slot.bot is not None:
                if failed is False and slot.psp is not None and slot.psp.ctl.online:
                    try:
                        slot.bot.leave()          # delete our objects, ClientLeaves, wait for acks
                    except Exception as e:        # noqa: BLE001
                        self.say("bot %02d leave: %s" % (slot.number, e))
                slot.bot.link.close()
        finally:
            if slot.psp is not None:
                slot.psp.close()
        slot.state = "failed" if failed else "left"
        self.roster.release(slot.team)
        if self.ever_accepted and not self.stopping:
            # the host keeps counting a seat for some seconds after its player left
            self.next_arrival = max(self.next_arrival, time.time() + SEAT_RETRY)
        if failed:
            self.failures += 1
        self.say("bot %02d %s %s: %s" % (slot.number, slot.name, "failed" if failed else "left", why))

    # -- room ---------------------------------------------------------------------------
    def learn_room(self):
        """Who else is in the room. Head count: the ad hoc group members that are not our
        bots (live: the server removes whoever logs out), so players who left stop counting.
        Sides: from the Persona objects the bots see (kept even after their owner left, so they
        are capped to the head count, newest first)."""
        ours = {s.bot.obj_base for s in self.slots if s.bot is not None and s.bot.obj_base is not None}
        seen = {}
        others = None
        mine = self.our_macs()
        for s in self.slots:
            if s.state == "active" and s.bot is not None:
                seen.update(s.bot.personas)
                if others is None and s.psp is not None and s.psp.ctl.online:
                    try:
                        others = sum(1 for p in s.psp.peers()
                                     if bytes(p.mac) not in mine and not p.ip.startswith(FAKE_ROOMS))
                    except Exception:           # noqa: BLE001
                        others = None
        humans = {obj: v for obj, v in seen.items() if obj not in ours}
        # In a match the soldiers themselves say which side everybody is on right now (their
        # team mask), whatever happened in the lobby: people who are not ours, counted by side.
        our_seals = {b + 2 for b in ours}
        soldiers = {}
        for s in self.slots:
            if s.state == "active" and s.bot is not None:
                for obj, r in s.bot.remotes.items():
                    if obj not in our_seals and coords.TEAM_MASKS.get(r.team_mask):
                        soldiers[obj] = r.team_mask
        key = (others, tuple(sorted((obj, mask) for obj, (_, mask) in humans.items())),
               tuple(sorted(soldiers.items())))
        if (humans or others) and key != self.humans_seen:
            self.humans_seen = key
            sides = [coords.TEAM_MASKS.get(m) for _, m in humans.values()]
            if others is not None:
                sides = sides[-others:] if others else []
            seals = sum(1 for t in sides if t == SEAL)
            mercs = sum(1 for t in sides if t == MERC)
            if soldiers and (others is None or len(soldiers) == others):
                seals = sum(1 for m in soldiers.values() if coords.TEAM_MASKS.get(m) == SEAL)
                mercs = sum(1 for m in soldiers.values() if coords.TEAM_MASKS.get(m) == MERC)
            if others is not None and seals + mercs < others:
                extra = others - seals - mercs      # in the group but no Persona seen yet
                seals += extra // 2 + extra % 2
                mercs += extra // 2
            self.roster.set_humans(seals, mercs)
            people = list(humans.values())          # FTB312: the same people as the head count above
            if others is not None:
                people = people[-others:] if others else []
            regulars.humans_seen((n, coords.TEAM_MASKS.get(m)) for n, m in people)
            self.say("room: %d others in the group (%d SEAL, %d Merc)%s" % (
                others if others is not None else len(humans), seals, mercs,
                ": " + ", ".join(n for n, _ in list(humans.values())[-6:]) if humans else ""))

    def control_file(self, name):
        """A control file in the run folder or in the log root; removed once read."""
        for folder in (self.run_dir, self.s.log_root()):
            f = folder / name
            if f.exists():
                try:
                    text = f.read_text(encoding="utf-8").strip()
                except OSError:
                    text = ""
                try:
                    f.unlink()
                except OSError:
                    pass
                return text
        return None

    def read_control(self):
        """Control files (run folder or log root): `stop` ends the run; `restart` ends it at the
        next round break with the restart exit code; `set-bots` holding a number changes how
        many bots are wanted (more arrive one by one; fewer makes the newest leave)."""
        if self.control_file("stop") is not None:
            self.say("control: stop")
            self.exit_code = EXIT_STOP
            return
        text = self.control_file("handover")
        if text is not None and not self.handover_at:
            self.handover_at = time.time() - (RESTART_MAX_WAIT + 1 if text == "now" else 0)   # "now": no wait
            self.say("control: handover at the next round break (keep %d bots in until told to stop)" % ANCHORS)
        if self.control_file("restart") is not None and not self.restart_at:
            self.restart_at = time.time()
            self.say("control: restart at the next round break")
        text = self.control_file("set-bots")
        if text is None:
            return
        try:
            want = max(0, min(15, int(text)))
        except ValueError:
            return
        self.roster.exact = None
        self.s.bots = want
        self.roster.wanted = want
        self.failures = 0
        self.say("control: %d bots wanted now" % want)
        extra = [s for s in self.slots if s.state in ("starting", "active")]
        for slot in reversed(extra[want:]):
            if slot.state == "active":
                self.drop(slot, "fewer bots wanted")

    def counts(self):
        out = {}
        for s in self.slots:
            key = s.state if s.state != "active" else (s.bot.state if s.bot else "active")
            out[key] = out.get(key, 0) + 1
        return out

    def status(self):
        return {
            "time": time.strftime("%Y-%m-%d %H:%M:%S"),
            "players": {"seal": self.roster.count(SEAL), "terr": self.roster.count(MERC)},
            "states": self.counts(),
            "round_phase": max([s.bot.game_phase or 0 for s in self.slots
                                if s.state == "active" and s.bot is not None] or [0]),
            "exit_code": self.exit_code,
            "handed_over": self.handed_over,
            "accepted": sum(1 for s in self.slots if s.state == "active" and s.bot is not None
                            and s.bot.obj_base is not None),
            "errors": self.errors,
            "bots": [self.slot_status(s) for s in self.slots],
            "metrics": self.samples[-1] if self.samples else None,
            "samples_all": self.samples,
        }

    @staticmethod
    def slot_status(s):
        row = dict(number=s.number, name=s.name, team=s.team, index=s.index, mac=format_mac(s.mac),
                   slot=s.state, error=s.error, persona=s.identity.persona.key,
                   skill=round(s.identity.skill.level, 2), primary=s.identity.loadout.primary)
        if s.bot is not None:
            b = s.bot
            row.update(state=b.state, client=b.client, obj_base=b.obj_base, alive=b.alive, deaths=b.deaths,
                       ready_delay=round(b.ready_delay, 1),
                       joined_s=round(b.joined_at - s.started, 1) if b.joined_at else None,
                       spawned=b.spawned)
        return row

    def write_status(self):
        (self.run_dir / "status.json").write_text(json.dumps(self.status(), indent=1), encoding="utf-8")

    @staticmethod
    def turned_away(bot):
        """Why this join cannot succeed any more, or "" while it still can. One sign only: the
        library saw the host mark its reliable frames as closing (link.host_closed, frame flag
        0x20), after which the host answers nothing on this connection. The second byte of the
        host's first handshake message is NOT such a sign: 3f, 3c and 00 all occur in joins
        that go through (FTB194 read 00 as "not ready" and turned late joiners away 16 times
        in a row on the cloud rig)."""
        if getattr(getattr(bot, "link", None), "host_closed", None):
            return "host closed the connection"
        return ""

    def join_overdue(self, slot, now):
        """The host has had join_timeout seconds to accept this bot. Counted from the moment
        the room was found (slot.adopted): a fleet that waited minutes for the player to host a
        game must not lose its first bot the second the room appears. The clock also stands
        still while the bots already in the room report that the host is loading a game, and
        starts again with every real step of the join (connect, hello, connected, arbitrate): a
        slow host that is answering is not a dead one. The library's own stamp cannot be used
        for this: it is renewed on every repeated ArbitrateJoin, and a bot whose connection the
        host had dropped sat in "arbitrate" for good (live, 2026-11-16 20:37, with every other
        bot waiting behind it). So: a bot in "arbitrate" gets ARBITRATE_PATIENCE seconds (an
        accept takes 30 ms when it comes) and is then given up so the join starts over on a
        fresh connection. Only while the host has not answered at all ("connect") and has
        accepted nobody yet does the first bot get SCOUT_PATIENCE times the limit."""
        if any(o.state == "active" and o.bot is not None and o.bot.obj_base is not None
               and o.bot.game_phase == 2 for o in self.slots):
            self.loading_seen = now                 # the host is loading a game: it accepts nobody
            return False                            # until it is in play, however long that takes
        state = getattr(slot.bot, "state", None)
        if state != slot.join_state:
            slot.join_state, slot.join_state_t = state, now
        since = max(slot.adopted or slot.started, self.loading_seen, slot.join_state_t)
        if state == "arbitrate":
            return now - since > ARBITRATE_PATIENCE
        silent = state == "connect" and not self.ever_accepted
        return now - since > self.s.join_timeout * (SCOUT_PATIENCE if silent else 1)

    # -- loop -----------------------------------------------------------------------------
    def step(self, now):
        # arrivals
        if not self.stopping and not self.restart_at and not self.handover_at and now >= self.next_arrival \
                and (self.failures < MAX_FAILURES or not self.ever_accepted):
            starting = sum(1 for s in self.slots if s.state == "starting")
            joining = sum(1 for s in self.slots if s.state == "active" and s.bot.obj_base is None)
            if not self.ever_accepted:
                # a scout: one bot at a time until the host has accepted somebody (no host yet,
                # or it has not created its game), then the others follow
                ok = starting + joining == 0
            else:
                ok = starting + joining < MAX_JOINING
            if ok and self.ever_accepted and not self.room_in_play():
                if self.s.lobby_cap and self.roster.placed() >= self.s.lobby_cap:
                    ok = False      # see settings.lobby_cap: the rest join once the match runs
                elif self.s.hold_last_seat and self.roster.total() >= MAX_PLAYERS - 1:
                    ok = False      # a full room starts the match by itself: leave START to the host
            team = self.roster.next_team() if ok else None
            if team is not None:
                from brain import switches as _sw
                paced = _sw.on("ram_pace")
                free = free_ram_gb()
                floor = RAM_HARD_GB if paced else RAM_FLOOR_GB
                if free < floor:
                    self.say("free RAM under %.1f GB: not adding more bots" % floor)
                    self.next_arrival = now + (10 if paced else 30)
                else:
                    held = self.held if self.held and self.room_in_play() else None
                    if held is not None:
                        self.held = None
                        team = held[1] if self.roster.count(held[1]) < 8 else team
                        self.add_bot(team, identity=held[0])     # the same player takes the last seat again
                    else:
                        self.add_bot(team)
                    wait = arrivals.gap(self.rng, self.s)
                    if paced and free < RAM_SOFT_GB:
                        wait = max(wait, RAM_SLOW_S)     # FTB484: low memory slows arrivals, never stops them above RAM_HARD_GB
                    if not self.ever_accepted and self.failures:
                        wait = max(wait, min(60.0, 10.0 * self.failures))     # no room yet: slow retries
                    self.next_arrival = now + wait
        from brain import switches, lobby_life as LL
        if switches.on("lobby_life"):
            LL.follow_all(self.slots, now)          # FTB486: a buddy pressed START, follow him
        for slot in self.slots:
            if slot.state == "starting":
                if slot.error:
                    self.drop(slot, slot.error, failed=True)
                elif slot.host is not None and not slot.helper.is_alive():
                    self.adopt(slot)
                    self.say("bot %02d host is %s %r at %s" % (slot.number, format_mac(slot.host.mac),
                                                              slot.host.nickname, slot.host.ip))
                continue
            if slot.state != "active":
                continue
            bot = slot.bot
            t0 = time.perf_counter()
            try:
                for chan, m in bot.link.poll():
                    bot.on_message(chan, m)
                bot.tick()
            except Exception:                   # noqa: BLE001  one bot's error must not stop the room
                slot.errors += 1
                self.errors += 1
                if now - slot.last_error_t > 5.0:
                    slot.first_error_t = now        # a new streak (the last one ended over 5 s ago)
                slot.last_error_t = now
                text = traceback.format_exc()
                with (self.run_dir / "errors.log").open("a", encoding="utf-8") as f:
                    f.write("%s bot %02d %s (state %s)" % (time.strftime("%H:%M:%S"), slot.number,
                                                          slot.name, bot.state) + os.linesep + text + os.linesep)
                if slot.errors == 1 or slot.errors % 200 == 0:
                    self.say("bot %02d error %d: %s" % (slot.number, slot.errors,
                                                        text.strip().splitlines()[-1]))
                if now - slot.first_error_t >= ERROR_STREAK_S:
                    # raising on every pass for this long: the bot is not coming back by itself
                    self.say("bot %02d error %d: still raising after %d s" % (slot.number, slot.errors, ERROR_STREAK_S))
                    self.drop(slot, "errors for %d s (errors.log)" % ERROR_STREAK_S)
                    continue
            took = time.perf_counter() - t0
            if took > SLOW_TICK:
                self.slow.append((round(took * 1000, 1), slot.number, bot.state))
            if bot.state == "refused":
                # the library would not take a 17th seat: the host still counts a player who just
                # left for 5-10 s. Step back and let the seat be tried again a little later.
                self.drop(slot, "room still full, trying again in a moment")
                self.next_arrival = max(self.next_arrival, now + SEAT_RETRY)
                continue
            if bot.obj_base is not None and not self.ever_accepted:
                self.ever_accepted = True
                self.failures = 0
            if not slot.psp.ctl.online:
                self.drop(slot, "ad hoc server dropped us")
                self.server_drops += 1
                self.next_arrival = max(self.next_arrival, now + 8.0)   # never refill a room that is going away
            elif bot.obj_base is None and self.turned_away(bot):
                # the host closed the connection: nothing will come of this join. Start over
                # shortly on a fresh connection; not a failed room.
                self.drop(slot, "the host is not taking this join (%s); joining again in %d s" % (
                    self.turned_away(bot), EARLY_RETRY), failed=True)
                self.failures = max(0, self.failures - 1)
                self.next_arrival = now + EARLY_RETRY
            elif bot.obj_base is None and self.join_overdue(slot, now):
                waited = now - max(slot.adopted or slot.started, slot.join_state_t)
                self.drop(slot, "host did not accept within %d s (state %s)" % (waited, bot.state), failed=True)
                if bot.state == "arbitrate":
                    # the host stopped answering this connection: not a failed room, just a join to
                    # start over, at once when nobody is in yet
                    self.failures = max(0, self.failures - 1)
                    if not self.ever_accepted:
                        self.next_arrival = now + 1.0

    def run(self, stop_event=None):
        stop_event = stop_event or threading.Event()
        (self.run_dir / "settings.json").write_text(json.dumps(self.s.to_dict(), indent=1), encoding="utf-8")
        self.say("manager: %d bots wanted, map %s, server %s:%d, log %s" % (
            self.roster.wanted, self.s.map_id, self.s.server_host, self.s.server_port, self.run_dir))
        t_end = time.time() + self.s.seconds if self.s.seconds else None
        t_status = t_room = time.time()
        try:
            while not stop_event.is_set() and (t_end is None or time.time() < t_end):
                t0 = time.perf_counter()
                now = time.time()
                if self.exit_code is not None or self.round_break_exit(now) or self.host_gone(now):
                    break
                self.handover_step(now)
                self.watch_lobby_return()
                self.churn.step(self, now)            # FTB331: coming and going between games
                self.mid_drop.step(self, now)         # FTB408: the odd drop mid-match
                self.step(now)
                if self.s.share_in_process:
                    self.sync_fleet()
                if now - t_room >= 1.0:
                    self.learn_room()
                    self.read_control()
                    self.play.sample(self.slots, now)
                    if self.s.pos_log:
                        self.note_positions()
                    for slot in self.slots:
                        log = getattr(slot.bot.link, "log", None) if slot.bot is not None else None
                        if isinstance(log, LazyLog):
                            log.sync()
                    t_room = now
                if now - t_status >= 10.0:
                    snap = self.window.snapshot()
                    snap["bots_active"] = sum(1 for s in self.slots if s.state == "active")
                    snap["free_ram_gb"] = round(free_ram_gb(), 2)
                    snap["slow_ticks"] = sorted(self.slow, reverse=True)[:5]
                    snap["sight_cache"] = [self.sight_cache.hits, self.sight_cache.misses]
                    snap["game_speed"] = self.game_speed()
                    self.slow = []
                    self.samples.append(snap)
                    self.window.reset()
                    self.write_status()
                    if len(self.samples) % 3 == 0:
                        self.play.write(self.run_dir)
                    self.say("lobby %s | %s | cpu %.1f%% of a core, %d MB, pass p95 %.1f ms%s" % (
                        self.status()["players"], self.counts(), snap["cpu_pct_one_core"],
                        snap["working_set_mb"], snap["pass_p95_ms"],
                        "" if snap["game_speed"] is None else ", game speed %.3f" % snap["game_speed"]))
                    t_status = now
                dt = time.perf_counter() - t0
                self.stats.pass_time(dt)
                self.window.pass_time(dt)
                time.sleep(max(0.001, self.pace() - dt))
        except KeyboardInterrupt:
            pass
        finally:
            self.shutdown()
        return self.exit_code or EXIT_STOP

    def watch_lobby_return(self):
        """When a match ends the whole room is back in the Game Lobby. With the host and 15 bots
        that is a full room, and a full room starts the next match by itself, before the host
        can change map or mode. So the bot that took the last seat steps out cleanly the moment
        the lobby comes back, and the same player (same identity) rejoins after the next START."""
        in_play = self.room_in_play()
        if self.was_in_play and not in_play and self.s.hold_last_seat:
            live = [s for s in self.slots if s.state == "active" and s.bot is not None and s.bot.obj_base is not None]
            lobby = any(s.bot.game_phase in (1, 2) for s in live)
            if lobby and live and self.roster.total() >= MAX_PLAYERS:
                slot = max(live, key=lambda s: s.number)
                self.held = (slot.identity, slot.team)
                self.say("lobby is back with a full room: bot %02d %s steps out until the next START" % (
                    slot.number, slot.name))
                self.drop(slot, "seat held open in the lobby")
                self.next_arrival = max(self.next_arrival, time.time() + 3.0)
        if in_play or any(s.state == "active" and s.bot is not None and s.bot.game_phase in (1, 2)
                          for s in self.slots):
            self.was_in_play = in_play

    def pace(self):
        """Seconds per pass over the bots. The full rate (settings.tick) while anybody is still
        joining or a match is loading, running or between rounds; LOBBY_TICK while every bot
        just sits in the Game Lobby, or while nobody is in yet and the fleet waits for a room:
        nothing there needs more, and a waiting fleet should cost next to nothing."""
        idle = True
        for slot in self.slots:
            if slot.state != "active" or slot.bot is None:
                continue
            bot = slot.bot
            if bot.obj_base is None or bot.game_phase != 1:
                idle = False                        # joining, or loading / in play / round over / unknown
                break
        return max(self.s.tick, LOBBY_TICK) if idle else self.s.tick

    def game_speed(self):
        """How fast the host's game runs against the wall clock since the last status line:
        1.000 = full speed. From the host's own clock in its Clock replies (the bots ask every
        3 s): the game's milliseconds that passed, over ours. None until two replies are in."""
        best = None
        for slot in self.slots:
            bot = slot.bot
            if slot.state == "active" and bot is not None and getattr(bot, "host_clock", None):
                if best is None or bot.host_clock[1] > best[1]:
                    best = bot.host_clock
        if best is None:
            return None
        last, self.speed_mark = self.speed_mark, best
        if last is None or best[1] - last[1] < 2.0 or best[0] < last[0]:
            return None
        return round((best[0] - last[0]) / 1000.0 / (best[1] - last[1]), 3)

    def room_in_play(self):
        """A match is running (GameState phase 3 in play or 4 round over), as far as the bots know."""
        return any(s.bot.game_phase in (3, 4) for s in self.slots if s.state == "active" and s.bot is not None)

    def round_break_exit(self, now):
        """A restart was asked for: leave when a round has just ended (GameState phase 4), so
        the new fleet joins between rounds; after RESTART_MAX_WAIT leave anyway."""
        if not self.restart_at:
            return False
        live = [s.bot for s in self.slots if s.state == "active" and s.bot is not None]
        if any(b.game_phase == 4 for b in live) or not live or now - self.restart_at > RESTART_MAX_WAIT:
            self.say("restart: leaving %s" % ("at the round break" if live else "now"))
            self.exit_code = EXIT_RESTART
            return True
        return False

    def handover_step(self, now):
        """A newer fleet is taking over: at the round break all but ANCHORS bots leave (the host
        ends its match about 15 s after the room is empty, so it is never emptied); the anchors
        stay until this run is stopped."""
        if not self.handover_at or self.handed_over:
            return
        live = [s for s in self.slots if s.state == "active" and s.bot is not None and s.bot.obj_base is not None]
        if any(s.bot.game_phase == 4 for s in live) or now - self.handover_at > RESTART_MAX_WAIT or len(live) <= ANCHORS:
            self.handed_over = True
            keep = sorted(live, key=lambda s: (not s.bot.spawned, s.number))[:ANCHORS]
            for slot in self.slots:
                if slot.state in ("starting", "active") and slot not in keep:
                    if slot.state == "active":
                        self.drop(slot, "handover to the next fleet")
                    else:
                        slot.error = slot.error or "handover"
            self.say("handover: %d anchors stay (%s)" % (len(keep), ", ".join(s.name for s in keep)))
            self.write_status()

    def host_gone(self, now):
        """The room we were in is gone (every bot dropped by the ad hoc server, or the host has
        been silent): end this run so the supervisor can wait for a new host."""
        if not self.ever_accepted:
            return False
        live = [s.bot for s in self.slots if s.state == "active" and s.bot is not None]
        silent = live and all(now - b.last_host_t > HOST_SILENT for b in live)
        if (not live and self.server_drops) or silent:
            self.say("host gone (%s)" % ("silent for %d s" % HOST_SILENT if silent else "server dropped every bot"))
            self.exit_code = EXIT_HOST_GONE
            return True
        return False

    def shutdown(self):
        """Every bot leaves: links closed, PDP sockets closed, logged out of the ad hoc server."""
        self.stopping = True
        for slot in self.slots:
            if slot.state == "starting" and slot.helper is not None:
                slot.helper.join(timeout=6)
                if slot.psp is not None:
                    slot.psp.close()
                slot.state = "left"
            elif slot.state == "active":
                self.drop(slot, "manager stopping")
        self.save_recent()
        self.write_status()
        self.play.write(self.run_dir)
        t = self.play.summary()["totals"]
        self.say("manager stopped; %s; kills %s, accuracy %s, time to kill %s s, stuck %s, bunched %s, "
                 "median time to kill %s s of %s" % (
                     self.counts(), t["kills"], t["accuracy"], t["ttk_avg_s"], t["stuck_share"], t["bunched_share"],
                     t.get("ttk_median_s"), t.get("ttk_n")))
