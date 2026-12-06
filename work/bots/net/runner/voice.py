"""Preset voice lines (app 9 "Message") and typed chat (app 10 "Chat") for a bot.

Wire layouts, read from the game's own sender and receiver code (SOCOMPSP.PRX; no real
Message or Chat was in the captures):

* Message, app 9, 6 bytes, always sent to every client (sender FUN_088f98e0, receiver
  FUN_088f9928): u16 sender soldier object, s16 audience, s16 line id. The receiver plays the
  line on the sender's soldier (text and sound from the sender's character type) when the
  audience is -1 (everyone), -3 and it is on the SEAL side, -2 and it is on the Mercenary side,
  or equal to its own soldier object id.
* Chat, app 10 (sender FUN_088f9cd4, receiver FUN_088f9a24): u16 total length (= len(text) + 6,
  also the receiver's consumed size), u16 scope (0 everyone, 1 SEALs, 2 Mercenaries, 3 a third
  group not traced), text, NUL, one spare byte. The receiver drops it when the sender and the
  reader differ in the dead flag (soldier +0xF0 bit 0x1000), when the text is empty or when
  the sender is muted, and shows "name (All): text" or "name (Team): text"; the name comes from
  the sending client, not the payload.

Lines 49 (ENEMY KILL) and 50 (GRENADE KILL) are played by the game on the killer by itself and
65-69 are the player's own typed taunts: none of them is ever sent from here.

What a bot says is a matter of its persona: some never say anything, most say little, tryhards
and objective players call things to their team, newbies and tubers taunt. Every line goes
through a per-bot limiter (gap, per minute, per round, same line) and, when the bots of one side
share a TeamVoice, a per-side limiter (no two lines on top of each other, per minute, same line).
A trigger schedules at most one line, 0.4-2.0 s later; while one is pending nothing else stacks.
Typed chat is rare, short and lower case, and only goes out while the bot is dead or no round
is in play, the way people typed on a PSP.
"""

import json
import struct
import sys
from collections import deque, namedtuple
from pathlib import Path

