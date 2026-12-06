"""Full 3D walkable layout of every map from the game's collision mesh (FTB394).

Dev tool (needs numpy; the loader work/nav/nav3d.py is standard library only). The nav grids
keep one height per 1 m cell; this tool reads the collision triangles (work/nav/los/data, the
ISLE polygons the game collides bodies with) and builds every floor a soldier can stand on, on
every level: ground, ramps, stairs, roofs, decks, window rooms, water beds. Each spot is a span
in a 0.5 m column with its height, the head room over it, its surface and its distance to the
nearest wall or edge. Spans join their neighbours by the game's step (6.5 units), climbs (up to
26.5 units with room on top) and drops (down to 30). Everything that joins a spawn is "reached".

Usage: python build_nav3d.py [--write] [--recast] [map_id ...]
  --write   writes data3d/<map>.json and data3d/index.json (report per map)
  --recast  floors from Recast (FTB396; tools/recast, zlib license, built by tools/recast/build.sh)
            at 0.25 m columns instead of this tool's own 0.5 m sampling; the walls, climbs,
            drops, reach and wall distance after it are the same
"""
import base64
import json
import math
import os
import sys
import zlib
from collections import deque

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
NAV = os.path.abspath(os.path.join(HERE, ".."))
for p in (NAV, os.path.join(NAV, "los")):
    if p not in sys.path:
        sys.path.insert(0, p)

from navmap import NavMap, list_maps            # noqa: E402
from losmesh import LosMesh                     # noqa: E402

OUT = os.path.join(NAV, "data3d")

CS = 5.0              # column size (units, 0.5 m)
WALK_NY = math.cos(math.radians(40.0))   # the game's slope limit
STEP = 6.5            # physics step up/down between neighbouring spots
CLIMB = 26.5          # highest climb (13 / 21.5 / 26.5 in the game)
DROP = 30.0           # one way drop
STAND = 18.0          # head room to stand
CROUCH = 11.0         # head room to crouch-walk
FOOT = 2.5            # solid this far over a floor is still the floor (seams, decals)
MERGE = 1.5           # floors closer than this in one column are one floor
MARGIN = 60.0
WATER, BED = 0x3C, 0x40

KIND_FLOOR, KIND_SLOPE, KIND_WATER = 0, 1, 2


def tris_of(mesh):
    t = np.array(mesh.tri, dtype=np.float64).reshape(-1, 9)
    v0 = t[:, 0:3]
    v1 = v0 + t[:, 3:6]
    v2 = v0 + t[:, 6:9]
    mat = np.array(mesh.mat, dtype=np.uint32)
    return v0, v1, v2, mat


def bounds(nav):
    xs, zs = [], []
    for g in nav.grids:
        xs += [g.x_min + g.ix0 * g.cell, g.x_min + (g.ix0 + g.width) * g.cell]
        zs += [g.z_min + g.iz0 * g.cell, g.z_min + (g.iz0 + g.rows) * g.cell]
    return min(xs) - MARGIN, max(xs) + MARGIN, min(zs) - MARGIN, max(zs) + MARGIN


