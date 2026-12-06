"""Regulars and the clans they play in (FTB310, switch regulars).

A 2013 FTB2 crowd was mostly the same people night after night: a player who was on every
weeknight after dinner, one who only showed up on Saturdays, one who came back after a month
away, and a dozen clans with set scrim nights who now and then met their rivals. This module
keeps that crowd:

  * a world made once and kept in a small file in the package (lobby-regulars.json beside
    settings.json): about a dozen clans, each with a tag, scrim nights, hours, rivals and home
    maps, and the regulars, each with a fixed name, clan, play style (persona), look, loadout
    habits, side preference and weekly schedule;
  * a session per launch, read off the PC clock: who is on tonight, which clans are out, and
    which of them are in rooms of their own (the Join list, FTB311);
  * a room plan per bot room (one per manager run): a clan war (one clan a side), a clan
    dropping in to scrim among itself, or a mixed pub room with a few regulars in it.

Skill is not part of a regular: the room's levels are dealt as before (skill_mix, pair_seats),
so the room is exactly as hard as without this switch. The play style comes from the same
persona mix as any other bot, so over a crowd the styles are spread as before too.

Hooks (each a line or two):
    manager.add_bot:     name = regulars.seat(team, self.names) or self.names.name()
    identity.make_bot:   reg = regulars.find(name)  -> persona, look and kit habits
    clan_tags.tag_for:   regulars.tag_for(name, team) first (a regular wears his clan's tag)
"""
import datetime as _dt
import json
import os
import random
import threading
from dataclasses import dataclass, field, asdict
from typing import Dict, List, Optional

from . import switches

VERSION = 1
FILE_NAME = 'lobby-regulars.json'
CLAN_COUNT = 12
FREE_REGULARS = (14, 20)           # regulars in no clan
CLAN_SIZE = (4, 7)                 # members per clan
SEAL, MERC = 'seal', 'terr'
MAPS = ['Market Day', 'Thin Ice', 'Silent Canyon', 'Rockslide', 'Bad Habit', 'Getaway', "Frosty's Revenge",
        'Cutoff', 'Rift', 'Surge', 'Tripwire', 'Siege']
MAP_WEIGHTS = [18, 14, 12, 10, 9, 8, 6, 6, 5, 4, 4, 4]
WEEKDAYS = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun']
# the player's own clan (player report, 2026-11-17 3:43 PM): always one of the dozen; a player whose
# name carries the tag is one of them
HOUSE_TAG, HOUSE_NAME = '!FXH!', 'FOXHOUND'

# kinds of regular: how many and when they play
KINDS = {                     # weight, days (count range or fixed set), start hour range, hours long
    'nightly':    (24, (5, 7), (18, 21), (3, 5)),
    'weeknights': (16, (0, 1, 2, 3), (19, 21), (2, 4)),
    'weekends':   (16, (4, 5, 6), (11, 16), (5, 9)),
    'late':       (12, (3, 6), (22, 24), (3, 4)),
    'daytime':    (10, (3, 5), (13, 16), (3, 5)),
    'occasional': (22, (), (0, 0), (0, 0)),
}

_lock = threading.RLock()
_world: Optional['World'] = None
_session: Optional['Session'] = None


# ------------------------------------------------------------------------------------- world
@dataclass
class Clan:
    tag: str
    nights: List[int]              # weekdays, 0 = Monday
    hours: List[int]               # [start, end) local hour; end may pass 24 (past midnight)
    rivals: List[int]              # other clans' indexes
    maps: List[str]                # home maps
    members: List[str] = field(default_factory=list)
    name: str = ''                 # full name, where the clan has one (FOXHOUND)


