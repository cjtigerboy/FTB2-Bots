"""The player's play, second by second, from his own session notes (FTB496, FTB497).

    python rig/player_play.py <session run>... [--json FILE]

Player report, 2026-11-19: bots should tune their dials to the player's recorded play and copy his
decisions (never his aim). Reads only notes: bot 01's (or the next bot's) "human pos" lines
(FTB326, 1 Hz: position, stance, alive, rounds fired that second), every bot's own "pos" notes,
the "in the game lobby as ... (SEALs|Mercenaries)" lines (the bots' sides) and "team mate 4"
lines (the player's side), and the bots' "hit 4" / "hit by 4" lines. Lobby and after-match time
(game phases 1, 6, 7) is left out. Clocks are lined up on the game phase notes.

timeline(run) -> [Sec]: one row a second while he is alive and in play, with
  x, z, h (m), stance, shots, speed (m/s over the last second), enemy_d (nearest living enemy bot,
  m, None when none is heard), enemies_30 (enemies within 30 m), mates_15 (team mates within 15 m),
  hit (he was hit that second), round_s (seconds since the round started).

stats(rows) -> the numbers the tuner matches (rig/tune_dials.py):
  hold_share, hold_median_s    holds: 3 s or more within 1 m
  pace_ms                      median speed while moving (over 1 m/s)
  burst_s, burst_rounds        a burst: seconds in a row with rounds fired; length and rounds (medians)
  open_range_m                 nearest enemy at the first shot of a fight (shots under 3 s apart)
  peek_s                       a peek: he leaves a spot (1.5 m+) and is back within 2 m of it in 6 s
                               or less; median time out
  prone_share, crouch_share    of alive time
"""
import argparse
import collections
import glob
import json
import math
import os
import re
import statistics
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
NET = os.path.dirname(HERE)
if NET not in sys.path:
    sys.path.insert(0, NET)

from rig import mine_routes as M     # noqa: E402  (timeline of map and phase)
from rig import camper_audit as C    # noqa: E402  (clock offsets)

HUMAN_RE = re.compile(r"^human pos (-?[\d.]+) (-?[\d.]+) (-?[\d.]+) (\S+) (alive|dead) shots (\d+)")
POS_RE = re.compile(r"^pos (-?[\d.]+) (-?[\d.]+) (-?[\d.]+) \S+ (alive|dead)")
LOBBY_RE = re.compile(r"^in the game lobby as '.*' \((SEALs|Mercenaries)\)")
MATE4_RE = re.compile(r"\bteam mate 4\b")
HIT4_RE = re.compile(r"^hit 4\b")
ROUND_RE = re.compile(r"^(new round|round reset)")
SIDE = {"SEALs": "seal", "Mercenaries": "terr"}
FIGHT_GAP_S = 3.0
HOLD_S, HOLD_M = 3.0, 1.0
MOVE_MS = 1.0
PEEK_OUT_M, PEEK_BACK_M, PEEK_MAX_S = 1.5, 2.0, 6.0


class Sec:
    __slots__ = ("t", "x", "z", "h", "stance", "shots", "speed", "enemy_d", "enemies_30",
                 "mates_15", "hit", "round_s")

    def __init__(self, **k):
        for s in self.__slots__:
            setattr(self, s, k.get(s))

    def as_dict(self):
        return {s: getattr(self, s) for s in self.__slots__}


def _bot_no(path):
    return int(re.search(r"bot-(\d+)\.notes", path).group(1))


def sides(notes):
    """({bot number: 'seal' | 'terr'} (its last lobby line), the player's side or None)."""
    side, mates = {}, collections.Counter()
    for n, rows in notes.items():
        for _, text in rows:
            m = LOBBY_RE.match(text)
            if m:
                side[n] = SIDE[m.group(1)]
            elif MATE4_RE.search(text) and n in side:
                mates[side[n]] += 1
    me = mates.most_common(1)[0][0] if mates else None
    return side, me


