"""A busy 2013 Join list: fake rooms that answer FTB2's discovery query (FTB242).

Every room is a fake PSP on its own loopback address (127.0.3.x by default, apart from the bots'
127.0.2.x and the emulators' 127.0.0.x) in the game's ad hoc group. A room answers the Join
list's query with a lobby record (room_record) and nothing else: the game cannot join it.
Rooms open and close over time, and their player counts drift between refreshes, so the list
changes the way a live one did.

Safety:
* Only PPSSPP instances (127.0.0.x) get an answer. Our bots' own probes go unanswered, so a
  bot can never take a fake room for the host.
* Every few seconds one room asks the group itself. When a PPSSPP instance answers, the player is
  hosting: with stand_down on (the default) every fake room logs out at once and the service
  ends, so the bots that join his room see only real players in the group. The manager ignores
  the fake rooms' subnet as well (FAKE_ROOMS in manager/manager.py: never a host, never a
  player), so with --stay the rooms can stay up during play.
* Loopback only: the transport refuses any other address, and the server must be on 127.x.
"""
import random
import select
import time
from dataclasses import dataclass, field
from typing import Callable, List, Optional

from adhoc import FakePsp
from adhoc.addresses import format_mac

from . import crowd_rooms
from . import room_record as R
from .room_names import RoomNameGenerator, encode

try:
    from runner.maps import MODE_TITLES
except Exception:                           # noqa: BLE001
    MODE_TITLES = {}

# how often each map and mode was up in a 2013 list (Market Day and Thin Ice by far the most)
MAP_WEIGHTS = {'Market Day': 18, 'Thin Ice': 14, 'Silent Canyon': 12, 'Rockslide': 10, 'Bad Habit': 9,
               'Getaway': 8, "Frosty's Revenge": 6, 'Cutoff': 6, 'Rift': 5, 'Surge': 4, 'Tripwire': 4, 'Siege': 4}
MODE_WEIGHTS = {'DEMOLITION': 50, 'SUPPRESSION': 22, 'TARGET': 8, 'EXTRACTION': 7, 'CAPTURETHEFLAG': 6,
                'CONTROL': 4, 'FREEFORALL': 3}
ROUNDS = [(5, 6), (7, 14), (9, 14), (11, 40), (13, 12), (15, 14)]
MINUTES = [(4, 6), (5, 16), (6, 50), (8, 16), (10, 12)]


@dataclass
class Settings:
    rooms_min: int = 7
    rooms_max: int = 13
    rooms_start: int = 10
    life_minutes: tuple = (6.0, 40.0)        # how long a room stays up
    change_seconds: tuple = (40.0, 150.0)    # between player count changes
    new_room_seconds: float = 90.0           # mean time between new rooms (between min and max)
    host_check: float = 3.0                  # seconds between our own queries for a real host
    stand_down: bool = True                  # close every room and end when a PPSSPP instance hosts
    subnet: str = '127.0.3'
    server: tuple = ('127.0.0.1', 27312)
    port_offset: int = 10000
    full_rows: int = 0                       # FTB513 (switch full_join_list): never fewer rooms than this, a closed one replaced at once (0: off)


@dataclass
class Room:
    psp: FakePsp
    name: str
    mission: int
    map_name: str
    mode: str
    players: int
    rounds: int
    minutes: int
    respawn: int
    session: int
    closes_at: float
    next_change: float
    opened: float
    answers: int = 0
    frames: Optional[list] = None        # FTB388: colored / animated room name, one frame per answer

    def shown_name(self):
        return self.frames[self.answers % len(self.frames)] if self.frames else self.name

    def record(self, missions):
        m = missions.by_number(self.mission)
        return R.build_record(bytes(self.psp.mac), encode(self.shown_name()), self.mission, self.players, self.rounds,
                              self.minutes, self.respawn, self.session,
                              '%s %s' % (m.map_name, m.title) if m else '', m.mode.title() if m else '',
                              locked=rooms_locked())


def rooms_locked():
    """FTB389 (switch fake_rooms_locked): every fake room shows the closed padlock and asks for a
    password, like a private room, instead of starting a join to a room that is not there."""
    try:
        from brain import switches
        return 'fake_rooms_locked' in switches.DEFAULTS and bool(switches.on('fake_rooms_locked'))
    except Exception:                       # noqa: BLE001
        return True


def room_colors(name, index):
    """FTB388 (switch room_name_colors): a few rooms' names colored or animated like 2013 modded
    hosts' ({*0} white, {*1} red, {*2} yellow). Its own random stream: the list's other choices
    stay as they were."""
    try:
        from brain import switches, name_colors
        if 'room_name_colors' not in switches.DEFAULTS or not switches.on('room_name_colors'):
            return None
        return name_colors.room_frames(random.Random('room:%s:%d:%f' % (name, index, time.time())), name)
    except Exception:                       # noqa: BLE001  (lobbies run without the brain too)
        return None


