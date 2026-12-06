"""Build per-map navigation data for the multiplayer maps from the unpacked ISO (read only).

Usage: python build_nav.py [iso_run_dir] [out_dir]
Writes one <map_id>.json per map plus index.json into work/nav/data.
"""
import base64
import glob
import json
import math
import os
import sys
import zlib

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from zdb import Zdb  # noqa: E402
from aimap import AiMap  # noqa: E402
from aimission import AiMission  # noqa: E402
import zrdr  # noqa: E402

ROOT = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
RUN = os.path.join(ROOT, "PSP_GAME", "USRDIR", "RUN")
OUT = os.path.join(ROOT, "work", "nav", "data")

# folder -> map id used by the loader
MAP_IDS = {
    "BORDER_TOWN_MP": "border-town",
    "DAM_MP": "dam",
    "FORT_MP": "fort",
    "HEROIN_COMPLEX_MP": "heroin-complex",
    "MP_CHILE_NEIGHBORHOOD": "chile-neighborhood",
    "MP_MOROCCO_MARKET": "morocco-market",
    "MP_MOROCCO_ROCKSLIDE": "morocco-rockslide",
    "MP_POLAND_WINTER": "poland-winter",
    "POPPY_FIELD_MP": "poppy-field",
    "SOVIET_BASE_MP": "soviet-base",
    "VILLA_MP": "villa",
    "WATER_RIG_MP": "water-rig",
}
MODE_SUFFIX = ("DEM", "EXT", "FFA", "INT", "SUP", "TAG", "TAR", "TOW")
LINK_STEP = 12.0   # a link is a walk-through when a cell at about the same height is this close in y
LINK_RADIUS = 3    # ...and within this many cells of the link position on the other grid
RUN_STEP = 8.0     # min height change per cell on both sides for a cell to count as part of a steep run


def pack(arr):
    return base64.b64encode(zlib.compress(np.ascontiguousarray(arr).tobytes(), 9)).decode("ascii")


def clearance(walk, cap=15):
    """Chebyshev distance (cells) from each walkable cell to the nearest non walkable one."""
    h, w = walk.shape
    d = np.where(walk, cap, 0).astype(np.uint8)
    pad = np.zeros((h + 2, w + 2), np.uint8)
    for _ in range(cap):
        pad[1:-1, 1:-1] = d
        m = pad[1:-1, 1:-1].copy()
        for dy in (0, 1, 2):
            for dx in (0, 1, 2):
                m = np.minimum(m, pad[dy:dy + h, dx:dx + w])
        nd = np.where(walk, np.minimum(d, m + 1), 0).astype(np.uint8)
        if (nd == d).all():
            break
        d = nd
    return d


def steep_runs(walk, h):
    """Bit 0: cell sits inside a steep run along x (stairs, ship ladder); bit 1: along z."""
    out = np.zeros(walk.shape, np.uint8)
    d = h[:, 1:] - h[:, :-1]
    ok = walk[:, 1:] & walk[:, :-1]
    a, b = d[:, :-1], d[:, 1:]
    m = ok[:, :-1] & ok[:, 1:] & (np.abs(a) >= RUN_STEP) & (np.abs(b) >= RUN_STEP) & (np.sign(a) == np.sign(b))
    out[:, 1:-1] |= m.astype(np.uint8)
    d = h[1:, :] - h[:-1, :]
    ok = walk[1:, :] & walk[:-1, :]
    a, b = d[:-1, :], d[1:, :]
    m = ok[:-1, :] & ok[1:, :] & (np.abs(a) >= RUN_STEP) & (np.abs(b) >= RUN_STEP) & (np.sign(a) == np.sign(b))
    out[1:-1, :] |= (m.astype(np.uint8) << 1)
    return out


