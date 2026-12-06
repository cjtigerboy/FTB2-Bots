"""Rooms of the nav the body never walks into (switch sealed_rooms).

Dev tool. build_walls.py leaves a step through a wall open where it is the only way between two
parts of the nav (WALLS.keep_ways: a doorway the line test meets at its jamb, a spawn room). Some
of those parts are rooms whose every way in is a wall: Frosty's Revenge, the building at (210 to
378, 984 to 1010), 50 cells, joined to the rest only through its south wall at (303, 968 to 978)
and its west wall at (203 to 213, 998), both closed to the mesh at every height. The planner
went through the south wall and the body stood at it (route check on FTB300: the only failing
route between two Demolition points, both walker seeds).

For each part that the wall steps cut off (POCKET cells or fewer, no climb or stair cell and no
hand-made link in it), every wall
step joining it to the rest is walked by the body's step rule (or climbed where the rule refuses
and the mesh shows a ledge or window, climb.over) from the outside cell's centre to the inside one's, along the centre line and along lines OFFSETS units to either side. When none
is walked in (a one-sided sheet of the mesh can let the body out), the part is listed with the
modes that have a spawn in it (Frosty's two door buildings: Free for All and Target, whose
spawns there walk out through a one-sided wall). runner/sealed_rooms.py takes the cells of the
rooms without a spawn of the mode played out of the nav, so a plan to a point in a room goes to
the nearest cell outside it.

Usage: python build_sealed.py [--write] [map_id ...]
  --write   writes data/sealed.json (every map of the run replaces its own entry)
"""
import json
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import build_walls as BW                        # noqa: E402
from build_walls import list_maps, LEVELS, WALLS   # noqa: E402

PATH = os.path.join(BW.NAV, "data", "sealed.json")
NOTE = ("Cells of rooms the body never walks into: per map, node numbers of the parts of the nav that "
        "only steps through a wall join to the rest, none of which the step rule walks. Made by "
        "work/nav/tools/build_sealed.py, read by work/bots/net/runner/sealed_rooms.py (switch sealed_rooms).")
POCKET = 400
OFFSETS = (0.0, 2.0, -2.0, 4.0, -4.0)


def _walks(nav, mesh, pa, pb):
    """By the step rule, or a climb where it refuses (up_edges' test)."""
    from runner import up_edges as UP
    return UP._passes(nav, mesh, pa, pb)


def walked(nav, mesh, a, b):
    """The step rule takes the body across the step from a to b (on some offset line)."""
    pa, pb = nav.pos(a), nav.pos(b)
    dx, dz = pb[0] - pa[0], pb[2] - pa[2]
    n = math.hypot(dx, dz) or 1.0
    sx, sz = -dz / n, dx / n
    for o in OFFSETS:
        qa = (pa[0] + sx * o, pa[1], pa[2] + sz * o)
        qb = (pb[0] + sx * o, pb[1], pb[2] + sz * o)
        if LEVELS.floor_at(nav, qa[0], qa[1], qa[2]) is None or LEVELS.floor_at(nav, qb[0], qb[1], qb[2]) is None:
            continue
        if _walks(nav, mesh, qa, qb):
            return True
    return False


def _spawn_modes(nav):
    """{cell: set of modes with a spawn there}."""
    out = {}
    for mode in nav.modes():
        for side in (0, 1):
            for g in (0, 1, 2):
                for s in nav.spawns(mode, side=side, group=g) or []:
                    n = nav.nearest_node(s["x"], s["y"], s["z"])
                    if n is not None:
                        out.setdefault(n, set()).add(mode)
    return out


def _linked(nav):
    out = set()
    for a, b in (getattr(nav, "_link_moves", None) or {}):
        out.update((a, b))
    for a, ends in (getattr(nav, "links", None) or {}).items():
        out.add(a)
        out.update(e[0] for e in ends)
    return out


def build(map_id):
    nav, mesh = BW.runner_nav(map_id, mask=False)
    ws = WALLS.wall_steps(nav, mesh)
    adj0 = {}
    for g in nav.grids:
        for o in range(g.size):
            if g.walk[o]:
                n = g.base + o
                adj0[n] = [m for m, _ in nav.neighbors(n)]
    lab0 = WALLS._labels(adj0)
    cut = {p for a, b in ws for p in ((a, b), (b, a))}
    lab = WALLS._labels({n: [m for m in ms if (n, m) not in cut] for n, ms in adj0.items()})
    parts = {}
    for n, l in lab.items():
        parts.setdefault(l, []).append(n)
    spawns = _spawn_modes(nav)
    linked = _linked(nav)
    out, rooms = [], []
    for l, cells in parts.items():
        if len(cells) > POCKET or linked.intersection(cells) or any(nav.kind(c) in (6, 7) for c in cells):
            continue                             # a climb, a stair or a hand-made link: ways the step rule does not walk
        cs = set(cells)
        joins = [(a, b) for a, b in ws if (a in cs) != (b in cs) and lab0.get(a) == lab0.get(b)]
        if not joins:
            continue                             # not cut off by wall steps (a pocket of its own)
        if any(walked(nav, mesh, b, a) if a in cs else walked(nav, mesh, a, b) for a, b in joins):
            continue
        modes = sorted(set().union(*[spawns.get(c, set()) for c in cells]))
        out.append({"cells": sorted(cells), "spawn_modes": modes})
        xs = [nav.pos(c) for c in cells]
        rooms.append((len(cells), len(joins), ",".join(modes) or "none", min(p[0] for p in xs), max(p[0] for p in xs),
                      min(p[2] for p in xs), max(p[2] for p in xs)))
    return {"rooms": sorted(out, key=lambda r: r["cells"][0])}, rooms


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
        e, rooms = build(map_id)
        d["maps"][map_id] = e
        print("%-20s %4d cells in %d sealed rooms" % (map_id, sum(len(r["cells"]) for r in e["rooms"]), len(rooms)))
        for r in rooms:
            print("    %d cells, %d wall steps, spawns of %s, x %.0f to %.0f, z %.0f to %.0f" % r)
    if write:
        with open(PATH, "w") as f:
            f.write('{"format": 1,\n "note": %s,\n "maps": {\n' % json.dumps(d["note"]))
            f.write(",\n".join('  %s: %s' % (json.dumps(k), json.dumps(d["maps"][k], separators=(",", ":")))
                               for k in sorted(d["maps"])))
            f.write("\n }\n}\n")


if __name__ == "__main__":
    main(sys.argv[1:])
