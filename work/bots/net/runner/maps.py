"""Which map and mode the host is running, from what it announces.

Three things on the wire name the mission (checked against every capture so far, all of them
Silent Canyon Demolition, mission 101):

* Game Signal (app 27, 20 bytes, host -> client at join, again on a mid-match join):
  u32 +0x00 mission hash, u32 +0x04 (always 0xFFFFFFFF), u32 +0x08 time, u16 +0x0C slot or
  refusal reason, u8 +0x0E kind, u8 +0x0F side (1/2 team, 3 spectator, 4 refused), u8 +0x10
  rotation index. The hash is the mission record's hash from GLOBAL.ZDB MSNl (the "hash" column
  of work/sp/data/maps.json): 0x34523B92 = mission 101. The 96 multiplayer hashes are unique,
  so the table names the mission exactly for every map and mode.
* The host's lobby record (unreliable reply to the discovery query, record type 0x1A, 472 bytes):
  u32 +0xD4 current mission number, text from +0x10C (game name, mission title such as
  "SILENT CANYON DEMOLITION", mode, respawn, rounds, round time), and the map rotation from
  +0x154: 12-byte slots, byte 0 the mission number, bits 8-11 of word 0 max rounds, bits 0-4 of
  word 1 round minutes, bits 7-8 respawn. The slot byte at +0x151 is probably the current slot
  index (game record +0x1B1; the record sits 0x60 bytes further on than this body, fixed by the
  first slot landing at +0x154 = record +0x1B4); it was 0 in every capture.
* GameState (class 4) field 13 (u8 @0x29): index into that rotation (0 in every capture). The
  field set the tracker also follows: 0 round seconds (360, 30 while a planted bomb burns),
  6 phase (1 lobby, 2 loading, 3 in play, 4 round over), 9 rounds played, 10 max rounds,
  11 and 12 the two teams' round wins (team order not confirmed), 15 match number in the host's
  session. Field 8 is 1 in the lobby, 2 from the round start until the first round win of the
  round, then 1 again: a round sub-state, not the game type.

The mode comes from the mission (maps.json game type; mission = map base + 1 demolition,
+2 extraction, +3 free for all, +4 intel grab, +5 suppression, +7 target, +8 tug of war).

MatchTracker takes all three, keeps the latest answer, and calls on_change(old, new, source)
when the mission the runner is using changes (first announcement, or the host moving to the
next rotation entry between rounds) so the runner can reload nav and sight. Until something is
announced current() falls back to Silent Canyon Demolition and logs that it did.
"""
import json
import os
import struct
from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional

_HERE = os.path.dirname(os.path.abspath(__file__))
_CANDIDATES = [
    os.path.join(_HERE, '..', '..', '..', 'sp', 'data', 'maps.json'),      # project tree
    os.path.join(_HERE, '..', 'data', 'maps.json'),                      # packaged copy
]

FALLBACK_MISSION = 101            # Silent Canyon Demolition

# maps.json game type code -> brain GameMode value (brain.interface.GameMode)
GAME_TYPES = {2: 'DEMOLITION', 3: 'TARGET', 5: 'EXTRACTION', 6: 'SUPPRESSION', 13: 'FREEFORALL',
              14: 'CONTROL', 15: 'CAPTURETHEFLAG'}
# mission number - map base -> mode
MODE_OFFSETS = {1: 'DEMOLITION', 2: 'EXTRACTION', 3: 'FREEFORALL', 4: 'CAPTURETHEFLAG', 5: 'SUPPRESSION',
                7: 'TARGET', 8: 'CONTROL'}
# brain GameMode value -> nav mode key (NavMap.spawns(key), brain.worldmap.mode_key)
NAV_KEYS = {'SUPPRESSION': 'SUP', 'DEMOLITION': 'DEM', 'EXTRACTION': 'EXT', 'FREEFORALL': 'FFA',
            'CAPTURETHEFLAG': 'INT', 'FREEZETAG': 'TAG', 'TARGET': 'TAR', 'CONTROL': 'TOW'}
MODE_TITLES = {'DEMOLITION': 'Demolition', 'EXTRACTION': 'Extraction', 'FREEFORALL': 'Free for all',
               'CAPTURETHEFLAG': 'Intel grab', 'SUPPRESSION': 'Suppression', 'TARGET': 'Target',
               'CONTROL': 'Tug of war'}