def resolve_link(amap, l):
    """Turn a game link (same x/z on two grids) into a walkable hop.

    The game switches grid by x/z only, so the cell on the other grid can sit on a different
    floor. Pick the closest cell on grid B that is at about the height of the cell on grid A.
    Returns (ix_b, iz_b, dy, vertical).
    """
    ga, gb = amap.grids[l.grid_a], amap.grids[l.grid_b]
    ya = ga.bmin[1] + ga.hstep * int(ga.hraw[l.iz_a, l.ix_a])
    # world position of the A cell, expressed in B cells
    wx = ga.bmin[0] + (l.ix_a + 0.5) * ga.cell_x
    wz = ga.bmin[2] + (l.iz_a + 0.5) * ga.cell_z
    cx = int((wx - gb.bmin[0]) / gb.cell_x)
    cz = int((wz - gb.bmin[2]) / gb.cell_z)
    best = None
    for dz in range(-LINK_RADIUS, LINK_RADIUS + 1):
        for dx in range(-LINK_RADIUS, LINK_RADIUS + 1):
            x, z = cx + dx, cz + dz
            if 0 <= x < gb.width and 0 <= z < gb.rows and gb.walk[z, x]:
                yb = gb.bmin[1] + gb.hstep * int(gb.hraw[z, x])
                if abs(yb - ya) <= LINK_STEP:
                    key = (dx * dx + dz * dz, abs(yb - ya))
                    if best is None or key < best[0]:
                        best = (key, x, z, yb - ya)
    if best:
        return best[1], best[2], round(float(best[3]), 2), 0
    yb = gb.bmin[1] + gb.hstep * int(gb.hraw[l.iz_b, l.ix_b])
    return l.ix_b, l.iz_b, round(float(yb - ya), 2), 1


def facing_vec(f):
    a = math.radians(45.0 * f)
    return round(math.sin(a), 4), round(-math.cos(a), 4)