def timeline(run):
    notes = C.read_notes(run)
    if not notes:
        return []
    offs = C.clock_offsets(notes)
    ref = min(notes)
    tl = M.timeline(notes.get(1) or notes[ref])
    side, me = sides(notes)
    bots = {}                       # second -> [(x, z, side)]
    hits = set()
    for n, rows in notes.items():
        off = offs.get(n, 0.0)
        for t, text in rows:
            m = POS_RE.match(text)
            if m and m.group(4) == "alive":
                bots.setdefault(int(round(t + off)), []).append((float(m.group(1)), float(m.group(2)), side.get(n)))
            elif HIT4_RE.match(text):
                hits.add(int(round(t + off)))
    human = []
    for n in sorted(notes):
        human = [(t + offs.get(n, 0.0), text) for t, text in notes[n] if text.startswith("human pos")]
        if human:
            break
    starts = sorted(t + offs.get(n, 0.0) for n, rows in notes.items() for t, text in rows
                    if ROUND_RE.match(text) and n == ref)
    out, last = [], None
    for t, text in human:
        m = HUMAN_RE.match(text)
        if not m or m.group(5) != "alive" or not M.at(tl, t)[2]:
            last = None
            continue
        x, z, h = float(m.group(1)), float(m.group(2)), float(m.group(3))
        sp = None
        if last is not None and 0.5 < t - last[0] < 1.6:
            sp = math.hypot(x - last[1], z - last[2]) / (t - last[0])
        last = (t, x, z)
        sec = int(round(t))
        en, mates = [], 0
        for bx, bz, bs in bots.get(sec, ()):
            d = math.hypot(bx - x, bz - z)
            if me is not None and bs is not None and bs != me:
                en.append(d)
            elif bs == me and d < 15.0:
                mates += 1
        rs = [s for s in starts if s <= t]
        out.append(Sec(t=t, x=x, z=z, h=h, stance=m.group(4), shots=int(m.group(6)), speed=sp,
                       enemy_d=min(en) if en else None, enemies_30=sum(1 for d in en if d < 30.0),
                       mates_15=mates, hit=sec in hits, round_s=(t - rs[-1]) if rs else None))
    return out


def _holds(rows):
    lens, start = [], None
    for a, b in zip(rows, rows[1:]):
        if b.t - a.t > 2.5:
            if start is not None and a.t - start.t >= HOLD_S:
                lens.append(a.t - start.t)
            start = None
            continue
        if start is None:
            start = a
        if math.hypot(b.x - start.x, b.z - start.z) > HOLD_M:
            if a.t - start.t >= HOLD_S:
                lens.append(a.t - start.t)
            start = b
    if start is not None and rows and rows[-1].t - start.t >= HOLD_S:
        lens.append(rows[-1].t - start.t)
    return lens


def _bursts(rows):
    out, cur = [], None
    for r in rows:
        if r.shots:
            if cur is not None and r.t - cur[1] < 1.6:
                cur = (cur[0], r.t, cur[2] + r.shots)
            else:
                if cur is not None:
                    out.append(cur)
                cur = (r.t, r.t, r.shots)
    if cur is not None:
        out.append(cur)
    return [(b - a + 1.0, n) for a, b, n in out]


def _peeks(rows):
    out = []
    for i, a in enumerate(rows):
        if i and math.hypot(a.x - rows[i - 1].x, a.z - rows[i - 1].z) > 0.5:
            continue                          # a peek starts from a spot he was standing at
        out_t = None
        for b in rows[i + 1:]:
            if b.t - a.t > PEEK_MAX_S + 1.0:
                break
            d = math.hypot(b.x - a.x, b.z - a.z)
            if out_t is None and d >= PEEK_OUT_M:
                out_t = b.t
            elif out_t is not None and d <= PEEK_BACK_M * 0.5:
                if b.t - a.t <= PEEK_MAX_S:
                    out.append(b.t - out_t + 1.0)
                break
    return out


def stats(rows):
    if not rows:
        return {}
    alive = len(rows)
    holds = _holds(rows)
    moving = [r.speed for r in rows if r.speed is not None and r.speed >= MOVE_MS]
    bursts = _bursts(rows)
    opens, last = [], None
    for r in rows:
        if r.shots:
            if last is None or r.t - last >= FIGHT_GAP_S:
                if r.enemy_d is not None:
                    opens.append(r.enemy_d)
            last = r.t
    peeks = _peeks(rows)
    st = collections.Counter(r.stance for r in rows)

    def med(v):
        return round(statistics.median(v), 2) if v else None

    return {"alive_min": round(alive / 60.0, 1), "hold_share": round(sum(holds) / float(alive), 3),
            "hold_median_s": med(holds), "pace_ms": med(moving), "burst_s": med([b[0] for b in bursts]),
            "burst_rounds": med([b[1] for b in bursts]), "bursts": len(bursts),
            "open_range_m": med(opens), "fights": len(opens), "peek_s": med(peeks), "peeks": len(peeks),
            "prone_share": round(st["prone"] / float(alive), 3), "crouch_share": round(st["crouch"] / float(alive), 3)}


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("runs", nargs="+")
    ap.add_argument("--json")
    a = ap.parse_args(argv)
    rows = []
    for run in a.runs:
        got = timeline(run)
        sys.stdout.write("%s: %d s alive in play, %s\n" % (os.path.basename(run.rstrip("/")), len(got),
                                                            json.dumps(stats(got))))
        rows += got
    s = stats(rows)
    sys.stdout.write("all: %s\n" % json.dumps(s))
    if a.json:
        with open(a.json, "w") as fh:
            json.dump(s, fh, indent=1)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
