"""Per-map tactical hints for the bots, derived from the nav data (work/nav/data) per game mode.

tactical.py <out.json>

Nothing here is authored by the game: the mission files only give spawns, objective points and
zones (all already in the nav data). This file adds, per map and mode:
  team_spawn   centre of each side's spawn records
  objectives   the mode's named points (bomb start, tents, flags, control points, hostages)
  route        the walkable path between the two spawn centres (length in units)
  chokes       the narrowest stretches of that route (openness <= 2), clustered
  cover        per objective, cells right next to an obstacle 40 to 150 units away
  sniper_spots cells next to an obstacle (cover at hand) that see at least three of the route
               samples, choke points and objectives at 300 to 1200 units (200 on tight maps, see
               sniper_min_range), by the line of sight
               mesh in work/nav/los; "side" is the nearer spawn, "sees" the count, "longest" the
               farthest of those sight lines
Units are game units (10 per metre). Sides: 0 SEAL, 1 Mercenary.
"""
import json
import math
import os
import sys

NAV = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "nav")
sys.path.insert(0, NAV)
sys.path.insert(0, os.path.join(NAV, "los"))
import navmap  # noqa: E402
import losmesh  # noqa: E402


def centre(pts):
    n = float(len(pts))
    return [sum(p[i] for p in pts) / n for i in range(3)]


def cluster(nodes, nm, radius):
    out = []
    for n in nodes:
        p = nm.pos(n)
        for c in out:
            if math.dist(p, c["pos"]) <= radius:
                c["n"] += 1
                break
        else:
            out.append({"pos": [round(v, 1) for v in p], "n": 1})
    return out


def main(out):
    doc = {"note": "derived hints, not game data; see tools/tactical.py", "maps": {}}
    for m in navmap.list_maps():
        nm = navmap.NavMap.load(m["map_id"])
        los = losmesh.LosMesh.load(m["map_id"]) if losmesh.LosMesh.available(m["map_id"]) else None
        modes = {}
        for mode, md in nm._modes.items():
            f = md["spawn_fields"]
            ix, iy, iz, iside = f.index("x"), f.index("y"), f.index("z"), f.index("side")
            sides = {}
            for s in md["spawns"]:
                sides.setdefault(s[iside], []).append((s[ix], s[iy], s[iz]))
            if len(sides) < 2:
                continue
            c0, c1 = centre(sides[0]), centre(sides[1])
            a, b = nm.nearest_node(*c0), nm.nearest_node(*c1)
            entry = {"game_type": md["game_type"],
                     "team_spawn": {"0": [round(v, 1) for v in c0], "1": [round(v, 1) for v in c1]},
                     "objectives": [{"name": p["name"], "pos": [p["x"], p["y"], p["z"]]} for p in md["points"]]}
            path = nm.find_path_nodes(a, b) if a is not None and b is not None else None
            if path:
                pts = [nm.pos(n) for n in path]
                entry["route_length"] = round(sum(math.dist(pts[i], pts[i + 1]) for i in range(len(pts) - 1)))
                third = len(path) // 5
                mid = path[third:len(path) - third] or path
                entry["chokes"] = cluster([n for n in mid if nm.openness(n) <= 2], nm, 60.0)[:8]
            # cover: cells right next to an obstacle within 150 units of each objective
            for ob in entry["objectives"]:
                op = ob["pos"]
                near = []
                for g in nm.grids:
                    for o in range(g.size):
                        if g.walk[o] and g.open[o] == 1:
                            n = g.base + o
                            q = nm.pos(n)
                            if abs(q[0] - op[0]) <= 150 and abs(q[2] - op[2]) <= 150 and abs(q[1] - op[1]) <= 30                                     and 40.0 <= math.dist(q, op) <= 150.0:
                                near.append(n)
                ob["cover"] = [c["pos"] for c in cluster(near, nm, 50.0)[:10]]
            if path and los is not None:
                targets = [c["pos"] for c in entry.get("chokes", [])] + [o["pos"] for o in entry["objectives"]]
                targets += [list(nm.pos(n)) for n in path[::max(1, len(path) // 16)]]
                cand = []
                for g in nm.grids:
                    for lz in range(0, g.size // g.width, 2):
                        for lx in range(0, g.width, 2):
                            o = lz * g.width + lx
                            if g.walk[o] and 1 <= g.open[o] <= 2:
                                cand.append(g.base + o)
                spots, near = [], 300.0
                for near in (300.0, 200.0):
                    scored = []
                    for n in cand[::max(1, len(cand) // 1500)]:
                        p = nm.pos(n)
                        seen = [math.dist(p, t) for t in targets
                                if near <= math.dist(p, t) <= 1200.0 and los.visible_from_feet(p, tuple(t))]
                        if len(seen) >= 3:
                            scored.append((len(seen), max(seen), n))
                    scored.sort(reverse=True)
                    spots = []
                    for cnt, far, n in scored:
                        p = nm.pos(n)
                        if all(math.dist(p, sp["pos"]) > 120.0 for sp in spots):
                            spots.append({"pos": [round(v, 1) for v in p], "sees": cnt, "longest": round(far),
                                          "side": 0 if math.dist(p, c0) <= math.dist(p, c1) else 1})
                        if len(spots) >= 10:
                            break
                    if len(spots) >= 3:
                        break
                entry["sniper_min_range"] = near
                entry["sniper_spots"] = spots
            modes[mode] = entry
        doc["maps"][m["map_id"]] = modes
        print(m["map_id"], {k: (v.get("route_length"), len(v.get("chokes", [])),
                                [(sp["sees"], sp["longest"], sp["side"]) for sp in v.get("sniper_spots", [])][:5])
                            for k, v in modes.items() if k in ("DEM", "TOW")})
    with open(out, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(doc, fh, indent=1)


if __name__ == "__main__":
    main(sys.argv[1])
