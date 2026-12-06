"""Score how smoothly the bots' soldiers move on the other screen, from the bot logs alone.

  python motion_audit.py <run folder> [<run folder> ...] [--out file.json] [--stall 0.15]

Read-only: it reads bot-NN.jsonl (and the rotated bot-NN.jsonl.1 before it) and prints a summary;
--out writes the same numbers as JSON (to the scratch folder or a dev tree, never the main tree).

The other game moves a remote soldier from its sticks between position updates and corrects to
each position when it arrives. So this replays each bot's own updates through the pad model
(runner/motion_out.py) and measures, per position update, how far the model had drifted from the
position sent: that drift is the size of the pull the other screen makes. Counted per bot-minute:

- stalls: moments when the whole bot process wrote nothing and then a backlog arrived at once
  (the loop was late for every bot at the same time), with what was going on around them;
- send gaps while the sticks were pushed (p50 / p95 / max), late gaps split into stalls and the rest;
- bursts (two position updates closer than 50 ms) and speed spikes (over 70 units/s between updates);
- pulls: updates where the model was more than 5 units (0.5 m) off, split by cause: a stall, a
  wall (blocked or sliding while the sticks say run), a turn, a stick change, the rest;
- the pad: changes of direction, reversals of an axis, pushes shorter than 0.15 s, thrash
  seconds (5 or more changes of direction in one second) and how far the soldier got in them,
  and line flips (a stick change that swings the soldier's line in the world by more than 60
  degrees, at once or after a release under 0.3 s: the heading does not count, only the pad);
- stick changes and stick pulses shorter than 0.15 s; the turn stick left on after a turn ended.

The human player's soldier, as the bots received it, goes through the same model as a yardstick:
what a real client's stream scores, and how well the pad model fits the real game.
"""
import argparse
import collections
import glob
import json
import math
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
from ftb2proto.frames import parse_frame, FrameError  # noqa: E402
from ftb2proto.messages import parse_messages  # noqa: E402
from runner import coords  # noqa: E402
from runner import motion_out as MO  # noqa: E402

BROADCAST = "ffffffffffff"
STATE_STANCE = {2: "stand", 1: "crouch", 3: "prone", 37: "crouch", 38: "prone"}
PULL_UNITS = 5.0        # a model drift this large at a position update counts as a pull
SPIKE_SPEED = 70.0      # units/s between two position updates
BURST_S = 0.05
LATE_GAP_S = 0.2
RESPAWN_JUMP = 150.0    # a step this long is a respawn, not movement
PULSE_S = 0.15
THRASH_CHANGES = 5      # this many changes of pad direction within one second is thrashing
FLIP_DEG = 60.0         # a stick change that swings the soldier's line in the world by more than this
FLIP_WITHIN_S = 0.3     # ... straight away or after a release shorter than this is a flip
TURN_STALE_S = 0.3


def pct(values, p):
    if not values:
        return None
    s = sorted(values)
    return s[min(len(s) - 1, int(len(s) * p))]


def r3(v):
    return None if v is None else round(v, 3)


