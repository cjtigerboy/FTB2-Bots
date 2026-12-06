"""Colored and animated names and clan tags, the way 2013 lobbies had them (NitePR / pspBricker).

FTB2's own text drawing reads a color markup inside any string it draws (checked live on the
cloud copy, 2026-11-18): {*0} white, {*1} red, {*2} yellow. A code colors everything after it
until the next code; {*3} and up draw nothing at all, so they are never written. The name and
the clan tag of every player (PersonaState fields 4 and 5) go through it, in the game lobby, the
in-game name box and the scoreboard, so a code inside a name shows as color and the code itself
is not drawn. pspBricker's "animated names" simply rewrote the name a few times a second.

This file is the shared part: the markup, limits, a parser for the player's own name file
(plugin/names.py) and the random styles bots wear (switch bot_name_colors):

    style = name_colors.bot_style(rng, name, tag)   # None for most bots
    style.frame(t)  -> (name bytes, tag bytes) for the wire at time t (seconds)
"""
import random
import re
from typing import List, Optional, Tuple

WHITE, RED, YELLOW = '{*0}', '{*1}', '{*2}'
COLORS = (WHITE, RED, YELLOW)
CODE = re.compile(r'\{\*(.)\}')
NAME_BYTES = 31            # PersonaState field 4 is char[32] with its end mark
TAG_BYTES = 15             # field 5 is char[16]
MIN_FPS, MAX_FPS = 0.5, 8.0


def strip(text: str) -> str:
    """The text as it reads on screen (codes removed)."""
    return CODE.sub('', text or '')


def safe(text: str) -> str:
    """Only the three codes that draw: any other {*x} is turned into white (never invisible)."""
    return CODE.sub(lambda m: m.group(0) if m.group(1) in '012' else WHITE, text or '')


def fit(text: str, limit: int) -> bytes:
    """UTF-8 bytes within `limit`, never cutting a code or a character in half."""
    text = safe(text)
    while text:
        raw = text.encode('utf-8')
        if len(raw) <= limit:
            return raw
        m = re.search(r'\{\*.\}$', text)
        text = text[:m.start()] if m else text[:-1]
    return b''


def open_tag(raw: bytes) -> bytes:
    """FTB385 (switch tag_full_color): the tag brings its own "[" after its leading color code,
    for a game whose tag format was changed from "[%s]" to "%s]" (plugin/names.py). Then the
    "[", the tag and the "]" after it all take the tag's color. Kept within the 15-byte field."""
    if not raw:
        return raw
    lead = re.match(rb'(?:\{\*.\})*', raw).group(0)
    rest = raw[len(lead):]
    if rest.startswith(b'['):
        return raw
    return fit((lead + b'[' + rest).decode('utf-8', 'replace'), TAG_BYTES)


def compact(text: str) -> str:
    """Drop codes that change nothing (a repeat of the color in force, or a code at the end)."""
    out, cur, pending = [], WHITE, None
    for part in re.split(r'(\{\*.\})', text):
        if CODE.fullmatch(part):
            pending = part
            continue
        if not part:
            continue
        if pending and pending != cur:
            out.append(pending)
            cur = pending
        pending = None
        out.append(part)
    return ''.join(out)


# ---------------------------------------------------------------- the player's own name file
class Frames:
    """A still or animated name: frames (name, tag) shown `fps` times a second, looping."""

    def __init__(self, names: List[str], tags: List[str], fps: float = 2.0):
        self.names = names or ['']
        self.tags = tags or ['']
        self.fps = max(MIN_FPS, min(MAX_FPS, float(fps)))

    @property
    def animated(self) -> bool:
        return len(self.names) > 1 or len(self.tags) > 1

    def index(self, t: float, n: int) -> int:
        return int(t * self.fps) % n if n > 1 else 0

    def frame(self, t: float) -> Tuple[bytes, bytes]:
        return (fit(self.names[self.index(t, len(self.names))], NAME_BYTES),
                fit(self.tags[self.index(t, len(self.tags))], TAG_BYTES))


def parse(text: str) -> Tuple[Frames, List[str]]:
    """The name file: 'tag:' and 'fps:' lines, then one name per line (several = animation).
    A tag line may repeat for an animated tag. '#' starts a comment. Returns (frames, problems)."""
    names, tags, fps, problems = [], [], 2.0, []
    for no, raw in enumerate(text.splitlines(), 1):
        line = raw.rstrip('\r\n')
        if not line.strip() or line.lstrip().startswith('#'):
            continue
        key, _, rest = line.partition(':')
        k = key.strip().lower()
        if k in ('tag', 'clan') and _:
            tags.append(rest.strip())
            continue
        if k == 'profile' and _:
            continue                               # plugin/names.py reads this one itself
        if k in ('fps', 'speed') and _:
            try:
                fps = float(rest.strip())
            except ValueError:
                problems.append('line %d: fps is not a number' % no)
            continue
        names.append(line.strip())
    for i, s in enumerate(names):
        if safe(s) != s:
            problems.append('name %r: only {*0} {*1} {*2} draw; other codes made white' % s)
        if len(safe(s).encode('utf-8')) > NAME_BYTES:
            problems.append('name %r is longer than %d bytes (codes count 4); cut' % (s, NAME_BYTES))
    for s in tags:
        if len(safe(s).encode('utf-8')) > TAG_BYTES:
            problems.append('tag %r is longer than %d bytes (codes count 4); cut' % (s, TAG_BYTES))
    return Frames(names, tags, fps), problems


