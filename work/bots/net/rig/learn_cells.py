"""Learn doubtful spots from many runs (FTB284, switch learned_cost): writes
brain/data/learned/<map>.json for runner/learned_cost.py.

    python rig/learn_cells.py <out dir> <run dir>...

A run folder has stats.json (manager/stats.py: per 2 m cell visits, stuck seconds, bunched
seconds, deaths) and bot-NN.notes.jsonl (fail-safe notes "watchdog N after ... at (x, y, z)",
"brain reset N times at (x, y, z): moved ..."). A cell is bad in a run when bots were stuck
there STUCK_S or more, or a fail-safe stage 3+ ("goal unreachable", a reset) or a reset move
happened there. Stage 2 ("another goal") is left out: crowds at spawns and bomb sites give it
all the time. A cell bad in MIN_RUNS runs or more, and in at least MIN_SHARE of the runs that
visited it, is doubtful: weight 1.1, plus 0.1 a further bad run, at most 1.5. One run proves
nothing (a crowd, a fight); a repeat is a spot, and a busy cell is not a spot because it is
busy. Only positions and counts are kept: no names, no times.

Recency (FTB286): runs span many builds, and a spot fixed since (a nav change, a steering fix)
must fade. A run's build is the commit its card.md names; builds are put in order by the first
run of each on any map (the run folder's time), so a later re-run of an old build does not make it new.
For each map, a run's age is the number of that map's builds newer than its own, and its
counts weigh 0.5 ** (age / HALF_LIFE) in the share, the bad total and the weight. A cell is
dropped as fixed when enough runs on builds newer than its last bad run went there and none
was bad there (CLEAR_RUNS at least, and so many that its old bad share would have shown in
them 4 times out of 5: 2 for a cell bad in every run, 5 for one bad in a third), and dropped as faded when its weighted bad total is under
MIN_BAD_W and its last bad run is FADE_AFTER builds old or more (a spot only bad several builds
ago that bots no longer show). A long stall (LONG_S stuck
seconds, or LONG_EVENTS stage 3+ notes and reset moves, in one cell in one run) on one of a
map's newest FADE_AFTER builds makes a cell doubtful even from that one run, and such a cell is
never dropped as fixed, faded or busy. Runs without a card (tests, old folders) have no build
and count as newest.
"""
import glob
import json
import math
import os
import re
import sys
import time

CELL_U = 20.0          # game units (2 m), as manager/stats.py and runner/learned_cost.py
STUCK_S = 5.0
MIN_RUNS = 2
MIN_SHARE = 0.2
BASE_W, STEP_W, MAX_W = 1.1, 0.1, 1.5
HALF_LIFE = 4.0        # builds of that map
CLEAR_RUNS = 2         # clean visits on newer builds that clear a spot, at least
CLEAR_P = 0.2          # ... and enough that the old bad rate would show it again 4 times in 5
MIN_BAD_W = 1.0        # weighted bad runs a spot needs to stay ...
FADE_AFTER = 2         # ... once its last bad run is this many builds old
LONG_S = 20.0          # stuck seconds in one run that make a long stall there ...
LONG_EVENTS = 3        # ... or this many stage 3+ notes and reset moves in one run
WATCH_RE = re.compile(r"^watchdog ([3-4]) after [\d.]+ s at \((-?\d+), (-?\d+), (-?\d+)\)")
RESET_RE = re.compile(r"^brain reset \d+ times at \((-?\d+), (-?\d+), (-?\d+)\): moved")
COMMIT_RE = re.compile(r"\bcommit ([0-9a-f]{7,40})\b")
PHASE_RE = re.compile(r'"game phase \d+ -> (\d+)')
OFF_PHASES = (1, 6, 7)  # lobby and match over (the notes never name the step into phase 3)
MAP_RE = re.compile(r"^map: (?:loaded )?[^(]*\(mission \d+, ([a-z0-9-]+) [A-Z]+\)")
SESSION_RE = re.compile(r"\bbots from ([0-9a-f]{7,40})\b")    # "build: ..., bots from X" or "FTB2 Bots B1, built ..., bots from X"
STAMP_RE = re.compile(r"(\d{8}-\d{6})")


def cell(x, z):
    return (int(math.floor(x / CELL_U)), int(math.floor(z / CELL_U)))


