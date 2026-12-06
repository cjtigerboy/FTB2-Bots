"""Planner steps through a wall (FTB233, switch wall_cuts).

Dev tool. Lists, per map, the neighbour steps of the nav grid that the step test along the move
finds closed both ways (work/bots/net/runner/walls.py has the rule and the reason). The nav is
taken as the runner has it before the mesh mask: floors, steep runs, slides, joins and links in. A step
stays open where it is the only way between two parts of the nav, before the mask and after it
(the main two-way body with the list and the mask is the one without the list).

Usage: python build_walls.py [--write] [map_id ...]
  --write   writes data/walls.json (every map of the run replaces its own entry)
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
NAV = os.path.abspath(os.path.join(HERE, ".."))
BOTS = os.path.abspath(os.path.join(HERE, "..", "..", "bots"))
for p in (NAV, BOTS, os.path.join(BOTS, "net")):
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
from runner import walls as WALLS               # noqa: E402
from runner import stalls as STALLS             # noqa: E402
from runner import tents as TENTS               # noqa: E402
from runner import sealed_rooms as SEALED       # noqa: E402

PATH = os.path.join(NAV, "data", "walls.json")
NOTE = ("Neighbour steps of the nav grid that go through a wall: per map, pairs of node numbers (flat) the "
        "planner and the straight lines leave out, both ways, because the step test along the move finds "
        "something taller than a step on the line from either cell centre to the other. Made by "
        "work/nav/tools/build_walls.py, read by work/bots/net/runner/walls.py (switch wall_cuts, FTB233).")


def runner_nav(map_id, mesh=None, steps=None, mask=True):
    """The nav as the runner has it before its first path: floors, runs, slides, joins, links,
    the listed wall steps closed, the closed boxes, the mesh mask. (nav, mesh)."""
    for cache in ("_blocked", "_pocket", "_masked"):
        getattr(LEVELS, cache, {}).clear()
    nav = NavMap.load(map_id)
    if mesh is None:
        mesh = BrainMap(nav, mode=nav.modes()[0], vec3=Vec3).mesh
    FLOORS.apply(nav)
    RUNS.apply(nav)
    SLIDES.apply(nav)
    SEAMS.apply(nav)
    LINKS.apply(nav)
    if steps:
        WALLS.close(nav, {p for a, b in steps for p in ((a, b), (b, a))})
    if mask:
        STALLS.apply(nav)                       # closed_stalls (FTB236): before the mask, as the runner
        TENTS.apply(nav)                        # closed_tents (FTB237): the same
        SEALED.apply(nav, "DEM")                # sealed_rooms (FTB301): the same, as in Demolition
        LEVELS.mask_mesh_blocked(nav, mesh)
    return nav, mesh


def build(map_id):
    nav, mesh = runner_nav(map_id, mask=False)
    steps, back = WALLS.keep_ways(nav, WALLS.wall_steps(nav, mesh))
    # the mask comes after the list in the runner and takes filled cells out: a step can be the
    # only way left once it has. The main two-way body with the mask must be the one without
    # the list: steps beside a cell it loses are given back until it is.
    body0 = LEVELS._main_scc(LEVELS._adjacency(runner_nav(map_id, mesh)[0]))
    steps = set(steps)
    while True:
        lost = body0 - LEVELS._main_scc(LEVELS._adjacency(runner_nav(map_id, mesh, steps)[0]))
        if not lost:
            break
        give = {s for s in steps if s[0] in lost or s[1] in lost}
        if not give:
            break
        steps -= give
        back.extend(sorted(give))
    return {"steps": [n for s in sorted(steps) for n in s], "kept_open": len(back), "two_way_cells": len(body0)}


def main(argv):
    write = "--write" in argv
    ids = [a for a in argv if not a.startswith("--")] or [m["map_id"] for m in list_maps()]
    try:
        with open(PATH) as f:
            d = json.load(f)
    except (OSError, ValueError):
        d = {}
    d = {"format": 1, "note": NOTE, "maps": dict(d.get("maps") or {})}
    for map_id in ids:
        e = build(map_id)
        d["maps"][map_id] = e
        print("%-20s %4d steps through a wall closed, %3d kept open (the only way between two parts)" % (
            map_id, len(e["steps"]) // 2, e["kept_open"]))
    if write:
        with open(PATH, "w") as f:
            f.write('{"format": 1,\n "note": %s,\n "maps": {\n' % json.dumps(d["note"]))
            f.write(",\n".join('  %s: %s' % (json.dumps(k), json.dumps(d["maps"][k], separators=(",", ":")))
                               for k in sorted(d["maps"])))
            f.write("\n }\n}\n")


if __name__ == "__main__":
    main(sys.argv[1:])