def rasterize(mesh, box):
    """Per column: floor heights (with surface type and slope) and solid height intervals."""
    x0, x1, z0, z1 = box
    nx, nz = int(math.ceil((x1 - x0) / CS)), int(math.ceil((z1 - z0) / CS))
    v0, v1, v2, mat = tris_of(mesh)
    n = np.cross(v1 - v0, v2 - v0)
    ln = np.linalg.norm(n, axis=1)
    ln[ln == 0] = 1.0
    nys = n[:, 1] / ln          # signed: the mesh faces outwards, floors face up
    ny = np.abs(nys)
    stype = (mat >> 8) & 0xFF
    floors = {}      # col -> list of (y, type, ny)
    solids = []      # (col, ylo, yhi)
    for k in range(len(v0)):
        a, b, c = v0[k], v1[k], v2[k]
        bx0, bx1 = min(a[0], b[0], c[0]), max(a[0], b[0], c[0])
        bz0, bz1 = min(a[2], b[2], c[2]), max(a[2], b[2], c[2])
        if bx1 < x0 or bx0 > x1 or bz1 < z0 or bz0 > z1:
            continue
        if ny[k] >= 0.2:
            # sample at column centres: exact height of the surface there
            i0 = max(0, int(math.floor((bx0 - x0) / CS - 0.5)))
            i1 = min(nx - 1, int(math.ceil((bx1 - x0) / CS - 0.5)))
            j0 = max(0, int(math.floor((bz0 - z0) / CS - 0.5)))
            j1 = min(nz - 1, int(math.ceil((bz1 - z0) / CS - 0.5)))
            if i1 < i0 or j1 < j0:
                continue
            ii, jj = np.meshgrid(np.arange(i0, i1 + 1), np.arange(j0, j1 + 1))
            px = x0 + (ii.ravel() + 0.5) * CS
            pz = z0 + (jj.ravel() + 0.5) * CS
            d = (b[2] - c[2]) * (a[0] - c[0]) + (c[0] - b[0]) * (a[2] - c[2])
            if abs(d) < 1e-9:
                continue
            l1 = ((b[2] - c[2]) * (px - c[0]) + (c[0] - b[0]) * (pz - c[2])) / d
            l2 = ((c[2] - a[2]) * (px - c[0]) + (a[0] - c[0]) * (pz - c[2])) / d
            l3 = 1.0 - l1 - l2
            e = -1e-6
            ins = (l1 >= e) & (l2 >= e) & (l3 >= e)
            if not ins.any():
                continue
            y = l1 * a[1] + l2 * b[1] + l3 * c[1]
            cols = (jj.ravel() * nx + ii.ravel())[ins]
            ys = y[ins]
            st = int(stype[k])
            if nys[k] >= WALK_NY:
                for col, yy in zip(cols.tolist(), ys.tolist()):
                    floors.setdefault(col, []).append((yy, st, float(ny[k])))
            if st != WATER:
                # a surface is solid for head room (a ceiling, a steep roof face)
                h = CS * math.sqrt(max(0.0, 1.0 - ny[k] ** 2)) / max(ny[k], 0.2) * 0.5
                for col, yy in zip(cols.tolist(), ys.tolist()):
                    solids.append((col, yy - h, yy + h))
        if ny[k] < WALK_NY and stype[k] != WATER:
            # steep faces (walls, crate sides, steep slopes): dense samples in the plane
            e1, e2 = b - a, c - a
            nu = max(1, int(math.ceil(np.linalg.norm(e1) / 2.0)))
            nv = max(1, int(math.ceil(np.linalg.norm(e2) / 2.0)))
            if nu * nv > 4000000:
                continue
            uu, vv = np.meshgrid(np.arange(nu + 1) / nu, np.arange(nv + 1) / nv)
            uu, vv = uu.ravel(), vv.ravel()
            keep = uu + vv <= 1.0 + 1e-9
            uu, vv = uu[keep], vv[keep]
            p = a + np.outer(uu, e1) + np.outer(vv, e2)
            ci = np.floor((p[:, 0] - x0) / CS).astype(np.int64)
            cj = np.floor((p[:, 2] - z0) / CS).astype(np.int64)
            ok = (ci >= 0) & (ci < nx) & (cj >= 0) & (cj < nz)
            if not ok.any():
                continue
            col = cj[ok] * nx + ci[ok]
            yy = p[ok, 1]
            order = np.argsort(col, kind="stable")
            col, yy = col[order], yy[order]
            uc, start = np.unique(col, return_index=True)
            lo = np.minimum.reduceat(yy, start)
            hi = np.maximum.reduceat(yy, start)
            for cc, a_, b_ in zip(uc.tolist(), lo.tolist(), hi.tolist()):
                solids.append((cc, a_, b_))
    sol = {}
    for col, lo, hi in solids:
        sol.setdefault(col, []).append((lo, hi))
    return nx, nz, floors, sol


