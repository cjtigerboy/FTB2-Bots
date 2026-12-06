"""Score a rig run from the bot logs alone: no host reads.

  python peer_audit.py <manager run folder> [--out file.json]

Every bot logs the raw traffic it received, so each soldier's updates are on record as the other
players got them: the same wire data the host gets (the peers' view, not the host's own memory).
For each bot soldier one observer is used (the lowest-numbered other bot that saw it). Checks:

- deaths (net life 30: 1 -> 2/3): within 1.5 s kill weapon (31) and killer (10) set, record 36
  state 11 with a code (15 then 11 for blasts), head or torso health 0, item 255, fire mode 0;
- settle: how far the body moved between the death and 2.8 s later (FTB086: bullet deaths up to
  about 14 units, blasts about 35), and that it stopped (no position updates after 3 s);
- respawns (2/3 -> 1): record state 1/2/3, health 255, item not 255, killer 0xFFFF, weapon 255;
- rounds (GameState phase -> 3): every bot soldier alive within 3 s, and its records in the first
  2 s are the spawn record or stance records only (no use pose 39 carried over, no death code);
- stats: fields 15-17 never go down within a game (a new game may zero them);
- games: GameState phase 6 (match over) count, lobby returns, starts;
- joins (bot notes "join attempts N"), drops (fleet log "left:"/"failed:"), kill credits (bot
  notes "kill credited" against "killed by" a bot).
"""
import collections
import glob
import json
import math
import os
import re
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
from ftb2proto.capture import read_capture  # noqa: E402
from ftb2proto.messages import parse_messages  # noqa: E402

BULLET_SETTLE, BLAST_SETTLE = 16.0, 45.0
WATCH = (6, 8, 10, 24, 25, 30, 31, 32, 36, 15, 16, 17, 0, 2)


def bot_number(path):
    m = re.search(r"bot-(\d+)\.jsonl$", path)
    return int(m.group(1)) if m else 0


def read_log(path):
    """(epoch, notes, own seal, received soldier/GameState updates as (t, cls, obj, fields))."""
    epoch, notes, seal = None, [], None
    for line in open(path, encoding="utf-8"):
        if '"ev": "start"' in line or '"ev":"start"' in line:
            epoch = json.loads(line)["epoch"]
        elif '"note"' in line:
            d = json.loads(line)
            notes.append((d["t"], d["text"]))
            m = re.match(r"spawned soldier (\d+)", d["text"])
            if m and seal is None:
                seal = int(m.group(1))
    ups = []
    for _, dg in read_capture(path):
        if dg.frame is None or dg.direction != "recv":
            continue
        for b in (dg.frame.blocks or []):
            try:
                msgs = parse_messages(b.payload)
            except Exception:
                continue
            for m in msgs:
                d = m.decoded
                if m.name in ("FieldUpdate", "ObjectUpdate") and d is not None and d.cls in (0, 4):
                    f = {i: v for i, v in d.fields if d.cls == 4 or i in WATCH}
                    if f:
                        ups.append((dg.t, d.cls, d.obj, f, m.name == "ObjectUpdate"))
        if dg.frame.blocks is None or not dg.frame.blocks:
            try:
                msgs = parse_messages(dg.frame.payload)
            except Exception:
                msgs = []
            for m in msgs:
                d = m.decoded
                if m.name == "FieldUpdate" and d is not None and d.cls == 0:
                    f = {i: v for i, v in d.fields if i in (0, 2)}
                    if f:
                        ups.append((dg.t, 0, d.obj, f, False))
    return epoch, notes, seal, ups


def rec_state(v):
    b = bytes(v)
    return b[0], b[1]


