"""List plain collision boxes that wrap a prop (candidates for los/open.json).

Dev tool. Usage: python find_wraps.py [map_id ...]        (default: all maps with a mesh)

A candidate is a connected group of surface type 08 triangles, under 15 m across, with 20 or
more other collision triangles inside its footprint and a top 3 m or more above the highest of
them: a box far taller than the thing inside it. The market stalls of Market Day are the model
(player report, 2026-11-16: bullets pass between the posts). A box goes into open.json only
with a report from play; this tool only lists.
"""
import collections
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
from losmesh import LosMesh, DATA_DIR, PLAIN_TYPE  # noqa: E402

MAX_SPAN, MIN_INNER, MIN_OVER = 150.0, 20, 30.0


def verts(m, k):
    t = m.tri[9 * k:9 * k + 9]
    return [(t[0], t[1], t[2]), (t[0] + t[3], t[1] + t[4], t[2] + t[5]), (t[0] + t[6], t[1] + t[7], t[2] + t[8])]


def groups(m):
    ks = [k for k in range(len(m.mat)) if (m.mat[k] >> 8) & 0xFF == PLAIN_TYPE]
    par = {}

    def find(a):
        while par.setdefault(a, a) != a:
            par[a] = par[par[a]]
            a = par[a]
        return a
    key = lambda p: (round(p[0], 1), round(p[1], 1), round(p[2], 1))
    for k in ks:
        v = [key(p) for p in verts(m, k)]
        for p in v[1:]:
            par[find(p)] = find(v[0])
    out = collections.defaultdict(list)
    for k in ks:
        out[find(key(verts(m, k)[0]))].append(k)
    return list(out.values())


def wraps(m):
    """(box, triangles in the group, other triangles inside, their top) per candidate; box is
    x0, x1, y0, y1, z0, z1."""
    others = []
    for k in range(len(m.mat)):
        if (m.mat[k] >> 8) & 0xFF != PLAIN_TYPE:
            v = verts(m, k)
            others.append((sum(p[0] for p in v) / 3, sum(p[2] for p in v) / 3, max(p[1] for p in v)))
    out = []
    for kk in groups(m):
        xs, ys, zs = zip(*[p for k in kk for p in verts(m, k)])
        x0, x1, y0, y1, z0, z1 = min(xs), max(xs), min(ys), max(ys), min(zs), max(zs)
        if x1 - x0 > MAX_SPAN or z1 - z0 > MAX_SPAN:
            continue
        inner = [t for cx, cz, t in others
                 if x0 - 1.5 <= cx <= x1 + 1.5 and z0 - 1.5 <= cz <= z1 + 1.5 and y0 + 0.5 <= t <= y1 + 1.0]
        if len(inner) >= MIN_INNER and y1 - max(inner) >= MIN_OVER:
            out.append(((x0, x1, y0, y1, z0, z1), len(kk), len(inner), max(inner)))
    return sorted(out)


if __name__ == "__main__":
    maps = sys.argv[1:] or sorted(f[:-5] for f in os.listdir(DATA_DIR) if f.endswith(".json"))
    for map_id in maps:
        found = wraps(LosMesh.load(map_id))
        print("%s: %d" % (map_id, len(found)))
        for box, n, inner, top in found:
            print('  {"box": [%s]}   %d triangles, %d inside, their top %.1f' % (
                ", ".join("%.1f" % c for c in box), n, inner, top))
