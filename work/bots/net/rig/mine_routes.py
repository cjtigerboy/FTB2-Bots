"""Ways the player walks that no lane covers become extra lanes (FTB327, switch learned_routes).

    python rig/mine_routes.py <run>[:<bot-01 raw log>] ... [--out DIR] [--report FILE] [--dry]

Player report, 2026-11-18: bots should learn new paths from the player. A run folder has
bot-NN.notes.jsonl; the player's walk comes from bot 01's "human pos" notes (FTB326) or, for the
older PC sessions, from bot 01's raw log (the player is soldier object 4; given after a colon).
Only the player's own sessions count (player_run: session.log beside the run folder); in a
rig room soldier 4 is the rig host. The map and mode of each stretch come from bot 01's "map: loaded" notes; lobby and after-match
time (game phases 1, 6, 7, as rig/learn_cells.py) is left out.

  - The walk is cut into lives (a death, a jump of JUMP_M, or no position for GAP_S) and resampled
    every SAMPLE_M.
  - An off stretch: OFF_M or more from every stored lane point of the map's set (main and flank,
    same floor when the height is known), for MIN_STRETCH_M of walking at least.
  - Off stretches from different lives that run together (SAME_SHARE of one within SAME_M of the
    other) are one way; a way walked in MIN_LIVES lives or more is a candidate.
  - The lane: SEAL base -> points along the player's stretch -> Mercenary base, built and checked
    as a flank lane is (brain/lane_data._flank_way: the planner's own legs, no doubling back, at
    most FLANK_RATIO times the shortest way, centred off the walls, every stretch clear of the
    mesh and walked both ways, a stop point outside the bases, not running with a stored lane).
    At most MAX_ROUTES per set, most-walked first.

Writes brain/data/learned/routes/<map>.json (the lane file's shape: 'modes' -> set index as in
brain/data/lanes/<map>.json, each set's 'lanes' of kind 'player' with 'lives' and 'runs') and a
short report with each way's game position, why a candidate was not kept, and how much of the
player's walking was off every lane. A map whose runs give no kept way gets no file.
"""
import argparse
import json
import math
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
NET = os.path.dirname(HERE)
BOTS = os.path.dirname(NET)
for p in (NET, BOTS):
    if p not in sys.path:
        sys.path.insert(0, p)

OUT = os.path.join(BOTS, "brain", "data", "learned", "routes")
SAMPLE_M = 2.0
JUMP_M = 8.0          # a jump this far between two positions under GAP_S apart is a respawn
GAP_S = 5.0
OFF_M = 12.0          # a lane point is within this of most ground a lane's bots walk
FLOOR_M = 2.5
MIN_STRETCH_M = 20.0
SAME_M = 8.0
SAME_SHARE = 0.5
MIN_LIVES = 2
MAX_ROUTES = 2
VIA_M = 15.0          # points along the player's stretch handed to the lane builder, this far apart
OFF_PHASES = (1, 6, 7)

HUMAN_RE = re.compile(r"^human pos (-?[\d.]+) (-?[\d.]+) (-?[\d.]+) \S+ (alive|dead)")
MAP_RE = re.compile(r"^map: (?:loaded )?[^(]*\(mission \d+, ([a-z0-9-]+) ([A-Z]+)\)")
PHASE_RE = re.compile(r"^game phase \d+ -> (\d+)")


# ------------------------------------------------------------------------------------ reading
def _notes(path):
    out = []
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            for line in fh:
                try:
                    r = json.loads(line)
                except ValueError:
                    continue
                if r.get("ev") == "note" and isinstance(r.get("t"), (int, float)):
                    out.append((float(r["t"]), str(r.get("text", ""))))
    except OSError:
        pass
    return out


def timeline(notes):
    """[(t, map id, mode, playing)] from bot 01's notes: the map in play and whether the game is."""
    out, mid, mode, phase = [], None, None, None
    for t, text in notes:
        m = MAP_RE.match(text)
        if m and "assuming" not in text and " -> " not in text:
            mid, mode = m.group(1), m.group(2)
        m = PHASE_RE.match(text)
        if m:
            phase = int(m.group(1))
        if text.startswith("new round") or text.startswith("round reset"):
            phase = None
        out.append((t, mid, mode, phase not in OFF_PHASES))
    return out


