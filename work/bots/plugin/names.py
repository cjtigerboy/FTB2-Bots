"""The player's own colored or animated name and clan tag (FTB353, switch my_name).

Ad hoc has no clan tag menu and the name entry has no color, so this does what NitePR's
pspBricker did on a real PSP: it rewrites the player's name and tag in the game's memory a few
times a second, through the package PPSSPP's own debugger (localhost only). The game draws
{*0} white, {*1} red and {*2} yellow inside names and tags (brain/name_colors.py).

What it writes (found live on the cloud copy, 2026-11-18): the player's PersonaState objects
(name char[32] at +0x0E, clan tag char[16] at +0x2E; the game keeps a working copy and a
last-sent copy). The game lobby rows, the in-game name box and the scoreboard tag read them
live. Kill lines and chat use the name the game had when the room was made; the 'profile: on'
line also colors the profile name in memory (frame 1 only) so those show color in the next
room. That copy can end up in the save when the game saves the profile.

The name file, my-name.txt beside settings.json in the package (made on first run):

    tag: {*2}!FXH!          # the clan tag, without brackets (several tag lines = animated tag)
    fps: 2                  # frames per second for an animation (0.5 to 8)
    profile: on             # on = chat and the scoreboard name show the color too (see above)
    {*1}Play{*2}er            # one line = a still name; several lines = an animation

Use: feature = MyName(path); feature.tick(dbg, now) about 10 times a second, where dbg has
read(addr, size) -> bytes and write(addr, data). The profile is searched once; persona memory is searched
256 KB at a time a few times a second only while a copy of the player is missing (the busy area
first), and a known copy is touched only when the frame changes or once a second.
"""
import os
import struct
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from brain import name_colors as NC       # noqa: E402

RAM_LO, RAM_HI = 0x08800000, 0x0A000000
HEAP_LO = 0x08E00000                     # personas live on the heap; the class template and the profile sit below
SLICE = 0x100000                         # profile search slice (done once)
SCAN = 0x40000                           # persona search slice: 256 KB, read at most a few times a second
HOT_LO = 0x09C00000                      # where the game put the player's personas in every room seen so far: searched first
SEARCH_GAP = 0.5                         # s between slices while a copy of the player is missing
IDLE_GAP = 2.0                           # s between slices before any copy was ever found (menus)
SETTLED_GAP = 5.0                        # s between slices when only one copy turned up in a whole sweep
ANIM_CHECK_GAP = 2.0                     # s between re-checks while animating (frames in between are writes only)
CHECK_GAP = 5.0                          # s between re-checks of known copies when the frame does not change
PROFILE_GAP = 5.0                        # s between profile searches until it is found
# FTB385 (switch tag_full_color): the game's clan tag formats, "[%s]" (lobby) and "[%s] %s"
# (scoreboard), as whole strings in the game's string table; changed in place to "%s]" / "%s] %s"
# so a tag can color its own "[" (every tag then brings it: name_colors.open_tag).
FORMATS = ((b"\0[%s]\0", b"\0%s]\0\0"), (b"\0[%s] %s\0", b"\0%s] %s\0\0"))
STRINGS_LO, STRINGS_HI = 0x08800000, 0x08E00000     # the game's code and string table
FORMAT_GAP = 3.0                         # s between checks of the changed formats (and the file the bots read)
FAST_GAP = 1.0                           # FTB387: s between whole-heap searches on process memory while a copy is missing
FAST_IDLE_GAP = 2.0                      # the same before any copy was ever found (menus)
FAST_SETTLED_GAP = 5.0                   # the same when a whole search found only one copy
FAST_CHUNK = 0x200000                    # read in 2 MB pieces (busy area first), so one missing page costs one piece only
NAME_OFF, CLAN_OFF = 0x0E, 0x2E
# FTB532 (switch name_soldier_anim): the in-game HUD name box (089a7c68) and scoreboards
# (089b05f8, 088ff8e0, 088fdf04) draw *(char **)(soldier + 0x10), a strdup copy made at spawn
# (08b045bc -> 0880f004), not PersonaState + 0x0E. Updating that buffer in place (never past its
# initial length, never touching the pointer itself) animates the name live in the match.
SOLDIER_KIND = 3
SOLDIER_NAME_OFF = 0x10
SOLDIER_SCAN_GAP = 2.0
TEAMS = (0, 0x40000001, 0x80000100)
# FTB514 (switch name_strict_persona): a real PersonaState as the game allocates it, proved on the
# rig: a heap block header u32 0x61 right before it, a real team (never 0), the blather object id
# (u16 at +0x0C, small, not 0) and name / tag fields that are zero after their end. A looser match
# took the profile's second name copy (team 0, empty tag) and a pointer table that once held the
# name; 48-byte writes there clobbered the profile and crashed the game.
STRICT_TEAMS = (0x40000001, 0x80000100)
HEAP_HEADER = 0x61
PROFILE_MARK = 0x2A                      # profile record: u32 0x2A, name at +4, the same name at +0x24
PROFILE_COPIES = (0x04, 0x24)