class Track:
    """One soldier's updates replayed through the pad model: an interval per position update.

    The real client sends x and z on their own, each when it changed enough, so the model keeps
    one drift per axis and an update scores only the axes it carries."""

    def __init__(self):
        self.xz = [None, None]
        self.axis_ok = [False, False]
        self.pred = [0.0, 0.0]           # model movement per axis since that axis was last sent
        self.pos_t = None
        self.head = None
        self.sticks = (0, 0)
        self.turn = 0
        self.head_t = None
        self.stance = "stand"
        self.t = None
        self.push_s = 0.0
        self.changes = 0
        self.head0 = None
        self.intervals = []
        self.moving_s = 0.0
        self.stick_changes = 0
        self.dir_changes = 0
        self.reversals = 0
        self.dir_log = []                # (t, direction) at every direction change
        self.pos_log = []                # (t, x, z) at every position update
        self.model = MO.PadModel()       # the other screen's soldier
        self.flips = 0                   # the pad swung the soldier's line by more than FLIP_DEG
        self.flip_log = []
        self.push_dir = None             # where the pad last pointed in the world, and when
        self.push_dir_t = None
        self.stick_t = None
        self.dir_t = None
        self.pulses = 0
        self.turn_stale = 0
        self.turn_stale_s = 0.0
        self.first_t = self.last_t = None

    @staticmethod
    def direction(pair):
        """Which way the pad points: (-1/0/1 forward, -1/0/1 left); small values count as released."""
        return ((pair[0] > 20) - (pair[0] < -20), (pair[1] > 20) - (pair[1] < -20))

    def advance(self, t):
        if self.t is not None and t > self.t:
            dt = t - self.t
            if self.sticks != (0, 0):
                self.push_s += dt
                self.moving_s += dt
            if self.head is not None:
                mx, mz = self.model.advance(dt, self.sticks[0], self.sticks[1], coords.heading_to_yaw(self.head), self.stance)
                self.pred[0] += mx
                self.pred[1] += mz
        if self.first_t is None:
            self.first_t = t
        self.t = self.last_t = t

    def update(self, t, fields, respawn=False):
        """fields: {index: value} of one FieldUpdate on this soldier at log time t."""
        self.advance(t)
        if 36 in fields:
            try:
                st = STATE_STANCE.get(bytes(fields[36])[0])
            except (TypeError, ValueError, IndexError):
                st = None
            if st:
                self.stance = st
        if 11 in fields:
            if self.turn and self.head_t is not None and t - self.head_t > TURN_STALE_S:
                self.turn_stale += 1
                self.turn_stale_s += t - self.head_t - TURN_STALE_S
            self.head = fields[11]
            self.head_t = t
        if 19 in fields:
            self.turn = fields[19]
            self.head_t = t
        if 18 in fields or 20 in fields:
            new = (fields.get(18, self.sticks[0]), fields.get(20, self.sticks[1]))
            if new != self.sticks:
                if self.stick_t is not None and self.sticks != (0, 0) and t - self.stick_t < PULSE_S:
                    self.pulses += 1
                d0, d1 = self.direction(self.sticks), self.direction(new)
                if d0 != d1:
                    self.dir_changes += 1
                    if d0[0] * d1[0] < 0 or d0[1] * d1[1] < 0:
                        self.reversals += 1
                    self.dir_log.append((t, d1))
                    self.dir_t = t
                if self.head is not None:
                    yaw = coords.heading_to_yaw(self.head)
                    before = MO.pad_direction(self.sticks[0], self.sticks[1], yaw)
                    after = MO.pad_direction(new[0], new[1], yaw)
                    if before is not None:
                        self.push_dir, self.push_dir_t = before, t
                    if after is not None and self.push_dir is not None and t - self.push_dir_t < FLIP_WITHIN_S:
                        dot = max(-1.0, min(1.0, after[0] * self.push_dir[0] + after[1] * self.push_dir[1]))
                        if math.degrees(math.acos(dot)) > FLIP_DEG:
                            self.flips += 1
                            self.flip_log.append(t)
                self.sticks = new
                self.stick_t = t
                self.changes += 1
                self.stick_changes += 1
        if 0 in fields or 2 in fields:
            same = bool(self.intervals) and abs(self.intervals[-1]["t1"] - t) < 0.001 and self.pos_t is not None and abs(self.pos_t - t) < 0.001
            rec = self.intervals[-1] if same else None
            for k, a in ((0, 0), (2, 1)):
                if k not in fields:
                    continue
                v = float(fields[k])
                if self.xz[a] is not None and self.axis_ok[a] and not respawn:
                    if rec is None:
                        turn = 0.0
                        if self.head0 is not None and self.head is not None:
                            turn = abs(((self.head - self.head0 + 32768) % 65536 - 32768) * 360.0 / 65536.0)
                        rec = {"t0": self.pos_t, "t1": t, "gap": t - self.pos_t, "push": self.push_s, "changes": self.changes,
                               "turn": turn, "stance": self.stance, "a": [0.0, 0.0], "p": [0.0, 0.0]}
                        self.intervals.append(rec)
                    rec["a"][a] = v - self.xz[a]
                    rec["p"][a] = self.pred[a]
                self.xz[a] = v
                self.pred[a] = 0.0
                self.axis_ok[a] = self.head is not None
            if rec is not None:
                ax, az = rec["a"]
                px, pz = rec["p"]
                rec["dist"] = math.hypot(ax, az)
                rec["pred"] = math.hypot(px, pz)
                rec["err"] = math.hypot(px - ax, pz - az)
                rec["ahead"] = rec["pred"] - (ax * px + az * pz) / rec["pred"] if rec["pred"] > 1e-6 else -rec["dist"]
            if self.xz[0] is not None and self.xz[1] is not None:
                self.pos_log.append((t, self.xz[0], self.xz[1]))
            if not same:
                self.push_s = 0.0
                self.changes = 0
                self.head0 = self.head
            self.pos_t = t