def at(tl, t):
    """(map id, mode, playing) at time t: the last timeline entry at or before t."""
    lo, hi = 0, len(tl)
    while lo < hi:
        m = (lo + hi) // 2
        if tl[m][0] <= t:
            lo = m + 1
        else:
            hi = m
    if lo == 0:
        return (None, None, False)
    return tl[lo - 1][1:]


def walk_from_notes(notes):
    """[(t, x m, z m, height m or None)] and death times from bot 01's "human pos" notes."""
    walk, deaths, alive = [], [], True
    for t, text in notes:
        m = HUMAN_RE.match(text)
        if not m:
            continue
        now = m.group(4) == "alive"
        if alive and not now:
            deaths.append(t)
        alive = now
        if now:
            walk.append((t, float(m.group(1)), float(m.group(2)), float(m.group(3))))
    return walk, deaths


def walk_from_raw(path):
    from rig import camper_audit as C
    sold = {}
    C.read_raw(path, sold)
    h = sold.get(C.HUMAN)
    if h is None:
        return [], []
    return [(t, x / 10.0, z / 10.0, None) for t, x, z in h.track], [t for t, _ in h.deaths]


def player_run(run):
    """A run of the player's own sessions (session-*/run-*, with session.log beside it). In a rig
    room soldier 4 is the rig host standing at a SEAL spawn, not the player: such runs are left out."""
    return os.path.isfile(os.path.join(os.path.dirname(os.path.abspath(run.rstrip("/"))), "session.log"))


def read_run(spec):
    """{(map id, mode): [life, ...]}, each life [(x, z, h)] every SAMPLE_M, for one run."""
    run, _, raw = spec.partition(":")
    notes = _notes(os.path.join(run, "bot-01.notes.jsonl"))
    tl = timeline(notes)
    walk, deaths = walk_from_notes(notes)
    if not walk:
        raw = raw or os.path.join(run, "bot-01.jsonl")
        walk, deaths = walk_from_raw(raw)
    return lives(walk, deaths, tl)


def lives(walk, deaths, tl):
    out, cur, key = {}, [], None
    deaths = sorted(deaths)
    di = 0

    def close():
        if cur and key is not None and key[0]:
            out.setdefault(key, []).append(resample(cur))

    last = None
    for t, x, z, h in walk:
        mid, mode, playing = at(tl, t)
        k = (mid, mode) if playing else None
        died = False
        while di < len(deaths) and deaths[di] <= t:
            died = True
            di += 1
        cut = (died or k != key or last is None or t - last[0] > GAP_S
               or math.hypot(x - last[1], z - last[2]) > JUMP_M)
        if cut:
            close()
            cur, key = [], k
        if k is not None:
            cur.append((x, z, h))
        last = (t, x, z)
    close()
    return out


def resample(pts, step=SAMPLE_M):
    if not pts:
        return []
    out, acc = [pts[0]], 0.0
    for a, b in zip(pts, pts[1:]):
        acc += math.hypot(b[0] - a[0], b[1] - a[1])
        if acc >= step:
            out.append(b)
            acc = 0.0
    return out