PHASES = {1: 'lobby', 2: 'loading', 3: 'in play', 4: 'round over'}

LOBBY_RECORD = 0x1A               # body[1] of the host's discovery reply (0x19 = the query)
LOBBY_MISSION = 0xD4
LOBBY_TEXT = (0x10C, 0x14C)
LOBBY_SLOT_INDEX = 0x151
LOBBY_SLOTS = 0x154
SLOT_SIZE = 12


# -- the mission table ------------------------------------------------------------------------
@dataclass(frozen=True)
class Mission:
    number: int
    hash: int
    world: int
    world_id: int
    map_name: str                 # menu name, "Silent Canyon"
    folder: str                   # RUN folder, "POPPY_FIELD_MP"
    nav_id: str                   # work/nav map id, "poppy-field"
    short_id: str                 # "MP52"
    game_type: int                # maps.json game type code
    mode: str                     # brain GameMode value, "DEMOLITION"
    nav_mode: str                 # nav mode key, "DEM"
    title: str                    # mission name in the mission list, "DEMOLITION"
    file: str                     # mode file, "dem.zdb"

    @property
    def base(self):
        return self.number - self.number % 10

    @property
    def label(self):
        return '%s %s (mission %d, %s %s)' % (self.map_name, MODE_TITLES.get(self.mode, self.mode),
                                             self.number, self.nav_id, self.nav_mode)

    def game_mode(self):
        """brain.interface.GameMode for this mission (the value string if the brain is not importable)."""
        try:
            from brain.interface import GameMode
            return GameMode(self.mode)
        except Exception:
            return self.mode


class MissionTable:
    """The multiplayer missions of maps.json (12 maps x 7 modes)."""

    def __init__(self, doc):
        self.missions: Dict[int, Mission] = {}
        self.by_hash_: Dict[int, Mission] = {}
        self.maps: Dict[str, List[Mission]] = {}
        for w in doc['maps']:
            if not (w.get('multiplayer') and w.get('nav_id') and w.get('short_id')):
                continue
            for m in w['missions']:
                mode = GAME_TYPES.get(m['game_type'])
                if mode is None:
                    continue                # the map's base mission (game type 10)
                ms = Mission(m['mission'], int(m['hash'], 16), w['world'], int(w['world_id'], 16), w['name'],
                             w['folder'], w['nav_id'], w['short_id'], m['game_type'], mode, NAV_KEYS[mode],
                             m['name'], m['file'])
                self.missions[ms.number] = ms
                self.by_hash_[ms.hash] = ms
                self.maps.setdefault(ms.nav_id, []).append(ms)

    @classmethod
    def load(cls, path=None):
        for p in ([path] if path else _CANDIDATES):
            if p and os.path.isfile(p):
                with open(p, encoding='utf-8') as f:
                    return cls(json.load(f))
        raise FileNotFoundError('maps.json not found (looked in %s)' % ', '.join(_CANDIDATES))

    def by_number(self, number) -> Optional[Mission]:
        return self.missions.get(number)

    def by_hash(self, h) -> Optional[Mission]:
        return self.by_hash_.get(h & 0xFFFFFFFF)

    def find(self, nav_or_name, mode) -> Optional[Mission]:
        """('poppy-field' / 'Silent Canyon' / 'POPPY_FIELD_MP' / 'MP52', 'DEMOLITION' / 'DEM')."""
        key = str(nav_or_name).lower()
        mode = str(getattr(mode, 'value', mode)).upper()
        for ms in self.missions.values():
            if key in (ms.nav_id, ms.map_name.lower(), ms.folder.lower(), ms.short_id.lower()) and \
                    mode in (ms.mode, ms.nav_mode):
                return ms
        return None

    def by_title(self, title, mode_title='') -> Optional[Mission]:
        """Lobby text ("SILENT CANYON DEMOLITION", "Demolition") -> mission; only a fallback."""
        t = (title or '').upper()
        names = sorted({ms.map_name for ms in self.missions.values()}, key=len, reverse=True)
        name = next((n for n in names if t.startswith(n.upper())), None)
        if name is None:
            return None
        rest = (t[len(name):].strip() + ' ' + (mode_title or '').upper()).replace('-', ' ')
        for ms in self.missions.values():
            if ms.map_name != name:
                continue
            words = {ms.title.upper().replace('-', ' '), MODE_TITLES[ms.mode].upper(), ms.mode}
            if any(w and w in rest for w in words):
                return ms
        return None