def soldier_fields(data, own=None):
    """(reliable?, [(obj, fields, full)]) for the class-0 (soldier) updates in one datagram."""
    try:
        f = parse_frame(data)
    except FrameError:
        return False, []
    out = []
    if f.channel == "unreliable":
        payloads = [f.payload]
    else:
        payloads = [b.payload for b in (f.blocks or [])]
    for p in payloads:
        if not p or p[:1] == bytes(1):
            continue
        try:
            msgs = parse_messages(p)
        except Exception:
            continue
        for m in msgs:
            d = m.decoded
            if m.name in ("FieldUpdate", "ObjectUpdate") and d is not None and getattr(d, "cls", None) == 0:
                if own is None or d.obj == own:
                    out.append((d.obj, dict(d.fields), m.name == "ObjectUpdate"))
    return f.channel != "unreliable", out


def log_files(path):
    """The rotated part first, then the current file."""
    return [p for p in (path + ".1", path) if os.path.isfile(p)]


def _t(line):
    # every line starts {"t": 852.0328, "ev": ...
    try:
        return float(line[6:line.index(",", 6)])
    except ValueError:
        return None


def _field(line, key):
    k = '"%s": "' % key
    i = line.find(k)
    if i < 0:
        return None
    j = line.find('"', i + len(k))
    return line[i + len(k):j]


def read_bot(path, stall_s):
    """One pass over a bot's log: its own soldier track, the quiet gaps, notes, who it heard."""
    track = Track()
    notes = []
    gaps = []                     # [t0, t1, backlog]
    smacs = collections.Counter()
    sample = {}                   # datagram text -> t, a thin sample for lining up the bots' clocks
    polls = []                    # spacing of the loop's passes (distinct write instants)
    rotations = []
    prev = None
    pending = None
    lines = 0
    first = last = None
    rel_to = None
    seal = None
    for fi, fp in enumerate(log_files(path)):
        with open(fp, encoding="utf-8") as fh:
            for line in fh:
                t = _t(line)
                if t is None or t <= 0:
                    continue
                lines += 1
                if first is None:
                    first = t
                last = t
                if prev is not None:
                    d = t - prev
                    if d > 0.004:
                        polls.append(d)
                    if d >= stall_s:
                        pending = [prev, t, 0]
                        gaps.append(pending)
                if pending is not None:
                    if t - pending[1] <= 0.005:
                        pending[2] += 1
                    else:
                        pending = None
                prev = t
                if '"ev": "recv.ret"' in line:
                    mac = _field(line, "smac")
                    smacs[mac] += 1
                    data = _field(line, "data")
                    if data and len(data) >= 40 and (hash(data) & 7) == 0:
                        sample[(mac, data)] = None if (mac, data) in sample else t
                elif '"ev": "send.call"' in line:
                    mac = _field(line, "dmac")
                    if mac != BROADCAST:
                        if rel_to is None:
                            rel_to = mac
                        if mac != rel_to:
                            continue               # the same reliable block goes to every peer: read one copy
                    reliable, ups = soldier_fields(bytes.fromhex(_field(line, "data")))
                    for obj, fields, full in ups:
                        if not reliable and seal is None:
                            seal = obj
                        if seal is not None and obj != seal:
                            continue
                        if reliable:
                            keep = {k: v for k, v in fields.items() if k in (36, 11) or (full and k in (0, 2))}
                            if keep:
                                track.update(t, keep, respawn=full)
                        else:
                            track.update(t, fields)
                elif '"ev": "note"' in line:
                    try:
                        notes.append((t, json.loads(line)["text"]))
                    except (ValueError, KeyError):
                        pass
        if fi == 0 and len(log_files(path)) > 1 and last is not None:
            rotations.append(last)
    if last is not None:
        track.advance(last)
    rate = lines / max(1e-6, (last or 0) - (first or 0)) if lines else 0.0
    stalls = [(a, b) for a, b, n in gaps if n >= max(3, 0.3 * rate * (b - a))]
    quiet = [(a, b) for a, b, n in gaps if n < max(3, 0.3 * rate * (b - a))]
    return {"path": path, "track": track, "notes": notes, "stalls": stalls, "quiet": quiet, "smacs": smacs,
            "sample": {k: v for k, v in sample.items() if v is not None}, "polls": polls, "rotations": rotations,
            "first": first, "last": last, "lines": lines, "seal": seal}


