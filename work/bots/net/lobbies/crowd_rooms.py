"""Tonight's regulars and clans in the Join list (FTB311, switch regular_rooms).

The fake rooms of FTB242 are still look-only: nobody can join them and they cost nothing but a
socket each. With this switch some of them belong to the crowd of brain/regulars.py:

  * a clan that is out tonight but not coming to the player's room has a room of its own: a
    clan war with a rival ("KoS vs DoA"), a scrim, tryouts or recruiting, on one of its home
    maps, fuller than most and up for a long time;
  * some regulars who are on tonight host a room under their own name ("Viper21's Game");
  * room names with a clan tag mostly use the kept clans' tags.

A regular hosting a room is not seated in the player's room while it is up; when it closes
by itself he is free again. Every launch draws a new list (new crowd session, new rooms).

    pick = crowd_rooms.pick(lobbies, at_start)     # None: a room as before
"""
from dataclasses import dataclass
from typing import Optional

try:
    from brain import regulars as REG, switches
except Exception:                                   # noqa: BLE001  (lobbies run without the brain too)
    REG = switches = None

from .room_names import MAX_BYTES, MAX_LEN, drawable, encode

WAR = ['{a} vs {b}', '{a} vs {b}', '{a} v {b}', '[{a}] vs [{b}]', '{a} vs {b} {m}', '{a} vs {b} clan war',
       '{a} vs {b} bo3', '{a}-vs-{b}', '{a} x {b}']
SCRIM = ['[{a}] scrims', '{a} scrims', '{a} scrim', '{a} practice', '[{a}] only', '{a} tryouts', '[{a}] tryouts',
         '{a} recruiting', '{a} Recruiting', '{a} clan room', '{a} vs anyone', '{a} vs all', '{a} {m} 24/7',
         '[{a}] {m}', '{a} pubs', '{a} home', '{a} vs ??', 'need clan {a}']
PLAYER = ["{p}'s Game", "{p}'s Game", "{p}'s Game", "{p}'s Game", '{p} pubs', '{p} n friends', '{p} room',
          '{p} vs all', "{p}'s house"]
PLAYER_TAGGED = ['[{a}] pubs', '{a} pubs', '[{a}] chill', '{a} n friends']
SHORT = {'Market Day': 'MD', 'Thin Ice': 'TI', 'Silent Canyon': 'SC', 'Rockslide': 'rock', 'Bad Habit': 'BH',
         "Frosty's Revenge": 'Frosty'}


@dataclass
class Pick:
    mission: object
    name: str
    host: str
    players: int
    life: float                     # times the room's usual life


_hosts = {}                         # room name (lower) -> host name, for rooms we opened
_clan_rooms = set()                 # clan indexes that have a room up
_owner = [None]                     # the FakeLobbies whose rooms these are


def enabled() -> bool:
    return REG is not None and switches.on('regulars') and switches.on('regular_rooms')


def kept_tag(rng) -> Optional[str]:
    """A kept clan's tag for a room name, or None (room_names._tag hook)."""
    if not enabled() or rng.random() < 0.3:
        return None
    try:
        w = REG.world()
    except Exception:                               # noqa: BLE001
        return None
    return rng.choice(w.clans).tag


def scaled(settings):
    """fake_lobbies hook: fewer rooms when few of the crowd are on (4 AM on a Wednesday), the
    usual count at prime time. Settings are copied, never changed."""
    if not enabled():
        return settings
    try:
        s = REG.session()
        share = len(s.online) / max(1, len(s.world.regulars))
    except Exception:                               # noqa: BLE001
        return settings
    k = max(0.4, min(1.0, 0.4 + 0.6 * share / 0.3))
    import dataclasses
    lo = max(2, round(settings.rooms_min * k))
    return dataclasses.replace(settings, rooms_min=lo, rooms_start=max(lo, round(settings.rooms_start * k)),
                               rooms_max=max(lo + 1, round(settings.rooms_max * k)))


def _fits(text):
    return len(text) <= MAX_LEN and len(encode(text)) <= MAX_BYTES and drawable(text)