def _weighted(rng, pairs):
    return rng.choices([v for v, _ in pairs], weights=[w for _, w in pairs])[0]


class FakeLobbies:
    def __init__(self, settings: Optional[Settings] = None, rng: Optional[random.Random] = None,
                 log: Optional[Callable[[str], None]] = None, missions=None):
        self.s = crowd_rooms.scaled(settings or Settings())     # FTB311: fewer rooms late at night
        if self.s.full_rows:                                    # FTB513: the Join list stays full (more rooms than rows on screen)
            import dataclasses
            n = self.s.full_rows
            self.s = dataclasses.replace(self.s, rooms_min=max(self.s.rooms_min, n), rooms_start=max(self.s.rooms_start, n),
                                         rooms_max=max(self.s.rooms_max, n + 3))
        if not str(self.s.server[0]).startswith('127.'):
            raise ValueError('fake rooms talk to a local ad hoc server only')
        self.rng = rng or random.Random()
        self.log = log or (lambda text: None)
        if missions is None:
            from runner.maps import table
            missions = table()
        self.missions = missions
        self.names = RoomNameGenerator(self.rng)
        self.rooms: List[Room] = []
        self.free = list(range(1, 255))
        self.macs = set()
        self.next_room = 0.0
        self.next_check = 0.0
        self.host_seen = None            # (mac, ip) of a PPSSPP instance that answered our query
        self.stopped = False
        self.queries = 0

    # -- rooms ---------------------------------------------------------------------------
    def _pick_mission(self):
        r = self.rng
        map_name = r.choices(list(MAP_WEIGHTS), weights=list(MAP_WEIGHTS.values()))[0]
        mode = r.choices(list(MODE_WEIGHTS), weights=list(MODE_WEIGHTS.values()))[0]
        for m in self.missions.missions.values():
            if m.map_name == map_name and m.mode == mode:
                return m
        return self.missions.by_number(101)

    def _start_players(self, at_start):
        r = self.rng
        if not at_start:
            return r.choice([1, 1, 2, 2, 3])               # just made: the host and a friend or two
        band = r.choices([(1, 3), (4, 8), (9, 13), (14, 16)], weights=[12, 25, 38, 25])[0]
        return r.randint(*band)

    def open_room(self, now, at_start=False):
        if not self.free:
            return None
        r = self.rng
        index = self.free.pop(r.randrange(len(self.free)))
        pick = crowd_rooms.pick(self, at_start)            # FTB311: tonight's regulars and clans host rooms too
        m = pick.mission if pick else self._pick_mission()
        name = pick.name if pick else self.names.name(m.map_name, m.mode)
        host = pick.host if pick else (self.names.names.name() if self.names.names is not None else 'host')
        psp = FakePsp(nickname=host, local_ip='%s.%d' % (self.s.subnet, index), server=tuple(self.s.server),
                      port_offset=self.s.port_offset, rng=r, taken_macs=self.macs)
        try:
            psp.login()
            psp.join_group()
            psp.pdp = psp.pdp_open(R.GAME_PORT)
        except Exception:
            psp.close()
            self.free.append(index)
            crowd_rooms.closed(name, 'failed')
            self.names.release(name)
            raise
        self.macs.add(bytes(psp.mac))
        life = r.uniform(*self.s.life_minutes) * 60.0 * (pick.life if pick else 1.0)
        if at_start:
            life *= r.uniform(0.15, 1.0)                   # rooms already up are part way through
        respawn = r.choices([0, 1, 2], weights=[84, 8, 8])[0]
        room = Room(psp, name, m.number, m.map_name, m.mode, pick.players if pick else self._start_players(at_start),
                    _weighted(r, ROUNDS), _weighted(r, MINUTES), respawn, r.randrange(1, 0xFFFF),
                    now + life, now + r.uniform(*self.s.change_seconds) * (0.3 if at_start else 1.0), now)
        room.frames = room_colors(name, index)
        self.rooms.append(room)
        self.log('lobby open: %r%s %s %s, %d players, %s at %s, closes in %.0f min' % (
            room.name, ' as %r' % room.frames if room.frames else '', room.map_name, MODE_TITLES.get(room.mode, room.mode), room.players, format_mac(psp.mac), psp.ip, life / 60.0))
        return room

    def close_room(self, room, why='closed'):
        try:
            room.psp.close()
        except Exception:                                   # noqa: BLE001
            pass
        if room in self.rooms:
            self.rooms.remove(room)
        self.free.append(int(room.psp.ip.rsplit('.', 1)[1]))
        self.macs.discard(bytes(room.psp.mac))
        self.names.release(room.name)
        crowd_rooms.closed(room.name, why)                  # FTB311
        self.log('lobby %s: %r after %.0f min, %d answers' % (why, room.name, (time.time() - room.opened) / 60.0,
                                                               room.answers))

    def drift(self, room, now):
        """A player or two came or went."""
        r = self.rng
        age = now - room.opened
        left = room.closes_at - now
        if left < 120:
            step = r.choice([-3, -2, -1, -1, 0])            # winding down
        elif age < 300 and room.players < 12:
            step = r.choice([0, 1, 1, 2, 2, 3])             # filling up
        elif room.players >= 16:
            step = r.choice([0, 0, -1, -1, -2])
        else:
            step = r.choice([-2, -1, -1, 0, 1, 1, 2])
        room.players = max(1, min(R.MAX_PLAYERS, room.players + step))
        room.next_change = now + r.uniform(*self.s.change_seconds)

    def tick(self, now=None):
        """Open, close and change rooms. Called a few times a second."""
        now = time.time() if now is None else now
        if self.stopped:
            return
        for room in list(self.rooms):
            if now >= room.closes_at or (room.players <= 1 and now - room.opened > 600 and self.rng.random() < 0.01):
                self.close_room(room)
            elif now >= room.next_change:
                self.drift(room, now)
        if len(self.rooms) < self.s.rooms_min:
            if self.s.full_rows and self.next_room:         # FTB513: a gap in the list is filled at once
                while len(self.rooms) < self.s.rooms_min and not self.stopped:
                    before = len(self.rooms)
                    self.open_room(now)
                    if len(self.rooms) == before:
                        break                               # no room could open (no socket): try again next pass
            else:
                self.next_room = min(self.next_room, now + self.rng.uniform(5, 25))
        if now >= self.next_room and len(self.rooms) < self.s.rooms_max:
            if self.next_room:                              # not the first pass
                self.open_room(now)
            self.next_room = now + self.rng.expovariate(1.0 / self.s.new_room_seconds)

    def start(self):
        now = time.time()
        for _ in range(self.s.rooms_start):
            self.open_room(now, at_start=True)
        self.next_room = now + self.rng.expovariate(1.0 / self.s.new_room_seconds)
        self.next_check = now + 1.0

    # -- the wire ------------------------------------------------------------------------
    def _is_emulator(self, psp, mac):
        peer = psp.ctl.resolve_mac(mac)
        return peer is not None and peer.ip.startswith('127.0.0.')

    def poll(self, timeout=0.1):
        """Answer queries waiting on any room's socket; watch for a real host's answer."""
        if not self.rooms:
            time.sleep(timeout)
            return
        socks = {room.psp.pdp.fileno(): room for room in self.rooms}
        try:
            ready, _, _ = select.select(list(socks), [], [], timeout)
        except (OSError, ValueError):
            return
        for fd in ready:
            room = socks.get(fd)
            if room is None:
                continue
            while True:
                got = room.psp.pdp.recv(0)
                if not got:
                    break
                mac, port, data = got
                if R.is_query(data):
                    if self._is_emulator(room.psp, mac):
                        room.psp.pdp.send(mac, port, R.build_answer(room.record(self.missions)))
                        room.answers += 1
                        self.queries += 1
                elif (len(data) > 6 and data[4] == 0 and data[5] == R.RECORD
                      and bytes(mac) not in self.macs and self._is_emulator(room.psp, mac)):
                    peer = room.psp.ctl.resolve_mac(mac)
                    self.host_seen = (bytes(mac), peer.ip)

    def check_host(self, now=None):
        """Ask the group the way a PSP in the lobby does; a PPSSPP host's answer comes to poll()."""
        now = time.time() if now is None else now
        if now < self.next_check or not self.rooms:
            return
        self.next_check = now + self.s.host_check
        room = self.rooms[0]
        try:
            room.psp.pdp.send(R.BROADCAST, R.GAME_PORT, R.build_query(bytes(room.psp.mac)))
        except OSError:
            pass

    def stand_down(self):
        mac, ip = self.host_seen
        self.log('lobby: a game is hosted at %s (%s): closing all %d fake rooms' % (ip, format_mac(mac), len(self.rooms)))
        for room in list(self.rooms):
            self.close_room(room, 'stood down')
        self.stopped = True

    def run(self, seconds=0.0, should_stop=None):
        self.start()
        end = time.time() + seconds if seconds else None
        try:
            while not self.stopped:
                if should_stop is not None and should_stop():
                    break
                if end is not None and time.time() >= end:
                    break
                self.poll(0.1)
                if self.host_seen is not None:
                    if self.s.stand_down:
                        self.stand_down()
                        break
                    self.host_seen = None
                self.tick()
                self.check_host()
        finally:
            self.close()

    def close(self):
        for room in list(self.rooms):
            self.close_room(room, 'closed at exit')
        self.stopped = True