@dataclass
class Regular:
    name: str
    clan: str                      # clan tag, '' for none
    persona: str                   # brain persona key
    look_seed: int
    kit_seed: int
    side: str                      # 'seal', 'terr' or 'any'
    kind: str
    days: List[int]
    hours: List[int]
    last_seen: str = ''            # 'YYYY-MM-DD'
    seen: int = 0                  # sessions this regular was on
    habit: dict = field(default_factory=dict)   # FTB487: style, favorite guns and lanes (brain/regular_habits.py)

    # -- habits ------------------------------------------------------------------------------
    def look_rng(self, team) -> random.Random:
        """The same look every time on the same side."""
        return random.Random('%d-look-%s' % (self.look_seed, _team_key(team)))

    def kit_rng(self, team, map_name, rng: random.Random) -> random.Random:
        """Loadout habits: most of the time his usual kit for this side (and map), now and then
        something else, as players did when they tried a gun or the map called for it."""
        if rng.random() < 0.78:
            return random.Random('%d-kit-%s-%s' % (self.kit_seed, _team_key(team), (map_name or '').lower()))
        return random.Random(rng.getrandbits(32))


def _team_key(team) -> str:
    v = getattr(team, 'value', team)
    return str(v).lower()


@dataclass
class World:
    seed: int
    created: str
    clans: List[Clan]
    regulars: List[Regular]
    path: Optional[str] = None

    def __post_init__(self):
        self.reindex()

    def reindex(self):
        self.by_name: Dict[str, Regular] = {r.name.lower(): r for r in self.regulars}
        self.by_tag: Dict[str, int] = {c.tag.lower(): i for i, c in enumerate(self.clans)}

    def to_dict(self):
        return {'version': VERSION, 'seed': self.seed, 'created': self.created,
                'clans': [asdict(c) for c in self.clans], 'regulars': [asdict(r) for r in self.regulars]}

    @classmethod
    def from_dict(cls, data, path=None):
        if data.get('version') != VERSION:
            raise ValueError('regulars file version %r' % data.get('version'))
        keep = set(Clan.__dataclass_fields__)
        clans = [Clan(**{k: v for k, v in c.items() if k in keep}) for c in data['clans']]   # keys of old trials dropped
        rkeep = set(Regular.__dataclass_fields__)
        regs = [Regular(**{k: v for k, v in r.items() if k in rkeep}) for r in data['regulars']]
        if not clans or not regs:
            raise ValueError('empty regulars file')
        return cls(int(data['seed']), str(data.get('created', '')), clans, regs, path)

    def save(self):
        if not self.path:
            return False
        tmp = self.path + '.tmp'
        try:
            with open(tmp, 'w', encoding='utf-8') as fh:
                json.dump(self.to_dict(), fh, indent=1, ensure_ascii=False)
            os.replace(tmp, self.path)
            return True
        except OSError:
            try:
                os.remove(tmp)
            except OSError:
                pass
            return False

    def clan_of(self, reg: Regular) -> Optional[Clan]:
        i = self.by_tag.get(reg.clan.lower()) if reg.clan else None
        return self.clans[i] if i is not None else None


def _schedule(rng, kind):
    _, spec, start, length = KINDS[kind]
    if kind == 'occasional':
        return [], []
    if kind in ('nightly', 'late', 'daytime'):
        days = sorted(rng.sample(range(7), rng.randint(*spec)))
    else:
        days = list(spec)
        if rng.random() < 0.3:                      # a weekend player who is on Thursday too, and so on
            extra = rng.choice([d for d in range(7) if d not in days])
            days = sorted(days + [extra])
    s = rng.randint(*start)
    return days, [s, s + rng.randint(*length)]