def spans_of(nx, nz, floors, sol):
    """Standable spans per column: (y, headroom, kind, water depth)."""
    out = {}
    for col, fl in floors.items():
        fl.sort()
        water = [f for f in fl if f[1] == WATER]
        dry = [f for f in fl if f[1] != WATER]
        merged = []
        for y, st, nyv in dry:
            if merged and y - merged[-1][0] < MERGE:
                if y > merged[-1][0]:
                    merged[-1] = (y, st, min(nyv, merged[-1][2]))
                continue
            merged.append((y, st, nyv))
        ss = sol.get(col, ())
        res = []
        for idx, (y, st, nyv) in enumerate(merged):
            top = 1e9
            if idx + 1 < len(merged):
                top = merged[idx + 1][0] - y
            for lo, hi in ss:
                if hi > y + STEP:        # lower solid is a step riser or a curb: the step rule's business
                    top = min(top, max(lo, y + FOOT) - y)
            if top < CROUCH:
                continue
            kind = KIND_SLOPE if nyv < 0.94 else KIND_FLOOR
            depth = 0.0
            for wy, _, _ in water:
                if y - 1.0 < wy < y + 40.0:
                    depth = wy - y
                    kind = KIND_WATER
                    break
            res.append((y, min(top, 99.0), kind, depth))
        if res:
            out[col] = res
    return out


class Layout(object):
    def __init__(self, nx, nz, x0, z0, spans, sol=None):
        self.nx, self.nz, self.x0, self.z0 = nx, nz, x0, z0
        self.sol = sol or {}
        cols = sorted(spans)
        self.col_of, self.y, self.room, self.kind, self.depth = [], [], [], [], []
        self.first = {}
        for c in cols:
            self.first[c] = len(self.y)
            for y, r, k, d in spans[c]:
                self.col_of.append(c)
                self.y.append(y)
                self.room.append(r)
                self.kind.append(k)
                self.depth.append(d)
        self.count = {c: len(spans[c]) for c in cols}
        self.n = len(self.y)

    def at_col(self, c):
        f = self.first.get(c)
        if f is None:
            return range(0)
        return range(f, f + self.count[c])

    def air(self, i, j, lo, hi):
        """True when nothing solid in column (i, j) lies between heights lo and hi."""
        for a, b in self.sol.get(j * self.nx + i, ()):
            if b > lo and a < hi:
                return False
        return True

    def walk_nb(self, s, dx, dz):
        """The span next door that one plain step reaches, or None."""
        c = self.col_of[s]
        i, j = c % self.nx + dx, c // self.nx + dz
        if not (0 <= i < self.nx and 0 <= j < self.nz):
            return None
        best, bd = None, STEP + 1e-6
        y = self.y[s]
        for t in self.at_col(j * self.nx + i):
            d = abs(self.y[t] - y)
            if d <= bd:
                best, bd = t, d
        return best


N8 = ((1, 0), (-1, 0), (0, 1), (0, -1), (1, 1), (1, -1), (-1, 1), (-1, -1))


def edges(L):
    """walk: 8-neighbour steps (diagonals need both sides); climb/drop: ledges 1-2 cells out."""
    walk = [[] for _ in range(L.n)]
    for s in range(L.n):
        for dx, dz in N8:
            t = L.walk_nb(s, dx, dz)
            if t is None:
                continue
            if dx and dz and (L.walk_nb(s, dx, 0) is None or L.walk_nb(s, 0, dz) is None):
                continue
            walk[s].append(t)
    up = [[] for _ in range(L.n)]
    for s in range(L.n):
        c = L.col_of[s]
        i, j = c % L.nx, c // L.nx
        y = L.y[s]
        for dx, dz in N8[:4]:
            if L.walk_nb(s, dx, dz) is not None:
                continue
            for r in range(1, int(round(10.0 / CS)) + 1):          # up to 1 m out
                ii, jj = i + dx * r, j + dz * r
                if not (0 <= ii < L.nx and 0 <= jj < L.nz):
                    break
                if r >= 2 and not L.air(i + dx * (r - 1), j + dz * (r - 1), y + FOOT, y + CLIMB + STAND):
                    break        # never over a wall: the columns between must be open over the ledge
                hit = False
                for t in L.at_col(jj * L.nx + ii):
                    dy = L.y[t] - y
                    if (STEP < dy <= CLIMB and L.room[t] >= CROUCH and L.room[s] >= dy + CROUCH * 0.5
                            and L.air(i, j, y + FOOT, L.y[t] + CROUCH)):
                        up[s].append(("climb", t))
                        hit = True
                    elif -DROP <= dy < -STEP:
                        up[s].append(("drop", t))
                        hit = True
                if hit:
                    break
    return walk, up


