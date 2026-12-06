"""Search the bots' dials so their play matches the player's (FTB498; writes brain/data/learned/dials.json
for brain/dials.py, switch tuned_dials). Needs Optuna in the cloud container only; the bots read the
small JSON it writes.

Player report, 2026-11-19: tune the dials (hold time, role lean, the stall limit) so the bots'
numbers match his recorded sessions, never more accurate than today. The objective is real play:
5-minute rig cards, one per trial, asked and told through a study folder (Optuna journal file),
so any rig can run the trials:

    python rig/tune_dials.py init --study DIR --player <session run>... --base <rig run>...
    python rig/tune_dials.py ask  --study DIR [--n 4]          -> DIR/trial-<N>.json (a dials file)
        (rig: copy it to brain/data/learned/dials.json, switches {"tuned_dials": true}, one 5-min card)
    python rig/tune_dials.py tell --study DIR --trial N --runs <rig run>...
    python rig/tune_dials.py best --study DIR [--out brain/data/learned/dials.json] [--report FILE]

  - Target: rig/player_play.stats() over his session runs: hold_share, hold_median_s, pace_ms.
  - Bots: every bot's own 1 Hz "pos" notes, measured as the player is (holds of 3 s+ within 1 m,
    pace over 1 m/s), lobby time left out. Guard numbers from stats.json: hits per round fired
    (hits / shots) and kills per alive minute.
  - Loss: the sum of each number's relative miss, plus GUARD_W x any rise of a guard number over
    the base runs (the build as it is). best writes only a trial whose guard numbers are within
    GUARD_PCT of the base; the final word is the usual rig A/B (15 % gate).
sim_stats() (brain.sim) is only a smoke check: its maps are toy grids and its bots already hold
as much as the player, so it is no target.
"""
import argparse
import json
import math
import os
import random
import statistics
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
NET = os.path.dirname(HERE)
BOTS = os.path.dirname(NET)
for p in (NET, BOTS):
    if p not in sys.path:
        sys.path.insert(0, p)

from brain import dials as DIALS        # noqa: E402
from rig import player_play as PP       # noqa: E402

TARGETS = ("hold_share", "hold_median_s", "pace_ms")
TUNED = ("brain.roles.LEAN_SHARE", "brain.roles.PUSH_HOLD", "brain.roles.LEAN.rusher.patience",
         "brain.roles.LEAN.flanker.patience", "brain.roles.LEAN.support.patience",
         "brain.roles.LEAN.escort.patience", "brain.states.hunt.STALL_S")
GUARD_W = 5.0
GUARD_PCT = 0.05          # best: guard numbers at most this much over the base runs
SIM_MAPS = ("compound", "alleys")
OUT = os.path.join(BOTS, "brain", "data", "learned", "dials.json")


class _Row:
    __slots__ = ("t", "x", "z", "speed")

    def __init__(self, t, x, z, speed):
        self.t, self.x, self.z, self.speed = t, x, z, speed


def sim_stats(seconds=300.0, seeds=(1, 2, 3)):
    """The sim bots measured as the player is, with hits per round and kills per alive minute."""
    from brain.catalog import Catalog
    from brain.identity import make_lobby
    from brain.interface import GameMode
    from brain.sim import maps
    from brain.sim.world import SimWorld
    cat = Catalog.load()
    holds, paces, alive_s = [], [], 0.0
    rounds = hits = kills = 0
    for mp in SIM_MAPS:
        for seed in seeds:
            rng = random.Random(seed)
            bots = make_lobby(rng, 7, 7, "DAM_MP", GameMode.DEMOLITION, 0.45, cat)
            w = SimWorld(maps.load(mp), bots, GameMode.DEMOLITION, seed=seed, catalog=cat)
            shots = [0]
            orig_shoot = w._shoot

            def shoot(p, wpn, scoped, _o=orig_shoot):
                shots[0] += 1
                return _o(p, wpn, scoped)
            w._shoot = shoot
            dmg = [0]
            orig_damage = w._damage

            def damage(victim, attacker, amount, weapon, _o=orig_damage):
                if attacker is not None and attacker is not victim:
                    dmg[0] += 1
                return _o(victim, attacker, amount, weapon)
            w._damage = damage
            tracks = {id(p): [] for p in w.players}
            per = int(round(1.0 / w.dt))
            steps = int(round(seconds / w.dt))
            for i in range(steps):
                w.step()
                if i % per == 0:
                    for p in w.players:
                        tr = tracks[id(p)]
                        if not p.alive:
                            if tr and tr[-1] is not None:
                                tr.append(None)
                            continue
                        x, z = p.pos.x, p.pos.y
                        last = tr[-1] if tr else None
                        sp = math.hypot(x - last.x, z - last.z) / max(1e-6, w.time - last.t) if last is not None else None
                        tr.append(_Row(w.time, x, z, sp))
            for tr in tracks.values():
                life = []
                for r in tr + [None]:
                    if r is None:
                        if life:
                            holds += PP._holds(life)
                            alive_s += len(life)
                            paces += [q.speed for q in life if q.speed is not None and q.speed >= PP.MOVE_MS]
                        life = []
                    else:
                        life.append(r)
            rounds += shots[0]
            hits += dmg[0]
            kills += sum(p.kills for p in w.players)
    return {"hold_share": sum(holds) / max(1.0, alive_s),
            "hold_median_s": statistics.median(holds) if holds else 0.0,
            "pace_ms": statistics.median(paces) if paces else 0.0,
            "hits_per_round": hits / float(max(1, rounds)),
            "kills_per_alive_min": kills / max(1e-6, alive_s / 60.0)}


