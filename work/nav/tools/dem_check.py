"""Demolition route check: the routes a Demolition round actually asks the bots to walk.

Dev tool, next to route_check.py (whose walker it uses: the runner's step rule, wall slide, climb
moves and fail-safe, at running speed, on the nav as the runner prepares it for Demolition).
route_check.py pairs every point of every mode; only a few of its routes are Demolition ones.
This one walks, per map and side:

  spawn>bomb     round-start spawns (two far apart per side) to StartBomb
  spawn>enemy    round-start spawns to the other side's plant spots (the carrier's walk)
  spawn>own      round-start spawns to the own side's plant spots (the defender's walk)
  bomb>site      StartBomb to every plant spot of both sides
  respawn>bomb   respawn groups 1 and 2 to StartBomb and to the enemy plant spots
  spawn>hunt     round-start spawns to random hunt cells (picked as the brain's roam picks them)
  hunt>site      hunt cells to a plant spot or StartBomb
  hunt>hunt      hunt cells to other hunt cells

Plant spots are the runner's own (runner.objectives.Sites.from_nav: captured plants, else the
stand points beside the tent node). Every route starts on a map as a match starts (nothing learned
from refused steps is carried over). Each route is walked with every walker seed asked for
(--seeds, default 1,2; WALK_SEED in the environment sets a single seed), and the report gives
both counts, the routes that pass on all seeds, and where the failed ones stopped.

Usage: python dem_check.py [--seeds 1,2] [--hunt 6] [--list] [--off a,b] [--on a,b] [map_id ...]
"""
import argparse
import os
import random
import sys

import route_check as RC
from route_check import NavMap, BrainMap, Vec3, list_maps, switches, LEVELS   # noqa: F401

from runner.objectives import Sites                    # noqa: E402

KINDS = ("spawn>bomb", "spawn>enemy", "spawn>own", "bomb>site", "respawn>bomb",
         "spawn>hunt", "hunt>site", "hunt>hunt")
DEM_ONLY = KINDS[:5]                                   # the fixed points of the mode, no hunt cells


def _key(p):
    return tuple(int(round(v)) for v in p)


def prepare(map_id):
    """nav and world for a map, prepared as route_check.check_map prepares them."""
    for cache in ("_blocked", "_pocket", "_masked"):
        getattr(LEVELS, cache, {}).clear()
    nav = NavMap.load(map_id)
    world = BrainMap(nav, mode="DEM", vec3=Vec3)
    for mod in (RC.FLOORS, RC.RUNS, RC.SLIDES, RC.SEAMS, RC.LINKS, RC.WALLS, RC.STALLS, RC.TENTS):
        mod.apply(nav)
    fill = getattr(RC, "FILL", None)
    if fill is not None:
        fill.apply(nav)
    sealed = getattr(RC, "SEALED", None)
    if sealed is not None:
        sealed.apply(nav, "DEM")
    if switches.on("mesh_paths") and hasattr(LEVELS, "mask_mesh_blocked"):
        LEVELS.mask_mesh_blocked(nav, world.mesh)
    return nav, world


def _two_far(recs):
    """The first spawn of a group and the one farthest from it."""
    if not recs:
        return []
    a = (recs[0]["x"], recs[0]["y"], recs[0]["z"])
    far = max(recs, key=lambda s: (s["x"] - a[0]) ** 2 + (s["z"] - a[2]) ** 2)
    b = (far["x"], far["y"], far["z"])
    return [a] if _key(a) == _key(b) else [a, b]


def routes_for(nav, hunt=6, rng_seed=7):
    """[(kind, side, a, b)] in game positions."""
    sites = Sites.from_nav(nav)
    start = sites.start
    spots = {s: list(v) for s, v in sites.spots.items()}
    rng = random.Random(rng_seed)
    out = []
    spawn = {s: _two_far(nav.spawns("DEM", side=s, group=0)) for s in (0, 1)}
    for s in (0, 1):
        foe = 1 - s
        for a in spawn[s]:
            if start is not None:
                out.append(("spawn>bomb", s, a, start))
            for b in spots.get(foe, ()):
                out.append(("spawn>enemy", s, a, b))
            for b in spots.get(s, ())[:1]:
                out.append(("spawn>own", s, a, b))
        for g in (1, 2):
            for a in _two_far(nav.spawns("DEM", side=s, group=g))[:1]:
                if start is not None:
                    out.append(("respawn>bomb", s, a, start))
                for b in spots.get(foe, ())[:1]:
                    out.append(("respawn>bomb", s, a, b))
    if start is not None:
        for s in (0, 1):
            for b in spots.get(s, ()):
                out.append(("bomb>site", None, start, b))
    cells = []
    for _ in range(hunt):
        n = nav.random_node(rng, min_clearance=1)
        if n is not None:
            cells.append(nav.pos(n))
    goals = [p for s in (0, 1) for p in spots.get(s, ())] + ([start] if start is not None else [])
    for i, c in enumerate(cells):
        s = i % 2
        if spawn[s]:
            out.append(("spawn>hunt", s, rng.choice(spawn[s]), c))
        if goals:
            out.append(("hunt>site", None, c, rng.choice(goals)))
        if len(cells) > 1:
            out.append(("hunt>hunt", None, c, cells[(i + 1) % len(cells)]))
    seen, uniq = set(), []
    for r in out:
        k = (r[0], _key(r[2]), _key(r[3]))
        if k not in seen and _key(r[2]) != _key(r[3]):
            seen.add(k)
            uniq.append(r)
    return uniq