def read_human(path, host):
    """The host player's soldier as this bot received it."""
    track = Track()
    key = '"smac": "%s"' % host
    seal = None
    for fp in log_files(path):
        with open(fp, encoding="utf-8") as fh:
            for line in fh:
                if key not in line:
                    continue
                t = _t(line)
                reliable, ups = soldier_fields(bytes.fromhex(_field(line, "data")))
                for obj, fields, full in ups:
                    if not reliable and seal is None:
                        seal = obj
                    if seal is not None and obj != seal:
                        continue
                    if reliable:
                        keep = {k: v for k, v in fields.items() if k in (36, 11) or (full and k in (0, 2))}
                        if keep:
                            track.update(t, keep, respawn=full)
                    else:
                        track.update(t, fields)
    return track


def overlaps(spans, t0, t1):
    return any(a < t1 and b > t0 for a, b in spans)


def note_kind(text):
    return re.sub(r"[-+]?\d+(\.\d+)?", "#", text)[:48]


def score_track(track, stalls, notes=()):
    """Numbers for one soldier. stalls: (t0, t1) spans in the same clock as the track."""
    respawn_t = [t for t, n in notes if "respawn" in n or "spawned" in n]
    iv = []
    for i in track.intervals:
        if i["dist"] > RESPAWN_JUMP or any(i["t0"] - 0.05 <= t <= i["t1"] + 0.05 for t in respawn_t):
            continue
        iv.append(i)
    pushed = [i for i in iv if i["push"] >= 0.9 * i["gap"] and i["gap"] > 0]
    gaps = [i["gap"] for i in pushed]
    late = [i for i in pushed if i["gap"] > LATE_GAP_S]
    late_stall = [i for i in late if overlaps(stalls, i["t0"], i["t1"])]
    late_slow = [i for i in late if i not in late_stall and i["dist"] < 0.6 * i["pred"]]
    pulls = collections.Counter()
    pull_units = collections.Counter()
    back = 0
    for i in iv:
        if i["err"] <= PULL_UNITS:
            continue
        if overlaps(stalls, i["t0"], i["t1"]):
            why = "stall"
        elif i["push"] >= 0.5 * i["gap"] and i["dist"] < 0.6 * i["pred"]:
            why = "wall"
        elif i["turn"] >= 20.0:
            why = "turn"
        elif i["changes"]:
            why = "stick change"
        else:
            why = "other"
        pulls[why] += 1
        pull_units[why] += i["err"]
        if i["ahead"] > 0:
            back += 1
    span = (track.last_t - track.first_t) if track.first_t is not None else 0.0
    # thrashing: whole seconds with THRASH_CHANGES or more changes of pad direction, and how far
    # the soldier really got in each (a small net distance = dithering on the spot)
    per_second = collections.Counter(int(t) for t, _ in track.dir_log)
    thrash = sorted(sec for sec, n in per_second.items() if n >= THRASH_CHANGES)
    net = []
    for sec in thrash:
        pts = [(x, z) for t, x, z in track.pos_log if sec <= t < sec + 1]
        if len(pts) >= 2:
            net.append(math.hypot(pts[-1][0] - pts[0][0], pts[-1][1] - pts[0][1]))
    short = sum(1 for (t0, d0), (t1, _) in zip(track.dir_log, track.dir_log[1:]) if d0 != (0, 0) and t1 - t0 < PULSE_S)
    return {
        "minutes": span / 60.0, "moving_minutes": track.moving_s / 60.0, "updates": len(iv),
        "gaps": gaps, "late": len(late), "late_stall": len(late_stall), "late_slow": len(late_slow),
        "bursts": sum(1 for i in iv if i["gap"] < BURST_S),
        "spikes": sum(1 for i in iv if i["gap"] >= 0.03 and i["dist"] / i["gap"] > SPIKE_SPEED),
        "errs": [i["err"] for i in iv if i["push"] > 0], "pulls": dict(pulls), "pull_units": dict(pull_units),
        "pulled_back": back, "stick_changes": track.stick_changes, "pulses": track.pulses,
        "turn_stale": track.turn_stale, "turn_stale_s": track.turn_stale_s,
        "dir_changes": track.dir_changes, "reversals": track.reversals, "short_pushes": short,
        "thrash_s": len(thrash), "thrash_net": net, "flips": track.flips,
        "flip_s": sum(1 for n in collections.Counter(int(t) for t in track.flip_log).values() if n >= 3),
    }