def reach(L, walk, up, seeds):
    seen = bytearray(L.n)
    q = deque()
    for s in seeds:
        if s is not None and not seen[s]:
            seen[s] = 1
            q.append(s)
    while q:
        s = q.popleft()
        for t in walk[s]:
            if not seen[t]:
                seen[t] = 1
                q.append(t)
        for _, t in up[s]:
            if not seen[t]:
                seen[t] = 1
                q.append(t)
    return seen


def wall_dist(L, walk):
    """Steps (0.5 m) to the nearest spot with a missing neighbour (a wall, a rail, an edge)."""
    INF = 255
    d = bytearray([INF]) * L.n
    q = deque()
    for s in range(L.n):
        if len(walk[s]) < 8:
            d[s] = 0
            q.append(s)
    while q:
        s = q.popleft()
        for t in walk[s]:
            if d[t] > d[s] + 1:
                d[t] = d[s] + 1
                q.append(t)
    return d


def span_near(L, x, y, z, reach_y=12.0):
    i, j = int((x - L.x0) // CS), int((z - L.z0) // CS)
    best, bd = None, 1e9
    for r in range(0, 4):
        for jj in range(j - r, j + r + 1):
            for ii in range(i - r, i + r + 1):
                if max(abs(ii - i), abs(jj - j)) != r or not (0 <= ii < L.nx and 0 <= jj < L.nz):
                    continue
                for t in L.at_col(jj * L.nx + ii):
                    dd = abs(L.y[t] - y) + r * CS
                    if abs(L.y[t] - y) <= reach_y + 10 and dd < bd:
                        best, bd = t, dd
        if best is not None:
            return best
    return best


def inbounds(nav, L, reach_m=3.0):
    """Columns within reach_m of any walkable cell of the game's nav (any grid, any height)."""
    have = bytearray(L.nx * L.nz)
    for g in nav.grids:
        for lz in range(g.rows):
            for lx in range(g.width):
                if g.walk[lz * g.width + lx]:
                    x = g.x_min + (lx + g.ix0 + 0.5) * g.cell
                    z = g.z_min + (lz + g.iz0 + 0.5) * g.cell
                    i, j = int((x - L.x0) // CS), int((z - L.z0) // CS)
                    for jj in (j - 1, j, j + 1):
                        for ii in (i - 1, i, i + 1):
                            if 0 <= ii < L.nx and 0 <= jj < L.nz:
                                have[jj * L.nx + ii] = 1
    r = int(round(reach_m * 10 / CS))
    out = bytearray(have)
    for _ in range(r):          # grow by one column per pass
        nxt = bytearray(out)
        for c in range(L.nx * L.nz):
            if out[c]:
                continue
            i, j = c % L.nx, c // L.nx
            if ((i > 0 and out[c - 1]) or (i + 1 < L.nx and out[c + 1])
                    or (j > 0 and out[c - L.nx]) or (j + 1 < L.nz and out[c + L.nx])):
                nxt[c] = 1
        out = nxt
    return out


def pack(arr, code):
    import array
    return base64.b64encode(zlib.compress(array.array(code, arr).tobytes(), 9)).decode("ascii")


RECAST = os.path.join(HERE, "recast", "rcdump")
RECAST_CS = 2.5


def recast_spans(map_id, mesh, box, nx, nz):
    """Recast's walkable compact spans (heightfield, ledge and low-head-room filters) per column."""
    import struct
    import subprocess
    import tempfile
    v0, v1, v2, mat = tris_of(mesh)
    st = (mat >> 8) & 0xFF
    sel = st != WATER                       # a water surface is neither floor nor solid; its bed is the floor
    V = np.stack([v0, v1, v2], 1)[sel].astype(np.float32)
    tmp = tempfile.mkdtemp(prefix="nav3d-")
    fin, fout = os.path.join(tmp, "in.tri"), os.path.join(tmp, "out.rc")
    with open(fin, "wb") as f:
        f.write(struct.pack("i", len(V)))
        f.write(V.tobytes())
        f.write(np.ones(len(V), np.uint8).tobytes())
    subprocess.check_call([RECAST, fin, fout, str(CS), "0.5", "0", str(STEP), str(CROUCH), "40",
                           str(box[0]), str(box[2]), str(box[1]), str(box[3])], stdout=subprocess.DEVNULL)
    with open(fout, "rb") as f:
        w, h = struct.unpack("ii", f.read(8))
        bmin = struct.unpack("fff", f.read(12))
        cs, ch = struct.unpack("ff", f.read(8))
        counts = np.frombuffer(f.read(4 * w * h), np.int32)
        rec = np.dtype([("y", "<u2"), ("h", "<u2"), ("a", "u1"), ("d", "<u2"), ("r", "<u2"), ("c", "<u4")])
        sp = np.frombuffer(f.read(), rec)
    for p in (fin, fout):
        os.remove(p)
    os.rmdir(tmp)
    assert (w, h) == (nx, nz), (w, h, nx, nz)
    out = {}
    k = 0
    for col in range(w * h):
        n = int(counts[col])
        if not n:
            continue
        res = []
        x = box[0] + (col % w + 0.5) * cs
        z = box[2] + (col // w + 0.5) * cs
        for r in sp[k:k + n]:
            if not r["a"]:
                continue
            y = bmin[1] + int(r["y"]) * ch
            room = min(99.0, int(r["h"]) * ch)
            kind, depth = KIND_FLOOR, 0.0
            try:
                wy = mesh.water_y(x, z)
            except Exception:
                wy = None
            if wy is not None and y - 1.0 < wy < y + 40.0:
                kind, depth = KIND_WATER, wy - y
            res.append((y, room, kind, depth))
        k += n
        if res:
            out[col] = res
    return out


def build(map_id, write=False, recast=False):
    global CS
    CS = RECAST_CS if recast else 5.0
    nav = NavMap.load(map_id)
    mesh = LosMesh.load(map_id)
    box = bounds(nav)
    nx, nz, floors, sol = rasterize(mesh, box)
    spans = recast_spans(map_id, mesh, box, nx, nz) if recast else spans_of(nx, nz, floors, sol)
    L = Layout(nx, nz, box[0], box[2], spans, sol)
    walk, up = edges(L)
    seeds = []
    for mode in nav.modes():
        try:
            for s in nav.spawns(mode):
                seeds.append(span_near(L, s["x"], s["y"], s["z"]))
        except Exception:
            pass
    # ladders and other hops of the game's own nav
    for a, lst in nav.links.items():
        pa = nav.pos(a)
        sa = span_near(L, *pa)
        for b, _, _ in lst:
            sb = span_near(L, *nav.pos(b))
            if sa is not None and sb is not None and sb not in walk[sa]:
                up[sa].append(("link", sb))
    seen = reach(L, walk, up, seeds)
    # compare with the nav grid
    cell_area = (CS / 10.0) ** 2
    reached = sum(seen)
    uncovered = []
    for s in range(L.n):
        if not seen[s]:
            continue
        c = L.col_of[s]
        x = L.x0 + (c % nx + 0.5) * CS
        z = L.z0 + (c // nx + 0.5) * CS
        n = nav.node_at(x, L.y[s], z)
        if n is None or abs(nav.pos(n)[1] - L.y[s]) > 12.0:
            uncovered.append(s)
    inb = inbounds(nav, L)
    for s in range(L.n):
        if seen[s] and not inb[L.col_of[s]]:
            seen[s] = 0        # out of the play area (the game's own nav has nothing within 3 m)
    reached = sum(seen)
    uncovered = [s for s in uncovered if seen[s]]
    # walls as the body meets them: anything not reached (out of play, inside props) is solid
    walk = [[t for t in walk[s] if seen[t]] if seen[s] else [] for s in range(L.n)]
    wd = wall_dist(L, walk)
    levels = {}
    for c in L.first:
        k = sum(1 for t in L.at_col(c) if seen[t])
        if k:
            levels[k] = levels.get(k, 0) + 1
    climbs = sum(1 for s in range(L.n) if seen[s] for e, _ in up[s] if e == "climb")
    report = {
        "map_id": map_id,
        "spans": L.n,
        "reached": reached,
        "reached_m2": round(reached * cell_area),
        "multi_level_m2": round(sum(v for k, v in levels.items() if k > 1) * cell_area),
        "levels_hist": {str(k): v for k, v in sorted(levels.items())},
        "missing_from_grid_m2": round(len(uncovered) * cell_area),
        "missing_open_m2": round(sum(1 for s in uncovered if wd[s] >= 2) * cell_area),
        "water_m2": round(sum(1 for s in range(L.n) if seen[s] and L.kind[s] == KIND_WATER) * cell_area),
        "climb_edges": climbs,
    }
    if write:
        os.makedirs(OUT, exist_ok=True)
        keep = [s for s in range(L.n) if seen[s]]          # spans in column order
        new = {s: i for i, s in enumerate(keep)}
        cols, count = [], []
        for s in keep:
            c = L.col_of[s]
            if cols and cols[-1] == c:
                count[-1] += 1
            else:
                cols.append(c)
                count.append(1)
        full_count = [0] * (nx * nz)
        for c, k in zip(cols, count):
            full_count[c] = k
        flags = [L.kind[s] & 3 for s in keep]
        ups = []
        for s in keep:
            for e, t in up[s]:
                if t in new:
                    ups.append([new[s], new[t], {"climb": 1, "drop": 2, "link": 3}[e]])
        doc = {
            "format": 2, "map_id": map_id,
            "source": ("Recast heightfield of the collision triangles (work/nav/los/data), FTB396" if recast
                       else "collision triangles (work/nav/los/data), FTB394 build_nav3d.py"),
            "cs": CS, "x0": L.x0, "z0": L.z0, "nx": nx, "nz": nz,
            "step": STEP, "stand": STAND, "crouch": CROUCH,
            "count": pack(full_count, "B"),     # spans per column, every column, row by row (z then x)
            "y": pack([int(round(L.y[s] * 10)) for s in keep], "i"),
            "room": pack([int(min(99, L.room[s])) for s in keep], "B"),
            "flags": pack(flags, "B"),
            "depth": pack([int(round(min(25.5, max(0.0, L.depth[s])) * 10)) for s in keep], "B"),
            "wall": pack([wd[s] for s in keep], "B"),
            "ups": pack([v for e in ups for v in e], "I"),
            "report": report,
        }
        with open(os.path.join(OUT, map_id + ".json"), "w") as f:
            json.dump(doc, f, separators=(",", ":"))
    return report, L, seen, uncovered


def main(argv):
    write = "--write" in argv
    ids = [a for a in argv if not a.startswith("--")] or [m["map_id"] for m in list_maps()]
    reps = []
    for mid in ids:
        rep = build(mid, write, "--recast" in argv)[0]
        print(json.dumps(rep))
        sys.stdout.flush()
        reps.append(rep)
    if write:
        path = os.path.join(OUT, "index.json")
        old = {}
        if os.path.isfile(path):
            with open(path) as f:
                old = {r["map_id"]: r for r in json.load(f)}
        for r in reps:
            old[r["map_id"]] = r
        with open(path, "w") as f:
            json.dump([old[k] for k in sorted(old)], f, indent=1)


if __name__ == "__main__":
    main(sys.argv[1:])
