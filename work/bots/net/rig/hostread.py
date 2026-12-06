"""Safe, light reads of a running host for the audit watchers (feed_watch, state_watch).

Run-20261116-082926: the host's debugger stopped answering at match start with two watchers
polling fast (feed 4 KB every 0.15 s, state many small reads up to 10 a second and an 8 MB heap
scan every 20 s) on top of the manager's screen reads, and both watchers wrote all-zero audits.

HostReader:
- every call has a short timeout (READ_TIMEOUT);
- 3 failed calls in a row: no reads for BACKOFF_S, then one try; after 3 such rounds it stops
  for the run (gave_up) and the watcher reports "no host data" instead of counts;
- read_many() merges nearby ranges into a few span reads (one request per span), so a tick of
  the state watcher is a handful of requests, not dozens;
- counts requests and bytes, for the read budget.

FleetEvents: the cue for a short burst of faster reads, taken from the fleet's own bot logs (a
"death sent" or "killed by" note just written), so nothing has to poll fast to notice a death.
"""
import glob
import os
import time

READ_TIMEOUT = 2.0
FAILS_PER_ROUND = 3
BACKOFF_S = 30.0
ROUNDS_TO_GIVE_UP = 3
SPAN_GAP = 0x8000          # ranges closer than this are read as one span (fewer requests, a few KB more)
SPAN_MAX = 0x40000         # never more than 256 KB in one request


class HostUnavailable(Exception):
    pass


class HostReader:
    def __init__(self, port, clock=time.time, connect=None):
        self.port = port
        self.clock = clock
        self._connect = connect
        self.d = None
        self.fails = 0
        self.rounds = 0
        self.pause_until = 0.0
        self.gave_up = False
        self.requests = 0
        self.bytes = 0
        self.ok_reads = 0
        self.last_error = None                # type name of the last failure (None after an answer)
        self.log = []                         # (time, what) for the report

    # -- connection and failure policy ---------------------------------------------------
    def _dbg(self):
        if self.d is None:
            if self._connect is not None:
                self.d = self._connect(self.port)
            else:
                from ppsspp_dbg import Dbg
                self.d = Dbg(self.port)       # socket timeout 10 s; each call waits READ_TIMEOUT
        return self.d

    def available(self):
        return not self.gave_up and self.clock() >= self.pause_until

    def _failed(self, why):
        self.last_error = why
        self.fails += 1
        if self.fails >= FAILS_PER_ROUND:
            self.fails = 0
            self.rounds += 1
            if self.rounds >= ROUNDS_TO_GIVE_UP:
                self.gave_up = True
                self.log.append((self.clock(), "gave up after %d silent rounds (%s)" % (self.rounds, why)))
            else:
                self.pause_until = self.clock() + BACKOFF_S
                self.log.append((self.clock(), "debugger silent (%s): no reads for %.0f s" % (why, BACKOFF_S)))
            try:
                if self.d is not None:
                    self.d.close()
            except Exception:
                pass
            self.d = None

    def call(self, event, **params):
        if not self.available():
            raise HostUnavailable("backing off" if not self.gave_up else "gave up")
        try:
            r = self._dbg().call(event, timeout=READ_TIMEOUT, **params)
        except Exception as e:                 # timeout, closed socket, refused connection
            self._failed(type(e).__name__)
            raise HostUnavailable(type(e).__name__)
        self.requests += 1
        self.fails = 0
        self.last_error = None
        return r

    def paused(self):
        return bool(self.call("cpu.status").get("stepping"))

    def read(self, addr, size):
        import base64
        out = b""
        while size > 0:
            n = min(size, SPAN_MAX)
            out += base64.b64decode(self.call("memory.read", address=addr, size=n)["base64"])
            addr, size = addr + n, size - n
        self.bytes += len(out)
        self.ok_reads += 1
        return out

    def read_many(self, ranges):
        """{addr: bytes} for every (addr, size), read as a few merged spans."""
        spans = merge_ranges(ranges)
        got = {}
        for lo, hi in spans:
            raw = self.read(lo, hi - lo)
            got[(lo, hi)] = raw
        out = {}
        for a, n in ranges:
            for (lo, hi), raw in got.items():
                if lo <= a and a + n <= hi:
                    out[a] = raw[a - lo:a - lo + n]
                    break
        return out

    def close(self):
        try:
            if self.d is not None:
                self.d.close()
        except Exception:
            pass
        self.d = None

    def report(self):
        return {"requests": self.requests, "bytes": self.bytes, "silent_rounds": self.rounds,
                "gave_up": self.gave_up, "events": [(round(t, 1), w) for t, w in self.log]}


def merge_ranges(ranges, gap=SPAN_GAP, cap=SPAN_MAX):
    """Sorted (lo, hi) spans covering every (addr, size): ranges closer than gap share a span,
    no span over cap bytes (a range longer than cap gets a span of its own)."""
    spans = []
    for a, n in sorted(ranges):
        if spans and a - spans[-1][1] <= gap and max(spans[-1][1], a + n) - spans[-1][0] <= cap:
            spans[-1][1] = max(spans[-1][1], a + n)
        else:
            spans.append([a, a + n])
    return [tuple(s) for s in spans]


def fleet_gone(run, quiet_s=20.0):
    """The fleet has stopped writing (no bot log grew in the last quiet_s): a host that stops
    answering then has simply closed at the end of the run."""
    newest = max((os.path.getmtime(p) for p in glob.glob(os.path.join(run or "", "bot-*.jsonl"))), default=0)
    return time.time() - newest > quiet_s


def host_closed(host, run):
    """Reads worked earlier and now the connection is refused or dropped (PPSSPP closed; a
    choked debugger times out instead), or it is silent and the fleet is done. The manager gives
    the watchers 20 s after closing the host to write their audits."""
    if host.ok_reads == 0:
        return False
    if host.last_error is not None and host.last_error not in ("TimeoutError", "RuntimeError"):
        return True
    return not host.available() and fleet_gone(run)


class FleetEvents:
    """New "death sent" / "killed by" notes in the run's bot logs since the last look, read from
    each file's end (only the bytes added since)."""

    KEYS = (b'"death sent', b'"killed by', b'"kill credited')

    def __init__(self, run):
        self.run = run
        self.pos = {}
        self.kills = []                       # wall times a death was noted (for the overflow rule)

    def poll(self):
        n = 0
        if not self.run or not os.path.isdir(self.run):
            return 0
        now = time.time()
        for p in glob.glob(os.path.join(self.run, "bot-*.jsonl")):
            try:
                size = os.path.getsize(p)
            except OSError:
                continue
            start = self.pos.get(p)
            if start is None:
                self.pos[p] = size              # only what happens from now on
                continue
            if size <= start:
                continue
            with open(p, "rb") as f:
                f.seek(start)
                chunk = f.read(size - start)
            cut = chunk.rfind(b"\n") + 1
            self.pos[p] = start + cut
            for line in chunk[:cut].splitlines():
                if b'"note"' in line and any(k in line for k in self.KEYS[:1]):
                    n += 1
                    self.kills.append(now)
        return n