def pad_numbers(tot, moving_minutes, thrash_net):
    """How the pad was worked, per minute of pushed sticks."""
    return {"direction_changes_per_moving_minute": round(tot["dir_changes"] / moving_minutes, 1),
            "reversals_per_moving_minute": round(tot["reversals"] / moving_minutes, 1),
            "pushes_under_%.2f_s_per_moving_minute" % PULSE_S: round(tot["short_pushes"] / moving_minutes, 1),
            "line_flips_per_moving_minute": round(tot["flips"] / moving_minutes, 1),
            "seconds_with_3_or_more_line_flips": tot["flip_s"],
            "thrash_seconds": tot["thrash_s"],
            "thrash_share_of_moving_time": round(tot["thrash_s"] / (moving_minutes * 60.0), 3),
            "net_units_in_a_thrash_second_p50": r3(pct(thrash_net, 0.5))}


def line_up(bots):
    """Clock offset of every bot's log against the first, from datagrams both received."""
    ref = bots[0]
    offsets = [0.0]
    for b in bots[1:]:
        diffs = sorted(t - ref["sample"][k] for k, t in b["sample"].items() if k in ref["sample"])
        offsets.append(diffs[len(diffs) // 2] if len(diffs) >= 5 else None)
    return offsets


def fleet_stalls(bots, offsets):
    """Stalls seen by most of the bots at the same moment (reference clock): [(t0, t1, share)]."""
    spans = []
    for b, off in zip(bots, offsets):
        if off is None:
            continue
        for a, c in b["stalls"]:
            spans.append((a - off, c - off, b))
    spans.sort(key=lambda s: s[0])
    out = []
    used = set()
    for i, (a, c, b) in enumerate(spans):
        if i in used:
            continue
        group = {id(b)}
        lo, hi = a, c
        for j in range(i + 1, len(spans)):
            a2, c2, b2 = spans[j]
            if a2 > hi:
                break
            if j not in used and a2 < hi and c2 > lo:
                used.add(j)
                group.add(id(b2))
                lo, hi = min(lo, a2), max(hi, c2)
        live = sum(1 for bb, off in zip(bots, offsets) if off is not None and bb["first"] - off <= lo and bb["last"] - off >= hi)
        out.append((lo, hi, len(group) / max(1, live), len(group)))
    return out


def audit(run, stall_s=0.15):
    paths = sorted(p for p in glob.glob(os.path.join(run, "bot-*.jsonl")) if os.path.getsize(p) > 4096 or os.path.isfile(p + ".1"))
    bots = [read_bot(p, stall_s) for p in paths]
    bots = [b for b in bots if b["lines"] > 100]
    out = {"run": os.path.basename(os.path.normpath(run)), "bots": len(bots)}
    if not bots:
        return out
    offsets = line_up(bots)
    # the host: the one sender every bot heard (a bot never hears itself)
    common = set(bots[0]["smacs"])
    for b in bots[1:]:
        common &= set(b["smacs"])
    host = max(common, key=lambda m: bots[0]["smacs"][m]) if common and len(bots) > 1 else None
    out["host"] = host

    fleet = fleet_stalls(bots, offsets)
    wide = [s for s in fleet if s[2] >= 0.6]
    minutes = sum((b["last"] - b["first"]) / 60.0 for b in bots)
    wall = (max(b["last"] - (o or 0) for b, o in zip(bots, offsets)) - min(b["first"] - (o or 0) for b, o in zip(bots, offsets))) / 60.0
    durs = [c - a for a, c, _, _ in wide]
    bands = collections.Counter()
    for d in durs:
        bands["0.15-0.25" if d < 0.25 else "0.25-0.5" if d < 0.5 else "0.5-1" if d < 1.0 else "over 1"] += 1
    # what was going on at each fleet-wide stall
    causes = collections.Counter()
    around = collections.Counter()
    phase = collections.Counter()
    for lo, hi, _, _ in wide:
        why = None
        for b, off in zip(bots, offsets):
            if off is None:
                continue
            if any(lo - 0.05 <= r - off <= hi + 0.05 for r in b["rotations"]):
                why = "log file rotation"
                break
        kinds = set()
        for b, off in zip(bots, offsets):
            if off is None:
                continue
            for t, n in b["notes"]:
                if lo - 0.02 <= t - off <= hi + 0.05:
                    kinds.add(note_kind(n))
        if why is None and any(k.startswith(("new round", "round reset", "round start", "spawned")) for k in kinds):
            why = "round start (all bots respawn and plan at once)"
        if why is None and any(k.startswith(("map ", "loading", "match start", "lobby")) for k in kinds):
            why = "match or map change"
        causes[why or "nothing logged (processor taken by the game, memory clean-up, a slow pass)"] += 1
        for k in kinds:
            around[k] += 1
        phase[int((lo % 10.0) * 2)] += 1
    polls = [p for b in bots for p in b["polls"]]
    out["process"] = {
        "bot_minutes": round(minutes, 1), "wall_minutes": round(wall, 1),
        "pass_spacing_s": {"p50": r3(pct(polls, 0.5)), "p95": r3(pct(polls, 0.95)), "p99": r3(pct(polls, 0.99)), "max": r3(max(polls) if polls else None)},
        "fleet_stalls": len(wide), "fleet_stalls_per_minute": round(len(wide) / max(1e-6, wall), 2),
        "stalled_share": round(sum(durs) / max(1e-6, wall * 60.0), 4),
        "stall_s": {"p50": r3(pct(durs, 0.5)), "p95": r3(pct(durs, 0.95)), "max": r3(max(durs) if durs else None)},
        "stall_bands": dict(bands), "stall_causes": dict(causes),
        "notes_around_stalls": around.most_common(8),
        "busiest_half_second_of_10": max(phase.values()) / max(1, len(wide)) if wide else None,
        "single_bot_stalls": sum(1 for s in fleet if s[2] < 0.6),
    }

    per = []
    tot = collections.Counter()
    tot_pulls = collections.Counter()
    all_gaps, all_errs, thrash_net = [], [], []
    for b in bots:
        s = score_track(b["track"], b["stalls"], b["notes"])
        m = re.search(r"bot-(\d+)\.jsonl$", b["path"])
        s["bot"] = int(m.group(1)) if m else 0
        per.append(s)
        for k in ("minutes", "moving_minutes", "updates", "late", "late_stall", "late_slow", "bursts", "spikes",
                  "pulled_back", "stick_changes", "pulses", "turn_stale", "turn_stale_s", "dir_changes", "reversals",
                  "short_pushes", "thrash_s", "flips", "flip_s"):
            tot[k] += s[k]
        thrash_net += s["thrash_net"]
        for k, v in s["pulls"].items():
            tot_pulls[k] += v
        all_gaps += s["gaps"]
        all_errs += s["errs"]
    bm = max(1e-6, tot["minutes"])
    mm = max(1e-6, tot["moving_minutes"])
    out["bots_motion"] = {
        "bot_minutes": round(bm, 1), "moving_minutes": round(mm, 1), "position_updates": tot["updates"],
        "gap_while_pushed_s": {"p50": r3(pct(all_gaps, 0.5)), "p95": r3(pct(all_gaps, 0.95)), "p99": r3(pct(all_gaps, 0.99)),
                               "max": r3(max(all_gaps) if all_gaps else None)},
        "per_bot_minute": {
            "late_gaps": round(tot["late"] / bm, 2), "late_gaps_in_stalls": round(tot["late_stall"] / bm, 2),
            "late_gaps_slow_or_blocked": round(tot["late_slow"] / bm, 2),
            "bursts": round(tot["bursts"] / bm, 3), "speed_spikes": round(tot["spikes"] / bm, 3),
            "pulls": round(sum(tot_pulls.values()) / bm, 2),
            "pulls_by_cause": {k: round(v / bm, 2) for k, v in tot_pulls.most_common()},
            "pulled_back": round(tot["pulled_back"] / bm, 2),
            "stick_changes": round(tot["stick_changes"] / bm, 1), "stick_pulses": round(tot["pulses"] / bm, 2),
            "turn_stick_left_on": round(tot["turn_stale"] / bm, 2),
            "reversals": round(tot["reversals"] / bm, 2), "line_flips": round(tot["flips"] / bm, 2),
            "thrash_seconds": round(tot["thrash_s"] / bm, 2),
        },
        "pulls_per_moving_minute": round(sum(tot_pulls.values()) / mm, 2),
        "drift_at_update_units": {"p50": r3(pct(all_errs, 0.5)), "p95": r3(pct(all_errs, 0.95)), "p99": r3(pct(all_errs, 0.99)),
                                  "max": r3(max(all_errs) if all_errs else None)},
        "turn_stick_left_on_share": round(tot["turn_stale_s"] / (bm * 60.0), 4),
        "pad": pad_numbers(tot, mm, thrash_net),
    }
    out["per_bot"] = [{"bot": s["bot"], "minutes": round(s["minutes"], 1), "moving_minutes": round(s["moving_minutes"], 1),
                       "gap_p95": r3(pct(s["gaps"], 0.95)), "late": s["late"], "pulls": s["pulls"],
                       "drift_p95": r3(pct(s["errs"], 0.95)), "stick_changes": s["stick_changes"],
                       "turn_stale": s["turn_stale"]} for s in per]

    if host is not None:
        ref = max(bots, key=lambda b: b["last"] - b["first"])
        h = score_track(read_human(ref["path"], host), ref["stalls"])
        hm = max(1e-6, h["minutes"])
        out["human"] = {
            "seen_by": os.path.basename(ref["path"]), "minutes": round(h["minutes"], 1), "moving_minutes": round(h["moving_minutes"], 1),
            "position_updates": h["updates"],
            "gap_while_pushed_s": {"p50": r3(pct(h["gaps"], 0.5)), "p95": r3(pct(h["gaps"], 0.95)), "max": r3(max(h["gaps"]) if h["gaps"] else None)},
            "drift_at_update_units": {"p50": r3(pct(h["errs"], 0.5)), "p95": r3(pct(h["errs"], 0.95)), "max": r3(max(h["errs"]) if h["errs"] else None)},
            "per_minute": {"late_gaps": round(h["late"] / hm, 2), "pulls": round(sum(h["pulls"].values()) / hm, 2),
                           "pulls_by_cause": {k: round(v / hm, 2) for k, v in h["pulls"].items()},
                           "stick_changes": round(h["stick_changes"] / hm, 1), "stick_pulses": round(h["pulses"] / hm, 2),
                           "speed_spikes": round(h["spikes"] / hm, 3)},
            "pad": pad_numbers(h, max(1e-6, h["moving_minutes"]), h["thrash_net"]),
        }
    return out


def show(o):
    print("run %s: %d bots" % (o["run"], o["bots"]))
    if "process" not in o:
        return
    p = o["process"]
    print("  process: %.1f bot-minutes over %.1f minutes; pass spacing p50 %s p95 %s p99 %s max %s s" % (
        p["bot_minutes"], p["wall_minutes"], p["pass_spacing_s"]["p50"], p["pass_spacing_s"]["p95"],
        p["pass_spacing_s"]["p99"], p["pass_spacing_s"]["max"]))
    print("  fleet-wide stalls: %d (%.2f a minute, %.2f %% of the time), length p50 %s p95 %s max %s s, bands %s" % (
        p["fleet_stalls"], p["fleet_stalls_per_minute"], 100.0 * p["stalled_share"], p["stall_s"]["p50"],
        p["stall_s"]["p95"], p["stall_s"]["max"], p["stall_bands"]))
    for k, v in sorted(p["stall_causes"].items(), key=lambda kv: -kv[1]):
        print("    %4d  %s" % (v, k))
    if p["notes_around_stalls"]:
        print("    notes around stalls: " + "; ".join("%s x%d" % (k, v) for k, v in p["notes_around_stalls"]))
    b = o["bots_motion"]
    m = b["per_bot_minute"]
    print("  bots: %d position updates, %.1f moving minutes of %.1f" % (b["position_updates"], b["moving_minutes"], b["bot_minutes"]))
    print("    send gap while pushed: p50 %s p95 %s p99 %s max %s s" % tuple(b["gap_while_pushed_s"][k] for k in ("p50", "p95", "p99", "max")))
    print("    per bot-minute: late gaps %.2f (in stalls %.2f, slow or blocked %.2f), bursts %.3f, speed spikes %.3f" % (
        m["late_gaps"], m["late_gaps_in_stalls"], m["late_gaps_slow_or_blocked"], m["bursts"], m["speed_spikes"]))
    print("    pulls over %.0f units per bot-minute: %.2f (%.2f per moving minute; pulled back %.2f) by cause %s" % (
        PULL_UNITS, m["pulls"], b["pulls_per_moving_minute"], m["pulled_back"], m["pulls_by_cause"]))
    print("    drift at an update: p50 %s p95 %s p99 %s max %s units" % tuple(b["drift_at_update_units"][k] for k in ("p50", "p95", "p99", "max")))
    print("    stick changes %.1f a bot-minute, pulses under %.2f s %.2f, turn stick left on %.2f (%.2f %% of the time)" % (
        m["stick_changes"], PULSE_S, m["stick_pulses"], m["turn_stick_left_on"], 100.0 * b["turn_stick_left_on_share"]))
    d = b["pad"]
    print("    pad per bot-minute: reversals %.2f, line flips %.2f, thrash seconds %.2f" % (m["reversals"], m["line_flips"], m["thrash_seconds"]))
    print("    pad: %s" % ", ".join("%s %s" % (k.replace("_", " "), v) for k, v in d.items()))
    h = o.get("human")
    if h:
        print("  human pad: %s" % ", ".join("%s %s" % (k.replace("_", " "), v) for k, v in h["pad"].items()))
        print("  human (seen by %s): %d updates in %.1f moving minutes; gap p50 %s p95 %s; drift p50 %s p95 %s max %s; per minute %s" % (
            h["seen_by"], h["position_updates"], h["moving_minutes"], h["gap_while_pushed_s"]["p50"], h["gap_while_pushed_s"]["p95"],
            h["drift_at_update_units"]["p50"], h["drift_at_update_units"]["p95"], h["drift_at_update_units"]["max"], h["per_minute"]))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("runs", nargs="+", help="manager run folders (bot-NN.jsonl inside)")
    ap.add_argument("--out", help="write the numbers as JSON here")
    ap.add_argument("--stall", type=float, default=0.15, help="quiet time that counts as a stall (s)")
    a = ap.parse_args(argv)
    try:
        from rig.lowprio import lower
        lower()
    except Exception:
        pass
    results = []
    for run in a.runs:
        o = audit(run, a.stall)
        results.append(o)
        show(o)
    if a.out:
        with open(a.out, "w", encoding="utf-8") as fh:
            json.dump(results, fh, indent=1)
    return 0


if __name__ == "__main__":
    sys.exit(main())
