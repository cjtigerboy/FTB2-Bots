"""Brain sim scores for the gunfight feel switches (FTB125): full teams on a real nav map, a
fixed length, the standing scores the brain sim can see, and the reload numbers.

    python -m brain.tests.feel_sim --map poppy-field --seeds 1 2 3 --seconds 600 --on cover_reload

The sim drives the brain only: its own simple trigger and movement stand in for the runner, so
burst_discipline and anything else inside runner\\firing.py or bot_runner.py does not show here
(the duel harness, runner\\tests\\duel_harness.py, and the rig cover those). There is no collision
mesh in the sim: sight and standing come from the nav grid.
"""
import argparse
import json
import math
import random

from brain import switches
from brain.catalog import Catalog
from brain.identity import make_lobby
from brain.interface import GameMode, Team
from brain.sim.navgrid import NavGrid
from brain.sim.world import SimWorld
from brain.worldmap import load_map

MAPS = {"poppy-field": "Silent Canyon", "morocco-market": "Market Day", "heroin-complex": "Bad Habit",
        "villa": "Getaway"}


def scores(map_id, seed, seconds=600.0, on=(), seals=8, mercs=7):
    switches._values = dict(switches.DEFAULTS, **{k: True for k in on})
    cat = Catalog.load()
    mode = GameMode.SUPPRESSION
    bots = make_lobby(random.Random(seed), seals, mercs, "DAM_MP", mode, 0.45, cat)
    grid = NavGrid(load_map(map_id, mode.value))
    w = SimWorld(grid, bots, mode, seed=seed, catalog=cat, respawn=False)
    bases = {t: grid.spawn_points(t) for t in (Team.SEAL, Team.MERC)}
    c = {"alive_s": 0.0, "bunched_s": 0.0, "base_s": 0.0, "reload_wishes": 0, "reload_in_view": 0,
         "fights": 0, "fights_low_mag": 0, "low_reloading": 0, "low_back_1s": 0, "dry_in_fight": 0,
         "deaths": 0, "deaths_empty": 0, "deaths_reloading": 0, "still_max": 0.0,
         "pushed": 0, "chased": 0, "held": 0, "gap_sum": 0.0, "gap_n": 0}
    still, was_engaged, ended, was_alive, had, pushed = {}, {}, {}, {}, {}, {}
    for p in w.players:
        brain = p.brain

        def to_intent(want, brain=brain, inner=brain._to_intent):
            out = inner(want)
            gun = brain.me.weapon
            if out.reload and brain.me.alive:
                c["reload_wishes"] += 1
                if brain.perception.visible_enemies() and gun is not None and gun.ammo_in_mag > 0:
                    c["reload_in_view"] += 1
            return out

        brain._to_intent = to_intent
    steps = 0
    while w.time < seconds:
        w.step()
        steps += 1
        for p in w.players:
            engaged = p.alive and p.brain.state.name == "engage"
            gun = p.weapons.get(p.slot)
            is_gun = gun is not None and gun.kind == "gun"
            if was_alive.get(p.pid, True) and not p.alive:
                c["deaths"] += 1
                c["deaths_empty"] += bool(is_gun and gun.mag == 0)
                c["deaths_reloading"] += bool(is_gun and p.reloading)
            was_alive[p.pid] = p.alive
            name = p.brain.state.name if p.alive else None
            if was_engaged.get(p.pid) and name == "investigate":
                c["chased"] += 1                       # went after a target it lost
            if was_engaged.get(p.pid) and name == "hold":
                c["held"] += 1
            if engaged:
                tid = getattr(p.brain.state, "target_id", None)
                foe = next((q for q in w.players if q.pid == tid and q.alive), None)
                if foe is not None:
                    c["gap_sum"] += math.hypot(foe.pos.x - p.pos.x, foe.pos.y - p.pos.y)
                    c["gap_n"] += 1
                if not was_engaged.get(p.pid):
                    pushed[p.pid] = False
                if getattr(p.brain.state, "push", False) and not pushed[p.pid]:
                    pushed[p.pid] = True
                    c["pushed"] += 1
            if engaged and not was_engaged.get(p.pid):
                c["fights"] += 1
                if gun is not None and gun.mag_size and gun.mag < 0.25 * gun.mag_size:
                    c["fights_low_mag"] += 1
                    c["low_reloading"] += bool(p.reloading)
                    c["low_back_1s"] += w.time - ended.get(p.pid, -99.0) < 1.0
            if was_engaged.get(p.pid) and not engaged and p.alive:
                ended[p.pid] = w.time
            if engaged and is_gun and gun.mag == 0 and had.get(p.pid, 1) > 0:
                c["dry_in_fight"] += 1
            had[p.pid] = gun.mag if is_gun else 1
            was_engaged[p.pid] = engaged
        if steps % 20:
            continue
        alive = [p for p in w.players if p.alive]
        for p in alive:
            c["alive_s"] += 1.0
            mates = sum(1 for q in alive if q is not p and q.team == p.team
                        and math.hypot(q.pos.x - p.pos.x, q.pos.y - p.pos.y) < 6.0)
            c["bunched_s"] += mates >= 2
            c["base_s"] += any(math.hypot(b.x - p.pos.x, b.y - p.pos.y) < 30.0 for b in bases.get(p.team, ()))
            at, since = still.get(p.pid, (p.pos, w.time))
            if math.hypot(at.x - p.pos.x, at.y - p.pos.y) > 1.5 or p.brain.state.name == "engage":
                still[p.pid] = (p.pos, w.time)
            else:
                c["still_max"] = max(c["still_max"], w.time - since)
        for p in w.players:
            if not p.alive:
                still.pop(p.pid, None)
    kills = sum(p.kills for p in w.players)
    shots, hits = sum(p.shots for p in w.players), sum(p.hits for p in w.players)
    minutes = seconds / 60.0
    bot_min = max(1e-6, c["alive_s"] / 60.0)
    share = w.state_share()
    return {"map": map_id, "seed": seed, "kills_per_min": round(kills / minutes, 2),
            "hits_per_round": round(hits / max(1, shots), 3), "rounds_per_kill": round(shots / max(1, kills), 1),
            "bunched_share": round(c["bunched_s"] / max(1.0, c["alive_s"]), 3),
            "near_base_share": round(c["base_s"] / max(1.0, c["alive_s"]), 3),
            "longest_still_s": round(c["still_max"]),
            "engage_share": round(share.get("engage", 0.0), 3),
            "reload_wishes_per_bot_min": round(c["reload_wishes"] / bot_min, 2),
            "reload_in_view": c["reload_in_view"],
            "fights_low_mag_share": round(c["fights_low_mag"] / max(1, c["fights"]), 3), "fights": c["fights"],
            # of the fights begun low: the bot already reloading; the same fight back within a second
            "low_already_reloading": c["low_reloading"], "low_back_within_1s": c["low_back_1s"],
            "fights_low_mag": c["fights_low_mag"], "dry_in_fight_share": round(c["dry_in_fight"] / max(1, c["fights"]), 3),
            "deaths": c["deaths"], "deaths_empty_gun": c["deaths_empty"], "deaths_reloading": c["deaths_reloading"],
            # press: fights the bot pushed in, lost targets it went after, fights it left for a hold,
            # and the mean distance to the target while fighting
            "pushed_share": round(c["pushed"] / max(1, c["fights"]), 3),
            "chased_share": round(c["chased"] / max(1, c["fights"]), 3),
            "held_share": round(c["held"] / max(1, c["fights"]), 3),
            "fight_gap_m": round(c["gap_sum"] / max(1, c["gap_n"]), 1)}


