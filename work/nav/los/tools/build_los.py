"""Build per-map line of sight data from the island collision polygons (ISLE chunk).

Dev tool. Reads the unpacked ISO (read only) and writes work/nav/los/data/<map_id>.json.
Usage: python build_los.py [map_id ...]        (default: all 12 multiplayer maps)

Each file holds the map's collision triangles (world units) and a 2 m column grid over x/z.
Every column lists the triangles that touch it plus the lowest and highest y of those
triangles inside the column, so the runtime can skip columns a sight line passes over.
"""
import array
import base64
import glob
import json
import math
import os
import sys
import time
import zlib

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "..", "tools"))
from isle import load_isle  # noqa: E402
from build_nav import MAP_IDS, RUN  # noqa: E402

OUT = os.path.join(HERE, "..", "data")
CELL = 20.0          # column size in world units (2 m)
FORMAT = 1


def _pack(arr):
    if sys.byteorder != "little":
        arr = array.array(arr.typecode, arr)
        arr.byteswap()
    return base64.b64encode(zlib.compress(arr.tobytes(), 9)).decode("ascii")


def triangles(polys):
    """Fan triangulate; drop slivers. Returns list of (a, b, c, material)."""
    out = []
    for p in polys:
        vs = p["verts"]
        for b, c in zip(vs[1:], vs[2:]):
            a = vs[0]
            e1 = [b[j] - a[j] for j in range(3)]
            e2 = [c[j] - a[j] for j in range(3)]
            n = (e1[1] * e2[2] - e1[2] * e2[1], e1[2] * e2[0] - e1[0] * e2[2], e1[0] * e2[1] - e1[1] * e2[0])
            if math.sqrt(n[0] * n[0] + n[1] * n[1] + n[2] * n[2]) < 1e-3:
                continue
            out.append((tuple(a), tuple(b), tuple(c), p["mat"]))
    return out


def _clip(poly, axis, value, keep_greater):
    """Clip a 3D polygon against the plane coordinate[axis] = value (Sutherland-Hodgman)."""
    out = []
    n = len(poly)
    for i in range(n):
        p, q = poly[i], poly[(i + 1) % n]
        pin = (p[axis] >= value) if keep_greater else (p[axis] <= value)
        qin = (q[axis] >= value) if keep_greater else (q[axis] <= value)
        if pin:
            out.append(p)
        if pin != qin:
            t = (value - p[axis]) / (q[axis] - p[axis])
            out.append(tuple(p[k] + (q[k] - p[k]) * t for k in range(3)))
    return out


def build(map_id, folder, run_dir=RUN):
    t0 = time.time()
    path = glob.glob(os.path.join(run_dir, folder, "ISLAND_*.ZDB"))[0]
    isle = load_isle(path)
    tris = triangles(isle.world_polys())
    xs = [v[0] for t in tris for v in t[:3]]
    zs = [v[2] for t in tris for v in t[:3]]
    x0 = math.floor(min(xs) / CELL) * CELL - CELL
    z0 = math.floor(min(zs) / CELL) * CELL - CELL
    nx = int(math.ceil((max(xs) - x0) / CELL)) + 1
    nz = int(math.ceil((max(zs) - z0) / CELL)) + 1
    cells = [[] for _ in range(nx * nz)]
    ylo = [1e30] * (nx * nz)
    yhi = [-1e30] * (nx * nz)
    for k, (a, b, c, m) in enumerate(tris):
        ix0 = max(0, int((min(a[0], b[0], c[0]) - x0) // CELL))
        ix1 = min(nx - 1, int((max(a[0], b[0], c[0]) - x0) // CELL))
        iz0 = max(0, int((min(a[2], b[2], c[2]) - z0) // CELL))
        iz1 = min(nz - 1, int((max(a[2], b[2], c[2]) - z0) // CELL))
        for iz in range(iz0, iz1 + 1):
            cz0 = z0 + iz * CELL
            row = _clip(_clip([a, b, c], 2, cz0, True), 2, cz0 + CELL, False)
            if not row:
                continue
            for ix in range(ix0, ix1 + 1):
                cx0 = x0 + ix * CELL
                piece = _clip(_clip(row, 0, cx0, True), 0, cx0 + CELL, False)
                if not piece:
                    continue
                o = iz * nx + ix
                cells[o].append(k)
                lo = min(p[1] for p in piece)
                hi = max(p[1] for p in piece)
                if lo < ylo[o]:
                    ylo[o] = lo
                if hi > yhi[o]:
                    yhi[o] = hi
    offs = array.array("I", [0])
    idx = array.array("I")
    for lst in cells:
        idx.extend(lst)
        offs.append(len(idx))
    tri = array.array("f")
    for a, b, c, m in tris:
        tri.extend(a)
        tri.extend((b[0] - a[0], b[1] - a[1], b[2] - a[2]))
        tri.extend((c[0] - a[0], c[1] - a[1], c[2] - a[2]))
    mat = array.array("I", [t[3] for t in tris])
    data = {
        "format": FORMAT,
        "map_id": map_id,
        "folder": folder,
        "source": "ISLE collision polygons (%s)" % os.path.basename(path),
        "triangles": len(tris),
        "cell": CELL,
        "x0": x0, "z0": z0, "nx": nx, "nz": nz,
        "tri": _pack(tri),
        "mat": _pack(mat),
        "offs": _pack(offs),
        "idx": _pack(idx),
        "ylo": _pack(array.array("f", [v if v < 1e29 else 0.0 for v in ylo])),
        "yhi": _pack(array.array("f", [v if v > -1e29 else -1e4 for v in yhi])),
    }
    if not os.path.isdir(OUT):
        os.makedirs(OUT)
    out = os.path.join(OUT, map_id + ".json")
    with open(out, "w") as f:
        json.dump(data, f, separators=(",", ":"))
    print("%-20s %6d tris  grid %dx%d  refs %7d  %6.0f KB  %.1fs" % (
        map_id, len(tris), nx, nz, len(idx), os.path.getsize(out) / 1024.0, time.time() - t0))


def main(argv):
    import argparse
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--run-dir", default=RUN, help="Path to PSP_GAME/USRDIR/RUN")
    ap.add_argument("maps", nargs="*", help="Optional map IDs or folders")
    args = ap.parse_args(argv)
    want = set(args.maps)
    for folder, map_id in sorted(MAP_IDS.items(), key=lambda kv: kv[1]):
        if want and map_id not in want and folder not in want:
            continue
        build(map_id, folder, run_dir=args.run_dir)


if __name__ == "__main__":
    main(sys.argv[1:])