# ---------------------------------------------------------------- bots
# A 2013 room: most names plain; a few colored (cheaters and modders were a minority), now and
# then one animated. Shares are per bot.
COLORED = 0.10         # a colored name
ANIMATED = 0.035      # an animated name (pspBricker)
TAG_COLORED = 0.20     # of the bots that wear a tag, the share whose tag is colored
ANIMATED_MORE = 0.10   # FTB515 (switch more_animated_bots): his B3.18 room of 16 had none at 0.035


def _more_animated() -> bool:
    try:
        from brain import switches
        return "more_animated_bots" in switches.DEFAULTS and bool(switches.on("more_animated_bots"))
    except Exception:  # noqa: BLE001
        return False


def _two_tone(r: random.Random, name: str) -> str:
    a, b = r.sample((WHITE, RED, YELLOW), 2) if r.random() < 0.3 else r.choice(((RED, YELLOW), (YELLOW, RED)))
    m = re.match(r'^([xX_\-=.~*]+)(.+?)([xX_\-=.~*]+)$', name)
    if m and len(m.group(2)) >= 2:                 # xXwrapXx: the wrap one color, the middle the other
        return a + m.group(1) + b + m.group(2) + a + m.group(3)
    cut = next((i for i in range(1, len(name)) if name[i - 1].islower() and name[i].isupper()), 0) \
        or next((i for i in range(1, len(name)) if name[i - 1].isalpha() != name[i].isalpha()), 0) \
        or len(name) // 2
    return a + name[:cut] + b + name[cut:]


def _alternate(name: str, first: str, second: str) -> str:
    return ''.join((first if i % 2 == 0 else second) + ch for i, ch in enumerate(name))


def colored_name(r: random.Random, name: str) -> str:
    """One still colored version of the name, in the styles people used."""
    roll = r.random()
    if roll < 0.45:
        out = r.choice((RED, YELLOW)) + name                           # all one color
    elif roll < 0.85:
        out = _two_tone(r, name)                                       # two colors
    else:
        a, b = r.choice(((RED, YELLOW), (RED, WHITE), (YELLOW, WHITE)))
        out = _alternate(name, a, b)                                   # letter by letter
    out = compact(out)
    return out if len(out.encode('utf-8')) <= NAME_BYTES else compact(r.choice((RED, YELLOW)) + name)


def animated_names(r: random.Random, name: str) -> List[str]:
    """pspBricker-style frames for the name (all within the field)."""
    kind = r.choice(('cycle', 'cycle', 'flash', 'wave', 'type'))
    if kind == 'cycle':                                                # whole name changes color
        frames = [c + name for c in r.choice(((RED, YELLOW, WHITE), (RED, YELLOW), (YELLOW, WHITE, RED)))]
    elif kind == 'flash':                                              # two-tone, the colors swap
        frames = [compact(RED + name[:len(name) // 2] + YELLOW + name[len(name) // 2:]),
                  compact(YELLOW + name[:len(name) // 2] + RED + name[len(name) // 2:])]
    elif kind == 'wave':                                               # a red letter runs along a yellow name
        frames = [compact(YELLOW + name[:i] + RED + name[i] + YELLOW + name[i + 1:]) for i in range(len(name))]
    else:                                                              # the name types itself out
        frames = [RED + name[:i] for i in range(1, len(name) + 1)] + [YELLOW + name] * 3
    frames = [compact(f) for f in frames]
    if any(len(f.encode('utf-8')) > NAME_BYTES for f in frames):
        frames = [compact(c + name) for c in (RED, YELLOW)]
    return frames


def colored_tag(r: random.Random, tag: str) -> str:
    out = compact(r.choice((RED, YELLOW)) + tag) if r.random() < 0.8 else compact(_two_tone(r, tag))
    return out if len(out.encode('utf-8')) <= TAG_BYTES else tag


def bot_style(r: random.Random, name: str, tag: str = '') -> Optional[Frames]:
    """None for a plain bot; else the frames this bot shows. Same seed, same style."""
    roll = r.random()
    animated = ANIMATED_MORE if _more_animated() else ANIMATED
    if roll < animated:
        names = animated_names(r, name)
    elif roll < animated + COLORED:
        names = [colored_name(r, name)]
    else:
        names = [name]
    tags = [colored_tag(r, tag)] if tag and r.random() < TAG_COLORED else [tag]
    if names == [name] and tags == [tag]:
        return None
    return Frames(names, tags, fps=r.choice((1.0, 2.0, 2.0, 4.0)))


# ---------------------------------------------------------------- fake Join list rooms (FTB388)
ROOM_COLORED = 0.18    # a room whose name is colored
ROOM_ANIMATED = 0.07   # a room whose name changes color at each Join list refresh
ROOM_BYTES = 30        # room_names.MAX_BYTES


def room_frames(r: random.Random, name: str) -> Optional[List[str]]:
    """None for a plain room; else the room name's frames (one per answer to the Join list's
    query, so an animation moves on with each refresh). Same rules as names: {*0}-{*2} only."""
    roll = r.random()
    if roll < ROOM_ANIMATED:
        frames = animated_names(r, name)
    elif roll < ROOM_ANIMATED + ROOM_COLORED:
        frames = [colored_name(r, name)]
    else:
        return None
    frames = [f for f in frames if len(f.encode('utf-8')) <= ROOM_BYTES]
    return frames or None
