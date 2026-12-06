"""The inside of each base's tent (FTB237, switch closed_tents).

Dev tool. For each map and each Demolition tent (nav points named *tent, runner/targets.py finds
the tent with its crates in the mesh), it lists the walkable cells inside the tent that the nav
joins to the floor outside only because the mesh mask keeps the tent node's own cell and gives
back a corridor through the crates to reach it: the cells inside the tent's outline that leave the
main two-way part when no spawn or objective point inside the outline keeps a cell. The nav is
taken as the runner has it (floors, steep runs, slides, joins, links, wall cuts, closed boxes,
then the mask).

Each map's list is judged against the nav without it, and used ("use": true) only when:
- the plant stand points of both sites are the same (Sites.from_nav);
- the route check (80 routes, seed 1) walks no fewer routes;
- no defender cover spot (tactical.json), tent node or plant stand point that was on the main
  part, on a cell a body can be in, ends up off it or on a cell no body can be in;
- no Demolition spawn lies on a listed cell.

Usage: python build_tents.py [--write] [--no-routes] [map_id ...]
  --write      writes data/tents.json (every map of the run replaces its own entry)
  --no-routes  skips the route check part of the judge (the list is then not used)
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
NAV = os.path.abspath(os.path.join(HERE, ".."))
BOTS = os.path.abspath(os.path.join(HERE, "..", "..", "bots"))
for p in (NAV, BOTS, os.path.join(BOTS, "net"), HERE):
    if p not in sys.path:
        sys.path.insert(0, p)

from navmap import NavMap, list_maps            # noqa: E402
from brain_map import BrainMap                  # noqa: E402
from brain.interface import Vec3                # noqa: E402
from runner import floors as FLOORS             # noqa: E402
from runner import levels as LEVELS             # noqa: E402
from runner import links as LINKS               # noqa: E402
from runner import runs as RUNS                 # noqa: E402
from runner import seams as SEAMS               # noqa: E402
from runner import slides as SLIDES             # noqa: E402
from runner import stalls as STALLS             # noqa: E402
from runner import targets as TARGETS           # noqa: E402
from runner import tents as TENTS               # noqa: E402
from runner import walls as WALLS               # noqa: E402

PATH = os.path.join(NAV, "data", "tents.json")
NOTE = ("Cells inside each Demolition base's tent that the nav joins to the floor only through a corridor the "
        "mesh mask gives back through the crates: per map, cell centres (x, y, z) taken out at load, and the "
        "judge of the list against the nav without it. Made by work/nav/tools/build_tents.py, read by "
        "work/bots/net/runner/tents.py (switch closed_tents, FTB237).")
LEVEL = 25.0         # a cell belongs to a tent's outline within this of the tent node's height
EDGE = 2.0           # the outline: the tent's solid samples, this much out
OUT = 12.0           # FTB292: a spawn on a listed cell has a cell of the main part this close (units)
SAME = 1.0           # FTB292: a plant stand point is the same when it moved no more than this (units)


def _set_list(map_id, cells):
    TENTS._lists[(map_id, None)] = tuple(cells) if cells else None


def runner_nav(map_id, cells=None, drop=None):
    """(nav, mesh, main) as the runner has it, with `cells` as the map's tent list. `drop`:
    outlines [(x0, x1, z0, z1, y)] whose spawn and objective points keep no cell in the mask."""
    for cache in ("_blocked", "_pocket", "_masked"):
        getattr(LEVELS, cache, {}).clear()
    LEVELS.RESTORED.pop(map_id, None)
    _set_list(map_id, cells)
    nav = NavMap.load(map_id)
    mesh = BrainMap(nav, mode="DEM", vec3=Vec3).mesh
    for m in (FLOORS, RUNS, SLIDES, SEAMS, LINKS, WALLS, STALLS, TENTS):
        m.apply(nav)
    was = TENTS.closed
    if drop:
        TENTS.closed = lambda nav_, x, y, z, data_dir=None: was(nav_, x, y, z, data_dir) or any(
            b[0] <= x <= b[1] and b[2] <= z <= b[3] and abs(y - b[4]) <= LEVEL for b in drop)
    try:
        LEVELS.mask_mesh_blocked(nav, mesh)
    finally:
        TENTS.closed = was
    return nav, mesh, set(LEVELS._main_scc(LEVELS._adjacency(nav)))


def outlines(nav, mesh):
    """[(x0, x1, z0, z1, node y, name)] of the map's tents with their crates."""
    out = []
    for p in nav.points("DEM"):
        if "tent" not in p["name"].lower():
            continue
        node = (p["x"], p["y"], p["z"])
        piece, _ = TARGETS.find_structure(nav, mesh, node)
        if not piece:
            continue
        xs = [node[0] + a * TARGETS.STEP for a, b in piece]
        zs = [node[2] + b * TARGETS.STEP for a, b in piece]
        out.append((min(xs) - EDGE, max(xs) + EDGE, min(zs) - EDGE, max(zs) + EDGE, node[1], p["name"]))
    return out


def find(map_id):
    """{tent name: [cell centre, ...]} and the outlines."""
    nav, mesh, main = runner_nav(map_id)
    lines = outlines(nav, mesh)
    _, _, cut_main = runner_nav(map_id, drop=lines)
    got = {}
    for b in lines:
        cells = []
        for n in sorted(main - cut_main):
            x, y, z = nav.pos(n)
            if b[0] <= x <= b[1] and b[2] <= z <= b[3] and abs(y - b[4]) <= LEVEL:
                cells.append((round(x, 2), round(y, 2), round(z, 2)))
        got[b[5]] = cells
    return got, lines


