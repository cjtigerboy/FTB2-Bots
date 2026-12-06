"""How the player moves and fights, beside the bots of the same runs (FTB328, switch learned_habits).

    python rig/player_habits.py <run>[:<bot-01 raw log>] ... [--json FILE]

Player report, 2026-11-18: bots should learn from the player's movement and gunplay. Read-only:
it measures; brain/data/learned/habits.json is written from its numbers by hand-checked passes
(bounded, per skill band), not by this tool.

Every soldier as bot 01 received it (raw log: fields 0, 2 position, 5 team, 30 alive, 33 shot
counter, 36 stance; the player is object 4, bot NN is NN*100+2). Bot 01 hears far soldiers only
now and then, so the movement at a shot counts only where the soldier's last position is under
FRESH_S old on both sides of the shot (the same rule for the player and the bots).

Per side (the player; the bots by skill band low < 0.25 <= mid < 0.7 <= high, from status.json):
  - rounds by range band to the nearest living enemy (as kit/combat_bands.py's bands)
  - at the shot: moving share (over MOVE_MS), strafing share (moving across the line to the
    target faster than STRAFE_MS while closing or backing off slower than that), stance share
  - alive time by stance; holds: spells of HOLD_S or more under HOLD_M of movement, from a 1 Hz
    position (the bots' own "pos" notes, the player's raw track sampled the same way): per alive
    minute and median length
"""
import argparse
import bisect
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

from rig.motion_audit import soldier_fields, log_files, _t, _field  # noqa: E402

HUMAN = 4
BANDS = ((0, 5), (5, 12), (12, 25), (25, 40), (40, 999))
STANCE = {2: "stand", 1: "crouch", 3: "prone", 38: "prone", 37: "crouch"}
FRESH_S = 0.6
MOVE_MS = 1.0
STRAFE_MS = 1.5
HOLD_S = 3.0
HOLD_M = 1.0
FIGHT_GAP_S = 3.0      # shots this close together are one fight; the first one opens it
POS_RE = re.compile(r"^pos (-?[\d.]+) (-?[\d.]+) (-?[\d.]+) \S+ (alive|dead)")


def band(d):
    for lo, hi in BANDS:
        if lo <= d < hi:
            return "%d-%s m" % (lo, hi if hi < 999 else "")
    return None


def tier(skill):
    if skill is None:
        return "bots"
    return "high" if skill >= 0.7 else "low" if skill < 0.25 else "mid"


class Track:
    def __init__(self):
        self.t, self.x, self.z, self.alive = [], [], [], []
        self.st_t, self.st = [], []
        self.shots = []
        self.heard = []
        self.team = None
        self._p, self._c33, self._alive = {}, None, True

    def add(self, t, fl, full):
        if not self.heard or t - self.heard[-1] > 0.05:
            self.heard.append(t)
        if 5 in fl and isinstance(fl[5], int) and fl[5]:
            self.team = fl[5]
        if 30 in fl:
            self._alive = fl[30] == 1
        elif full:
            self._alive = True
        if 0 in fl:
            self._p["x"] = float(fl[0])
        if 2 in fl:
            self._p["z"] = float(fl[2])
        if "x" in self._p and "z" in self._p and (0 in fl or 2 in fl or 30 in fl):
            self.t.append(t)
            self.x.append(self._p["x"] / 10.0)
            self.z.append(self._p["z"] / 10.0)
            self.alive.append(self._alive)
        if 36 in fl:
            try:
                s = bytes(fl[36])[0] if isinstance(fl[36], (bytes, bytearray, list, tuple)) else int(fl[36])
            except (TypeError, ValueError, IndexError):
                s = None
            if s in STANCE:
                self.st_t.append(t)
                self.st.append(STANCE[s])
        if 33 in fl and isinstance(fl[33], int):
            if self._c33 is not None and fl[33] != self._c33:
                n = (fl[33] - self._c33) % 256
                if 0 < n < 40 and self._alive:
                    self.shots.append((t, n))
            self._c33 = fl[33]

    def i_at(self, t):
        return bisect.bisect_right(self.t, t) - 1

    def at(self, t, stale=3.0):
        i = self.i_at(t)
        if i < 0 or t - self.t[i] > stale or not self.alive[i]:
            return None
        return self.x[i], self.z[i]

    def pos_at(self, t):
        """The last position at or before t (raw tracks carry changes only), or None when dead."""
        i = self.i_at(t)
        if i < 0 or not self.alive[i]:
            return None
        return self.x[i], self.z[i]

    def heard_near(self, a, b):
        """Bot 01 heard this soldier (any field) between a and b."""
        i = bisect.bisect_left(self.heard, a)
        return i < len(self.heard) and self.heard[i] <= b

    def velocity(self, t, half=0.5):
        """(vx, vz) in m/s from t - half to t + half, when bot 01 heard the soldier within FRESH_S
        of both ends (no position change while heard is no move)."""
        a, b = t - half, t + half
        if not (self.heard_near(a - FRESH_S, a) and self.heard_near(b, b + FRESH_S)):
            return None
        p, q = self.pos_at(a), self.pos_at(b)
        if p is None or q is None:
            return None
        return (q[0] - p[0]) / (2 * half), (q[1] - p[1]) / (2 * half)

    def stance(self, t):
        i = bisect.bisect_right(self.st_t, t) - 1
        return self.st[i] if i >= 0 else "stand"