def loss(got, target, base):
    miss = sum(abs(got[k] - target[k]) / max(1e-6, abs(target[k])) for k in TARGETS if target.get(k))
    guard = 0.0
    for k in ("hits_per_round", "kills_per_alive_min"):
        if base.get(k):
            guard += max(0.0, got[k] / base[k] - 1.0)
    return miss + GUARD_W * guard


def suggest(trial, name):
    lo, hi = DIALS.SPEC[name]
    if isinstance(lo, tuple):
        a = trial.suggest_float(name + "#lo", lo[0], lo[1])
        b = trial.suggest_float(name + "#hi", hi[0], hi[1])
        return (round(a, 3), round(b, 3))
    return round(trial.suggest_float(name, lo, hi), 3)


def bot_rows(run):
    """{bot number: [rows]} from the bots' own pos notes, alive and in play, clocks lined up."""
    from rig import camper_audit as C
    from rig import mine_routes as M
    notes = C.read_notes(run)
    if not notes:
        return {}
    offs = C.clock_offsets(notes)
    tl = M.timeline(notes.get(1) or notes[min(notes)])
    out = {}
    for n, rows in notes.items():
        off, last, cur = offs.get(n, 0.0), None, []
        for t, text in rows:
            m = PP.POS_RE.match(text)
            if not m:
                continue
            t += off
            if m.group(4) != "alive" or not M.at(tl, t)[2]:
                last = None
                continue
            x, z = float(m.group(1)), float(m.group(2))
            sp = None
            if last is not None and 0.5 < t - last[0] < 1.6:
                sp = math.hypot(x - last[1], z - last[2]) / (t - last[0])
            last = (t, x, z)
            cur.append(_Row(t, x, z, sp))
        out[n] = cur
    return out


def run_stats(runs):
    holds, paces, alive_s = [], [], 0.0
    shots = hits = kills = 0
    bot_alive = 0.0
    for run in runs:
        for rows in bot_rows(run).values():
            holds += PP._holds(rows)
            alive_s += len(rows)
            paces += [q.speed for q in rows if q.speed is not None and q.speed >= PP.MOVE_MS]
        try:
            with open(os.path.join(run, "stats.json")) as fh:
                st = json.load(fh)
        except (OSError, ValueError):
            continue
        tot = st.get("totals") or {}
        shots += int(tot.get("shots") or 0)
        hits += int(tot.get("hits") or 0)
        kills += int(tot.get("kills") or 0)
        bot_alive += sum(float(b.get("alive_s") or 0) for b in st.get("per_bot") or [])
    return {"hold_share": sum(holds) / max(1.0, alive_s),
            "hold_median_s": statistics.median(holds) if holds else 0.0,
            "pace_ms": statistics.median(paces) if paces else 0.0,
            "hits_per_round": hits / float(max(1, shots)),
            "kills_per_alive_min": kills / max(1e-6, bot_alive / 60.0),
            "alive_min": alive_s / 60.0, "runs": len(runs)}


def _storage(study_dir):
    import optuna
    from optuna.storages.journal import JournalFileBackend, JournalFileOpenLock
    path = os.path.join(study_dir, "journal.log")        # (an open() lock: the shared folder has no symlinks)
    return optuna.storages.JournalStorage(JournalFileBackend(path, lock_obj=JournalFileOpenLock(path)))


def _study(study_dir, seed=7):
    import optuna
    optuna.logging.set_verbosity(optuna.logging.WARNING)
    return optuna.create_study(study_name="dials", storage=_storage(study_dir), load_if_exists=True,
                               direction="minimize", sampler=optuna.samplers.TPESampler(seed=seed))


def _meta(study_dir, data=None):
    path = os.path.join(study_dir, "meta.json")
    if data is not None:
        with open(path, "w") as fh:
            json.dump(data, fh, indent=1)
    with open(path) as fh:
        return json.load(fh)