def make_world(rng: random.Random, created: str = '') -> World:
    """A new crowd: CLAN_COUNT clans and their members, plus regulars in no clan."""
    from .clan_tags import TAGS, style, TAGGED_NAME
    from .names import NameGenerator
    from .personas import pick_persona
    seed = rng.getrandbits(32)
    gen = NameGenerator(rng, max_len=15)
    # clan tags: distinct, not the sides' own words
    base = [t for t in TAGS if t.upper() not in ('SEAL', 'MERC', 'PSP', 'USN')]
    tags, seen = [], set()
    for t in rng.sample(base, len(base)):
        s = style(rng, t)
        if s.lower() not in seen and t.lower() not in seen:
            tags.append(s)
            seen.update((s.lower(), t.lower()))
        if len(tags) == CLAN_COUNT - 1:
            break
    tags.insert(0, HOUSE_TAG)
    clans = []
    for tag in tags:
        weekend = rng.random() < 0.3
        pool = [4, 5, 6] if weekend else [0, 1, 2, 3, 4, 6]
        nights = sorted(rng.sample(pool, rng.randint(2, 3)))
        start = rng.randint(13, 17) if weekend and rng.random() < 0.5 else rng.randint(18, 21)
        maps = []
        while len(maps) < 2:
            m = rng.choices(MAPS, weights=MAP_WEIGHTS)[0]
            if m not in maps:
                maps.append(m)
        clans.append(Clan(tag, nights, [start, start + rng.randint(3, 4)], [], maps,
                          name=HOUSE_NAME if tag == HOUSE_TAG else ''))
    # rivalries: everyone has one or two
    order = list(range(len(clans)))
    rng.shuffle(order)
    for a, b in zip(order[0::2], order[1::2]):
        clans[a].rivals.append(b)
        clans[b].rivals.append(a)
    for i in rng.sample(range(len(clans)), len(clans) // 2):
        j = rng.choice([k for k in range(len(clans)) if k != i and k not in clans[i].rivals])
        clans[i].rivals.append(j)
        clans[j].rivals.append(i)

    kinds = list(KINDS)
    weights = [KINDS[k][0] for k in kinds]

    def new_regular(clan_tag, clan=None):
        for _ in range(50):
            name = gen.name()
            if not clan_tag or not any(ch in name for ch in TAGGED_NAME):
                break
        kind = rng.choices(kinds, weights=weights)[0]
        days, hours = _schedule(rng, kind)
        side = rng.choices(['any', SEAL, MERC], weights=[50, 25, 25])[0]
        return Regular(name=name, clan=clan_tag, persona=pick_persona(rng).key,
                       look_seed=rng.getrandbits(32), kit_seed=rng.getrandbits(32), side=side, kind=kind,
                       days=days, hours=hours)

    regulars = []
    for c in clans:
        for _ in range(rng.randint(*CLAN_SIZE)):
            r = new_regular(c.tag, c)
            c.members.append(r.name)
            regulars.append(r)
    for _ in range(rng.randint(*FREE_REGULARS)):
        regulars.append(new_regular(''))
    return World(seed, created, clans, regulars)


# --------------------------------------------------------------------------------- the file
def state_path() -> Optional[str]:
    """Where the crowd is kept: FTB2_REGULARS if set ('' or 'memory' = keep nothing), else
    lobby-regulars.json in the package folder (the one holding settings.json and app\\). In the
    project tree (rig, tests) nothing is written: every process gets a fresh crowd."""
    env = os.environ.get('FTB2_REGULARS')
    if env is not None:
        return None if env.strip().lower() in ('', 'memory', 'off') else env
    here = os.path.dirname(os.path.abspath(__file__))          # ...\app\bots\brain
    app = os.path.dirname(os.path.dirname(here))
    root = os.path.dirname(app)
    if os.path.basename(app).lower() == 'app' and os.path.isfile(os.path.join(root, 'settings.json')):
        return os.path.join(root, FILE_NAME)
    return None


def load_world(path: Optional[str] = None, rng: Optional[random.Random] = None, today: str = '') -> World:
    """The kept crowd, or a new one (written to the file when there is one)."""
    path = state_path() if path is None else (path or None)
    if path and os.path.isfile(path):
        try:
            with open(path, encoding='utf-8') as fh:
                w = World.from_dict(json.load(fh), path)
            if ensure_house_clan(w) | _habits(w):
                w.save()
            return w
        except (OSError, ValueError, KeyError, TypeError):
            try:
                os.replace(path, path + '.bad')                  # keep it for a look, start over
            except OSError:
                pass
    w = make_world(rng or random.Random(), today or _dt.date.today().isoformat())
    w.path = path
    _habits(w)
    w.save()
    return w


def _habits(w: World) -> bool:
    """FTB487: every regular gets his habits on his record (made from his name when absent)."""
    from . import regular_habits
    return regular_habits.fill(w)


def ensure_house_clan(w: World) -> bool:
    """A crowd made before FOXHOUND existed: the last clan becomes FOXHOUND (members keep their
    names, wear the new tag). True when the crowd changed."""
    if HOUSE_TAG.lower() in w.by_tag:
        return False
    c = w.clans[-1]
    old = c.tag
    c.tag, c.name = HOUSE_TAG, HOUSE_NAME
    for g in w.regulars:
        if g.clan == old:
            g.clan = HOUSE_TAG
    w.reindex()
    return True


# ------------------------------------------------------------------------------- the clock
def _in_window(days, hours, now: _dt.datetime, slack: float = 0.0) -> bool:
    """True when `now` falls in hours [start, end) of one of `days` (a window that runs past
    midnight belongs to the day it started), widened by `slack` hours at both ends."""
    if not days or not hours:
        return False
    h = now.hour + now.minute / 60.0
    for back in (0, 1):
        day = (now.weekday() - back) % 7
        if day in days and hours[0] - slack <= h + 24 * back < hours[1] + slack:
            return True
    return False


def _days_since(stamp: str, today: _dt.date) -> int:
    try:
        return (today - _dt.date.fromisoformat(stamp)).days
    except (TypeError, ValueError):
        return 30


def online_chance(reg: Regular, now: _dt.datetime, clan_out: bool = False) -> float:
    if reg.kind == 'occasional':
        # comes back now and then: the longer away, the likelier tonight
        p = min(0.45, 0.06 + 0.025 * _days_since(reg.last_seen, now.date()))
    elif _in_window(reg.days, reg.hours, now):
        p = 0.72
    elif _in_window(reg.days, reg.hours, now, slack=1.5):
        p = 0.3
    else:
        p = 0.05
    if clan_out:
        p = max(p, 0.8)
    return p


def clan_out_chance(clan: Clan, now: _dt.datetime) -> float:
    if _in_window(clan.nights, clan.hours, now):
        return 0.85
    if _in_window(clan.nights, clan.hours, now, slack=1.5):
        return 0.35
    return 0.05                             # a few of them on anyway, looking for a game


# ------------------------------------------------------------------------- session and rooms
class Session:
    """Tonight: who is on and where. One per launch (process)."""

    def __init__(self, world: World, now: Optional[_dt.datetime] = None, rng: Optional[random.Random] = None):
        self.world = world
        self.now = now or _dt.datetime.now()
        self.rng = rng or random.Random()
        r = self.rng
        self.clans_out = [i for i, c in enumerate(world.clans) if r.random() < clan_out_chance(c, self.now)]
        # each clan that is out is in the player's room's queue ('yours') or in a room of its own
        self.clans_yours = [i for i in self.clans_out if r.random() < 0.6]
        self.clans_away = [i for i in self.clans_out if i not in self.clans_yours]
        out_tags = {world.clans[i].tag.lower() for i in self.clans_out}
        self.online: List[Regular] = [g for g in world.regulars
                                      if r.random() < online_chance(g, self.now, g.clan.lower() in out_tags)]
        r.shuffle(self.online)
        self.hosting: Dict[str, Regular] = {}     # Join-list room hosts (FTB311)
        self.seated: List[str] = []               # names seated in the last bot room
        self.room: Optional['Room'] = None
        self.rooms = 0
        self.humans: Dict[str, str] = {}          # people in the room (not bots): name -> side
        self._mark_seen()

    def house_side(self) -> Optional[str]:
        """The side of a person wearing the house clan's tag, when one is in the room."""
        for name, team in self.humans.items():
            if HOUSE_TAG.lower() in name and team in (SEAL, MERC):
                return team
        return None

    def _mark_seen(self):
        today = self.now.date().isoformat()
        changed = False
        for g in self.online:
            if g.last_seen != today:
                g.last_seen = today
                g.seen += 1
                changed = True
        if changed:
            self.world.save()

    def free(self) -> List[Regular]:
        """Online regulars not hosting a Join-list room."""
        return [g for g in self.online if g.name.lower() not in self.hosting]

    def new_room(self, taken=()) -> 'Room':
        self.rooms += 1
        self.humans = {}
        house = HOUSE_TAG.lower() in ' '.join(n.lower() for n in taken)
        i = self.world.by_tag.get(HOUSE_TAG.lower())
        if house and i is not None and i in self.clans_away:     # his clan plays with him when he wears the tag
            self.clans_away.remove(i)
            self.clans_yours.append(i)
        self.room = Room(self, set(n.lower() for n in taken))
        return self.room


class Room:
    """One bot room: what kind it is and who of tonight's regulars is coming, side by side."""

    def __init__(self, session: Session, taken=frozenset()):
        self.s = session
        w, r = session.world, session.rng
        self.taken = set(taken)
        stayed = set(session.seated)
        free = [g for g in session.free() if g.name.lower() not in self.taken]
        yours = list(session.clans_yours)
        r.shuffle(yours)
        self.clan_a = self.clan_b = None
        if len(yours) >= 2 and r.random() < 0.75:
            a = yours[0]
            rivals = [b for b in yours[1:] if b in w.clans[a].rivals]
            self.kind, self.clan_a, self.clan_b = 'war', a, (rivals or yours[1:])[0]
        elif yours and r.random() < 0.7:
            if len(yours) >= 2:
                a, b = yours[0], yours[1]
                self.kind, self.clan_a, self.clan_b = 'war', a, b
            else:
                self.kind, self.clan_a = 'scrim', yours[0]
        else:
            self.kind = 'mixed'
        if self.kind == 'war' and r.random() < 0.5:
            self.clan_a, self.clan_b = self.clan_b, self.clan_a
        self.queue = {SEAL: [], MERC: []}
        tag_a = w.clans[self.clan_a].tag.lower() if self.clan_a is not None else None
        tag_b = w.clans[self.clan_b].tag.lower() if self.clan_b is not None else None
        # who stayed from the last room goes first, then clans, then the rest
        free.sort(key=lambda g: 0 if g.name.lower() in stayed and r.random() < 0.6 else 1)
        away = {w.clans[i].tag.lower() for i in session.clans_away}
        clan_n = {SEAL: 0, MERC: 0}
        others = []
        flip = r.random() < 0.5
        for g in free:
            t = g.clan.lower()
            if self.kind == 'war' and t == tag_a and clan_n[SEAL] < 6:
                self.queue[SEAL].append(g)
                clan_n[SEAL] += 1
            elif self.kind == 'war' and t == tag_b and clan_n[MERC] < 6:
                self.queue[MERC].append(g)
                clan_n[MERC] += 1
            elif self.kind == 'scrim' and t == tag_a and sum(clan_n.values()) < 8:
                side = SEAL if flip else MERC               # the clan splits itself over both sides
                flip = not flip
                self.queue[side].append(g)
                clan_n[side] += 1
            elif (self.kind != 'mixed' and t in (tag_a, tag_b)) or (t and t in away):
                continue                                     # the rest of a playing clan sits out; clans in their own room stay there
            else:
                others.append(g)
        # a few other regulars in any room; more in a pub room
        want = r.randint(2, 4) if self.kind != 'mixed' else r.randint(3, 7)
        for g in others[:want]:
            side = g.side if g.side in (SEAL, MERC) and r.random() < 0.8 else r.choice((SEAL, MERC))
            self.queue[side].append(g)
        self.clan_queue = dict(clan_n)
        self.tags: Dict[str, str] = {}
        self.aligned = False

    def _align(self):
        """Once the house player's side is known: his clan plays on his side."""
        side = self.s.house_side()
        if self.aligned or side is None:
            return
        self.aligned = True
        w = self.s.world
        house = w.by_tag.get(HOUSE_TAG.lower())
        other = MERC if side == SEAL else SEAL
        if self.kind == 'war' and house in (self.clan_a, self.clan_b):
            house_side = SEAL if self.clan_a == house else MERC
            if house_side != side:
                self.queue[SEAL], self.queue[MERC] = self.queue[MERC], self.queue[SEAL]
                self.clan_a, self.clan_b = self.clan_b, self.clan_a
            return
        moving = [g for g in self.queue[other] if g.clan == HOUSE_TAG]
        self.queue[other] = [g for g in self.queue[other] if g.clan != HOUSE_TAG]
        self.queue[side] = moving + self.queue[side]

    def seat(self, team, names) -> Optional[Regular]:
        """A regular for the next seat on `team`, or None (a stranger gets the seat)."""
        self._align()
        q = self.queue.get(team) or []
        r = self.s.rng
        while q:
            g = q[0]
            if g.name.lower() in names.taken:
                q.pop(0)
                continue
            # clans come in early; other regulars spread among the strangers
            chance = 0.9 if (g.clan and g.clan.lower() in self.playing_tags()) else 0.55
            if r.random() >= chance:
                return None
            q.pop(0)
            names.reserve(g.name)
            self.s.seated.append(g.name.lower())
            return g
        return None

    def playing_tags(self):
        w = self.s.world
        return {w.clans[i].tag.lower() for i in (self.clan_a, self.clan_b) if i is not None}

    def stranger_tag(self, name: str) -> Optional[str]:
        """Tag for a bot that is not a regular: none or a one-off in a clan room; in a pub room
        the old plan decides (None), but never a kept clan's tag."""
        key = name.lower()
        if key in self.tags:
            return self.tags[key]
        if self.kind == 'mixed':
            return None
        r = self.s.rng
        tag = ''
        if r.random() < 0.12:
            from .clan_tags import TAGS, style
            for _ in range(20):
                t = style(r, r.choice(TAGS))
                if t.lower() not in self.s.world.by_tag:
                    tag = t
                    break
        self.tags[key] = tag
        return tag


# ------------------------------------------------------------------------------------ API
def world() -> World:
    global _world
    with _lock:
        if _world is None:
            _world = load_world()
        return _world


def session() -> Session:
    global _session
    with _lock:
        if _session is None:
            _session = Session(world())
        return _session


def reset(world_obj: Optional[World] = None, now: Optional[_dt.datetime] = None,
          rng: Optional[random.Random] = None) -> Session:
    """Tests (or a new launch inside one process): a given crowd and clock."""
    global _world, _session
    with _lock:
        _world = world_obj or make_world(rng or random.Random())
        _session = Session(_world, now, rng)
        return _session


def seat(team, names) -> Optional[str]:
    """manager.add_bot hook: the name of a regular for this seat, or None. `names` is the room's
    NameGenerator: a new generator means a new room."""
    if not switches.on('regulars'):
        return None
    with _lock:
        s = session()
        room = getattr(names, '_regulars_room', None)
        if room is None or room is not s.room:
            room = s.new_room(names.taken)
            try:
                names._regulars_room = room
            except AttributeError:
                return None
        g = room.seat(_team_key(team), names)
        return g.name if g else None


def humans_seen(people) -> None:
    """manager hook (when the room's people change): [(name, side)] of everyone who is not a bot."""
    if not switches.on('regulars'):
        return
    with _lock:
        s = _session
        if s is not None:
            s.humans = {str(n).lower(): t for n, t in people if n}


def find(name: str) -> Optional[Regular]:
    """identity.make_bot hook: the regular with this name, if it is one."""
    if not switches.on('regulars') or not name:
        return None
    with _lock:
        return world().by_name.get(name.lower())


def tag_for(name: str, team) -> Optional[str]:
    """clan_tags.tag_for hook: a regular's own clan tag ('' for none); for anybody else in a
    clan room none or a one-off tag; None = let the room plan decide."""
    if not switches.on('regulars'):
        return None
    with _lock:
        w = world()
        g = w.by_name.get(name.lower())
        if g is not None:
            return g.clan
        s = _session
        if s is None or s.room is None:
            return None
        return s.room.stranger_tag(name)


def kept_tag(tag: str) -> bool:
    """True when `tag` is one of the kept clans' tags (a stranger must not wear it)."""
    if not tag or not switches.on('regulars'):
        return False
    with _lock:
        return tag.lower() in world().by_tag


def tonight() -> str:
    """One line for the session log: what the crowd looks like tonight."""
    s = session()
    w = s.world
    out = [w.clans[i].tag for i in s.clans_out]
    return 'regulars: %d of %d on tonight (%s %s); clans out: %s' % (
        len(s.online), len(w.regulars), WEEKDAYS[s.now.weekday()], s.now.strftime('%H:%M'),
        ', '.join(out) or 'none')
