"""What a fleet in one process can share to cost less CPU than 15 separate bots.

Profile of 15 bots (2026-11-16, mock host, 27 s of work in 80 s): line of sight casts 21 %,
parsing every other bot's broadcasts 22 %, wire log writes 10 %, sockets 9 %, paths 10 %.
Three things are shared here, none of which changes what goes on the wire:

  * SharedSight: one line of sight answer per pair of places for a short time. Bot A looking
    at B and B looking at A ask the same question (the mesh test is symmetric), and each bot
    asks again every tick. Endpoints are rounded to 0.5 m (0.25 m in height) and an answer
    is kept for SIGHT_TTL seconds.
  * parse cache: a broadcast datagram reaches every bot in the process; it is parsed once and
    the parsed frame and messages are handed to the others (read-only by convention: nothing
    in Link.feed or the bots' on_message changes a parsed message).
  * LazyLog: the wire log file is flushed by the manager every couple of seconds instead of
    after every datagram.
"""

import time

SIGHT_TTL = 0.35
PARSE_CACHE_MAX = 4096


class SharedSight:
    """Proxy for a bot's world (MapQuery): line_of_sight answered from a fleet-wide cache."""

    def __init__(self, world, cache):
        self._world = world
        self._cache = cache

    def __getattr__(self, name):
        return getattr(self._world, name)

    def line_of_sight(self, a, b):
        ka = (round(a.x * 2), round(a.y * 2), round(a.z * 4))
        kb = (round(b.x * 2), round(b.y * 2), round(b.z * 4))
        key = (ka, kb) if ka <= kb else (kb, ka)
        cache = self._cache
        now = time.monotonic()
        if now - cache.born > SIGHT_TTL:
            cache.clear(now)
        hit = cache.data.get(key)
        if hit is not None:
            cache.hits += 1
            return hit
        cache.misses += 1
        value = bool(self._world.line_of_sight(a, b))
        cache.data[key] = value
        return value


class SightCache:
    def __init__(self):
        self.data = {}
        self.born = time.monotonic()
        self.hits = self.misses = 0

    def clear(self, now):
        self.data = {}
        self.born = now


def _memo(fn, store):
    def cached(data):
        hit = store.get(data)
        if hit is None:
            if len(store) >= PARSE_CACHE_MAX:
                store.clear()
            hit = store[data] = fn(data)
        return hit
    cached.__wrapped__ = fn
    return cached


def install_parse_cache():
    """Make Link.feed reuse parsed frames and messages across the bots of this process.
    Errors are not cached (the parser raises again for the next receiver). Idempotent."""
    from ftb2proto import link as L
    if getattr(L.parse_frame, "__wrapped__", None) is None:
        L.parse_frame = _memo(L.parse_frame, {})
    if getattr(L.parse_messages, "__wrapped__", None) is None:
        L.parse_messages = _memo(L.parse_messages, {})


class LazyLog:
    """File wrapper whose flush() does nothing; the manager calls sync() now and then."""

    def __init__(self, f):
        self._f = f

    def write(self, text):
        return self._f.write(text)

    def flush(self):
        pass

    def sync(self):
        try:
            self._f.flush()
        except (OSError, ValueError):
            pass

    def close(self):
        self._f.close()


class CappedLog(LazyLog):
    """A bot's wire log that cannot grow without end: when the file passes `cap_bytes` it is
    renamed to <name>.1 (replacing the previous one) and a new file starts, so a bot never
    holds more than twice the cap on disk. notes_only keeps just the bot's own notes (deaths,
    kills, stats, brain events) and drops the datagrams."""

    def __init__(self, f, path, cap_bytes, notes_only=False):
        super().__init__(f)
        self._path = path
        self._cap = int(cap_bytes)
        self._notes_only = notes_only
        self._size = 0
        self.rotations = 0

    def write(self, text):
        if self._notes_only and '"ev": "note"' not in text and '"ev": "start"' not in text:
            return 0
        self._size += len(text)
        n = self._f.write(text)
        if self._cap and self._size >= self._cap:
            self.rotate()
        return n

    def rotate(self):
        try:
            self._f.close()
            old = self._path.with_name(self._path.name + ".1")
            if old.exists():
                old.unlink()
            self._path.rename(old)
        except OSError:
            pass
        try:
            self._f = open(self._path, "a", encoding="utf-8")
        except OSError:
            self._f = open(self._path.with_name(self._path.name + ".new"), "a", encoding="utf-8")
        self._size = 0
        self.rotations += 1


class SplitLog(LazyLog):
    """Two files per bot: the raw wire log, size-capped and rotated (CappedLog), and beside it
    every note the bot writes (deaths, kills, stats, brain events, the once-a-second position
    line), uncapped, so a whole session can be scored however long it runs."""

    def __init__(self, raw, notes_file):
        super().__init__(notes_file)
        self._raw = raw

    def write(self, text):
        self._raw.write(text)
        if '"ev": "note"' in text or '"ev": "start"' in text:
            return self._f.write(text)
        return 0

    def sync(self):
        self._raw.sync()
        super().sync()

    def close(self):
        self._raw.close()
        super().close()
