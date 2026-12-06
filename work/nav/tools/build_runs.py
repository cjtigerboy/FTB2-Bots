"""Steep runs of the nav grid that the collision mesh does not carry (FTB231, switch mesh_runs).

Dev tool. Lists, per map, the cells whose steep-run mark is taken off at load
(work/bots/net/runner/runs.py, which has the rule and the reason). The floors of FTB147 are in
first, as in the runner, so a run that a re-heighted floor already took away is not listed.

Usage: python build_runs.py [--write] [map_id ...]
  --write   writes data/runs.json (every map of the run replaces its own entry)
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
from runner import runs as RUNS                 # noqa: E402

PATH = os.path.join(NAV, "data", "runs.json")
NOTE = ("Steep-run marks of the nav grid taken off at load: per map, the cells (node numbers) whose mark along x "
        "and along z goes, because the collision mesh carries no walk up the step the mark opens. Made by "
        "work/nav/tools/build_runs.py, read by work/bots/net/runner/runs.py (switch mesh_runs, FTB231).")


def build(map_id):
    nav = NavMap.load(map_id)
    mesh = BrainMap(nav, mode=nav.modes()[0], vec3=Vec3).mesh
    FLOORS.apply(nav)
    marks, real, false = RUNS.false_marks(nav, mesh)
    return {"x": marks["x"], "z": marks["z"], "steps_carried": real, "steps_closed": false}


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
        print("%-20s %4d run steps the mesh does not carry, %2d it does; marks off: %4d along x, %4d along z" % (
            map_id, e["steps_closed"], e["steps_carried"], len(e["x"]), len(e["z"])))
    if write:
        with open(PATH, "w") as f:
            f.write('{"format": 1,\n "note": %s,\n "maps": {\n' % json.dumps(d["note"]))
            f.write(",\n".join('  %s: %s' % (json.dumps(k), json.dumps(d["maps"][k], separators=(",", ":")))
                               for k in sorted(d["maps"])))
            f.write("\n }\n}\n")


if __name__ == "__main__":
    main(sys.argv[1:])