def _mission(lobbies, map_name, mode='DEMOLITION'):
    for m in lobbies.missions.missions.values():
        if m.map_name == map_name and m.mode == mode:
            return m
    return None


def _name(lobbies, patterns, **kw):
    r = lobbies.rng
    m = kw.pop('map_name', '')
    for _ in range(30):
        text = r.choice(patterns).format(m=SHORT.get(m, m), **kw).strip()
        if _fits(text) and text.lower() not in lobbies.names.taken:
            lobbies.names.taken.add(text.lower())
            return text
    return None


def _clan_room(lobbies, s, at_start):
    r = lobbies.rng
    w = s.world
    waiting = [i for i in s.clans_away if i not in _clan_rooms]
    if not waiting:
        return None
    a = waiting[0]
    clan = w.clans[a]
    rivals = [b for b in waiting[1:] if b in clan.rivals]
    war = bool(rivals) and r.random() < 0.8
    map_name = r.choice(clan.maps)
    mode = 'DEMOLITION' if r.random() < 0.7 else r.choice(['SUPPRESSION', 'DEMOLITION', 'TARGET'])
    m = _mission(lobbies, map_name, mode) or _mission(lobbies, map_name)
    if m is None:
        return None
    if war:
        b = rivals[0]
        name = _name(lobbies, WAR, a=clan.tag, b=w.clans[b].tag, map_name=map_name)
        players = r.randint(10, 16) if at_start else r.randint(4, 9)
    else:
        b = None
        name = _name(lobbies, SCRIM, a=clan.tag, map_name=map_name)
        players = r.randint(4, 12) if at_start else r.randint(2, 6)
    if name is None:
        return None
    members = [g for g in s.online if g.clan.lower() == clan.tag.lower() and g.name.lower() not in s.hosting]
    host = members[0] if members else None
    host_name = host.name if host else (clan.members[0] if clan.members else lobbies.names._player())
    if host is not None:
        s.hosting[host.name.lower()] = host
    _clan_rooms.add(a)
    if b is not None:
        _clan_rooms.add(b)
    _hosts[name.lower()] = (host_name, a, b)
    return Pick(m, name, host_name, players, 2.0 if at_start else 1.6)


def _player_room(lobbies, s, at_start):
    r = lobbies.rng
    seated = set(s.seated)
    free = [g for g in s.free() if g.name.lower() not in seated]
    if not free:
        return None
    g = r.choice(free)
    if g.clan and r.random() < 0.25:
        name = _name(lobbies, PLAYER_TAGGED, a=g.clan)
    else:
        name = _name(lobbies, PLAYER, p=g.name)
    if name is None:
        return None
    s.hosting[g.name.lower()] = g
    _hosts[name.lower()] = (g.name, None, None)
    m = lobbies._pick_mission()
    return Pick(m, name, g.name, lobbies._start_players(at_start), 1.0)


def pick(lobbies, at_start=False) -> Optional[Pick]:
    """fake_lobbies.open_room hook: a room from tonight's crowd, or None (a room as before)."""
    if not enabled():
        return None
    try:
        s = REG.session()
        with REG._lock:
            if _owner[0] is not lobbies:            # a new list: the last one's rooms are over
                _owner[0] = lobbies
                s.hosting.clear()
                reset()
            p = _clan_room(lobbies, s, at_start)
            if p is None and lobbies.rng.random() < 0.4:
                p = _player_room(lobbies, s, at_start)
            return p
    except Exception:                               # noqa: BLE001  the Join list is decoration
        return None


def closed(room_name, why='closed'):
    """fake_lobbies.close_room hook. A room that ended by itself frees its host (and clans);
    rooms closed because the player hosts or the list ends keep theirs: they are still playing."""
    if REG is None:
        return
    entry = _hosts.pop(room_name.lower(), None)
    if entry is None:
        return
    host, a, b = entry
    for i in (a, b):
        if i is not None:
            _clan_rooms.discard(i)
    if why != 'closed':
        return
    try:
        with REG._lock:
            REG.session().hosting.pop(host.lower(), None)
    except Exception:                               # noqa: BLE001
        pass


def reset():
    """Tests: forget the rooms."""
    _hosts.clear()
    _clan_rooms.clear()