def run_maps(run):
    """[(map id, bad cells, visited cells, long-stall cells)] for one run folder: one entry for a
    plain run, one per map for a run whose room went round several maps (FTB325). The notes say
    which map each fail-safe note belongs to ("map: loaded ..."); stats.json is one map's name
    over every game's cells, so a run that changed maps keeps only its notes (visited = bad).
    Fail-safe notes in the lobby or after the match (game phases 1, 6, 7, until the next round
    start) are left out: in the lobby the brain runs on at the last
    map's spot (Rockslide's file got 3 cells at Rift positions that way)."""
    try:
        with open(os.path.join(run, "stats.json"), encoding="utf-8") as fh:
            st = json.load(fh)
    except (OSError, ValueError):
        return []
    mid, cm = st.get("map"), float(st.get("cell_m", 2.0))
    if not mid or abs(cm * 10.0 - CELL_U) > 1e-6:
        return []
    events = {}            # map -> {cell: count}
    maps = {mid}
    for f in glob.glob(os.path.join(run, "bot-*.notes.jsonl")):
        cur, phase = mid, None
        with open(f, encoding="utf-8") as fh:
            for line in fh:
                if '"game phase ' in line:
                    m = PHASE_RE.search(line)
                    if m:
                        phase = int(m.group(1))
                    continue
                if '"new round' in line or '"round reset' in line:
                    phase = None   # the entry to phase 3 is not noted: a round start ends the lobby
                    continue
                if '"map: ' in line:
                    try:
                        t = json.loads(line).get("text", "")
                    except ValueError:
                        continue
                    m = MAP_RE.match(t)
                    if m and " -> " not in t and "assuming" not in t:
                        cur = m.group(1)
                        maps.add(cur)
                    continue
                if '"watchdog ' not in line and '"brain reset ' not in line:
                    continue
                if phase in OFF_PHASES:
                    continue       # the brain runs on in the lobby, at the last map's spot
                try:
                    t = json.loads(line).get("text", "")
                except ValueError:
                    continue
                m = WATCH_RE.match(t)
                if m:
                    k = cell(float(m.group(2)), float(m.group(4)))
                else:
                    m = RESET_RE.match(t)
                    if not m:
                        continue
                    k = cell(float(m.group(1)), float(m.group(3)))
                ev = events.setdefault(cur, {})
                ev[k] = ev.get(k, 0) + 1
    one = len(maps) == 1                                     # stats.json holds one map's cells
    maps = set(m for m in maps if m == mid or m in events)   # no notes on a map: nothing learned there
    out = []
    for m_id in sorted(maps):
        bad, seen, long_ = set(), set(), set()
        if one:
            for k, v in (st.get("cells") or {}).items():
                cx, cz = (int(a) for a in k.split(","))
                if v and v[0] > 0:
                    seen.add((cx, cz))
                if len(v) >= 2 and v[1] >= STUCK_S:
                    bad.add((cx, cz))
                if len(v) >= 2 and v[1] >= LONG_S:
                    long_.add((cx, cz))
        ev = events.get(m_id, {})
        bad |= set(ev)
        long_ |= set(k for k, n in ev.items() if n >= LONG_EVENTS)
        out.append((m_id, bad, seen | bad, long_))
    return out


def run_cells(run):
    """(map id, bad cells, visited cells, long-stall cells) of a run's first (stats) map, or Nones."""
    got = run_maps(run)
    try:
        with open(os.path.join(run, "stats.json"), encoding="utf-8") as fh:
            mid = json.load(fh).get("map")
    except (OSError, ValueError):
        mid = None
    for row in got:
        if row[0] == mid:
            return row
    return None, None, None, None


def bad_cells(run):
    """(map id, set of bad cells, set of visited cells) for one run folder, or (None, None, None)."""
    return run_cells(run)[:3]


def run_build(run):
    """Short commit of the build a run played: card.md "commit X" (rig runs), else the package
    build line "bots from X" in the session.log one folder up (the player's own sessions,
    FTB324), else None."""
    try:
        with open(os.path.join(run, "card.md"), encoding="utf-8") as fh:
            m = COMMIT_RE.search(fh.read(4096))
        return m.group(1)[:7] if m else None
    except OSError:
        pass
    try:
        with open(os.path.join(os.path.dirname(os.path.normpath(run)), "session.log"), encoding="utf-8",
                  errors="replace") as fh:
            m = SESSION_RE.search(fh.read(8192))
    except OSError:
        return None
    return m.group(1)[:7] if m else None


def run_time(run):
    """Sortable time of a run: the folder's or the fleet log's stamp, else the stats file's age."""
    m = STAMP_RE.search(os.path.basename(os.path.normpath(run)))
    if not m:
        logs = sorted(glob.glob(os.path.join(run, "rig-fleet-*.log")))
        m = STAMP_RE.search(os.path.basename(logs[0])) if logs else None
    if m:
        return m.group(1)
    try:
        return time.strftime("%Y%m%d-%H%M%S", time.localtime(os.path.getmtime(os.path.join(run, "stats.json"))))
    except OSError:
        return ""


def first_runs(runs):
    """{build: time of its first run on any map}: the order builds came in."""
    first = {}
    for r in runs:
        b = r["build"]
        if b is not None and (b not in first or r["when"] < first[b]):
            first[b] = r["when"]
    return first