_table = None


def table() -> MissionTable:
    global _table
    if _table is None:
        _table = MissionTable.load()
    return _table


# -- wire records -----------------------------------------------------------------------------
@dataclass
class GameSignal:
    mission_hash: int
    word4: int
    time: int
    slot: int                     # slot, or the refusal reason when side == 4
    kind: int
    side: int                     # 1/2 team, 3 spectator, 4 refused
    rotation: int                 # rotation index

    @property
    def refused(self):
        return self.side == 4


def parse_game_signal(body) -> Optional[GameSignal]:
    if body is None or len(body) < 0x11:
        return None
    h, w4, t, slot, kind, side = struct.unpack_from('<IIIHBB', body, 0)
    return GameSignal(h, w4, t, slot, kind, side, body[0x10])


def build_game_signal(mission_hash, side=2, kind=1, rotation=0, time=0, slot=0):
    """A Game Signal body (for tests and mock hosts)."""
    return struct.pack('<IIIHBBI', mission_hash, 0xFFFFFFFF, time, slot, kind, side, rotation)


@dataclass
class Slot:
    mission: int
    max_rounds: int
    round_minutes: int
    respawn: int
    raw: bytes = b''


@dataclass
class LobbyInfo:
    mission: int                  # u32 +0xD4
    current_slot: int             # byte +0x151 (probably; 0 in every capture)
    slots: List[Slot] = field(default_factory=list)
    text: List[str] = field(default_factory=list)   # game name, mission title, mode, respawn, rounds, time

    @property
    def game_name(self):
        return self.text[0] if self.text else ''

    @property
    def mission_title(self):
        return self.text[1] if len(self.text) > 1 else ''

    @property
    def mode_title(self):
        return self.text[2] if len(self.text) > 2 else ''

    @property
    def rotation(self):
        return [s.mission for s in self.slots]


def is_lobby_record(body):
    return body is not None and len(body) >= LOBBY_SLOTS + SLOT_SIZE and body[0] == 0 and body[1] == LOBBY_RECORD


def parse_lobby_info(body) -> Optional[LobbyInfo]:
    """The host's discovery reply (Link: unreliable 'Raw' message; capture reader: 'Discovery')."""
    if not is_lobby_record(body):
        return None
    mission = struct.unpack_from('<I', body, LOBBY_MISSION)[0]
    raw = body[LOBBY_TEXT[0]:LOBBY_TEXT[1]]
    text = [s.decode('latin-1') for s in raw.split(b'\0')]
    while text and not text[-1]:
        text.pop()
    slots = []
    pos = LOBBY_SLOTS
    while pos + SLOT_SIZE <= len(body) and body[pos]:
        w0, w1 = struct.unpack_from('<II', body, pos)
        slots.append(Slot(body[pos], (w0 >> 8) & 0xF, w1 & 0x1F, (w1 >> 7) & 3, bytes(body[pos:pos + SLOT_SIZE])))
        pos += SLOT_SIZE
    return LobbyInfo(mission, body[LOBBY_SLOT_INDEX], slots, text)