def build_map(folder, map_id):
    mdir = os.path.join(RUN, folder)
    island = glob.glob(os.path.join(mdir, "ISLAND_*.ZDB"))[0]
    z = Zdb(island)
    amap = AiMap(z.data(z.find("AIMi")[0]))
    grids = []
    crops = []
    for g in amap.grids:
        ys, xs = np.where(g.mask)
        iz0, iz1, ix0, ix1 = ys.min(), ys.max() + 1, xs.min(), xs.max() + 1
        crops.append((ix0, iz0))
        walk = g.walk[iz0:iz1, ix0:ix1]
        kind = g.kind[iz0:iz1, ix0:ix1].copy()
        hraw = g.hraw[iz0:iz1, ix0:ix1].copy()
        opn = g.open[iz0:iz1, ix0:ix1]
        mask = g.mask[iz0:iz1, ix0:ix1]
        # flags: bit0 walkable, bit1 height known on a non walkable cell
        known = mask & ~walk & (hraw > 0) & (hraw != 0x1ff) & (hraw != 0x3ff) & (kind == 0)
        runs = steep_runs(walk, g.bmin[1] + g.hstep * hraw.astype(np.float32))
        flags = walk.astype(np.uint8) | (known.astype(np.uint8) << 1) | (runs << 2)
        grids.append({
            "index": int(g.index),
            "name": g.name,
            "ix0": int(ix0), "iz0": int(iz0),
            "width": int(ix1 - ix0), "rows": int(iz1 - iz0),
            "cell": float(g.cell_x),
            "x_min": float(g.bmin[0]), "z_min": float(g.bmin[2]),
            "y_min": float(g.bmin[1]), "y_step": float(g.hstep),
            "walkable_cells": int(walk.sum()),
            "height": pack(hraw.astype("<u2")),
            "kind": pack(kind),
            "flags": pack(flags),
            "open": pack(opn.astype(np.uint8)),
            "clear": pack(clearance(walk)),
        })

    def world(gi, ix, iz):
        g = amap.grids[gi]
        x = g.bmin[0] + (ix + 0.5) * g.cell_x
        zz = g.bmin[2] + (iz + 0.5) * g.cell_z
        y = g.bmin[1] + g.hstep * int(g.hraw[iz, ix])
        return round(float(x), 2), round(float(y), 2), round(float(zz), 2)

    modes = {}
    raw_links_out = []
    links = None
    code = None
    for f in sorted(glob.glob(os.path.join(mdir, "*.ZDB"))):
        zz = Zdb(f)
        if not zz.find("AIMm") or not zz.find("MISN"):
            continue
        base = os.path.basename(f)[:-4]
        key = next((s for s in MODE_SUFFIX if base.endswith(s)), "DEFAULT")
        tree = zrdr.parse(zz.data(zz.find("ZRDR")[0]))
        gt = zrdr.find(tree, "game_type")
        tag = zrdr.find(tree, "SND_DEF_TAG")
        if tag and not code:
            code = tag[0]
        am = AiMission(zz.data(zz.find("AIMm")[0]))
        if links is None:
            links = []
            raw_links = []
            for l in am.links:
                bx, bz, dy, vert = resolve_link(amap, l)
                links.append([l.grid_a, l.ix_a, l.iz_a, l.grid_b, bx, bz, dy, vert])
                raw_links.append([l.grid_a, l.ix_a, l.iz_a, l.grid_b, l.ix_b, l.iz_b])
            # a vertical record is dropped when the opposite direction resolved to a walk-through
            walk_pairs = {(r[0], r[3]) for r, k in zip(raw_links, links) if not k[7]}
            keep = []
            for r, k in zip(raw_links, links):
                if k[7] and ((r[3], r[0]) in walk_pairs or (r[0], r[3]) in walk_pairs):
                    same = [q for q, kk in zip(raw_links, links)
                            if not kk[7] and q[0] == r[3] and q[3] == r[0] and q[1:3] == r[4:6]]
                    if same:
                        continue
                keep.append(k)
            links = keep
            raw_links_out = raw_links
        spawns = []
        for s in am.spawns:
            x, y, zc = world(s.grid, s.ix, s.iz)
            fx, fz = facing_vec(s.facing)
            walk = bool(amap.grids[s.grid].walk[s.iz, s.ix])
            spawns.append([s.grid, s.ix, s.iz, x, y, zc, s.facing, fx, fz, s.side, s.alt, s.group, s.slot, int(walk)])
        points = []
        for p in am.named:
            x, y, zc = world(p.grid, p.ix, p.iz)
            points.append({"name": p.name, "grid": p.grid, "ix": p.ix, "iz": p.iz,
                           "x": x, "y": round(float(p.y), 2), "z": zc})
        zones = []
        for q in am.zones:
            x, y, zc = world(q.grid, q.ix, q.iz)
            zones.append({"name": q.name, "grid": q.grid, "ix": q.ix, "iz": q.iz,
                          "x": x, "y": y, "z": zc, "a": q.a, "b": q.b, "raw": q.raw})
        modes[key] = {"file": base, "game_type": gt[0] if gt else None,
                      "spawn_fields": ["grid", "ix", "iz", "x", "y", "z", "facing", "face_dx", "face_dz",
                                       "side", "alt", "group", "slot", "on_walkable"],
                      "spawns": spawns, "points": points, "zones": zones}
    world_zdb = [f for f in glob.glob(os.path.join(mdir, "*.ZDB")) if Zdb(f).find("UNIV")]
    mpu = None
    if world_zdb:
        wz = Zdb(world_zdb[0])
        tree = zrdr.parse(wz.data(wz.find("ZRDR")[0]))
        up = zrdr.find(tree, "universe_params")
        v = zrdr.find(up, "MetersPerUnit") if up else None
        mpu = v[0] if v else None
    return {
        "format": 1,
        "map_id": map_id,
        "folder": folder,
        "island": amap.grids[0].name,
        "code": code,
        "meters_per_unit": round(mpu, 6) if mpu else 0.1,
        "grids": grids,
        "links": links or [],
        "link_fields": ["grid_a", "ix_a", "iz_a", "grid_b", "ix_b", "iz_b", "dy", "vertical"],
        "raw_links": raw_links_out,
        "modes": modes,
    }


def main():
    global RUN
    if len(sys.argv) > 1:
        RUN = os.path.abspath(sys.argv[1])
    out = sys.argv[2] if len(sys.argv) > 2 else OUT
    os.makedirs(out, exist_ok=True)
    index = []
    for folder, map_id in MAP_IDS.items():
        data = build_map(folder, map_id)
        path = os.path.join(out, map_id + ".json")
        with open(path, "w", newline="\n") as f:
            json.dump(data, f, separators=(",", ":"))
        index.append({"map_id": map_id, "folder": folder, "island": data["island"], "code": data["code"],
                      "grids": len(data["grids"]), "links": len(data["links"]),
                      "walkable_cells": sum(g["walkable_cells"] for g in data["grids"]),
                      "modes": sorted(data["modes"])})
        print("%-20s grids=%d links=%2d walkable=%6d modes=%d size=%dk" % (
            map_id, len(data["grids"]), len(data["links"]), index[-1]["walkable_cells"],
            len(data["modes"]), os.path.getsize(path) // 1024))
    with open(os.path.join(out, "index.json"), "w", newline="\n") as f:
        json.dump(index, f, indent=1)


if __name__ == "__main__":
    main()