def _ages(runs_of_map, first=None):
    """{build: age} for one map: 0 for its newest build, 1 for the one before, ...; None = 0.
    Builds are put in order by their first run on any map (first), so an A/B re-run of an old
    build on this map later does not make it this map's newest."""
    first = first or first_runs(runs_of_map)
    order = sorted(set(r["build"] for r in runs_of_map if r["build"] is not None),
                   key=lambda b: (first.get(b, ""), b), reverse=True)
    ages = {b: i for i, b in enumerate(order)}
    ages[None] = 0
    return ages


def clear_needs(rate):
    """Clean runs in a row on newer builds that clear a spot bad in this share of its runs: so
    many that a spot as bad as before would have shown up again in them 4 times out of 5."""
    if rate >= 1.0:
        return CLEAR_RUNS
    if rate <= 0.0:
        return CLEAR_RUNS
    return max(CLEAR_RUNS, int(math.ceil(math.log(CLEAR_P) / math.log(1.0 - rate) - 1e-9)))


def score(runs_of_map, first=None):
    """{cell: detail} for one map's runs: n bad runs, weighted bad and seen, newest bad age,
    clean newer visits, and why it is out (None = doubtful)."""
    ages = _ages(runs_of_map, first)
    cells = {}
    for r in runs_of_map:
        age = ages[r["build"]]
        f = 0.5 ** (age / HALF_LIFE)
        for k in r["seen"]:
            c = cells.setdefault(k, {"n": 0, "bad_w": 0.0, "seen_w": 0.0, "last_bad": None, "last_long": None,
                                     "visits": []})
            c["seen_w"] += f
            is_bad = k in r["bad"]
            c["visits"].append((age, is_bad))
            if is_bad:
                c["n"] += 1
                c["bad_w"] += f
                if c["last_bad"] is None or age < c["last_bad"]:
                    c["last_bad"] = age
                if k in r["long"] and (c["last_long"] is None or age < c["last_long"]):
                    c["last_long"] = age
    out = {}
    for k, c in cells.items():
        if not c["n"]:
            continue
        clean_after = sum(1 for age, b in c["visits"] if age < c["last_bad"] and not b)
        bad_after = any(b for age, b in c["visits"] if age < c["last_bad"])
        before = sum(1 for age, b in c["visits"] if age >= c["last_bad"])
        c["clean_after"] = clean_after
        c["clear_needs"] = clear_needs(c["n"] / float(max(1, before)))
        if c["last_long"] is not None and c["last_long"] < FADE_AFTER:
            why = None             # a long stall on the newest builds: doubtful even once
        elif c["n"] < MIN_RUNS:
            why = "once"
        elif clean_after >= c["clear_needs"] and not bad_after:
            why = "fixed"
        elif c["bad_w"] < MIN_SHARE * c["seen_w"]:
            why = "busy"
        elif c["bad_w"] < MIN_BAD_W and c["last_bad"] >= FADE_AFTER:
            why = "faded"
        else:
            why = None
        c["why"] = why
        if why is None:
            c["w"] = round(min(MAX_W, max(BASE_W, BASE_W + STEP_W * (c["bad_w"] - MIN_RUNS))), 1)
        del c["visits"]
        out[k] = c
    return out


def collect(runs):
    """{map id: [run record]} for the run folders that have stats."""
    per_map = {}
    for run in runs:
        build, when = None, None
        for mid, bad, seen, long_ in run_maps(run):
            if when is None:
                build, when = run_build(run), run_time(run)
            per_map.setdefault(mid, []).append({"run": run, "bad": bad, "seen": seen, "long": long_,
                                                "build": build, "when": when})
    return per_map


def learn(runs, detail=False):
    out = {}
    per_map = collect(runs)
    first = first_runs([r for rs in per_map.values() for r in rs])
    for mid, rs in per_map.items():
        sc = score(rs, first)
        w = {"%d,%d" % k: c["w"] for k, c in sc.items() if c["why"] is None}
        out[mid] = {"cell_u": CELL_U, "runs": len(rs), "weights": dict(sorted(w.items()))}
        if detail:
            out[mid]["detail"] = sc
            out[mid]["builds"] = len(_ages(rs, first)) - 1
    return out


def write(out_dir, learned):
    os.makedirs(out_dir, exist_ok=True)
    for mid, data in sorted(learned.items()):
        keep = {k: data[k] for k in ("cell_u", "runs", "weights")}
        with open(os.path.join(out_dir, "%s.json" % mid), "w") as f:
            json.dump(keep, f, indent=0, sort_keys=True)
            f.write("\n")


def main(argv):
    out_dir, runs = argv[0], argv[1:]
    learned = learn(runs)
    write(out_dir, learned)
    for mid, data in sorted(learned.items()):
        print("%s: %d runs, %d doubtful cells" % (mid, data["runs"], len(data["weights"])))


if __name__ == "__main__":
    main(sys.argv[1:])
