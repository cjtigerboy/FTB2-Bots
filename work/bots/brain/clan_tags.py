"""Clan tags for bots (FTB243, switch clan_tags, off by default).

FTB2 keeps a player's clan tag in its own field (PersonaState field 5, char[16]) and draws it as
[TAG] in front of the name in the game lobby and on the scoreboard (checked live, FTB242). The
brackets are the game's; the tag is the text inside. Online, the tag came from the player's
clan, so a 2013 room had a few tagged players, friends sharing a tag, and now and then two clans
meeting on opposite sides. One plan per room (per process) decides which of these this room is:

  mixed  (about 60 %)  a third of the bots tagged, from a handful of tags, so some repeat
  squad  (about 15 %)  one clan of 3 to 6 bots spread over both teams, a few other tags
  war    (about 25 %)  a clan war: most SEAL bots wear one clan's tag, most Mercs a rival's

Tags use only glyphs the game's font has (lobbies.room_names.DRAWABLE has the full set); a bot
whose name already carries a tag-like wrap ([..], =..=) gets none. The same name always gets the
same tag in a room (a bot that leaves and comes back keeps it).

    tag = clan_tags.tag_for(name, team)      # '' for no tag
"""
import random
import threading
from typing import Dict, Optional

from .interface import Team

# tags: short, mixed case, a few with the symbols the font draws
TAGS = ['KoS', 'SoG', 'RiP', 'TKO', 'DoA', 'MiA', 'LoD', 'KiA', 'RoK', 'DTA', 'oG', 'zR', 'EvO', 'SoK', 'vK',
        'TxS', 'HxC', 'SnD', 'ViP', 'MoB', 'AoD', 'UnR', 'iLL', 'HiT', 'WaR', 'XiL', 'Ke', 'sS', 'TsF', 'BsK',
        'GoW', 'D3', 'L7', 'S2', 'F2', 'SiK', 'x7', 'NoX', 'FaZ', 'ToX', 'iNk', 'VeX', 'oPs', 'SEAL', 'NSW',
        'DEVG', 'ST6', 'UDT', 'MERC', 'PMC', 'FTB', 'FTB2', 'PSP', 'USN', 'MaD', 'BaD', 'ReD', 'iCe', 'DmG',
        'KnG', 'GoD', 'LvL', 'ZoN', 'PwN', 'ExE', 'TnT', 'BoB', 'Ace', 'K9', 'B2', 'V8', 'XxX', 'EsP', 'ArK',
        'NV', 'GrN', 'BLK', 'oNe', 'dK', 'jK', 'Tk', 'wR', 'eL', 'Xo']
STYLE = ['{t}'] * 14 + ['x{t}x', '-{t}-', '={t}=', '~{t}~', '*{t}*', '^{t}^', '|{t}|', '.{t}.', '{t}™', '©{t}',
                        '«{t}»', '°{t}°', '{t}¡', '¿{t}?', '{t}®', '_{t}_']
ACCENT = {'o': 'øö', 'O': 'ØÖ', 'a': 'åä', 'A': 'ÅÄ', 'e': 'ëé', 'E': 'Ë', 'i': 'ï', 'I': 'Ï', 'u': 'ü', 'n': 'ñ', 'N': 'Ñ'}
MAX_LEN = 6
TAGGED_NAME = ('[', ']', '=', '|', '{', '<', '(')

_lock = threading.Lock()
_plan: Optional['RoomPlan'] = None


def style(rng: random.Random, tag: str) -> str:
    """The tag as a clan would have typed it: mostly plain, sometimes with symbols or an accent."""
    if rng.random() < 0.12:
        tag = ''.join(rng.choice(ACCENT[ch]) if ch in ACCENT and rng.random() < 0.6 else ch for ch in tag)
    out = rng.choice(STYLE).format(t=tag)
    return out if len(out) <= MAX_LEN else tag


class RoomPlan:
    def __init__(self, rng: Optional[random.Random] = None, kind: Optional[str] = None):
        self.rng = rng or random.Random()
        r = self.rng
        self.kind = kind or r.choices(['mixed', 'squad', 'war'], weights=[60, 15, 25])[0]
        picks = r.sample(TAGS, 8)
        self.pool = [style(r, t) for t in picks[:r.randint(3, 5)]]       # this room's handful of tags
        self.clan_a = style(r, picks[5])
        self.clan_b = style(r, picks[6])
        while self.clan_b == self.clan_a:
            self.clan_b = style(r, r.choice(TAGS))
        self.squad_left = r.randint(3, 6)
        self.tags: Dict[str, str] = {}

    def _other(self, chance):
        r = self.rng
        if r.random() >= chance:
            return ''
        return r.choice(self.pool)

    def tag_for(self, name: str, team) -> str:
        key = name.lower()
        if key in self.tags:
            return self.tags[key]
        r = self.rng
        if any(ch in name for ch in TAGGED_NAME):
            tag = ''
        elif self.kind == 'war' and team in (Team.SEAL, Team.MERC):
            tag = (self.clan_a if team == Team.SEAL else self.clan_b) if r.random() < 0.7 else self._other(0.15)
        elif self.kind == 'squad' and self.squad_left > 0 and r.random() < 0.6:
            self.squad_left -= 1
            tag = self.clan_a
        else:
            tag = self._other(0.3 if self.kind == 'mixed' else 0.2)
        self.tags[key] = tag
        return tag


def plan(rng: Optional[random.Random] = None) -> RoomPlan:
    """This process's room plan (made on first use)."""
    global _plan
    with _lock:
        if _plan is None:
            _plan = RoomPlan(rng)
        return _plan


def reset(rng: Optional[random.Random] = None, kind: Optional[str] = None) -> RoomPlan:
    """A new room: forget the old plan (tests, or a manager starting a new room)."""
    global _plan
    with _lock:
        _plan = RoomPlan(rng, kind)
        return _plan


def tag_for(name: str, team) -> str:
    from . import regulars                       # FTB310: regulars wear their clan's tag; strangers never a kept clan's
    kept = regulars.tag_for(name, team)
    if kept is not None:
        return kept
    p = plan()
    with _lock:
        tag = p.tag_for(name, team)
    return '' if regulars.kept_tag(tag) else tag


def wire(tag: str) -> bytes:
    """The bytes for PersonaState field 5 (UTF-8, as the game reads it; at most 15 bytes)."""
    raw = tag.encode('utf-8')
    while len(raw) > 15:
        tag = tag[:-1]
        raw = tag.encode('utf-8')
    return raw
