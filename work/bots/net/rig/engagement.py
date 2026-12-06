"""Engagement statistics of a fleet run, from the bots' own logs (no host access needed).

  python engagement.py <run folder> [--json out.json]

Per bot life (spawn or round reset to death or the next reset): time to first sight of an enemy
(first "brain engage"), first Hit landed, first kill; shots fired (field 33 steps), Hits landed,
kills, deaths; share of alive time in each brain state; position samples every second. Over the
whole run: kills per minute, how many lives ever saw an enemy, shots and Hits per kill, the
nearest-enemy distance over time, both teams' heat maps on a 10 m grid (top cells), and how
often several bots stood inside one grenade radius (7 m).
"""
import argparse
import collections
import glob
import json
import math
import os
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from ftb2proto.capture import read_capture  # noqa: E402

CELL = 100.0          # units (10 m)
GRENADE_R = 70.0      # units


def bot_log(path, team):
    t0 = None
    with open(path, encoding="utf-8") as f:
        for line in f:
            if '"start"' in line:
                try:
                    t0 = json.loads(line).get("epoch")
                except ValueError:
                    pass
                break
    lives, cur = [], None
    states = collections.Counter()
    last_state = None
    pos = []
    seal = None
    shots_last = None
    # notes and own sends in time order
    with open(path, encoding="utf-8") as f:
        recs = [json.loads(l) for l in f if '"note"' in l]
    notes = [(r["t"], r["text"]) for r in recs]
    for t, text in notes:
        if text.startswith("spawned soldier") or text.startswith("round reset"):
            m = re.search(r"soldier (\d+)", text)
            if m:
                seal = int(m.group(1))
            if cur:
                cur["end"] = t
                lives.append(cur)
            cur = dict(start=t, sight=None, first_hit=None, first_kill=None, hits=0, kills=0, died=None, shots=0)
            last_state = (t, "respawn")
            continue
        if cur is None:
            continue
        if text.startswith("brain "):
            st = text[6:].split(":")[0]
            if last_state:
                states[last_state[1]] += t - last_state[0]
            last_state = (t, st)
            if st == "engage" and cur["sight"] is None:
                cur["sight"] = t - cur["start"]
        elif text.startswith("hit ") and " at " in text:
            cur["hits"] += 1
            if cur["first_hit"] is None:
                cur["first_hit"] = t - cur["start"]
        elif text.startswith("kill credited"):
            cur["kills"] += 1
            if cur["first_kill"] is None:
                cur["first_kill"] = t - cur["start"]
        elif text.startswith("death sent"):
            cur["died"] = t - cur["start"]
            if last_state:
                states[last_state[1]] += t - last_state[0]
            last_state = None
    if cur:
        cur["end"] = notes[-1][0] if notes else cur["start"]
        lives.append(cur)
    # positions and shots from our own sends
    last_t = -9
    for _, dg in read_capture(path):
        t = dg.t
        if dg.direction != "send":
            continue
        for m in dg.messages:
            if m.name == "FieldUpdate" and m.decoded and m.decoded.cls == 0 and m.decoded.obj == seal:
                f = dict(m.decoded.fields)
                if 33 in f:
                    for lf in lives:
                        if lf["start"] <= t <= lf.get("end", 1e9):
                            lf["shots"] += 1
                            break
                if 0 in f and 2 in f and t - last_t >= 1.0:
                    since = min((t - lf["start"] for lf in lives if lf["start"] <= t), default=999.0)
                    pos.append(((t0 or 0) + t, f[0], f[2], since))
                    last_t = t
    return dict(team=team, lives=lives, states=states, pos=pos, t0=t0)


def pct(v, q):
    v = sorted(x for x in v if x is not None)
    return round(v[min(len(v) - 1, int(q * len(v)))], 1) if v else None