TEMPLATE = """# ===== Your name in FTB2 (FTB2-Bots) =====
# Save this file and the game picks it up in about a second, even mid-match.
#
# COLORS: {*0} = white   {*1} = red   {*2} = yellow   (the game has only these three)
# A color code colors everything after it, until the next code.
# Each code uses 4 of your letters: a name holds 31, a tag 15.
#
# CLAN TAG: the "tag:" line, without the [ ] brackets (the game adds them).
#   tag: !FXH!              plain white tag
#   tag: {*2}!FXH!          yellow tag
#   tag: {*1}!{*2}FXH{*1}!  red ! with yellow FXH
#   tag:                    no tag
# Several tag: lines = an animated tag (one frame each).
#
# NAME: every other line is a name. One line = a still name.
#   {*1}%(n)s                       all red
#   {*1}%(a)s{*2}%(b)s                 red then yellow
# Several name lines = an animation, played in order, one frame per line, looping:
#   {*1}%(n)s / {*2}%(n)s / {*0}%(n)s         color cycle (3 lines)
#   {*1}%(a)s{*2}%(b)s / {*2}%(a)s{*1}%(b)s       colors swap (2 lines)
#   {*1}%(t1)s / {*1}%(t2)s / ... / {*2}%(n)s    types itself out (one line per letter)
#
# fps: frames per second for animations (0.5 = slow, 2 = normal, 8 = fast).
# profile: on = chat and the scoreboard also use your colored name (first name line), from the
#          next room on. off = only the lobby, your name box and the scoreboard tag.
#          (Kill lines are drawn in one color by the game, for everybody.)
# Lines starting with # are notes and are ignored.

tag: {*2}!FXH!
fps: 2
profile: on
{*1}%(n)s
"""