# ------------------------------------------------------------------------------------ mining
class Near:
    """Nearest stored lane point, by 10 m buckets."""

    def __init__(self, pts):
        self.cells = {}
        for q in pts:
            self.cells.setdefault((int(q[0] // 10.0), int(q[1] // 10.0)), []).append(q)

    def dist(self, p, reach=3):
        cx, cz = int(p[0] // 10.0), int(p[1] // 10.0)
        best = 1e9
        for ix in range(cx - reach, cx + reach + 1):
            for iz in range(cz - reach, cz + reach + 1):
                for q in self.cells.get((ix, iz), ()):
                    if p[2] is not None and abs(p[2] - q[2]) >= FLOOR_M:
                        continue
                    best = min(best, math.hypot(p[0] - q[0], p[1] - q[1]))
        return best


def length(pts):
    return sum(math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in zip(pts, pts[1:]))


def stretches(life, near, off_m=OFF_M, min_m=MIN_STRETCH_M):
    """Maximal runs of points OFF_M or more from every lane point, MIN_STRETCH_M long at least."""
    out, cur = [], []
    for p in life:
        if near.dist(p) >= off_m:
            cur.append(p)
        else:
            if length(cur) >= min_m:
                out.append(cur)
            cur = []
    if length(cur) >= min_m:
        out.append(cur)
    return out


def share(a, b, m=SAME_M):
    if not a:
        return 0.0
    nb = Near(b)
    return sum(1 for p in a if nb.dist(p, reach=1) < m) / float(len(a))


def ways(found):
    """found: [(life id, run, stretch)]. Groups of stretches that run together, most lives first:
    [{'stretch': longest, 'lives': n, 'runs': n, 'members': [...]}]."""
    order = sorted(found, key=lambda f: -length(f[2]))
    groups = []
    for f in order:
        for g in groups:
            r = g["members"][0][2]
            if share(f[2], r) >= SAME_SHARE or share(r, f[2]) >= SAME_SHARE:
                g["members"].append(f)
                break
        else:
            groups.append({"members": [f]})
    for g in groups:
        g["stretch"] = g["members"][0][2]
        g["lives"] = len({m[0] for m in g["members"]})
        g["runs"] = len({m[1] for m in g["members"]})
    groups.sort(key=lambda g: (-g["lives"], -g["runs"], -length(g["stretch"])))
    return groups


def vias(stretch, via_m=VIA_M):
    """Points along the stretch, VIA_M apart, ends inside by a few metres."""
    if not stretch:
        return []
    out, acc = [stretch[min(2, len(stretch) - 1)]], 0.0
    for a, b in zip(stretch, stretch[1:]):
        acc += math.hypot(b[0] - a[0], b[1] - a[1])
        if acc >= via_m:
            out.append(b)
            acc = 0.0
    end = stretch[max(0, len(stretch) - 3)]
    if math.hypot(end[0] - out[-1][0], end[1] - out[-1][1]) > via_m / 3.0:
        out.append(end)
    return out


def build(gr, s, stretch, kept, D):
    """A player lane through the stretch: (points, None) or (None, why not)."""
    nav = gr.nav
    a, b = gr.node(s["seal"]), gr.node(s["terr"])
    if a is None or b is None:
        return None, "no base cell"
    direct = nav.find_path_nodes(a, b)
    if not direct:
        return None, "no way between the bases"
    best_len = D.length([gr.metres(n) for n in direct])
    nodes, prev_h = [], None
    for x, z, h in vias(stretch):
        if h is None:
            h = prev_h if prev_h is not None else _lane_h(s, x, z)
        n = nav.nearest_node(x * 10.0, h * 10.0, z * 10.0)
        if n is None or D._d2(gr.metres(n), (x, z)) > 3.0:
            return None, "(%.0f, %.0f) is not on a walkable cell" % (x, z)
        prev_h = gr.metres(n)[2]
        if not nodes or n != nodes[-1]:
            nodes.append(n)
    got, why = D._flank_way(gr, a, b, nodes, best_len, s["seal"], s["terr"], kept)
    if got is None:
        return None, why
    ns, p = got
    return [(round(q[0], 2), round(q[1], 2), round(q[2], 2), 1 if gr.stop(n) else 0) for n, q in zip(ns, p)], None


def _lane_h(s, x, z):
    best, h = 1e9, s["seal"][2]
    for lane in s["lanes"]:
        for q in lane:
            d = math.hypot(q[0] - x, q[1] - z)
            if d < best:
                best, h = d, q[2]
    return h


def mine(walks, load_map=None, log=None):
    """walks: {(map id, mode): [(run, life id, life)]}. {map id: (file dict, report rows)}."""
    from brain import lane_data as D
    if load_map is None:
        from brain.worldmap import load_map
    by_set = {}
    for (mid, mode), ls in walks.items():
        lf = _lane_file(D, mid)
        i = (lf.get("modes") or {}).get(mode)
        if i is None:
            continue
        by_set.setdefault((mid, i), {"modes": set(), "lives": []})
        by_set[(mid, i)]["modes"].add(mode)
        by_set[(mid, i)]["lives"] += ls
    out = {}
    for (mid, i), got in sorted(by_set.items()):
        mode = sorted(got["modes"])[0]
        s = D.load(mid, mode, flanks=True)
        if s is None:
            continue
        near = Near([q for lane in s["lanes"] for q in lane])
        walked = off = 0.0
        found = []
        for run, lid, life in got["lives"]:
            walked += length(life)
            for st in stretches(life, near):
                off += length(st)
                found.append((lid, run, st))
        rows = {"set": i, "modes": sorted(got["modes"]), "lives": len(got["lives"]),
                "runs": len({r for r, _, _ in got["lives"]}), "walked": walked, "off": off,
                "kept": [], "not": []}
        cands = [g for g in ways(found) if g["lives"] >= MIN_LIVES]
        rows["once"] = len([g for g in ways(found) if g["lives"] < MIN_LIVES])
        lanes = []
        if cands:
            gr = D._Ground(load_map(mid, mode))
            kept = [list(l) for l in s["lanes"]]
            for g in cands:
                if len(lanes) >= MAX_ROUTES:
                    break
                c = g["stretch"][len(g["stretch"]) // 2]
                pts, why = build(gr, s, g["stretch"], kept, D)
                if pts is None:
                    rows["not"].append("(%.0f, %.0f), %d lives: %s" % (c[0] * 10, c[1] * 10, g["lives"], why))
                    continue
                kept.append(pts)
                lanes.append({"length": round(D.length(pts), 1), "kind": "player", "points": [list(q) for q in pts],
                              "lives": g["lives"], "runs": g["runs"]})
                rows["kept"].append("(%.0f, %.0f), %d lives in %d runs: %.0f m lane" % (
                    c[0] * 10, c[1] * 10, g["lives"], g["runs"], D.length(pts)))
        if lanes:
            f = out.setdefault(mid, {"map": mid, "modes": {}, "sets": {}})
            f["sets"][str(i)] = {"seal": list(s["seal"]), "terr": list(s["terr"]), "lanes": lanes}
            for m, j in (_lane_file(D, mid).get("modes") or {}).items():
                if j == i:
                    f["modes"][m] = i
        out.setdefault(mid + "#rows", []).append(rows)
    return out


def _lane_file(D, mid):
    try:
        with open(os.path.join(D.DATA_DIR, "%s.json" % mid), encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return {}


def report(out):
    lines = ["# Player routes", ""]
    for key in sorted(k for k in out if k.endswith("#rows")):
        mid = key[:-5]
        for r in out[key]:
            lines.append("## %s set %d (%s): %d lives in %d runs, %.0f m walked, %.0f %% off every lane" % (
                mid, r["set"], ", ".join(r["modes"]), r["lives"], r["runs"], r["walked"],
                100.0 * r["off"] / max(1.0, r["walked"])))
            for k in r["kept"]:
                lines.append("- kept %s" % k)
            for k in r["not"]:
                lines.append("- not kept %s" % k)
            if r["once"]:
                lines.append("- %d off-lane ways walked in one life only (need %d)" % (r["once"], MIN_LIVES))
    return "\n".join(lines) + "\n"


def write(out, out_dir=OUT):
    os.makedirs(out_dir, exist_ok=True)
    done = []
    for mid, f in out.items():
        if mid.endswith("#rows"):
            continue
        path = os.path.join(out_dir, "%s.json" % mid)
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(f, fh, indent=1)
            fh.write("\n")
        done.append(path)
    return done


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("runs", nargs="+", help="run folder, or run folder:bot-01 raw log")
    ap.add_argument("--out", default=OUT)
    ap.add_argument("--report")
    ap.add_argument("--dry", action="store_true")
    a = ap.parse_args(argv)
    walks, rig = {}, 0
    for spec in a.runs:
        if not player_run(spec.partition(":")[0]):
            rig += 1
            continue
        run = os.path.basename(spec.partition(":")[0].rstrip("/"))
        for key, ls in read_run(spec).items():
            for j, life in enumerate(ls):
                walks.setdefault(key, []).append((run, "%s/%d" % (run, j), life))
    out = mine(walks)
    text = report(out)
    if rig:
        text += "\n%d rig run(s) left out: soldier 4 there is the rig host, not the player.\n" % rig
    if not a.dry:
        write(out, a.out)
    if a.report:
        with open(a.report, "w") as fh:
            fh.write(text)
    sys.stdout.write(text)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