def _spots(nav):
    from runner.objectives import Sites
    s = Sites.from_nav(nav)
    plant = {k: sorted(tuple(round(c, 1) for c in p) for p in v) for k, v in s.spots.items()}
    looks = []
    for side, pts in sorted(s.cover.items()):
        looks += [("cover %d" % side, tuple(p)) for p in pts]
    looks += [("tent %d" % side, tuple(p)) for side, p in sorted(s.tents.items())]
    for side, pts in sorted(s.spots.items()):
        looks += [("plant %d" % side, tuple(p)) for p in pts]
    return plant, looks


def _out_near(nav, main, s):
    """FTB292: a spawn on a listed cell is fine when a cell of the main part lies within OUT of it
    at its level: the body walks there first (FTB172's walk to the nearest cell)."""
    for dz in (-1, 0, 1):
        for dx in (-1, 0, 1):
            n = nav.node_at(s["x"] + dx * 10.0, s["y"], s["z"] + dz * 10.0)
            if n is not None and n in main:
                x, y, z = nav.pos(n)
                if abs(x - s["x"]) <= OUT and abs(z - s["z"]) <= OUT and abs(y - s["y"]) <= TENTS.NEAR_Y:
                    return True
    return False


def _same_spots(a, b):
    """FTB292: the plant stand points of each site the same, each within SAME of its own."""
    if sorted(a) != sorted(b):
        return False
    for k in a:
        if len(a[k]) != len(b[k]):
            return False
        if any(max(abs(u - v) for u, v in zip(p, q)) > SAME for p, q in zip(sorted(a[k]), sorted(b[k]))):
            return False
    return True


def _fine(nav, mesh, main, p):
    n = nav.nearest_node(*p)
    return n is not None and n in main and not LEVELS.cell_solid(nav, mesh, n)


def judge(map_id, cells, routes=True):
    """The judge of a map's list: dict with "use" and what each part found."""
    import route_check as RC
    nav0, mesh0, main0 = runner_nav(map_id, None)
    nav1, mesh1, main1 = runner_nav(map_id, cells)
    plant0, looks0 = _spots(nav0)
    _set_list(map_id, cells)
    plant1, looks1 = _spots(nav1)
    worse = [(what, tuple(round(c) for c in p)) for (what, p) in looks0
             if _fine(nav0, mesh0, main0, p) and not _fine(nav1, mesh1, main1, p)]
    bad = sum(1 for what, p in looks1 if not _fine(nav1, mesh1, main1, p))
    _set_list(map_id, cells)
    spawns_on = [tuple(round(c) for c in (s["x"], s["y"], s["z"])) for side in (0, 1) for s in nav1.spawns("DEM", side=side)
                 if TENTS.closed(nav1, s["x"], s["y"], s["z"]) and not _out_near(nav1, main1, s)]
    out = dict(cells=len(cells), main_before=len(main0), main_after=len(main1),
               plant_spots_same=_same_spots(plant0, plant1), plant_spots=dict((str(k), len(v)) for k, v in sorted(plant1.items())),
               spots_worse=worse, spots_off_or_solid_after=bad, spawns_on_cells=spawns_on)
    if routes:
        _set_list(map_id, None)
        r0 = RC.check_map(map_id, 80, 1)
        _set_list(map_id, cells)
        r1 = RC.check_map(map_id, 80, 1)
        out.update(routes_before=r0["ok"], routes_after=r1["ok"], no_plan_after=r1["no_plan"])
    out["use"] = bool(cells) and out["plant_spots_same"] and not worse and not spawns_on and routes \
        and out["routes_after"] >= out["routes_before"] and out["no_plan_after"] == 0
    return out


def main(argv):
    write = "--write" in argv
    routes = "--no-routes" not in argv
    ids = [a for a in argv if not a.startswith("--")] or [m["map_id"] for m in list_maps()]
    try:
        with open(PATH) as f:
            d = json.load(f)
    except (OSError, ValueError):
        d = {"format": 1, "note": NOTE, "maps": {}}
    for map_id in ids:
        got, lines = find(map_id)
        cells = sorted(c for v in got.values() for c in v)
        j = judge(map_id, cells, routes)
        print("%-20s %s; judge %s" % (map_id, ", ".join("%s %d cells" % (k, len(v)) for k, v in got.items()) or "no tent",
                                      json.dumps(j)))
        sys.stdout.flush()
        d["maps"][map_id] = {"use": j["use"], "tents": {k: len(v) for k, v in got.items()}, "judge": j,
                             "cells": [list(c) for c in cells]}
    if write:
        d["format"], d["note"] = 1, NOTE
        with open(PATH, "w") as f:
            f.write('{"format": 1,\n "note": %s,\n "maps": {\n' % json.dumps(NOTE))
            keys = sorted(d["maps"])
            for i, k in enumerate(keys):
                f.write("  %s: %s%s\n" % (json.dumps(k), json.dumps(d["maps"][k]), "," if i < len(keys) - 1 else ""))
            f.write(" }\n}\n")


if __name__ == "__main__":
    main(sys.argv[1:])