def read_raw(path):
    tracks = {}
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
                    tracks.setdefault(obj, Track()).add(t, fl, full)
    return tracks


def holds(samples):
    """samples: [(t, x, z)] about 1 s apart, alive. (spells, seconds alive, [spell lengths])."""
    lens, alive, start = [], 0.0, None
    for (t0, x0, z0), (t1, x1, z1) in zip(samples, samples[1:]):
        if t1 - t0 > 2.5:
            if start is not None and t0 - start[0] >= HOLD_S:
                lens.append(t0 - start[0])
            start = None
            continue
        alive += t1 - t0
        if start is None:
            start = (t0, x0, z0)
        if math.hypot(x1 - start[1], z1 - start[2]) > HOLD_M:
            if t0 - start[0] >= HOLD_S:
                lens.append(t0 - start[0])
            start = (t1, x1, z1)
    if start is not None and samples and samples[-1][0] - start[0] >= HOLD_S:
        lens.append(samples[-1][0] - start[0])
    return lens, alive


def one_hz(track):
    """[(t, x, z)] once a second while alive and heard (a gap over 2.5 s unheard breaks it)."""
    out = []
    if not track.heard:
        return out
    t, end = track.heard[0], track.heard[-1]
    while t <= end:
        p = track.pos_at(t)
        if p is not None and track.heard_near(t - 2.5, t):
            out.append((t, p[0], p[1]))
        t += 1.0
    return out


def notes_pos(path):
    out = []
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            for line in fh:
                try:
                    r = json.loads(line)
                except ValueError:
                    continue
                if r.get("ev") != "note":
                    continue
                m = POS_RE.match(str(r.get("text", "")))
                if m and m.group(4) == "alive":
                    out.append((float(r["t"]), float(m.group(1)), float(m.group(2))))
    except OSError:
        pass
    return out


class Fights:
    """Fights of one soldier: shots under FIGHT_GAP_S apart. Opening range, and whether he was
    prone at any shot of it."""

    def __init__(self, a):
        self.a, self.last, self.prone = a, None, False

    def shot(self, t, dist, stance):
        if self.last is None or t - self.last >= FIGHT_GAP_S:
            self.close()
            self.a["fights"] += 1
            if dist is not None:
                self.a["open_m"].append(dist)
        self.prone = self.prone or stance == "prone"
        self.last = t

    def close(self):
        if self.last is not None and self.prone:
            self.a["prone_fights"] += 1
        self.last, self.prone = None, False