def main():
    sys.path.insert(0, str(HERE))
    import lowprio
    lowprio.lower()
    ap = argparse.ArgumentParser()
    ap.add_argument("run")
    ap.add_argument("--json")
    a = ap.parse_args()
    st = json.load(open(os.path.join(a.run, "status.json"), encoding="utf-8"))
    teams = {b["number"]: b["team"] for b in st["bots"]}
    bots = {}
    for p in sorted(glob.glob(os.path.join(a.run, "bot-*.jsonl"))):
        n = int(re.search(r"bot-(\d+)", p).group(1))
        bots[n] = bot_log(p, teams.get(n, "?"))
    lives = [lf for b in bots.values() for lf in b["lives"]]
    dur = sum((lf.get("died") or (lf["end"] - lf["start"])) for lf in lives)
    states = collections.Counter()
    for b in bots.values():
        states.update(b["states"])
    tot = sum(states.values()) or 1
    kills = sum(lf["kills"] for lf in lives)
    hits = sum(lf["hits"] for lf in lives)
    shots = sum(lf["shots"] for lf in lives)
    t_first = min((p[0] for b in bots.values() for p in b["pos"]), default=0)
    lens = sorted((lf.get("end", lf["start"]) - lf["start"]) for lf in lives if lf.get("died") is None)
    t_last = max((p[0] for b in bots.values() for p in b["pos"]), default=0)
    # nearest enemy distance per second, heat map, grenade-radius clumps
    by_sec = collections.defaultdict(dict)
    for n, b in bots.items():
        for t, x, z, since in b["pos"]:
            by_sec[int(t)][n] = (x, z, b["team"], since)
    nearest, clumps, heat = [], 0, {"seal": collections.Counter(), "terr": collections.Counter()}
    clumps_late = samples_late = 0
    for sec, snap in by_sec.items():
        items = list(snap.items())
        for n, (x, z, tm, since) in items:
            if tm in heat:
                heat[tm][(int(x // CELL), int(z // CELL))] += 1
            d = [math.hypot(x - x2, z - z2) for m, (x2, z2, t2, _s) in items if t2 != tm]
            if d:
                nearest.append(min(d) / 10.0)
            if sum(1 for m, (x2, z2, t2, _s) in items if t2 == tm and math.hypot(x - x2, z - z2) < GRENADE_R) >= 3:
                clumps += 1
                if since > 15.0:
                    clumps_late += 1
            if since > 15.0:
                samples_late += 1
    samples = sum(len(s) for s in by_sec.values()) or 1
    out = {
        "bots": len(bots), "lives": len(lives), "minutes": round((t_last - t_first) / 60.0, 1),
        "kills": kills, "kills_per_min": round(kills / max(0.1, (t_last - t_first) / 60.0), 2),
        "lives_that_saw_enemy": sum(1 for lf in lives if lf["sight"] is not None),
        "time_to_sight_s": {"p50": pct([lf["sight"] for lf in lives], 0.5), "p90": pct([lf["sight"] for lf in lives], 0.9)},
        "time_to_first_hit_s": {"p50": pct([lf["first_hit"] for lf in lives], 0.5)},
        "time_to_first_kill_s": {"p50": pct([lf["first_kill"] for lf in lives], 0.5)},
        "shots": shots, "hits": hits, "shots_per_kill": round(shots / kills, 1) if kills else None,
        "hits_per_kill": round(hits / kills, 1) if kills else None,
        "state_share": {k: round(v / tot, 3) for k, v in states.most_common()},
        "nearest_enemy_m": {"p10": pct(nearest, 0.1), "p50": pct(nearest, 0.5), "p90": pct(nearest, 0.9)},
        "three_in_grenade_radius_share": round(clumps / samples, 3),
        "three_in_grenade_radius_after_15s": round(clumps_late / max(1, samples_late), 3),
        "heat_top": {tm: [[c[0], c[1], n] for c, n in h.most_common(8)] for tm, h in heat.items()},
    }
    print(json.dumps(out, indent=1))
    if a.json:
        json.dump(out, open(a.json, "w", encoding="utf-8"), indent=1)


if __name__ == "__main__":
    main()
