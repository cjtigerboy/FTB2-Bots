"""Card lines for campers: how often bots die to a man lying in wait, and how fast he is cleared
(FTB330, switch camper_answer).

    python rig/camper_audit.py <run folder>[:<bot-01 raw log>] ... [--json out]

A run folder has bot-NN.notes.jsonl; the raw log is bot-01.jsonl (and bot-01.jsonl.1 before
it), in the run folder for rig runs, or given after a colon for the player's PC sessions, whose
raw logs come in their own zip. With the raw log every soldier is read as bot 01 received it:
ground position (fields 0, 2), stance (field 36) and the killer each victim names (field 10).
Without it, notes only: bot deaths ("killed by K"), bot positions from their "pos" notes, the
bots' clocks lined up on the game phase notes every bot writes at once; a kill by the player
then has no stillness and counts as unknown.

A still kill: the killer was prone, or moved under STILL_M in the STILL_S before the kill
(runner/camper_answer.py's own test). Bots' positions come from their own 1 Hz "pos" notes
(bot 01 hears far soldiers only now and then); a gap over SAMPLE_GAP_S in that window makes the
kill unknown. The player's position and every stance come from the raw log. Per run:
  - deaths to still killers per alive bot-minute (bot victims), split by killer (the player,
    object 4, against bots), with the player's own deaths to still bots beside them;
  - camper streaks: still kills by one killer from one spot (within SPOT_M of his first) before
    he dies, makes a kill that is not still, or is seen SPOT_M from the spot: mean, p90, and
    streaks of 3 kills or more;
  - time to clear a camper: from his first still kill to his death, for the streaks that end in
    his death at the spot (the rest: he was seen SPOT_M away first, or the run ended);
  - the camper_answer notes ("... lies in wait", "frag at") and stats camper_marked, camper_nades.
Read-only; prints the lines, --json writes the numbers.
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
sys.path.insert(0, os.path.dirname(HERE))
from rig.motion_audit import soldier_fields, log_files, _t, _field, STATE_STANCE  # noqa: E402

STILL_S = 3.0          # as runner/camper_answer.py
STILL_M = 1.5
SPOT_M = 3.0           # a streak's kills come from within this of its first
HUMAN = 4              # the player's soldier object (the host)
UNITS = 10.0
NONE_KILLER = 65535
NOTE_FILE = re.compile(r"bot-(\d+)\.notes\.jsonl$")
KILLED_RE = re.compile(r"^killed by (\d+)")
POS_RE = re.compile(r"^pos (-?[\d.]+) (-?[\d.]+) (-?[\d.]+) \S+ (alive|dead)")
PHASE_RE = re.compile(r"^game phase \d+ -> \d+")
WAIT_RE = re.compile(r"^camper_answer: soldier \d+ lies in wait")
FRAG_RE = re.compile(r"^camper_answer: frag at")


def bot_obj(n):
    """Soldier object of bot NN (bot 01 is 102)."""
    return n * 100 + 2


SAMPLE_GAP_S = 2.5     # a 1 Hz notes track with a longer gap here says nothing


class Soldier:
    def __init__(self, sampled=False):
        self.sampled = sampled  # track from 1 Hz "pos" notes (gaps are missing data), not changes
        self.track = []        # (t, x, z) game units
        self.stance = []       # (t, stance)
        self.deaths = []       # (t, killer)

    def pos_at(self, t):
        best = None
        for p in self.track:
            if p[0] > t:
                break
            best = p
        return best

    def stance_at(self, t):
        st = "stand"
        for s in self.stance:
            if s[0] > t:
                break
            st = s[1]
        return st

    def still_at(self, t):
        """True / False, or None when the track does not reach back far enough."""
        if self.stance and self.stance_at(t) == "prone":
            return True
        if self.sampled:
            pts = [p for p in self.track if t - STILL_S - 1.2 <= p[0] <= t + 0.6]
            if not pts or pts[0][0] > t - STILL_S + 1.2 or pts[-1][0] < t - 1.2 or any(
                    b[0] - a[0] > SAMPLE_GAP_S for a, b in zip(pts, pts[1:])):
                return None
            ref = min(pts, key=lambda p: abs(p[0] - t))
            return all(math.hypot(p[1] - ref[1], p[2] - ref[2]) <= STILL_M * UNITS for p in pts)
        now = self.pos_at(t)
        if now is None:
            return None
        span = [p for p in self.track if t - STILL_S <= p[0] <= t]
        before = self.pos_at(t - STILL_S)
        if before is None:
            return None
        pts = [before] + span
        return all(math.hypot(p[1] - now[1], p[2] - now[2]) <= STILL_M * UNITS for p in pts)


def read_notes(run):
    """{bot number: [(t, text)]} of a run folder."""
    out = {}
    for f in sorted(glob.glob(os.path.join(run, "bot-*.notes.jsonl"))):
        m = NOTE_FILE.search(f)
        if not m:
            continue
        rows = []
        with open(f, encoding="utf-8", errors="replace") as fh:
            for line in fh:
                try:
                    d = json.loads(line)
                except ValueError:
                    continue
                if d.get("ev") == "note":
                    rows.append((float(d.get("t", 0.0)), d.get("text", "")))
        out[int(m.group(1))] = rows
    return out


def clock_offsets(notes, ref=1):
    """{bot: seconds to add to its note times to get bot `ref`'s clock}, from the game phase
    notes all bots write at the same moment (median of the matched pairs)."""
    ph = {n: [t for t, x in rows if PHASE_RE.match(x)] for n, rows in notes.items()}
    base = ph.get(ref) or []
    out = {}
    for n, ts in ph.items():
        if n == ref or not base or not ts:
            out[n] = 0.0
            continue
        out[n] = statistics.median(min(base, key=lambda b: abs(b - t)) - t for t in ts)
    out[ref] = 0.0
    return out


def read_raw(path, soldiers):
    """Every soldier bot 01 received: positions, stances, deaths (field 10 turning to a killer)."""
    killer_now = {}
    for fp in log_files(path):
        with open(fp, encoding="utf-8", errors="replace") as fh:
            for line in fh:
                if '"ev": "recv.ret"' not in line:
                    continue
                t = _t(line)
                data = _field(line, "data")
                if t is None or not data:
                    continue
                _, ups = soldier_fields(bytes.fromhex(data))
                for obj, fl, full in ups:
                    s = soldiers.setdefault(obj, Soldier())
                    if 0 in fl or 2 in fl:
                        last = s.track[-1] if s.track else (t, None, None)
                        x = float(fl[0]) if 0 in fl else last[1]
                        z = float(fl[2]) if 2 in fl else last[2]
                        if x is not None and z is not None and (not s.track or (x, z) != s.track[-1][1:]):
                            s.track.append((t, x, z))
                    if 36 in fl:
                        try:
                            st = STATE_STANCE.get(bytes(fl[36])[0])
                        except (TypeError, ValueError, IndexError):
                            st = None
                        if st and (not s.stance or s.stance[-1][1] != st):
                            s.stance.append((t, st))
                    if 10 in fl:
                        try:
                            k = int(fl[10])
                        except (TypeError, ValueError):
                            continue
                        if k != NONE_KILLER and killer_now.get(obj, NONE_KILLER) == NONE_KILLER:
                            s.deaths.append((t, k))
                        killer_now[obj] = k


def from_notes(notes, offsets, soldiers, raw):
    """Bots' own positions (always: bot 01 receives far soldiers' positions only now and then,
    so its raw view of a bot can sit still while the bot runs) and, without a raw log, their
    deaths, from their notes on bot 01's clock. Bot 01 never receives its own soldier, so its
    deaths always come from its notes. Stances stay those of the raw log."""
    for n, rows in notes.items():
        obj = bot_obj(n)
        old = soldiers.get(obj)
        s = soldiers[obj] = Soldier(sampled=True)
        if old is not None:
            s.stance = old.stance
            s.deaths = old.deaths if n != 1 else []
        off = offsets.get(n, 0.0)
        for t, x in rows:
            m = POS_RE.match(x)
            if m:
                s.track.append((t + off, float(m.group(1)) * UNITS, float(m.group(2)) * UNITS))
                continue
            m = KILLED_RE.match(x)
            if m and (not raw or n == 1):
                s.deaths.append((t + off, int(m.group(1))))
    for s in soldiers.values():
        s.track.sort()
        s.deaths.sort()


def alive_minutes(run, notes):
    try:
        with open(os.path.join(run, "stats.json"), encoding="utf-8") as fh:
            rows = json.load(fh).get("per_bot") or []
        a = sum(r.get("alive_s") or 0 for r in rows)
        if a > 0:
            return a / 60.0
    except (OSError, ValueError):
        pass
    total = 0.0
    for rows in notes.values():
        ps = [(t, POS_RE.match(x).group(4)) for t, x in rows if POS_RE.match(x)]
        for (t0, a), (t1, _) in zip(ps, ps[1:]):
            if a == "alive":
                total += min(5.0, t1 - t0)
    return total / 60.0


def answer_counts(notes):
    c = {"lies_in_wait": 0, "frag_at": 0, "camper_marked": 0, "camper_nades": 0}
    for rows in notes.values():
        last = {}
        for t, x in rows:
            if WAIT_RE.match(x):
                c["lies_in_wait"] += 1
            elif FRAG_RE.match(x):
                c["frag_at"] += 1
            elif x.startswith("stats {"):
                try:
                    last = json.loads(x[6:])
                except ValueError:
                    pass
        c["camper_marked"] += int(last.get("camper_marked", 0))
        c["camper_nades"] += int(last.get("camper_nades", 0))
    return c


def streaks(kills, soldiers):
    """kills: [(t, killer, victim, still)] in time order -> [{killer, n, t0, t1, cleared}]."""
    out, live = [], {}
    deaths = {o: [t for t, _ in s.deaths] for o, s in soldiers.items()}

    def died_between(o, a, b):
        return next((t for t in deaths.get(o, []) if a < t <= b), None)

    def left(o, st, until):
        """He was seen SPOT_M from his spot after his last still kill (and before `until`)."""
        sx, sz = st["spot"]
        return any(st["t1"] < t <= until and math.hypot(x - sx, z - sz) > SPOT_M * UNITS
                   for t, x, z in (soldiers[o].track if o in soldiers else ()))

    def close(o, died_t):
        st = live.pop(o)
        st["cleared"] = died_t if died_t is not None and not (st["has_spot"] and left(o, st, died_t)) else None
        out.append(st)

    for t, k, v, still in kills:
        st = live.get(k)
        if st is not None:
            d = died_between(k, st["t1"], t)
            pos = soldiers[k].pos_at(t) if k in soldiers else None
            far = pos is not None and st["has_spot"] and math.hypot(pos[1] - st["spot"][0], pos[2] - st["spot"][1]) > SPOT_M * UNITS
            if d is not None:
                close(k, d)
            elif not still or far:
                close(k, None)
        if not still:
            continue
        st = live.get(k)
        if st is None:
            pos = soldiers[k].pos_at(t) if k in soldiers else None
            live[k] = {"killer": k, "n": 1, "t0": t, "t1": t, "spot": (pos[1], pos[2]) if pos else (0.0, 0.0),
                       "has_spot": pos is not None}
        else:
            st["n"] += 1
            st["t1"] = t
    for k in list(live):
        close(k, died_between(k, live[k]["t1"], float("inf")))
    for st in out:
        st.pop("spot", None)
        st.pop("has_spot", None)
    return out


def audit(run, raw=None):
    notes = read_notes(run)
    if raw is None:
        cand = os.path.join(run, "bot-01.jsonl")
        raw = cand if log_files(cand) else None
    soldiers = {}
    if raw:
        read_raw(raw, soldiers)
    from_notes(notes, clock_offsets(notes), soldiers, bool(raw))
    kills = []
    for v, s in soldiers.items():
        for t, k in s.deaths:
            if k == v or k == NONE_KILLER:
                continue
            ks = soldiers.get(k)
            still = ks.still_at(t) if ks is not None else None
            kills.append((t, k, v, still))
    kills.sort()
    bot_victims = [x for x in kills if x[2] != HUMAN]
    alive = alive_minutes(run, notes)
    by = collections.Counter()
    for t, k, v, still in bot_victims:
        by[("human" if k == HUMAN else "bots", {True: "still", False: "moving", None: "unknown"}[still])] += 1
    human_deaths = collections.Counter({True: "still", False: "moving", None: "unknown"}[x[3]]
                                       for x in kills if x[2] == HUMAN)
    ss = streaks([(t, k, v, bool(still)) for t, k, v, still in kills], soldiers)
    ns = sorted(s["n"] for s in ss)
    clears = [s["cleared"] - s["t0"] for s in ss if s["cleared"] is not None]
    p90 = ns[min(len(ns) - 1, int(math.ceil(0.9 * len(ns))) - 1)] if ns else None
    return {
        "run": os.path.basename(os.path.normpath(run)), "raw": bool(raw), "alive_bot_min": round(alive, 1),
        "bot_deaths": len(bot_victims),
        "still_deaths_per_alive_min": {
            "all": round((by[("human", "still")] + by[("bots", "still")]) / max(1e-6, alive), 3),
            "human": round(by[("human", "still")] / max(1e-6, alive), 3),
            "bots": round(by[("bots", "still")] / max(1e-6, alive), 3)},
        "bot_deaths_by_killer": {"%s %s" % k: n for k, n in sorted(by.items())},
        "human_deaths": dict(human_deaths),
        "streaks": {"count": len(ns), "mean": round(sum(ns) / len(ns), 2) if ns else None, "p90": p90,
                    "three_plus": sum(1 for n in ns if n >= 3),
                    "human_three_plus": sum(1 for s in ss if s["n"] >= 3 and s["killer"] == HUMAN)},
        "clear_s": {"cleared": len(clears), "not_cleared": len(ss) - len(clears),
                    "median": round(statistics.median(clears), 1) if clears else None,
                    "mean": round(sum(clears) / len(clears), 1) if clears else None},
        "answer": answer_counts(notes),
    }


def lines(o):
    s, c, d = o["streaks"], o["clear_s"], o["still_deaths_per_alive_min"]
    return [
        "- campers %s (%s, %.1f alive bot-min): bot deaths to still killers per alive bot-min %.3f "
        "(player %.3f, bots %.3f); bot deaths by killer %s; player's deaths %s" % (
            o["run"], "raw" if o["raw"] else "notes only", o["alive_bot_min"], d["all"], d["human"], d["bots"],
            o["bot_deaths_by_killer"], o["human_deaths"] or "{}"),
        "- camper streaks %d: mean %s, p90 %s, 3+ kills %d (player %d); cleared %d, median %s s, mean %s s; "
        "not cleared %d" % (s["count"], s["mean"], s["p90"], s["three_plus"], s["human_three_plus"],
                            c["cleared"], c["median"], c["mean"], c["not_cleared"]),
        "- camper_answer: lies in wait %d, frag at %d; stats camper_marked %d, camper_nades %d" % (
            o["answer"]["lies_in_wait"], o["answer"]["frag_at"], o["answer"]["camper_marked"],
            o["answer"]["camper_nades"]),
    ]


def pooled(runs):
    """One line over several runs (an arm of an A/B): rates over the summed alive minutes."""
    al = sum(o["alive_bot_min"] for o in runs) or 1e-6
    by = collections.Counter()
    for o in runs:
        by.update(o["bot_deaths_by_killer"])
    st = sum(o["streaks"]["count"] for o in runs)
    three = sum(o["streaks"]["three_plus"] for o in runs)
    cl = sum(o["clear_s"]["cleared"] for o in runs)
    return ["- campers pooled over %d runs (%.1f alive bot-min): bot deaths to still killers per alive bot-min %.3f "
            "(player %.3f, bots %.3f); streaks %d, 3+ kills %d (%.1f per 100 alive bot-min); cleared %d of %d" % (
                len(runs), al, (by["human still"] + by["bots still"]) / al, by["human still"] / al, by["bots still"] / al,
                st, three, 100.0 * three / al, cl, st)]


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("runs", nargs="+", help="run folder, or run folder:bot-01 raw log")
    ap.add_argument("--json")
    a = ap.parse_args(argv)
    out = []
    for spec in a.runs:
        run, raw = (spec.split(":", 1) + [None])[:2] if ":" in spec else (spec, None)
        o = audit(run, raw)
        out.append(o)
        print("\n".join(lines(o)))
    if len(out) > 1:
        print("\n".join(pooled(out)))
    if a.json:
        with open(a.json, "w") as f:
            json.dump(out, f, indent=1)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