def _one(args):
    return scores(*args)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--map", nargs="+", default=list(MAPS))
    ap.add_argument("--seeds", nargs="+", type=int, default=[1, 2, 3])
    ap.add_argument("--seconds", type=float, default=600.0)
    ap.add_argument("--on", action="append", default=[])
    ap.add_argument("--jobs", type=int, default=1)
    ap.add_argument("--out")
    a = ap.parse_args(argv)
    jobs = [(m, s, a.seconds, tuple(a.on)) for m in a.map for s in a.seeds]
    if a.jobs > 1:
        import multiprocessing
        with multiprocessing.Pool(a.jobs) as pool:
            rows = pool.map(_one, jobs)
    else:
        rows = [_one(j) for j in jobs]
    keys = [k for k in rows[0] if k not in ("map", "seed")]
    print("| map | " + " | ".join(keys) + " |")
    print("|" + "---|" * (len(keys) + 1))
    for m in a.map:
        mine = [r for r in rows if r["map"] == m]
        print("| %s | " % MAPS.get(m, m) + " | ".join(
            str(round(sum(r[k] for r in mine) / len(mine), 3)) for k in keys) + " |")
    if a.out:
        with open(a.out, "w", encoding="utf-8") as fh:
            json.dump(rows, fh)


if __name__ == "__main__":
    main()