def build_lobby_info(rotation, mission=None, current_slot=0, text=('host\'s Game',), rounds=11, minutes=6):
    """A host lobby record body (472 bytes) carrying a rotation (for tests and mock hosts)."""
    body = bytearray(472)
    body[0], body[1] = 0, LOBBY_RECORD
    struct.pack_into('<H', body, 2, len(body) - 2)
    body[0x0C:0x0E] = b'PO'
    struct.pack_into('<I', body, LOBBY_MISSION, rotation[current_slot] if mission is None else mission)
    t = b'\0'.join(s.encode('latin-1') for s in text)[:LOBBY_TEXT[1] - LOBBY_TEXT[0]]
    body[LOBBY_TEXT[0]:LOBBY_TEXT[0] + len(t)] = t
    body[LOBBY_SLOT_INDEX] = current_slot
    for i, m in enumerate(rotation[:(len(body) - LOBBY_SLOTS) // SLOT_SIZE]):
        struct.pack_into('<II', body, LOBBY_SLOTS + i * SLOT_SIZE, m | (rounds & 0xF) << 8, minutes & 0x1F)
    return bytes(body)


# -- the tracker ------------------------------------------------------------------------------
class MatchTracker:
    """Feed it GameState fields, Game Signal bodies and the host's lobby record; ask current()."""

    def __init__(self, on_change: Optional[Callable] = None, log: Optional[Callable] = None,
                 missions: Optional[MissionTable] = None, fallback=FALLBACK_MISSION):
        self.missions = missions or table()
        self.on_change = on_change        # on_change(old Mission or None, new Mission, source)
        self.log = log or (lambda text: None)
        self.fallback = self.missions.by_number(fallback)
        self.rotation: Dict[int, int] = {}   # rotation index -> mission number
        self.rotation_index = None          # GameState field 13
        self.state: Dict[int, object] = {}  # GameState field -> last value
        self.signal: Optional[GameSignal] = None
        self.lobby: Optional[LobbyInfo] = None
        self.resolved: Optional[Mission] = None   # from an announcement
        self.resolved_index = None          # rotation index it was announced under, when known
        self.source = None
        self.active: Optional[Mission] = None     # the mission the runner was handed
        self.stale = False                  # rotation index moved to an entry we do not know
        self._said = set()

    # -- answers -------------------------------------------------------------
    @property
    def known(self):
        return self.resolved is not None

    @property
    def wants_lobby_info(self):
        """True when the rotation index moved somewhere we cannot name: re-send the discovery query."""
        return self.stale

    def current(self) -> Mission:
        """The mission to play now; Silent Canyon Demolition (logged) when nothing was announced."""
        if self.resolved is not None:
            self.active = self.resolved
            return self.resolved
        self._once('fallback', 'map: nothing announced yet, assuming %s' % self.fallback.label)
        self.active = self.fallback
        self.source = 'fallback'
        return self.fallback

    @property
    def mission(self) -> Mission:
        return self.current()

    @property
    def phase(self):
        return self.state.get(6)

    @property
    def phase_name(self):
        return PHASES.get(self.phase, 'unknown')

    @property
    def in_play(self):
        return self.phase == 3

    @property
    def round_number(self):
        return self.state.get(9)

    @property
    def max_rounds(self):
        return self.state.get(10)

    @property
    def round_seconds(self):
        return self.state.get(0)

    @property
    def wins(self):
        """(field 11, field 12): the two teams' round wins; which team is which is not confirmed."""
        return self.state.get(11), self.state.get(12)

    @property
    def match_number(self):
        return self.state.get(15)

    def round_phase(self):
        """brain RoundPhase: LIVE in play, OVER after a round, WARMUP otherwise."""
        try:
            from brain.interface import RoundPhase
        except Exception:
            return {3: 'live', 4: 'over'}.get(self.phase, 'warmup')
        return {3: RoundPhase.LIVE, 4: RoundPhase.OVER}.get(self.phase, RoundPhase.WARMUP)

    def describe(self):
        m = self.resolved or self.fallback
        return '%s [%s] phase %s round %s/%s wins %s rotation %s index %s' % (
            m.label, self.source or 'nothing yet', self.phase_name, self.round_number, self.max_rounds,
            self.wins, [self.rotation[i] for i in sorted(self.rotation)], self.rotation_index)

    # -- input ---------------------------------------------------------------
    def feed_message(self, m):
        """One ftb2proto Message from the host. Returns True when it was one the tracker reads."""
        d = m.decoded
        if m.name in ('FieldUpdate', 'ObjectUpdate') and d is not None and d.cls == 4:
            self.feed_game_state(d.fields)
            return True
        if m.name == 'Game Signal':
            return self.feed_game_signal(m.body)
        if m.name in ('Raw', 'Discovery'):
            return self.feed_lobby_info(m.body)
        return False

    def feed_game_state(self, fields):
        """GameState fields as (index, value) pairs or a dict (FieldUpdate or ObjectUpdate)."""
        f = dict(fields)
        for k, v in f.items():
            if k != 5:
                self.state[k] = v
        if 13 in f:
            self._rotation_index(f[13])

    def feed_game_signal(self, body):
        sig = parse_game_signal(body)
        if sig is None:
            return False
        self.signal = sig
        ms = self.missions.by_hash(sig.mission_hash)
        if ms is None:
            self._once(('hash', sig.mission_hash), 'map: Game Signal mission hash %08x is not a multiplayer mission'
                       % sig.mission_hash)
            return True
        if sig.rotation < 32:
            self.rotation[sig.rotation] = ms.number
        self._resolve(ms, 'Game Signal', sig.rotation)
        return True

    def feed_lobby_info(self, body):
        info = parse_lobby_info(body)
        if info is None:
            return False
        self.lobby = info
        if info.slots:
            self.rotation = {i: s.mission for i, s in enumerate(info.slots)}
        idx = self.rotation_index if self.rotation_index is not None else info.current_slot
        ms = self.missions.by_number(self.rotation.get(idx, -1))
        if ms is not None:
            self._resolve(ms, 'lobby rotation', idx)
            return True
        ms = self.missions.by_number(info.mission)
        if ms is not None:
            self._resolve(ms, 'lobby record', None)
            return True
        ms = self.missions.by_title(info.mission_title, info.mode_title)
        if ms is not None:
            self._resolve(ms, 'lobby title', None)
        else:
            self._once(('lobby', info.mission), 'map: lobby record names mission %d (%r), not a multiplayer mission'
                       % (info.mission, info.mission_title))
        return True

    # -- internals -----------------------------------------------------------
    def _rotation_index(self, idx):
        if idx == self.rotation_index:
            return
        self.rotation_index = idx
        ms = self.missions.by_number(self.rotation.get(idx, -1))
        if ms is not None:
            self._resolve(ms, 'GameState rotation index', idx)
        elif self.resolved is not None and self.resolved_index is not None and idx != self.resolved_index:
            self.stale = True
            self.log('map: rotation index %d, that rotation entry is not known (still playing %s)'
                     % (idx, self.resolved.label))

    def _resolve(self, ms, source, idx):
        self.stale = False
        if idx is not None:
            self.resolved_index = idx
        if self.resolved is None or self.resolved.number != ms.number:
            if self.resolved is not None:
                self.log('map: %s -> %s (%s)' % (self.resolved.label, ms.label, source))
            else:
                self.log('map: %s (%s)' % (ms.label, source))
        self.resolved = ms
        self.source = source
        old = self.active
        if old is not None and old.number == ms.number:
            return
        self.active = ms
        if old is not None and old is self.fallback:
            self.log('map: the fallback was wrong, switching to %s' % ms.label)
        if self.on_change is not None:
            self.on_change(old, ms, source)

    def _once(self, key, text):
        if key not in self._said:
            self._said.add(key)
            self.log(text)


WORLDS_KEPT = 2      # FTB178: worlds kept for the process: the map in play and the one before
_worlds = {}         # (nav id, mode) -> (world, nav), oldest first


def forget_worlds():
    """Drop the shared worlds (tests; a process that wants the memory back)."""
    _worlds.clear()


def load_world(mission: Mission):
    """(brain MapQuery, NavMap) for a mission: the BrainMap built for its mode and the NavMap inside it.
    Needs work/bots on sys.path (the runner puts it there).

    FTB178: one world per map and mode for the whole process. Every bot of a fleet loaded its own
    copy when the host's mission differed from the one it was built with (a map switch between
    games; at every start in any mode but Demolition, where the fallback's mode differs): fifteen
    loads and fifteen mask passes of 1 to 3 s each on the one thread that runs every bot, and
    fifteen copies of the map in memory. The manager already hands one world to all its bots."""
    from brain.worldmap import load_map
    from brain import switches
    if not switches.on("shared_worlds"):
        world = load_map(mission.nav_id, mission.mode)
        return world, world.nav
    key = (mission.nav_id, mission.mode)
    got = _worlds.pop(key, None)
    if got is None:
        world = load_map(mission.nav_id, mission.mode)
        got = (world, world.nav)
    _worlds[key] = got                              # newest last
    while len(_worlds) > WORLDS_KEPT:
        _worlds.pop(next(iter(_worlds)))
    return got