def blank():
    return {"rounds": collections.Counter(), "shots": 0, "moving": 0, "strafing": 0, "fresh": 0,
            "stance_shot": collections.Counter(), "stance_time": collections.Counter(),
            "holds": [], "alive_s": 0.0, "open_m": [], "fights": 0, "prone_fights": 0}


HUMAN_RE = re.compile(r"^human pos (-?[\d.]+) (-?[\d.]+) (-?[\d.]+) (\S+) (alive|dead) shots (\d+)")


def measure_notes(run, acc, playing, offs, st):
    """No raw log: the player from bot 01's "human pos" notes (FTB326), the bots from their own
    "pos" notes. Rounds by range (nearest living enemy bot that second), stance time, holds; the
    movement at the shot needs the raw log."""
    teams = {b.get("number"): b.get("team") for b in st.get("bots", [])}
    players = st.get("players") or {}
    me_team = next((k for k, v in players.items() if v), None)
    enemy = {}
    for n, team in teams.items():
        if n is None or team == me_team:
            continue
        for t, x, z in notes_pos(os.path.join(run, "bot-%02d.notes.jsonl" % n)):
            enemy.setdefault(int(round(t + offs.get(n, 0.0))), []).append((x, z))
    a = acc.setdefault("player", blank())
    fights = Fights(a)
    samples, last = [], None
    try:
        fh = open(os.path.join(run, "bot-01.notes.jsonl"), encoding="utf-8", errors="replace")
    except OSError:
        return False
    with fh:
        for line in fh:
            try:
                r = json.loads(line)
            except ValueError:
                continue
            m = HUMAN_RE.match(str(r.get("text", ""))) if r.get("ev") == "note" else None
            if not m:
                continue
            t = float(r["t"])
            if m.group(5) != "alive" or not playing(t):
                last = None
                continue
            x, z, stance, n = float(m.group(1)), float(m.group(2)), m.group(4), int(m.group(6))
            samples.append((t, x, z))
            if last is not None and t - last[0] < 2.0:
                a["stance_time"][last[1]] += t - last[0]
            last = (t, stance)
            if n and me_team:
                near = [math.hypot(px - x, pz - z) for px, pz in enemy.get(int(round(t)), ())]
                fights.shot(t, min(near) if near else None, stance)
                if near:
                    a["rounds"][band(min(near))] += n
                    a["shots"] += 1
                    a["stance_shot"][stance] += 1
    fights.close()
    lens, alive = holds(samples)
    a["holds"] += lens
    a["alive_s"] += alive
    return bool(samples)