def check_map(map_id, seeds=(1, 2), hunt=6):
    nav, world = prepare(map_id)
    routes = routes_for(nav, hunt)
    clean = [bytes(g.walk) for g in nav.grids]
    res = []
    for kind, side, a, b in routes:
        row = {"kind": kind, "side": side, "a": a, "b": b, "ok": {}, "at": {}}
        for seed in seeds:
            if hasattr(LEVELS, "reset_learned"):
                LEVELS.reset_learned()
            for g, w0 in zip(nav.grids, clean):
                if bytes(g.walk) != w0:
                    g.walk = bytearray(w0)
                    nav._comp = None
            ok, secs, w = RC.walk_route(nav, world, a, b, seed)
            row["ok"][seed] = ok
            if ok is False:
                row["at"][seed] = _key(w.pos)
        res.append(row)
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("maps", nargs="*")
    ap.add_argument("--seeds", default=os.environ.get("WALK_SEED", "1,2"))
    ap.add_argument("--hunt", type=int, default=6, help="random hunt cells per map")
    ap.add_argument("--list", action="store_true", help="every failed or unplanned route")
    ap.add_argument("--off", default="")
    ap.add_argument("--on", default="")
    a = ap.parse_args()
    seeds = tuple(int(s) for s in a.seeds.split(",") if s)
    switches.on("decks")
    for name in filter(None, a.off.split(",")):
        switches._values[name] = False
    for name in filter(None, a.on.split(",")):
        switches._values[name] = True
    tot = {k: {s: [0, 0] for s in seeds} for k in KINDS}
    every = [0, 0, 0, 0]          # DEM-only routes passing on all seeds, of; all routes the same
    no_plan = 0
    for m in a.maps or [x["map_id"] for x in list_maps()]:
        rows = check_map(m, seeds, a.hunt)
        line = []
        for s in seeds:
            planned = [r for r in rows if r["ok"][s] is not None]
            line.append("seed %d %3d of %3d" % (s, sum(1 for r in planned if r["ok"][s]), len(planned)))
        dem = [r for r in rows if r["kind"] in DEM_ONLY and all(r["ok"][s] is not None for s in seeds)]
        dem_ok = sum(1 for r in dem if all(r["ok"][s] for s in seeds))
        print("%-20s %s, Demolition points %d of %d on every seed" % (m, ", ".join(line), dem_ok, len(dem)))
        for r in rows:
            if any(r["ok"][s] is None for s in seeds):
                no_plan += 1
            for s in seeds:
                if r["ok"][s] is not None:
                    tot[r["kind"]][s][1] += 1
                    tot[r["kind"]][s][0] += bool(r["ok"][s])
            planned = all(r["ok"][s] is not None for s in seeds)
            if planned:
                good = all(r["ok"][s] for s in seeds)
                every[2] += good
                every[3] += 1
                if r["kind"] in DEM_ONLY:
                    every[0] += good
                    every[1] += 1
            if a.list and not (planned and all(r["ok"][s] for s in seeds)):
                how = ", ".join("seed %d %s" % (s, "no plan" if r["ok"][s] is None else
                                                ("ok" if r["ok"][s] else "stopped at %s" % (r["at"][s],)))
                                for s in seeds)
                print("      %-12s side %s %s to %s: %s" % (r["kind"], r["side"], _key(r["a"]), _key(r["b"]), how))
        sys.stdout.flush()
    print("by kind:")
    for k in KINDS:
        print("  %-12s %s" % (k, ", ".join("seed %d %d of %d" % (s, tot[k][s][0], tot[k][s][1]) for s in seeds)))
    print("Demolition points (no hunt cells) %d of %d on every seed; all routes %d of %d; %d without a plan"
          % (every[0], every[1], every[2], every[3], no_plan))


if __name__ == "__main__":
    main()