def dials_of(params):
    out = {}
    for name in TUNED:
        if name + "#lo" in params:
            out[name] = [round(params[name + "#lo"], 3), round(params[name + "#hi"], 3)]
        elif name in params:
            out[name] = round(params[name], 3)
    return out


def passes(got, base):
    return all(got[k] <= base[k] * (1.0 + GUARD_PCT) for k in ("hits_per_round", "kills_per_alive_min")
               if base.get(k))


def main(argv):
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("init")
    p.add_argument("--study", required=True)
    p.add_argument("--player", nargs="+", required=True)
    p.add_argument("--base", nargs="+", required=True)
    p = sub.add_parser("ask")
    p.add_argument("--study", required=True)
    p.add_argument("--n", type=int, default=1)
    p = sub.add_parser("tell")
    p.add_argument("--study", required=True)
    p.add_argument("--trial", type=int, required=True)
    p.add_argument("--runs", nargs="+", required=True)
    p = sub.add_parser("best")
    p.add_argument("--study", required=True)
    p.add_argument("--out", default=OUT)
    p.add_argument("--report")
    a = ap.parse_args(argv)
    if a.cmd == "init":
        os.makedirs(a.study, exist_ok=True)
        rows = []
        for r in a.player:
            rows += PP.timeline(r)
        target = PP.stats(rows)
        base = run_stats(a.base)
        _meta(a.study, {"target": {k: target.get(k) for k in TARGETS + ("alive_min",)}, "base": base,
                        "player_runs": [os.path.basename(r.rstrip("/")) for r in a.player],
                        "base_runs": [os.path.basename(r.rstrip("/")) for r in a.base]})
        _study(a.study)
        sys.stdout.write("target %s\nbase %s\n" % (json.dumps(target), json.dumps(base)))
        return 0
    meta = _meta(a.study)
    study = _study(a.study)
    if a.cmd == "ask":
        for _ in range(a.n):
            tr = study.ask()
            for name in TUNED:
                suggest(tr, name)
            path = os.path.join(a.study, "trial-%d.json" % tr.number)
            with open(path, "w") as fh:
                json.dump({"note": "tune_dials trial %d" % tr.number, "dials": dials_of(tr.params)}, fh, indent=1)
            sys.stdout.write(path + "\n")
        return 0
    if a.cmd == "tell":
        got = run_stats(a.runs)
        value = loss(got, meta["target"], meta["base"])
        study.tell(a.trial, value)
        with open(os.path.join(a.study, "told-%d.json" % a.trial), "w") as fh:
            json.dump({"runs": [os.path.basename(r.rstrip("/")) for r in a.runs], "got": got, "loss": value,
                       "guard_ok": passes(got, meta["base"])}, fh, indent=1)
        sys.stdout.write("trial %d: loss %.3f, %s, guard %s\n" % (a.trial, value, json.dumps(got),
                                                                 "ok" if passes(got, meta["base"]) else "FAILS"))
        return 0
    # best
    told = []
    for tr in study.trials:
        path = os.path.join(a.study, "told-%d.json" % tr.number)
        if tr.value is None or not os.path.isfile(path):
            continue
        with open(path) as fh:
            t = json.load(fh)
        told.append((tr.value, tr.number, tr.params, t))
    ok = sorted((x for x in told if x[3]["guard_ok"]), key=lambda x: x[0])
    base_loss = loss(meta["base"], meta["target"], meta["base"])
    lines = ["# Dials tuning", "", "player: %s" % json.dumps(meta["target"]), "bots now: %s (loss %.3f)" % (
        json.dumps({k: round(v, 3) for k, v in meta["base"].items()}), base_loss), ""]
    for v, n, params, t in sorted(told):
        lines.append("- trial %d: loss %.3f%s, %s" % (n, v, "" if t["guard_ok"] else " (guard fails)",
                                                     json.dumps({k: round(x, 3) for k, x in t["got"].items()})))
    if not ok or ok[0][0] >= base_loss:
        lines.append("\nNo trial beats the build as it is within the guard: nothing written.")
        code = 1
    else:
        v, n, params, t = ok[0]
        data = {"note": "player report, 2026-11-19: dials tuned so the bots' holds and pace match the player's "
                        "sessions (rig/tune_dials.py trial %d of %d, rig cards)" % (n, len(told)),
                "player": meta["target"], "before": meta["base"], "after": t["got"], "dials": dials_of(params)}
        with open(a.out, "w") as fh:
            json.dump(data, fh, indent=1)
            fh.write("\n")
        lines.append("\nWrote trial %d (loss %.3f, the build as it is %.3f): %s" % (n, v, base_loss, json.dumps(data["dials"])))
        code = 0
    text = "\n".join(lines) + "\n"
    if a.report:
        with open(a.report, "w") as fh:
            fh.write(text)
    sys.stdout.write(text)
    return code


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