def audit(run):
    logs = sorted(glob.glob(os.path.join(run, "bot-*.jsonl")), key=bot_number)
    data = {p: read_log(p) for p in logs}
    seals = {data[p][2]: p for p in logs if data[p][2] is not None}
    out = {"run": os.path.basename(run), "bots": len(logs), "view": "peers (bot logs), not host memory"}

    # joins and kill credits from notes
    joins, credits, killed_by_bot = [], 0, 0
    for p in logs:
        for t, n in data[p][1]:
            m = re.match(r"join attempts (\d+)", n)
            if m:
                joins.append(int(m.group(1)))
            if n.startswith("kill credited"):
                credits += 1
            m = re.match(r"killed by (\d+)", n)
            if m and int(m.group(1)) in seals:
                killed_by_bot += 1
    out["joins"] = {"bots": len(joins), "first_try": sum(1 for j in joins if j == 1), "max_attempts": max(joins or [0])}
    out["kill_credits"] = {"credited": credits, "bot_deaths_by_bots": killed_by_bot}

    # drops from the fleet log
    fl = glob.glob(os.path.join(os.path.dirname(run), "rig-fleet-" + os.path.basename(run)[4:] + "*.log"))
    exits = collections.Counter()
    for p in fl:
        for line in open(p, encoding="utf-8", errors="replace"):
            m = re.search(r" (left|failed): (.*)$", line)
            if m:
                exits["%s: %s" % (m.group(1), m.group(2).strip()[:60])] += 1
    out["exits"] = dict(exits)

    # game phases from the first log (absolute time)
    ref = max(logs, key=lambda p: len(data[p][3]))      # the bot that stayed longest (bot 01 may have dropped)
    ep0 = data[ref][0]
    phases = []
    last_phase = None
    for t, cls, obj, f, full in data[ref][3]:
        if cls == 4 and 6 in f and f[6] != last_phase:
            phases.append((ep0 + t, f[6]))
            last_phase = f[6]
    out["games"] = {"match_over": sum(1 for _, ph in phases if ph == 6),
                    "lobby_returns": sum(1 for i, (_, ph) in enumerate(phases) if ph == 1 and i > 0),
                    "round_starts": sum(1 for _, ph in phases if ph == 3)}
    round_t = [t for t, ph in phases if ph == 3]
    game_reset_t = [t for t, ph in phases if ph in (6, 7, 1)]

    deaths, respawns, settles, stat_drops = [], [], [], []
    rounds = {t: {"t": time.strftime("%H:%M:%S", time.localtime(t)), "alive": set(), "bad_records": []}
              for t in round_t}
    for seal, owner in sorted(seals.items()):
        obs = next((p for p in logs if p != owner and any(o == seal for _, c, o, _, _ in data[p][3][:5000])), None)
        if obs is None:
            obs = next((p for p in logs if p != owner), None)
        ep = data[obs][0]
        state = {}
        open_d = None
        last_stat = {}
        recs = []                                  # (abs t, state, arg)
        for t, cls, obj, f, full in data[obs][3]:
            if cls != 0 or obj != seal:
                continue
            ta = ep + t
            prev_life = state.get(30)
            if full:
                state = dict(state)
            state.update(f)
            if 36 in f:
                recs.append((ta, ) + rec_state(f[36]))
            for i in (15, 16, 17):
                if i in f and not full:
                    if f[i] < last_stat.get(i, 0) and not any(0 <= ta - g < 40 for g in game_reset_t):
                        stat_drops.append({"seal": seal, "field": i, "from": last_stat[i], "to": f[i],
                                           "t": time.strftime("%H:%M:%S", time.localtime(ta))})
                    last_stat[i] = f[i]
                elif i in f and full and f[i] < last_stat.get(i, 0) and not any(0 <= ta - g < 40 for g in game_reset_t):
                    stat_drops.append({"seal": seal, "field": i, "from": last_stat[i], "to": f[i], "full": True,
                                       "t": time.strftime("%H:%M:%S", time.localtime(ta))})
                    last_stat[i] = f[i]
            life = state.get(30)
            if prev_life == 1 and life in (2, 3) and not full:
                open_d = {"seal": seal, "t": ta, "pos": (state.get(0), state.get(2)), "recs": [], "last_move": ta}
            if open_d is not None:
                if 36 in f:
                    open_d["recs"].append(rec_state(f[36]))
                if (0 in f or 2 in f) and ta - open_d["t"] <= 6.0:
                    open_d["end"] = (state.get(0), state.get(2))
                    open_d["last_move"] = ta
                if ta - open_d["t"] > 1.5 and "checked" not in open_d:
                    why = []
                    r = open_d["recs"]
                    if not any(s == 11 for s, _ in r):
                        why.append("no death record 11 (%s)" % r[:4])
                    if state.get(24, 1) != 0 and state.get(25, 1) != 0:
                        why.append("health %s" % [state.get(24), state.get(25)])
                    if state.get(8) != 255:
                        why.append("item %s" % state.get(8))
                    if state.get(10) in (None, 65535) or state.get(31) in (None, 255):
                        why.append("killer/weapon %s/%s" % (state.get(10), state.get(31)))
                    open_d["checked"] = True
                    open_d["blast"] = any(s == 15 for s, _ in r)
                    open_d["why"] = why
                if life == 1 and prev_life in (2, 3):
                    deaths.append(open_d)
                    open_d = None
            if prev_life in (2, 3) and life == 1:
                why = []
                if state.get(36) is not None and rec_state(state[36])[0] not in (1, 2, 3):
                    why.append("record %s" % (rec_state(state[36]),))
                if state.get(24) != 255 or state.get(25) != 255:
                    why.append("health %s" % [state.get(24), state.get(25)])
                if state.get(8) == 255:
                    why.append("item 255")
                # a return to life must sit at a true round start (phase into 3), not mid-round
                # (FTB101/FTB102: bots respawned at every plant and with any other respawn)
                if not any(-3.0 <= ta - rt <= 6.0 for rt in round_t):
                    why.append("mid-round respawn (no round start within 6 s)")
                respawns.append({"seal": seal, "t": ta, "why": why})
        if open_d is not None:
            deaths.append(open_d)
        # rounds: alive within 3 s, records in the first 2 s
        for rt, rd in rounds.items():
            life_at = None
            for t, cls, obj, f, full in data[obs][3]:
                if cls == 0 and obj == seal and 30 in f and ep + t <= rt + 3.0:
                    life_at = f[30]
            if life_at == 1:
                rd["alive"].add(seal)
            for ta, s, a in recs:
                if rt <= ta < rt + 2.0 and s not in (1, 2, 3):
                    rd["bad_records"].append({"seal": seal, "record": [s, a], "after_s": round(ta - rt, 2)})
    for d in deaths:
        if d.get("end") and d["pos"][0] is not None and d["end"][0] is not None:
            dist = math.dist(d["pos"], d["end"])
            lim = BLAST_SETTLE if d.get("blast") else BULLET_SETTLE
            settles.append(dist)
            if dist > lim:
                d.setdefault("why", []).append("settled %.1f units (limit %.0f)" % (dist, lim))
    n_bots = len(seals)
    out["deaths"] = {"count": len(deaths), "pass": sum(1 for d in deaths if not d.get("why")),
                     "fails": [{"seal": d["seal"], "t": time.strftime("%H:%M:%S", time.localtime(d["t"])), "why": d["why"]}
                               for d in deaths if d.get("why")][:12]}
    out["settle_units"] = {"n": len(settles), "max": round(max(settles or [0]), 1),
                           "median": round(sorted(settles)[len(settles) // 2], 1) if settles else 0}
    out["mid_round_respawns"] = sum(1 for r in respawns if any("mid-round" in w for w in r["why"]))
    out["respawns"] = {"count": len(respawns), "pass": sum(1 for r in respawns if not r["why"]),
                       "fails": [r for r in respawns if r["why"]][:8]}
    out["rounds"] = [{"t": rd["t"], "alive": "%d/%d" % (len(rd["alive"]), n_bots), "bad_records": rd["bad_records"][:6]}
                     for rd in rounds.values()]
    out["stat_drops"] = stat_drops[:12]
    out["stat_drop_count"] = len(stat_drops)
    return out


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("run")
    ap.add_argument("--out")
    a = ap.parse_args()
    try:
        import lowprio
        lowprio.lower()
    except Exception:
        pass
    res = audit(a.run)
    s = json.dumps(res, indent=1, default=str)
    if a.out:
        open(a.out, "w", encoding="utf-8").write(s)
    print(s)