def template(name):
    half = max(1, len(name) // 2)
    return TEMPLATE % {"n": name, "a": name[:half], "b": name[half:], "t1": name[:1], "t2": name[:2]}


def _switch(name):
    try:
        from brain import switches
        return name in switches.DEFAULTS and bool(switches.on(name))   # on() is True for unknown names
    except Exception:                    # noqa: BLE001
        return False


def _real_name(raw):
    """FTB507: a player name as the game stores it: valid UTF-8, printable, at least 3 letters or
    digits once color codes are removed, within the field."""
    if not raw or len(raw) > 31:
        return False
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        return False
    if any(ord(c) < 0x20 or ord(c) == 0x7F or c == "\ufffd" for c in text):
        return False
    return sum(1 for c in NC.strip(text) if c.isascii() and c.isalnum()) >= 3


def persona_ok(m, base):
    """FTB514: m[base:] is a live PersonaState (m[base - 4] is its heap header)."""
    if base < 4 or base + 0x40 > len(m):
        return False
    hdr, team = struct.unpack_from("<II", m, base - 4)
    blather = struct.unpack_from("<H", m, base + 0x0C)[0]
    if hdr != HEAP_HEADER or team not in STRICT_TEAMS or not 0 < blather < 0x1000:
        return False
    for off, size in ((NAME_OFF, 32), (CLAN_OFF, 16)):
        field = bytes(m[base + off:base + off + size])
        end = field.find(b"\0")
        if end < 0 or field[end:].strip(b"\0"):
            return False
    return True


def _cstr(b):
    return bytes(b).split(b"\0", 1)[0]


class MyName:
    switch = "my_name"

    def __init__(self, path):
        self.path = Path(path)
        self.mtime = None
        self.frames = None
        self.profile_on = False
        self.problems = []
        self.plain = None                # the profile name as the player typed it
        self.profile_at = None
        self.known = {}                  # persona address -> (name bytes, tag bytes) last written
        self.cursor = HOT_LO
        self.next_scan = self.next_check = self.next_profile = self.next_load = 0.0
        self.ever_found = False
        self.swept = 0
        self.last_frame = None
        self.started = time.time()
        self.profile_done = None
        self.history = (set(), set())    # every name / tag written this session (the file can change mid-room)
        self.formats = []                # FTB385: addresses of the tag formats changed ("" -> "%s]")
        self.next_format = 0.0
        self.tag_open = False
        self.profile_names = set()       # FTB392: both copies of the profile name as found
        self.strict = _switch("name_strict_persona")   # FTB514: exact PersonaState match, read before every write
        self.soldier = None              # FTB532: (body_ptr, name_ptr, cap) for the host's live soldier
        self.next_soldier_scan = 0.0
        self.last_soldier_name = None
        self.soldier_overflow = None     # (name_ptr, cap) already logged as too short for a frame
        self.misses = 0
        self.root = self.path.parent     # the package root (logs/plugin/tag-format.json for the bots)

    # ------------------------------------------------------------------ the name file
    def load(self):
        try:
            m = self.path.stat().st_mtime
        except OSError:
            if self.plain is None:
                return False
            self.path.write_text(template(self.bare().decode("utf-8", "replace")), encoding="utf-8")
            m = self.path.stat().st_mtime
        if m != self.mtime:
            text = self.path.read_text(encoding="utf-8", errors="replace")
            self.frames, self.problems = NC.parse(text)
            self.profile_on = any(l.strip().lower().replace(" ", "") in ("profile:on", "profile:yes")
                                  for l in text.splitlines())
            self.mtime = m
            self.profile_done = None
        return self.frames is not None

    def ours(self):
        """Every name / tag this feature may have written (to recognise its own work)."""
        names = {NC.fit(n, NC.NAME_BYTES) for n in self.frames.names} | {self.plain, self.bare()} | self.history[0] \
            | self.profile_names
        tags = {NC.fit(t, NC.TAG_BYTES) for t in self.frames.tags}
        tags = tags | {NC.open_tag(t) for t in tags} | {b""} | self.history[1]
        return names, tags

    def bare(self):
        """The profile name without codes (a name colored by 'profile: on' in an earlier session)."""
        return NC.strip(self.plain.decode("utf-8", "replace")).encode("utf-8")

    # ------------------------------------------------------------------ finding things
    def find_profile(self, dbg):
        """The profile record: u32 0x2A, the name at +4 and again at +0x24, searched where the
        game keeps it (HEAP_LO - 2 MB .. HEAP_LO) only. FTB392 (switch name_profile_fix): the two
        copies may differ by color codes (a name colored by 'profile: on' that the game saved).
        FTB507: each copy must be a real name (valid UTF-8 text, no control or 0xFF bytes, at least
        3 letters or digits): B3.12 on the player's PC took b'\\xff\\xff' / b'\\xff\\xff' in live
        memory for the profile 2 s after start, before the real one was loaded, and wrote over it.
        Until a real record turns up, nothing is written and the search runs again."""
        fix = _switch("name_profile_fix")
        mark = struct.pack("<I", PROFILE_MARK)
        wanted = self.file_names()
        for a in range(HEAP_LO - SLICE * 2, HEAP_LO, SLICE):
            m = dbg.read(a, SLICE + 0x44)
            i = m.find(mark)
            while 0 <= i < SLICE:
                n1, n2 = _cstr(m[i + 4:i + 0x24]), _cstr(m[i + 0x24:i + 0x44])
                if i % 4 == 0 and _real_name(n1) and _real_name(n2) and self.same_profile(n1, n2, fix, wanted):
                    plain = next((n for n in (n1, n2) if b"{*" not in n), None)
                    self.profile_at = a + i
                    self.plain = plain if plain is not None else NC.strip(n1.decode("utf-8")).encode("utf-8")
                    self.profile_names = {n1, n2}
                    self.say_status("profile found at 0x%08x: %r / %r" % (a + i, n1, n2))
                    return True
                i = m.find(mark, i + 1)
        self.misses += 1
        if self.misses in (3, 30, 300):
            self.say_status("profile record not found yet (%d searches)" % self.misses)
        return False

    @staticmethod
    def same_profile(n1, n2, fix, wanted):
        """The two copies name the same player: equal; or (FTB392) equal once color codes are
        removed; or one copy is a colored name from the player's own my-name.txt (what 'profile: on'
        writes) and the other his plain profile name."""
        if n1 == n2:
            return True
        if not fix:
            return False
        s1, s2 = NC.strip(n1.decode("utf-8")), NC.strip(n2.decode("utf-8"))
        if s1 == s2:
            return True
        return any(b"{*" in n and NC.strip(n.decode("utf-8")) in wanted and b"{*" not in o
                   for n, o in ((n1, n2), (n2, n1)))

    def file_names(self):
        """The names in my-name.txt as they read on screen (codes removed); empty without a file."""
        try:
            frames, _ = NC.parse(self.path.read_text(encoding="utf-8", errors="replace"))
            return {NC.strip(n) for n in frames.names if n}
        except OSError:
            return set()

    def say_status(self, text):
        """FTB392: one line about the feature in <root>/logs/plugin/my-name.log (finding things)."""
        try:
            p = self.root / "logs" / "plugin" / "my-name.log"
            p.parent.mkdir(parents=True, exist_ok=True)
            with open(p, "a", encoding="utf-8") as fh:
                fh.write("%s %s\n" % (time.strftime("%H:%M:%S"), text))
        except OSError:
            pass

    def scan(self, dbg):
        """Search the next 256 KB slice for the player's PersonaState copies."""
        a = self.cursor
        self.cursor = HEAP_LO if a + SCAN >= RAM_HI else a + SCAN
        self.search(a, dbg.read(a, min(SCAN + 0x40, RAM_HI - a)))

    def scan_all(self, dbg):
        """FTB387: the whole persona heap in one go (process memory only: reads there never stop
        the emulator). The busy area first; a piece that cannot be read is skipped."""
        starts = list(range(HOT_LO, RAM_HI, FAST_CHUNK)) + list(range(HEAP_LO, HOT_LO, FAST_CHUNK))
        for a in starts:
            try:
                m = dbg.read(a, min(FAST_CHUNK + 0x40, RAM_HI - a))
            except Exception as e:        # noqa: BLE001  the memory went away: the host reconnects
                if type(e).__name__ == "MemoryGone":
                    raise
                continue
            self.search(a, m)
            if len(self.known) >= 2:
                return

    def search(self, a, m):
        names, tags = self.ours()
        for nm in names:
            pat = b"\0" + nm + b"\0"
            i = m.find(pat)
            while i >= 0:
                base = i + 1 - NAME_OFF
                if 0 <= base and base + 0x40 <= len(m) and base % 2 == 0:
                    team = struct.unpack_from("<I", m, base)[0]
                    if self.strict and not persona_ok(m, base):
                        pass
                    elif team in TEAMS and _cstr(m[base + CLAN_OFF:base + CLAN_OFF + 16]) in tags:
                        if a + base not in self.known:
                            self.known[a + base] = (None, None)
                            self.swept = 0
                        self.ever_found = True
                i = m.find(pat, i + 1)

    # ------------------------------------------------------------------ writing
    def write_personas(self, dbg, name, tag):
        """Check every known copy with as few debugger calls as possible (each call holds the
        emulator for a moment): one read over all copies when they sit close together, then one
        write of name and tag together (they are next to each other) for each copy that differs."""
        want = name.ljust(32, b"\0") + tag.ljust(16, b"\0")
        if self.strict:
            return self.write_strict(dbg, name, tag, want)
        addrs = sorted(self.known)
        span = addrs[-1] - addrs[0] + 0x40
        blocks = [(addrs[0], dbg.read(addrs[0], span))] if span <= 0x400 else [(x, dbg.read(x, 0x40)) for x in addrs]
        names, tags = self.ours()
        for addr in addrs:
            base, mem = next((b, m) for b, m in blocks if b <= addr < b + len(m))
            cur = mem[addr - base:addr - base + 0x40]
            if len(cur) < 0x40 or struct.unpack_from("<I", cur, 0)[0] not in TEAMS \
                    or _cstr(cur[NAME_OFF:NAME_OFF + 32]) not in names or _cstr(cur[CLAN_OFF:CLAN_OFF + 16]) not in tags:
                self.known.pop(addr, None)   # the game reused this memory: not ours any more
                continue
            if cur[NAME_OFF:NAME_OFF + 48] != want:
                dbg.write(addr + NAME_OFF, want)
            self.known[addr] = (name, tag)
        self.history[0].add(name)
        self.history[1].add(tag)

    def write_strict(self, dbg, name, tag, want):
        """FTB514: every write follows a fresh read of that copy, header included, and only a copy
        that is still a PersonaState carrying one of our names is written (no blind writes)."""
        names, tags = self.ours()
        addrs = sorted(self.known)
        span = addrs[-1] - addrs[0] + 0x44
        blocks = [(addrs[0] - 4, dbg.read(addrs[0] - 4, span))] if span <= 0x400 \
            else [(x - 4, dbg.read(x - 4, 0x44)) for x in addrs]
        for addr in addrs:
            base, mem = next((b, m) for b, m in blocks if b <= addr - 4 < b + len(m))
            cur = mem[addr - 4 - base:addr - 4 - base + 0x44]
            if not persona_ok(cur, 4) or _cstr(cur[4 + NAME_OFF:4 + NAME_OFF + 32]) not in names \
                    or _cstr(cur[4 + CLAN_OFF:4 + CLAN_OFF + 16]) not in tags:
                self.known.pop(addr, None)   # the game reused this memory: not ours any more
                continue
            if cur[4 + NAME_OFF:4 + NAME_OFF + 48] != want:
                dbg.write(addr + NAME_OFF, want)
            self.known[addr] = (name, tag)
        self.history[0].add(name)
        self.history[1].add(tag)

    def open_formats(self, dbg, now):
        """FTB385: change the tag formats (once per game start) and keep the bots' file fresh.
        Each site is read back before a write: only an exact "[%s]" / "[%s] %s" is changed."""
        if now < self.next_format:
            return
        self.next_format = now + FORMAT_GAP
        ok = bool(self.formats)
        for addr, want in self.formats:
            if dbg.read(addr, len(want)) != want:
                ok = False
        if not ok:
            self.formats = []
            m = dbg.read(STRINGS_LO, STRINGS_HI - STRINGS_LO)
            for old, new in FORMATS:
                for pat in (old, new):
                    i = m.find(pat)
                    while i >= 0:
                        if pat == old:
                            dbg.write(STRINGS_LO + i, new)
                        self.formats.append((STRINGS_LO + i, new))
                        i = m.find(pat, i + 1)
            ok = bool(self.formats)
        self.tag_open = ok
        self.say_formats(ok, now)

    def say_formats(self, ok, now):
        """<root>/logs/plugin/tag-format.json for the bots (net/runner/tag_format.py reads it)."""
        p = self.root / "logs" / "plugin" / "tag-format.json"
        try:
            p.parent.mkdir(parents=True, exist_ok=True)
            tmp = p.with_suffix(".tmp")
            tmp.write_text('{"t": %.1f, "open": %s}' % (now, "true" if ok else "false"), encoding="utf-8")
            os.replace(tmp, p)
        except OSError:
            pass

    @staticmethod
    def fast(dbg):
        """True on the package PPSSPP's process memory (plugin/procmem.py), where a read costs the
        game nothing; the debugger halts the emulator per call and keeps the slow search."""
        if not _switch("name_fast_find"):
            return False
        return getattr(type(dbg), "__module__", "").endswith("procmem") or bool(getattr(dbg, "free_reads", False))

    def find_soldier_name(self, dbg):
        """FTB532: locate the host soldier's (object 4, kind 3) strdup name buffer at +0x10."""
        from plugin import soldiers
        names = self.ours()[0]
        try:
            ptrs = soldiers.body_pointers(dbg)
        except Exception as e:           # noqa: BLE001
            if type(e).__name__ == "MemoryGone":
                raise
            return False
        for p in ptrs:
            try:
                hdr = dbg.read(p, 0x14)
                if len(hdr) < 0x14:
                    continue
                obj, _, _, kind, name_ptr = struct.unpack_from("<5I", hdr, 0)
                if obj != soldiers.HOST_OBJECT or kind != SOLDIER_KIND:
                    continue
                if not (RAM_LO <= name_ptr < RAM_HI - 32):
                    continue
                cur = _cstr(dbg.read(name_ptr, 32))
            except Exception as e:       # noqa: BLE001
                if type(e).__name__ == "MemoryGone":
                    raise
                continue
            if cur in names:
                self.soldier = (p, name_ptr, len(cur))
                self.say_status("soldier name at 0x%08x (body 0x%08x, cap %d): %r" % (name_ptr, p, len(cur), cur))
                return True
        return False

    def write_soldier_name(self, dbg, name):
        """FTB532: update the host soldier's name buffer in place after a fresh check, never past cap."""
        if self.soldier is None:
            return False
        from plugin import soldiers
        body_ptr, name_ptr, cap = self.soldier
        try:
            hdr = dbg.read(body_ptr, 0x14)
            if len(hdr) < 0x14:
                self.soldier = self.last_soldier_name = None
                return False
            obj, _, _, kind, cur_ptr = struct.unpack_from("<5I", hdr, 0)
            if obj != soldiers.HOST_OBJECT or kind != SOLDIER_KIND or cur_ptr != name_ptr:
                self.soldier = self.last_soldier_name = None
                return False
            cur = _cstr(dbg.read(name_ptr, min(32, cap + 1)))
        except Exception as e:           # noqa: BLE001
            if type(e).__name__ == "MemoryGone":
                raise
            self.soldier = self.last_soldier_name = None
            return False
        if cur not in self.ours()[0]:
            self.soldier = self.last_soldier_name = None
            return False
        if len(name) > cap:
            if self.soldier_overflow != (name_ptr, cap):
                self.soldier_overflow = (name_ptr, cap)
                self.say_status("soldier name frame too long (%d > cap %d), skipped" % (len(name), cap))
            self.last_soldier_name = name
            return False
        if cur != name:
            dbg.write(name_ptr, name + b"\0")
        self.history[0].add(name)
        self.last_soldier_name = name
        return True

    def write_profile(self, dbg, name):
        if self.profile_at is None or self.profile_done == name:
            return
        for off in PROFILE_COPIES:
            cur = _cstr(dbg.read(self.profile_at + off, 32))
            if cur in self.ours()[0]:
                dbg.write(self.profile_at + off, name.ljust(32, b"\0"))
        self.profile_done = name

    def tick(self, dbg, now=None):
        """Cheap by design (the game runs while the debugger reads): the profile is searched once,
        persona memory 256 KB at a time only while a copy is missing (none at all once both copies
        are known: a room that ends shows as a failed check, which starts the search again), and
        known copies cost one read every 5 s (2 s while animating) plus one write per copy and frame.
        A still name in a room: about 0.2 debugger calls a second; an animation: one write per copy
        per frame plus a check every 2 s (2 fps, two copies: about 4.5 a second)."""
        now = time.time() if now is None else now
        if self.plain is None:
            if now < self.next_profile:
                return
            self.next_profile = now + PROFILE_GAP
            if not self.find_profile(dbg):
                return
        if now >= self.next_load or self.frames is None:
            self.next_load = now + 1.0
            if not self.load():
                return
        frame = self.frames.frame(now - self.started)
        if _switch("tag_full_color") and self.fast(dbg):  # process memory only (a 6 MB search)
            self.open_formats(dbg, now)
            if self.tag_open and frame[1]:
                frame = (frame[0], NC.open_tag(frame[1]))
        if self.known and now >= self.next_check:
            self.next_check = now + (ANIM_CHECK_GAP if self.frames.animated else CHECK_GAP)
            self.write_personas(dbg, *frame)     # one read over the copies, then a write where needed
            self.last_frame = frame
        elif self.known and frame != self.last_frame and self.strict:
            self.write_personas(dbg, *frame)     # FTB514: a frame change is checked before it is written
            self.last_frame = frame
        elif self.known and frame != self.last_frame:
            want = frame[0].ljust(32, b"\0") + frame[1].ljust(16, b"\0")
            for addr in self.known:              # a frame change between checks: writes only
                dbg.write(addr + NAME_OFF, want)
                self.known[addr] = frame
            self.history[0].add(frame[0])
            self.history[1].add(frame[1])
            self.last_frame = frame
        if len(self.known) < 2 and now >= self.next_scan and self.fast(dbg):
            before = len(self.known)
            self.scan_all(dbg)
            gap = FAST_GAP if self.ever_found else FAST_IDLE_GAP
            if len(self.known) == 1:
                gap = FAST_SETTLED_GAP       # one copy only after a whole search: look now and then
            self.next_scan = now + gap
            if len(self.known) > before:
                self.next_check = 0.0
        elif len(self.known) < 2 and now >= self.next_scan:
            before = len(self.known)
            self.scan(dbg)
            self.swept += SCAN
            gap = SEARCH_GAP if self.ever_found else IDLE_GAP
            if self.known and self.swept >= RAM_HI - HEAP_LO:
                gap = SETTLED_GAP            # one copy only, after a whole sweep: look now and then
            self.next_scan = now + gap
            if len(self.known) > before:
                self.next_check = 0.0        # a copy just found is checked and named on the next tick
        if _switch("name_soldier_anim") and (self.frames.animated or self.fast(dbg)):
            if self.soldier is None and now >= self.next_soldier_scan:
                self.next_soldier_scan = now + SOLDIER_SCAN_GAP
                if self.find_soldier_name(dbg):
                    self.write_soldier_name(dbg, frame[0])
            elif self.soldier is not None and (frame[0] != self.last_soldier_name or now >= self.next_soldier_scan):
                self.next_soldier_scan = now + (ANIM_CHECK_GAP if self.frames.animated else CHECK_GAP)
                self.write_soldier_name(dbg, frame[0])
        if self.profile_on:
            self.write_profile(dbg, NC.fit(self.frames.names[0], NC.NAME_BYTES))
        elif self.profile_done is not None:
            self.write_profile(dbg, self.bare())  # switched off in the file: the plain name goes back
            self.profile_done = None


class DbgAdapter:
    """read/write over net/rig/ppsspp_dbg.Dbg (PPSSPP's WebSocket debugger, memory.read / memory.write)."""

    def __init__(self, dbg):
        self.dbg = dbg

    def read(self, addr, size):
        return self.dbg.read(addr, size)

    def write(self, addr, data):
        import base64
        self.dbg.call("memory.write", address=addr, base64=base64.b64encode(bytes(data)).decode())


def main():
    import argparse
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "net" / "rig"))
    from ppsspp_dbg import Dbg
    ap = argparse.ArgumentParser(description="the player's colored / animated name (FTB353)")
    ap.add_argument("--port", type=int, required=True)
    ap.add_argument("--file", default="my-name.txt")
    ap.add_argument("--seconds", type=float, default=0)
    a = ap.parse_args()
    feat, dbg = MyName(a.file), None
    end = time.time() + a.seconds if a.seconds else None
    while end is None or time.time() < end:
        try:
            if dbg is None:
                dbg = DbgAdapter(Dbg(a.port, timeout=3))
            feat.tick(dbg)
        except Exception as e:           # noqa: BLE001  a memory hiccup never ends the feature
            print("my_name: %s (reconnecting)" % e, flush=True)
            try:
                dbg.dbg.close()
            except Exception:            # noqa: BLE001
                pass
            dbg = None                   # a connection made before a world load goes stale: a new one
            time.sleep(2)
        time.sleep(0.1)


if __name__ == "__main__":
    main()