def measure(run, raw, acc, player=True):
    from rig import mine_routes as M
    from rig import camper_audit as C
    tracks = read_raw(raw) if log_files(raw) else {}
    try:
        with open(os.path.join(run, "status.json")) as fh:
            st = json.load(fh)
    except (OSError, ValueError):
        st = {}
    tl = M.timeline(M._notes(os.path.join(run, "bot-01.notes.jsonl")))
    offs = C.clock_offsets(C.read_notes(run))

    def playing(t):
        return M.at(tl, t)[2]

    if not player and not tracks:
        return False
    if player and HUMAN not in tracks:
        return measure_notes(run, acc, playing, offs, st)
    skill = {b["obj_base"] + 2: b.get("skill") for b in st.get("bots", []) if b.get("obj_base") is not None}
    num = {b["obj_base"] + 2: b.get("number") for b in st.get("bots", []) if b.get("obj_base") is not None}

    def side(obj):
        return "player" if obj == HUMAN else tier(skill.get(obj))

    living = [(o, tr) for o, tr in tracks.items() if tr.team]
    for obj, tr in living:
        if obj == HUMAN and not player:
            continue                      # the rig host: a target for the bots, not measured
        if obj != HUMAN and obj not in skill:
            continue
        a = acc.setdefault(side(obj), blank())
        fights = Fights(a)
        for t, n in tr.shots:
            if not playing(t):
                continue
            me = tr.at(t)
            if me is None:
                continue
            best = None
            for o2, t2 in living:
                if t2.team == tr.team or o2 == obj:
                    continue
                p = t2.at(t)
                if p is None:
                    continue
                d = math.hypot(p[0] - me[0], p[1] - me[1])
                if best is None or d < best[0]:
                    best = (d, p)
            if best is None:
                continue
            fights.shot(t, best[0], tr.stance(t))
            b = band(best[0])
            a["rounds"][b] += n
            a["shots"] += 1
            a["stance_shot"][tr.stance(t)] += 1
            v = tr.velocity(t)
            if v is None:
                continue
            a["fresh"] += 1
            sp = math.hypot(*v)
            if sp >= MOVE_MS:
                a["moving"] += 1
            d = best[0] or 1e-6
            ux, uz = (best[1][0] - me[0]) / d, (best[1][1] - me[1]) / d
            radial = v[0] * ux + v[1] * uz
            lateral = abs(-v[0] * uz + v[1] * ux)
            if lateral >= STRAFE_MS and abs(radial) < STRAFE_MS:
                a["strafing"] += 1
        fights.close()
        for i in range(1, len(tr.t)):
            if tr.alive[i - 1] and tr.t[i] - tr.t[i - 1] < 2.0 and playing(tr.t[i - 1]):
                a["stance_time"][tr.stance(tr.t[i - 1])] += tr.t[i] - tr.t[i - 1]
        if obj == HUMAN:
            samples = one_hz(tr)
        else:
            off = offs.get(num.get(obj), 0.0) if num.get(obj) else 0.0
            samples = [(t + off, x, z) for t, x, z in notes_pos(os.path.join(run, "bot-%02d.notes.jsonl" % num[obj]))] \
                if num.get(obj) else []
        samples = [p for p in samples if playing(p[0])]
        lens, alive = holds(samples)
        a["holds"] += lens
        a["alive_s"] += alive


def summary(acc):
    out = {}
    for k, a in sorted(acc.items()):
        tot = sum(a["rounds"].values()) or 1
        st = sum(a["stance_time"].values()) or 1
        ss = sum(a["stance_shot"].values()) or 1
        mins = a["alive_s"] / 60.0
        out[k] = {
            "rounds_by_band": {b: round(a["rounds"][b] / float(tot), 3) for b in
                               ["%d-%s m" % (lo, hi if hi < 999 else "") for lo, hi in BANDS]},
            "rounds": sum(a["rounds"].values()),
            "moving_at_shot": round(a["moving"] / float(a["fresh"] or 1), 3),
            "strafing_at_shot": round(a["strafing"] / float(a["fresh"] or 1), 3),
            "shots_with_movement": a["fresh"],
            "stance_at_shot": {s: round(n / float(ss), 3) for s, n in a["stance_shot"].most_common()},
            "stance_time": {s: round(n / float(st), 3) for s, n in a["stance_time"].most_common()},
            "holds_per_alive_min": round(len(a["holds"]) / mins, 2) if mins else None,
            "hold_median_s": round(statistics.median(a["holds"]), 1) if a["holds"] else None,
            "held_share": round(sum(a["holds"]) / a["alive_s"], 3) if a["alive_s"] else None,
            "alive_min": round(mins, 1),
            # FTB328 knobs (learned_habits): hold_share, open_range_m, prone_fight_share
            "hold_share": round(sum(a["holds"]) / a["alive_s"], 3) if a["alive_s"] else None,
            "open_range_m": round(statistics.median(a["open_m"]), 1) if a["open_m"] else None,
            "prone_fight_share": round(a["prone_fights"] / float(a["fights"]), 3) if a["fights"] else None,
            "fights": a["fights"],
        }
    return out


