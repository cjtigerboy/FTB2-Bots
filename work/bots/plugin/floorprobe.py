"""Live floor check of the bots' walkable maps (test copies only, FTB358).

The bots walk on work/nav maps built from the level files. This asks the game itself: the
player's own soldier (object 4) is dropped from DROP units above a nav cell, and where it
lands says whether the game has floor there.

    ok      landed within TOL of the nav height
    higher  landed on something above the nav floor (a crate, a roof, a rail)
    lower   fell below the nav floor: no floor there in the game
    pushed  landed but moved sideways more than TOL: the cell sits inside or against a wall
    lost    the soldier died or respawned during the drop (stopped being object 4, or ended up
            more than JUMP units away): the probe says nothing
    unsure  two drops on the same cell disagreed (every result but ok is dropped twice)

Use (test rig only, never while a player session is active; the soldier is moved around the map):

    nsenter -t <host pid> -n python3 -m plugin.floorprobe --port 45002 --map morocco-market \\
        --count 300 --out probe.jsonl [--seed 1] [--patches]

--around <probe.jsonl> probes every nav cell within --radius units (default 30) of each cell that was
not ok in an earlier run on this map (a dense pass that outlines the objects), instead of sampling.
--patches adds every cell of the map's floor patches (the cells the nav build was unsure of).
One JSON line per probe: {"node", "x", "z", "nav_y", "y", "dx", "result"}; a summary at the end.
"""
import argparse
import json
import math
import os
import random
import struct
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from plugin import soldiers as S                # noqa: E402
from plugin.dbg import Debugger, DebuggerGone   # noqa: E402

DROP = 20.0          # units above the nav floor (2 m)
TOL = 5.0            # units (0.5 m)
JUMP = 60.0          # units: further than a drop can push, so the soldier respawned
SETTLE = 0.45        # seconds after the drop before reading where it landed


def classify(nav_y, x, z, land):
    lx, ly, lz = land
    dx = math.hypot(lx - x, lz - z)
    if dx > JUMP:
        return "lost", dx
    if dx > TOL:
        return "pushed", dx
    if ly < nav_y - TOL:
        return "lower", dx
    if ly > nav_y + TOL:
        return "higher", dx
    return "ok", dx


def probe(dbg, own, x, nav_y, z, sleep=time.sleep, now=time.time):
    v = own.read(dbg, now())
    if v is None:
        return None
    dbg.write(own.ptr + S.POS, struct.pack("<3f", x, nav_y + DROP, z))
    sleep(SETTLE)
    v = own.read(dbg, now())
    if v is None:
        return None
    return v["pos"]


def reconnect(port, tries=10):
    for _ in range(tries):
        time.sleep(3.0)
        try:
            return Debugger(port)
        except (DebuggerGone, OSError):
            continue
    return None


def once(dbg, own, x, y, z):
    land = probe(dbg, own, x, y, z)
    if land is None:
        time.sleep(1.0)
        return "lost", None, [None, None, None]
    res, dx = classify(y, x, z, land)
    if res == "lost":
        time.sleep(1.0)
    return res, dx, land


def around_cells(nav, path, radius):
    seen, cells = set(), []
    for line in open(path):
        r = json.loads(line)
        if r["result"] in ("ok", "lost"):
            continue
        n0 = r["node"]
        cx, cy, cz = nav.pos(n0)
        steps = int(radius // 10)
        for ix in range(-steps, steps + 1):
            for iz in range(-steps, steps + 1):
                x, z = cx + 10 * ix, cz + 10 * iz
                if math.hypot(x - cx, z - cz) > radius:
                    continue
                n = nav.nearest_node(x, cy, z, max_radius=4)
                if n is not None and n not in seen:
                    seen.add(n)
                    cells.append((n, nav.pos(n)))
    return cells


def nav_cells(map_id, count, seed, patches, around=None, radius=30.0):
    nav_dir = Path(__file__).resolve().parents[2] / "nav"
    sys.path.insert(0, str(nav_dir))
    from navmap import NavMap                   # noqa: E402
    nav = NavMap.load(map_id)
    if around:
        return around_cells(nav, around, radius)
    rng = random.Random(seed)
    cells = []
    for _ in range(count):
        n = nav.random_node(rng)
        cells.append((n, nav.pos(n)))
    if patches:
        fl = json.load(open(nav_dir / "data" / ("%s.floors.json" % map_id)))
        for p in fl.get("patches", []):
            for x in range(int(p["x"][0]), int(p["x"][1]) + 1, 10):
                for z in range(int(p["z"][0]), int(p["z"][1]) + 1, 10):
                    n = nav.nearest_node(x, p["floor_y"][0], z, max_radius=5)
                    if n is not None:
                        cells.append((n, nav.pos(n)))
    return cells


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=45002)
    ap.add_argument("--map", required=True)
    ap.add_argument("--count", type=int, default=300)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--patches", action="store_true")
    ap.add_argument("--exe", help="use this PPSSPP's process memory instead of the debugger (no stalls)")
    ap.add_argument("--around")
    ap.add_argument("--radius", type=float, default=30.0)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    if a.exe:
        from plugin import procmem
        dbg = procmem.attach(a.exe, writable=True)
        if dbg is None:
            sys.exit("cannot attach: %s" % procmem.last_why)
    else:
        dbg = Debugger(a.port)
    own = S.OwnBody()
    start = own.read(dbg, time.time())
    if start is None:
        sys.exit("the player's soldier (object 4) is not in the game")
    tally = {}
    with open(a.out, "w") as fh:
        for node, (x, y, z) in nav_cells(a.map, a.count, a.seed, a.patches, a.around, a.radius):
            try:
                res, dx, land = once(dbg, own, x, y, z)
                if res not in ("ok", "lost"):
                    res2, _, _ = once(dbg, own, x, y, z)
                else:
                    res2 = res
            except DebuggerGone:                         # the emulator stalled: reconnect, mark the cell lost
                dbg = reconnect(a.port) if not a.exe else None
                if dbg is None:
                    break
                own = S.OwnBody()
                res, res2, dx, land = "lost", "lost", None, [None, None, None]
            if res2 != res:
                res = "lost" if res2 == "lost" else "unsure"
            tally[res] = tally.get(res, 0) + 1
            fh.write(json.dumps({"node": node, "x": round(x, 1), "z": round(z, 1), "nav_y": round(y, 1),
                                 "y": land[1], "dx": None if dx is None else round(dx, 1),
                                 "result": res}) + "\n")
            fh.flush()
    if own.ptr is not None:
        dbg.write(own.ptr + S.POS, struct.pack("<3f", *start["pos"]))
    print(json.dumps(tally))


if __name__ == "__main__":
    main()