NET = Path(__file__).resolve().parents[1]
BOTS = NET.parent
WORK = BOTS.parent
for _p in (str(NET), str(BOTS)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

try:
    from brain import chat as _brain_chat           # the brain's 2013 lines
    CHAT_LINES = _brain_chat.LINES
    CHAT_MAX = _brain_chat.MAX_CHARS
except Exception:                                    # pragma: no cover - brain package missing
    CHAT_LINES = {'over': ['gg', 'ggs'], 'won': ['gg', 'gg ez'], 'lost': ['gg', 'nt'],
                  'died': ['lag', 'wtf', 'ns', 'lucky'], 'hello': ['hey', 'sup']}
    CHAT_MAX = 48

try:
    from brain.personas import PERSONAS as _PERSONAS
except Exception:                                    # pragma: no cover
    _PERSONAS = {}

MESSAGE_APP = 9          # "Message", registration order = wire id
CHAT_APP = 10            # "Chat"
# Clayton (2026-11-16): FTB2 on the PSP had no in-game typed chat for players, so bots never type
# (the game's code has an app 10 sender and receiver, but nothing a PSP player could use reaches
# it). Preset voice and radio lines (app 9), taunt lines included, stay. Not a package switch.
TYPED_CHAT = False

# Message audience
TO_ALL = -1
TO_MERCS = -2            # receiver FUN_088f9928: -2 -> FUN_088f17a0 (local side == Mercenary mask)
TO_SEALS = -3            # -3 -> FUN_088f16cc (local side == SEAL mask)
# Chat scope
CHAT_ALL = 0
CHAT_SEALS = 1
CHAT_MERCS = 2

SEAL_MASK = 0x40000001
MERC_MASK = 0x80000100

# Line ids (the same on all eight multiplayer character types except the taunts' wording)
FIRE_AT_WILL = 3
HOLD_FIRE = 6
CLEAR_AREA = 23
COVER_ME = 56
DEFUSE_BOMB = 57
GOT_POINT = 59
DEFUSE_DONE = 82
TAUNTS = (70, 71, 72)
CALLOUTS = (FIRE_AT_WILL, HOLD_FIRE, CLEAR_AREA, COVER_ME, DEFUSE_BOMB, GOT_POINT, DEFUSE_DONE)
SENDABLE = frozenset(CALLOUTS + TAUNTS)
NEVER_SEND = frozenset((49, 50, 65, 66, 67, 68, 69))
LINE_NAMES = {3: 'FIRE AT WILL', 6: 'HOLD YOUR FIRE', 23: 'CLEAR THE AREA', 56: 'COVER ME',
              57: 'DEFUSE BOMB', 59: "I'VE GOT POINT", 82: 'DEFUSE SUCCESSFUL',
              70: 'taunt 1', 71: 'taunt 2', 72: 'taunt 3'}

VOICE_DELAY = (0.4, 2.0)         # seconds from the trigger to the line
TAUNT_DELAY = (1.2, 2.0)         # after the game's own ENEMY KILL line on the killer
DAMAGE_FLOOR = 0.55              # health share under which a hurt bot may ask for cover
MATE_CHECK = 8.0                 # seconds between looks at "teammates near"

Outgoing = namedtuple('Outgoing', 'app payload kind line text scope trigger_t t desc')


# ------------------------------------------------------------------ wire
def message_payload(sender_obj, audience, line):
    """App 9 body. Refuses the lines the game plays by itself and the typed taunts."""
    line = int(line)
    if line in NEVER_SEND or line not in SENDABLE:
        raise ValueError('line %d is not one a bot may send' % line)
    if not (audience in (TO_ALL, TO_MERCS, TO_SEALS) or 0 <= audience < 0x8000):
        raise ValueError('bad audience %r' % (audience,))
    return struct.pack('<Hhh', int(sender_obj) & 0xFFFF, int(audience), line)


def clean_text(text):
    """What a PSP keyboard could type: printable ASCII, no '$' or '~' (the receiver treats
    "$~" as a cut mark in names), at most CHAT_MAX characters."""
    out = ''.join(ch for ch in str(text) if 32 <= ord(ch) < 127 and ch not in '$~')
    return out.strip()[:CHAT_MAX]


def chat_payload(text, scope=CHAT_ALL):
    """App 10 body: u16 len(text) + 6, u16 scope, text, NUL, spare byte (as FUN_088f9cd4 builds it)."""
    raw = clean_text(text).encode('ascii')
    if not raw:
        raise ValueError('empty chat text')
    if scope not in (CHAT_ALL, CHAT_SEALS, CHAT_MERCS):
        raise ValueError('bad chat scope %r' % (scope,))
    return struct.pack('<HH', len(raw) + 6, scope) + raw + b'\x00\x00'


def parse_message(body):
    """(sender, audience, line) of an app 9 body."""
    return struct.unpack_from('<Hhh', body, 0)


def parse_chat(body):
    """(scope, text) of an app 10 body."""
    n, scope = struct.unpack_from('<HH', body, 0)
    text = body[4:n].split(b'\x00', 1)[0].decode('ascii', 'replace')
    return scope, text


def _side(team):
    v = getattr(team, 'value', team)
    if isinstance(v, int):
        return {SEAL_MASK: 'seal', MERC_MASK: 'terr'}.get(v & 0xFFFFFFFF, 'none')
    return {'seal': 'seal', 'terr': 'terr', 'merc': 'terr'}.get(str(v).lower(), 'none')


def team_audience(team):
    """Message audience for the bot's own side (None in free for all)."""
    return {'seal': TO_SEALS, 'terr': TO_MERCS}.get(_side(team))


def chat_scope(team):
    """Chat scope for the bot's own side (everyone in free for all)."""
    return {'seal': CHAT_SEALS, 'terr': CHAT_MERCS}.get(_side(team), CHAT_ALL)


_voice_table = None


def line_text(char_type, line):
    """The text a line shows for a character type (work/sp/data/voice-lines.json), for logs."""
    global _voice_table
    if _voice_table is None:
        try:
            with open(WORK / 'sp' / 'data' / 'voice-lines.json', encoding='utf-8') as f:
                raw = json.load(f)
            _voice_table = {t: {r['id']: r['text'] for r in rows} for t, rows in raw.get('types', {}).items()}
        except (OSError, ValueError):
            _voice_table = {}
    return _voice_table.get(char_type or '', {}).get(line) or LINE_NAMES.get(line, str(line))


# ------------------------------------------------------------------ personas
# persona: (chance of a silent player, how much it talks, team calls, taunting)
VOICE_PERSONA = {
    'tryhard':   (0.10, 1.3, 1.0, 0.25),
    'objective': (0.20, 1.0, 0.9, 0.15),
    'support':   (0.25, 0.9, 0.8, 0.10),
    'rusher':    (0.30, 0.9, 0.4, 0.50),
    'newbie':    (0.25, 1.0, 0.2, 0.80),
    'noobtuber': (0.20, 1.1, 0.15, 0.90),
    'flanker':   (0.40, 0.6, 0.4, 0.30),
    'sniper':    (0.55, 0.5, 0.3, 0.35),
    'camper':    (0.50, 0.5, 0.3, 0.30),
    'sneaker':   (0.70, 0.4, 0.3, 0.05),
}

# tier: (gap s, lines a minute, lines a round, chat gap s, chat lines a match)
TIERS = {
    'silent': (1e9, 0, 0, 1e9, 0),
    'quiet':  (40.0, 1, 2, 150.0, 2),
    'normal': (20.0, 2, 4, 75.0, 5),
    'chatty': (10.0, 3, 7, 35.0, 12),
}
SAME_LINE_GAP = 30.0
SAME_TAUNT_GAP = 60.0
TAUNT_GAP = 45.0
CHAT_EXPIRES = 12.0

# ------------------------------------------------------------------ taunt_moments (FTB241)
# Clayton, 2026-11-16 9:26 PM: taunts "after round win or game win announcements, when someone
# killed another player sometimes or randomly throughout the match when getting into encounters
# and then having to hide or move position ... just to tease each other". Real online footage
# (briefs\footage-xThWbVw1JlQ.md): about 12 taunts from 6 of about 11 players in 5 minutes,
# 3-7 s after a kill or a round win, some in the first seconds of a round before any contact,
# once from cover after healing. Only the game's own taunt lines (70-72, app 9), never typed,
# alive only. Off: the kill taunt of FTB076 alone, as before.
TM_KILL_DELAY = (3.0, 7.0)       # after our kill (the game's own ENEMY KILL plays first)
TM_TAUNTER = (0.30, 0.50)        # chance a bot taunts at all: 0.30 + 0.50 x the persona's taunting
                                 # (about half the room, as on film; silent players included,
                                 # since a taunt is two button presses, not talk)
TM_KILL = 0.35                   # these chances x (0.6 + 0.8 x the persona's taunting)
TM_WIN_DELAY = (3.0, 7.0)        # after the round-over announcement
TM_WIN = 0.40                    # alive when the round ends: the side that won it, mostly
TM_MATCH = 0.65                  # alive when the match ends
TM_POST_S = 10.0                 # how long after the announcement a taunt may still go out
TM_START_DELAY = (2.0, 12.0)     # early in a round, before anyone has met
TM_START = 0.20
TM_BREAK_S = 1.5                 # contact at least this long, then lost: an encounter broken off
TM_BREAK_DELAY = (1.5, 4.0)      # behind cover or on the move again
TM_BREAK = 0.14
TM_GAP = 30.0                    # per bot, between two taunts (any moment)
ROOM_TAUNT_GAP = 2.0             # nobody taunts within this of anyone else's taunt ...
ROOM_TAUNTS_A_MINUTE = 4         # ... and the room hears at most this many a minute


def _own_rng(rng, label):
    """A generator of its own for `label`, tied to the bot's generator without a draw from it."""
    try:
        from brain import fightfeel
        return fightfeel.own_rng(rng, label)
    except Exception:                                # pragma: no cover
        import random
        return random.Random('%r:%s' % (rng.getstate()[1][:4], label))


def _taunt_moments():
    try:
        from brain import switches
        return switches.on('taunt_moments')
    except Exception:                                # pragma: no cover - brain package missing
        return False


class RoomTaunts:
    """Every bot of this process: no two taunts on top of each other, a cap a minute."""

    def __init__(self):
        self.recent = deque()

    def allows(self, now):
        while self.recent and now - self.recent[0] >= 60.0:
            self.recent.popleft()
        return len(self.recent) < ROOM_TAUNTS_A_MINUTE and (not self.recent or now - self.recent[-1] >= ROOM_TAUNT_GAP)

    def take(self, now):
        self.recent.append(now)


ROOM_TAUNTS = RoomTaunts()


def pick_tier(persona_key, rng):
    silent = VOICE_PERSONA.get(persona_key, (0.35, 1.0, 0.5, 0.3))[0]
    r = rng.random()
    if r < silent:
        return 'silent'
    r = (r - silent) / max(1e-9, 1.0 - silent)
    return 'quiet' if r < 0.45 else ('normal' if r < 0.85 else 'chatty')


# ------------------------------------------------------------------ team limiter
class TeamVoice:
    """One side's shared limiter: lines never overlap (gap), a per-minute cap and no two bots
    shouting the same line within a few seconds. Share one object between the bots of one side
    in one process (shared_team())."""

    def __init__(self, gap=3.0, per_minute=8, same_line=12.0, chat_gap=5.0):
        self.gap = gap
        self.per_minute = per_minute
        self.same_line = same_line
        self.chat_gap = chat_gap
        self.recent = deque()           # times of lines in the last minute
        self.last_t = -1e9
        self.last_line = {}
        self.last_chat = -1e9

    def allows(self, now, line):
        while self.recent and now - self.recent[0] >= 60.0:
            self.recent.popleft()
        return (now - self.last_t >= self.gap and len(self.recent) < self.per_minute
                and now - self.last_line.get(line, -1e9) >= self.same_line)

    def take(self, now, line):
        self.recent.append(now)
        self.last_t = now
        self.last_line[line] = now

    def allows_chat(self, now):
        return now - self.last_chat >= self.chat_gap

    def take_chat(self, now):
        self.last_chat = now


_shared = {}


def shared_team(team):
    """The process-wide TeamVoice of a side (free for all players each get their own)."""
    side = _side(team)
    if side == 'none':
        return TeamVoice()
    if side not in _shared:
        _shared[side] = TeamVoice()
    return _shared[side]


# ------------------------------------------------------------------ the bot's voice
class VoiceBox:
    """Owned by a HuntBot. Feed it events with the bot's clock; tick() returns what to send."""

    def __init__(self, persona, team, rng, team_voice=None, tier=None, char_type=None):
        self.key = getattr(persona, 'key', persona) or ''
        p = _PERSONAS.get(self.key)
        self.aggression = getattr(persona, 'aggression', getattr(p, 'aggression', 0.5))
        self.team = team
        self.rng = rng
        self.team_voice = team_voice
        self.char_type = char_type
        self.tier = tier or pick_tier(self.key, rng)
        _, self.talk, self.calls, self.taunts = VOICE_PERSONA.get(self.key, (0.35, 1.0, 0.5, 0.3))
        self.gap, self.per_minute, self.per_round, self.chat_gap, self.chat_cap = TIERS[self.tier]
        # a taunter is a player who taunts at all; the rest never do
        self.taunter = self.tier != 'silent' and rng.random() < min(0.95, 0.1 + self.taunts * (0.5 + 0.5 * self.aggression))
        self.typing_speed = rng.uniform(1.6, 3.5)        # characters a second on the PSP keyboard
        self.lazy = rng.random() < 0.3
        self.pending = None              # (play time, line, audience, priority, trigger time)
        self.chat_pending = None         # (ready, expires, text, scope, trigger time)
        self.recent = deque()
        self.last_t = -1e9
        self.last_line = {}
        self.round_n = 0
        self.last_taunt = -1e9
        self.kills_since_taunt = 99
        self.kill_streak = 0
        self.deaths_in_a_row = 0
        self.last_health = 1.0
        self.last_mates = -1e9
        self.last_kill_t = -1e9
        self.last_chat = -1e9
        self.chat_n = 0
        self.said = []
        self.sent = []                   # (t, line) history, for tests and logs
        # taunt_moments: an own generator (the voice box's stream runs on as without it)
        self.tm_rng = _own_rng(rng, 'taunts')
        self.in_contact_since = None
        self.round_over_t = None
        self.room = ROOM_TAUNTS
        self.tm_taunter = self.tm_rng.random() < TM_TAUNTER[0] + TM_TAUNTER[1] * self.taunts

    @property
    def silent(self):
        return self.tier == 'silent'

    # -------------------------------------------------------------- limits
    def _allows(self, now, line):
        while self.recent and now - self.recent[0] >= 60.0:
            self.recent.popleft()
        same = SAME_TAUNT_GAP if line in TAUNTS else SAME_LINE_GAP
        return (not self.silent and now - self.last_t >= self.gap and len(self.recent) < self.per_minute
                and self.round_n < self.per_round and now - self.last_line.get(line, -1e9) >= same)

    def _want(self, now, line, audience, chance, priority=1, delay=VOICE_DELAY):
        """Schedule one line if the dice, the limits and the queue allow it."""
        if self.silent or audience is None or line not in SENDABLE:
            return False
        if self.pending is not None and self.pending[3] >= priority:
            return False                  # never stack: the line already queued wins
        if self.rng.random() >= min(1.0, chance):
            return False
        play = now + self.rng.uniform(*delay)
        if not self._allows(play, line):
            return False
        if self.team_voice is not None and not self.team_voice.allows(play, line):
            return False
        self.pending = (play, line, audience, priority, now)
        return True

    def _mine(self):
        return team_audience(self.team)

    def _taunt(self, now, chance, delay, priority=1):
        """taunt_moments: one of the game's taunt lines to everyone, if this bot taunts at all,
        the dice (own generator) say so and nothing is queued."""
        if not self.tm_taunter or now - self.last_taunt < TM_GAP:
            return False
        if self.pending is not None and self.pending[3] >= priority:
            return False
        r = self.tm_rng
        if r.random() >= min(1.0, chance * (0.6 + 0.8 * self.taunts)):
            return False
        play = now + r.uniform(*delay)
        line = r.choice([t for t in TAUNTS if now - self.last_line.get(t, -1e9) >= SAME_TAUNT_GAP] or TAUNTS)
        self.pending = (play, line, TO_ALL, priority, now)
        return True

    # -------------------------------------------------------------- events
    def round_start(self, now):
        """A round is in play (respawn at a round reset)."""
        self.round_n = 0
        self.pending = None
        self.kill_streak = 0
        self.kills_since_taunt = 99
        self.last_health = 1.0
        self.chat_pending = None          # the typing window closed
        self.round_over_t = None
        self.in_contact_since = None
        if _taunt_moments() and self._taunt(now, TM_START, TM_START_DELAY):
            return
        self._want(now, GOT_POINT, self._mine(), 0.08 * self.calls * self.talk)

    def round_end(self, now, won=None):
        """Round over: no more voice, maybe a typed "gg". With taunt_moments a bot still
        standing may taunt after the announcement."""
        self.pending = None
        self.round_over_t = now
        if _taunt_moments():
            self._taunt(now, TM_WIN, TM_WIN_DELAY, priority=3)
        pool = 'over' if won is None else ('won' if won else 'lost')
        self._type(now, pool, {'quiet': 0.15, 'normal': 0.3, 'chatty': 0.5}.get(self.tier, 0.0), CHAT_ALL,
                   urgent=True)

    def match_end(self, now):
        """The match is over (game phase 6): a bot still standing may taunt the losers."""
        self.pending = None
        self.round_over_t = now
        if _taunt_moments():
            self._taunt(now, TM_MATCH, TM_WIN_DELAY, priority=3)

    def joined(self, now):
        self._type(now, 'hello', {'quiet': 0.05, 'normal': 0.15, 'chatty': 0.35}.get(self.tier, 0.0), CHAT_ALL)

    def kill(self, now, explosive=False, mates_near=0, boost=1.0):
        """Our kill. The game already plays 49/50 on us; sometimes a taunt follows, never every
        kill, never two kills running."""
        self.kill_streak += 1
        self.deaths_in_a_row = 0
        self.kills_since_taunt += 1
        self.last_kill_t = now
        if _taunt_moments():
            if self._taunt(now, TM_KILL * (1.4 if explosive else 1.0) * (1.5 if self.kill_streak >= 3 else 1.0)
                           * boost, TM_KILL_DELAY):     # boost: FTB488, a rival's kill of the player
                return
        elif (self.taunter and self.kills_since_taunt >= 2 and now - self.last_taunt >= TAUNT_GAP):
            chance = 0.35 * self.taunts * self.talk * (1.4 if explosive else 1.0)
            if self.kill_streak >= 3:
                chance *= 1.5
            if self._want(now, self.rng.choice(TAUNTS), TO_ALL, chance, priority=1, delay=TAUNT_DELAY):
                return
        if mates_near:
            self._want(now, CLEAR_AREA, self._mine(), 0.10 * self.calls * self.talk)

    def damaged(self, now, health, mates_near=0, friendly=False):
        """We took a hit; health is the 0..1 share left."""
        was = self.last_health
        self.last_health = health
        if health <= 0.0:
            return
        if friendly:
            self._want(now, HOLD_FIRE, self._mine(), 0.45 * self.talk, priority=2)
        elif mates_near and health < DAMAGE_FLOOR <= was:
            self._want(now, COVER_ME, self._mine(), 0.40 * self.calls * self.talk, priority=2)

    def teammates(self, now, mates_near, contact=False):
        """Called as often as liked (brain tick); looked at every MATE_CHECK seconds. With
        taunt_moments the contact flag also marks encounters: one broken off after at least
        TM_BREAK_S may draw a taunt from behind cover or on the move."""
        if _taunt_moments():
            if contact and self.in_contact_since is None:
                self.in_contact_since = now
            elif not contact and self.in_contact_since is not None:
                if now - self.in_contact_since >= TM_BREAK_S:
                    self._taunt(now, TM_BREAK, TM_BREAK_DELAY)
                self.in_contact_since = None
        if mates_near <= 0 or now - self.last_mates < MATE_CHECK:
            return
        self.last_mates = now
        if contact:
            self._want(now, FIRE_AT_WILL, self._mine(), 0.10 * self.calls * self.talk)
        elif now - self.last_kill_t < 6.0:
            self._want(now, CLEAR_AREA, self._mine(), 0.08 * self.calls * self.talk)
        else:
            self._want(now, GOT_POINT, self._mine(), 0.04 * self.calls * self.talk)

    def bomb_planted(self, now, near=True, defender=True):
        """The bomb went down; near = this bot is close enough to care."""
        if not near:
            return
        if defender:
            self._want(now, DEFUSE_BOMB, self._mine(), 0.5 * max(0.4, self.calls) * self.talk, priority=3)
        else:
            self._want(now, COVER_ME, self._mine(), 0.3 * self.calls * self.talk, priority=3)

    def defused(self, now, by_me=False):
        if by_me:
            self._want(now, DEFUSE_DONE, self._mine(), 0.6 * max(0.5, self.calls) * self.talk, priority=3)

    def carrier_off(self, now):
        """This bot picked up the bomb (or intel) and sets off with it."""
        line = COVER_ME if self.rng.random() < 0.6 else GOT_POINT
        self._want(now, line, self._mine(), 0.45 * max(0.3, self.calls) * self.talk, priority=3)

    def died(self, now, weapon_class='', distance=0.0):
        """We died: whatever was about to be said is dropped; dead chat maybe."""
        self.pending = None
        self.in_contact_since = None
        self.kill_streak = 0
        self.kills_since_taunt = 99
        self.deaths_in_a_row += 1
        if self.deaths_in_a_row >= 4:
            pool = 'feeding'
        elif weapon_class == 'explosive':
            pool = 'died_tube'
        elif weapon_class == 'sniper' or distance > 55.0:
            pool = 'died_sniper'
        elif distance and distance < 6.0 and self.rng.random() < 0.5:
            pool = 'died_close'
        else:
            pool = 'died'
        scope = CHAT_ALL if self.rng.random() < 0.8 else chat_scope(self.team)
        self._type(now, pool, {'quiet': 0.04, 'normal': 0.10, 'chatty': 0.22}.get(self.tier, 0.0), scope)

    def brain_line(self, now, text, team_only=False):
        """A line the brain's own chatter finished; goes through the same chat limits."""
        if self.silent or self.chat_pending is not None or not self._chat_allowed(now):
            return False
        text = clean_text(text)
        if not text:
            return False
        self.chat_pending = (now, now + CHAT_EXPIRES, text, chat_scope(self.team) if team_only else CHAT_ALL, now)
        return True

    # -------------------------------------------------------------- typed chat
    def _chat_allowed(self, now):
        return self.chat_n < self.chat_cap and now - self.last_chat >= self.chat_gap

    def _type(self, now, pool, chance, scope, urgent=False):
        if not TYPED_CHAT or self.silent or self.chat_pending is not None or pool not in CHAT_LINES:
            return
        if not self._chat_allowed(now) or self.rng.random() >= chance:
            return
        options = [t for t in CHAT_LINES[pool] if t not in self.said[-6:]] or CHAT_LINES[pool]
        raw = self.rng.choice(options)
        text = self._style(raw)
        if not text:
            return
        ready = now + (0.6 if urgent else self.rng.uniform(1.0, 2.5)) + len(text) / self.typing_speed
        self.chat_pending = (ready, ready + CHAT_EXPIRES, text, scope, now)
        self.said.append(raw)

    def _style(self, text):
        """2013 PSP keyboard: lower case, lazy spellings, the odd swapped or doubled letter."""
        r = self.rng
        text = text.lower()
        if self.lazy or r.random() < 0.15:
            text = (text.replace('you', 'u').replace(' are', ' r').replace('please', 'plz')
                    .replace('to ', '2 ').replace('thanks', 'thx'))
        if r.random() < 0.10 and text[-1:].isalpha():
            text += text[-1] * r.randint(1, 2)
        if r.random() < 0.10 and len(text) > 4:
            i = r.randrange(1, len(text) - 2)
            if text[i].isalpha() and text[i + 1].isalpha():
                text = text[:i] + text[i + 1] + text[i] + text[i + 2:]
        if r.random() < 0.06:
            text += r.choice([' lol', ' xd', ' :)', ' -_-', '?'])
        return clean_text(text)

    # -------------------------------------------------------------- output
    def tick(self, now, sender_obj, alive=True, live=True):
        """What is due now: a list of Outgoing (at most one voice line and one chat line).
        Voice only while alive and in play; chat only while dead or between rounds."""
        out = []
        p = self.pending
        if p is not None and now >= p[0]:
            self.pending = None
            play, line, audience, _prio, trig = p
            # taunt_moments: a taunt after the round-over announcement goes out while the bot
            # still stands, inside TM_POST_S
            post = (line in TAUNTS and not live and self.round_over_t is not None
                    and now - self.round_over_t <= TM_POST_S and _taunt_moments())
            if line in TAUNTS and _taunt_moments():
                # a taunt has its own limits (TM_GAP, the same line not within a minute, the room's
                # cap), not the talk tier's: a quiet player still presses taunt now and then
                ok = (alive and (live or post) and sender_obj is not None and now - self.last_taunt >= TM_GAP
                      and now - self.last_line.get(line, -1e9) >= SAME_TAUNT_GAP and self.room.allows(now))
            else:
                ok = alive and live and sender_obj is not None and self._allows(now, line)
                if ok and self.team_voice is not None:
                    ok = self.team_voice.allows(now, line)
            if ok:
                self.recent.append(now)
                self.last_t = now
                self.last_line[line] = now
                self.round_n += 1
                if line in TAUNTS:
                    self.last_taunt = now
                    self.kills_since_taunt = 0
                    if _taunt_moments():
                        self.room.take(now)
                if self.team_voice is not None:
                    self.team_voice.take(now, line)
                self.sent.append((now, line))
                to = {TO_ALL: 'all', TO_SEALS: 'seals', TO_MERCS: 'mercs'}.get(audience, str(audience))
                txt = line_text(self.char_type, line)
                out.append(Outgoing(MESSAGE_APP, message_payload(sender_obj, audience, line), 'voice', line,
                                    txt, audience, trig, now, 'voice %d "%s" to %s' % (line, txt, to)))
        c = self.chat_pending
        if c is not None:
            ready, expires, text, scope, trig = c
            if now >= expires:
                self.chat_pending = None
            elif now >= ready and (not alive or not live):
                if self.team_voice is None or self.team_voice.allows_chat(now):
                    self.chat_pending = None
                    self.last_chat = now
                    self.chat_n += 1
                    if self.team_voice is not None:
                        self.team_voice.take_chat(now)
                    out.append(Outgoing(CHAT_APP, chat_payload(text, scope), 'chat', None, text, scope, trig, now,
                                        'chat "%s" (%s)' % (text, 'all' if scope == CHAT_ALL else 'team')))
        return out