def pooled_bots(acc):
    """One accumulator for every bot side."""
    out = blank()
    for k, a in acc.items():
        if k == "player":
            continue
        for f in ("rounds", "stance_shot", "stance_time"):
            out[f].update(a[f])
        for f in ("shots", "moving", "strafing", "fresh", "fights", "prone_fights", "alive_s"):
            out[f] += a[f]
        out["holds"] += a["holds"]
        out["open_m"] += a["open_m"]
    return out


def habits_file(acc, passes, note="", bots_from=None):
    """brain/data/learned/habits.json (brain/habits.py): the player's knobs and the bots' (from
    bots_from, this build's rig runs, when given; else the bots of the player's own runs)."""
    s = summary({"player": acc.get("player", blank()), "bots": pooled_bots(bots_from or acc)})
    keep = ("hold_share", "open_range_m", "prone_fight_share", "fights", "alive_min")
    return {"note": note or "player report, 2026-11-18: bots learn from the player's play (FTB328)",
            "passes": passes,
            "player": {k: s["player"][k] for k in keep}, "bots": {k: s["bots"][k] for k in keep}}


def lines(s):
    out = []
    for k, v in s.items():
        b = ", ".join("%s %d %%" % (x, round(100 * y)) for x, y in v["rounds_by_band"].items())
        out.append("- %s (%.0f alive min, %d rounds): rounds by range %s" % (k, v["alive_min"], v["rounds"], b))
        out.append("  at the shot: moving %d %%, strafing %d %% (%d shots with movement known); stance %s" % (
            round(100 * v["moving_at_shot"]), round(100 * v["strafing_at_shot"]), v["shots_with_movement"],
            ", ".join("%s %d %%" % (x, round(100 * y)) for x, y in v["stance_at_shot"].items())))
        out.append("  holds %s per alive min, median %s s, %s of alive time; time by stance %s" % (
            v["holds_per_alive_min"], v["hold_median_s"],
            "%d %%" % round(100 * v["held_share"]) if v["held_share"] is not None else "-",
            ", ".join("%s %d %%" % (x, round(100 * y)) for x, y in v["stance_time"].items())))
        out.append("  knobs: hold_share %s, open_range_m %s, prone_fight_share %s (%d fights)" % (
            v["hold_share"], v["open_range_m"], v["prone_fight_share"], v["fights"]))
    return out


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("runs", nargs="+", help="run folder:bot-01 raw log (or a run folder holding bot-01.jsonl)")
    ap.add_argument("--json")
    ap.add_argument("--habits", help="write brain/data/learned/habits.json here (player runs and this build's rig runs)")
    ap.add_argument("--passes", type=int, default=1, help="with --habits: passes taken so far (10 %% a knob each)")
    ap.add_argument("--note", default="")
    a = ap.parse_args(argv)
    from rig.mine_routes import player_run
    acc, rig_acc = {}, {}
    for spec in a.runs:
        run, _, raw = spec.partition(":")
        if not player_run(run):
            sys.stdout.write("- %s left out: a rig run (soldier 4 is the rig host there; the bots are measured, the player side is not)\n"
                             % os.path.basename(run.rstrip("/")))
            measure(run, raw or os.path.join(run, "bot-01.jsonl"), rig_acc, player=False)
            continue
        measure(run, raw or os.path.join(run, "bot-01.jsonl"), acc)
    s = summary(acc)
    sys.stdout.write("\n".join(lines(s)) + "\n")
    if rig_acc:
        sys.stdout.write("rig runs (this build's bots):\n" + "\n".join(lines(summary(rig_acc))) + "\n")
    if a.json:
        with open(a.json, "w") as fh:
            json.dump({"player_runs": s, "rig_runs": summary(rig_acc)}, fh, indent=1)
    if a.habits:
        h = habits_file(acc, a.passes, a.note, bots_from=rig_acc or None)
        if not h["player"]["fights"] or not h["bots"]["fights"]:
            sys.stdout.write("no habits file: the player side or the bot side has no fights\n")
            return 1
        with open(a.habits, "w") as fh:
            json.dump(h, fh, indent=1)
            fh.write("\n")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
