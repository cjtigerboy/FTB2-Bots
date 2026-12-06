"""ISLE chunk reader: the collision polygons of a map island (SOCOM FTB2, PSP).

Dev tool (reads the unpacked ISO, read only). Layout notes are in docs/nav-los.md.

The ISLE chunk is a pointer-linked object image; every pointer is an offset from the chunk start.
Objects start with a class id:

  0x0090b05c  scene node          0x0090a13c  sector node (28 x 28 grid of 10 m cells)
  0x009077ac  shared shape        0x0090df64  collision polygon
  0x00945ea4  render mesh         0x00907554  texture

Node and shape layout (same for all three node kinds):
  +0x10 4x4 float matrix, row vectors (p' = p * M, translation in the last row)
  +0x50 vec of child node pointers     +0x60 vec of collision polygon pointers
  +0x7c 0xffffffff                    +0x88 shared shape pointer (or 0)
  +0x94 u32 flags (low byte 1 plain, 2 instance of a shared shape, 6 shared shape, 9 sector)
  +0xb4 bbox min (3 f32), +0xc0 bbox max
A vec is (begin, end, capacity, 0).

Polygon layout:
  +0x04 u32 a    +0x08 u32 b    +0x0c u32 material    +0x10 u32 shape (bit 0 set: 4 vertices, else 3)
  +0x14 vertex pointer, vertices are 4 f32 (x, y, z, 0) in the owner's local space.
"""
import struct

NODE = 0x0090b05c
SECTOR = 0x0090a13c
SHAPE = 0x009077ac
POLY = 0x0090df64
CLASS_IDS = (NODE, SECTOR, SHAPE, POLY, 0x00945ea4, 0x00907554)


def _on_plane(vs, v, tol=0.5, reach=400.0, tol_quad=25.0):
    a, b, c = vs[0], vs[1], vs[2]
    e1 = [b[j] - a[j] for j in range(3)]
    e2 = [c[j] - a[j] for j in range(3)]
    n = [e1[1] * e2[2] - e1[2] * e2[1], e1[2] * e2[0] - e1[0] * e2[2], e1[0] * e2[1] - e1[1] * e2[0]]
    ln = sum(x * x for x in n) ** 0.5
    if ln == 0:
        return False
    d = [v[j] - a[j] for j in range(3)]
    if sum(x * x for x in d) > reach * reach:
        return False
    # terrain quads are often not flat (seen up to about 2 m off the plane), so the 4th vertex gets
    # a loose test; any further vertices must be on the plane
    return abs(sum(n[j] * d[j] for j in range(3))) / ln < (tol_quad if len(vs) == 3 else tol)


def _mul(a, b):
    """4x4 row-vector matrices: result applies a then b."""
    return tuple(sum(a[r * 4 + k] * b[k * 4 + c] for k in range(4)) for r in range(4) for c in range(4))


IDENT = (1.0, 0, 0, 0, 0, 1.0, 0, 0, 0, 0, 1.0, 0, 0, 0, 0, 1.0)


class Isle(object):
    def __init__(self, data):
        self.d = data
        n = len(data) // 4
        self.u = struct.unpack("<%dI" % n, data[:n * 4])
        u = self.u
        self.nodes = [i * 4 for i, x in enumerate(u[:n - 0x40])
                      if x in (NODE, SECTOR) and u[i + 0x1f] == 0xffffffff]
        self.shapes = set(i * 4 for i, x in enumerate(u[:n - 0x40]) if x == SHAPE and u[i + 0x1f] == 0xffffffff)

    def f(self, o, n):
        return struct.unpack_from("<%df" % n, self.d, o)

    def w(self, o):
        return self.u[o // 4]

    def vec(self, o):
        b, e = self.w(o), self.w(o + 4)
        if e < b or e > len(self.d) or (e - b) % 4:
            return []
        return [self.w(q) for q in range(b, e, 4)]

    def matrix(self, o):
        return self.f(o + 0x10, 16)

    def own_polys(self, o):
        out = []
        for p in self.vec(o + 0x60):
            if p + 0x18 > len(self.d) or self.w(p) != POLY:
                continue
            shape = self.w(p + 0x10)
            vs = self.poly_verts(self.w(p + 0x14))
            if len(vs) < 3:
                continue
            out.append({"verts": vs, "mat": self.w(p + 0x0c), "a": self.w(p + 4), "b": self.w(p + 8),
                        "shape": shape, "off": p})
        return out

    def poly_verts(self, vp):
        """Vertex rows run until the next object (class id) or a row whose w is not 0.

        No vertex count field was found, so extra rows are kept only while they stay close to
        the first three and (beyond the 4th) on their plane.
        """
        vs = []
        while len(vs) < 8 and vp + 16 * len(vs) + 16 <= len(self.d):
            q = vp + 16 * len(vs)
            if self.w(q) in CLASS_IDS or self.w(q + 12) != 0:
                break
            v = self.f(q, 3)
            if any(c != c or abs(c) > 1e5 for c in v):
                break
            if len(vs) >= 3 and not _on_plane(vs, v):
                break
            vs.append(v)
        return vs

    def node_polys(self, o):
        own = self.own_polys(o)
        if own:
            return own, "own"
        s = self.w(o + 0x88)
        if s in self.shapes:
            return self.own_polys(s), "shape"
        return [], None

    def world_polys(self):
        """All collision polygons in world space: list of dicts (verts, mat, a, b, shape, off, node)."""
        children = set()
        for n in self.nodes:
            for c in self.vec(n + 0x50):
                children.add(c)
        out = []
        seen = set()

        def walk(n, parent):
            if n in seen:
                return
            seen.add(n)
            m = self.matrix(n)
            if parent is not None:
                m = _mul(m, parent)
            polys, src = self.node_polys(n)
            for p in polys:
                vs = []
                for x, y, z in p["verts"]:
                    vs.append((x * m[0] + y * m[4] + z * m[8] + m[12],
                               x * m[1] + y * m[5] + z * m[9] + m[13],
                               x * m[2] + y * m[6] + z * m[10] + m[14]))
                q = dict(p)
                q["verts"] = vs
                q["node"] = n
                q["src"] = src
                out.append(q)
            for c in self.vec(n + 0x50):
                if c in self._nodeset:
                    walk(c, m)

        self._nodeset = set(self.nodes)
        for n in self.nodes:
            if n not in children:
                walk(n, None)
        for n in self.nodes:
            walk(n, None)
        return out


def load_isle(zdb_path):
    import os
    import sys
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "tools"))
    from zdb import Zdb
    z = Zdb(zdb_path)
    e = z.find("ISLE")[0]
    return Isle(z.data(e))
