"""Nav cells the game itself says no body stands on (FTB359, switch probe_cells).

Dev tool. Reads the live floor probe's drops (work/bots/plugin/floorprobe.py, FTB358: the host
soldier dropped from 2 m over a sampled nav cell, and where the game let it land) and lists, per
map in data/probe.json, the walkable cells the game puts a body somewhere else on every drop:

- solid: the body came to rest more than OVER (a step and a bit) over the cell (result "higher",
  no sideways push), not within 1 of the drop height (a canopy the body may stand under), and our
  mesh holds no floor from a step over the cell up to the landing: the game has something there
  we lack. Where our mesh does hold a floor over the cell (a ceiling or roof slab the drop started
  in, a tunnel under the ground), the landing says nothing about the cell, and it is kept.
- void: the body came to rest more than OVER under the cell (result "lower", no sideways push):
  the game has no floor at the cell's height.

A cell with any "ok" drop, drops that disagree, or only "unsure", "lost" or "pushed" drops (the host shot, or a wall
beside it), is kept. So is a cell the game puts a body a step or less over (Market Day's roof
strip at z 1317, stored at 87, the game's floor at 93.5): that floor is walked, only stored low. runner/probe_cells.py takes the listed cells out with the mesh mask, so a
spawn or objective that would be cut off keeps its corridor.

Usage: python build_probe.py [--write] [--dir notes/floorprobe] [map_id ...]
"""
import argparse
import collections
import glob
import json
import os
import sys

import route_check as RC                                               # noqa: F401  (paths)
from route_check import NavMap, BrainMap, Vec3, list_maps               # noqa: F401

STEP = 6.5            # the game's step
DROP = 20.0           # the probe drops from this far over the cell
OVER = 7.5            # more than a step and a bit: a floor a step over the cell (a roof the grid stores low) is not an object
PUSH = 1.0            # a landing this far or more to the side was pushed, not dropped
MESH_NEAR = 2.0       # our mesh's floor this close to the landing: an overhang we have
HERE = os.path.dirname(os.path.abspath(__file__))
PATH = os.path.normpath(os.path.join(HERE, "..", "data", "probe.json"))
NOTE = ("FTB359 probe_cells: walkable cells the live game puts a dropped body more than a step "
        "over (inside an object) or under (no floor), from work/nav/tools/build_probe.py")


def drops(folder, map_id):
    out = []
    for p in sorted(glob.glob(os.path.join(folder, map_id + "*.jsonl"))):
        with open(p) as f:
            for line in f:
                try:
                    e = json.loads(line)
                    out.append((round(float(e["x"]), 1), round(float(e["z"]), 1), round(float(e["nav_y"]), 1),
                                float(e["y"]), float(e.get("dx", 0.0)), str(e["result"])))
                except (ValueError, KeyError, TypeError):
                    continue
    return out


def cell_of(nav, x, y, z):
    """(grid, lx, lz) of the walkable cell at (x, z) within 1 of y, or None."""
    for gi, g in enumerate(nav.grids):
        lx, lz = g.local(x, z)
        if g.inside(lx, lz):
            o = lz * g.width + lx
            if g.walk[o] and g.h[o] is not None and abs(g.h[o] - y) <= 1.0:
                return gi, lx, lz
    return None


def judge(rows, mesh):
    """'solid', 'void' or None for one cell's drops."""
    if not rows or any(r[5] == "ok" for r in rows):
        return None
    kinds = set()
    for x, z, ny, y, dx, res in rows:
        if dx >= PUSH or res not in ("higher", "lower"):
            continue
        up = y - ny
        if res == "higher" and up > OVER and abs(up - DROP) > 1.0 and \
                mesh.ground_y(x, z, y + MESH_NEAR, reach=0.0, depth=y + MESH_NEAR - (ny + STEP)) is None:
            kinds.add("solid")                    # something our mesh lacks, over the cell's floor
        elif res == "lower" and -up > OVER:
            kinds.add("void")
        else:
            kinds.add("other")                    # a step-high floor, an overhang, or at the drop height itself
    if len(kinds) == 1 and "other" not in kinds:
        return kinds.pop()
    return None


def build(map_id, folder):
    rows = drops(folder, map_id)
    if not rows:
        return None
    nav = NavMap.load(map_id)
    mesh = BrainMap(nav, mode=nav.modes()[0], vec3=Vec3).mesh
    by = collections.defaultdict(list)
    for r in rows:
        by[(r[0], r[1], r[2])].append(r)
    entry = {"use": True, "solid": [], "void": [], "drops": len(rows), "cells": len(by)}
    for (x, z, ny), rs in sorted(by.items()):
        k = judge(rs, mesh)
        if k is None:
            continue
        c = cell_of(nav, x, ny, z)
        if c is None:
            continue
        entry[k].append(list(c))
        print("  %s %s at (%.0f, %.1f, %.0f): %s" % (map_id, k, x, ny, z,
              ", ".join("%s %.1f" % (r[5], r[3]) for r in rs)))
    return entry


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--dir", default=os.path.join(HERE, "..", "notes", "floorprobe"))
    ap.add_argument("maps", nargs="*")
    a = ap.parse_args(argv)
    ids = a.maps or [m["map_id"] for m in list_maps()]
    try:
        with open(PATH) as f:
            d = json.load(f)
    except (OSError, ValueError):
        d = {}
    maps = dict(d.get("maps") or {})
    for map_id in ids:
        e = build(map_id, a.dir)
        if e is None:
            continue
        maps[map_id] = e
        print("%-20s %d drops on %d cells: %d solid, %d void" % (map_id, e["drops"], e["cells"], len(e["solid"]), len(e["void"])))
    if a.write:
        with open(PATH, "w") as f:
            f.write('{"format": 1,\n "note": %s,\n "maps": {\n' % json.dumps(NOTE))
            f.write(",\n".join('  %s: %s' % (json.dumps(k), json.dumps(maps[k], separators=(",", ":"))) for k in sorted(maps)))
            f.write("\n }\n}\n")


if __name__ == "__main__":
    main(sys.argv[1:])
