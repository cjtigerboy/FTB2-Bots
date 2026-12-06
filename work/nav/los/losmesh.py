"""FTB2-Bots — Created by Clayton Collins (@cjtigerboy), MIT License.

Line of sight against a map's collision mesh (SOCOM FTB2 multiplayer maps).

Standard library only. Data files live in work/nav/los/data (built by tools/build_los.py from the
island's ISLE collision polygons, the same surfaces the game collides players and bullets with).

    from losmesh import LosMesh
    mesh = LosMesh.load("poppy-field")
    mesh.visible(eye_a, eye_b)          # True when nothing solid lies between the two points
    mesh.sight(eye_a, eye_b)            # the same for eyes and bullets: open volumes do not block
    mesh.first_hit(a, b)                # (t, point, material) of the first surface, or None
    mesh.ground_y(x, z, near_y)         # height of the nearest floor below near_y + 2 m

Coordinates are the game's world units: x and z horizontal, y up, 10 units = 1 metre.
See docs/nav-los.md.
"""
import array
import base64
import json
import math
import os
import sys
import zlib

DATA_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")

# Eye heights above the feet, world units (10 = 1 m); the same as the brain's EYE_HEIGHT.
EYE_STAND = 16.0
EYE_CROUCH = 10.5
EYE_PRONE = 3.5
EYE = {"stand": EYE_STAND, "crouch": EYE_CROUCH, "prone": EYE_PRONE}

# Material bit 22 marks low barriers 1-2 m tall (railings, chain-link and wire fences). They are
# treated as see-through for sight tests. Inferred from the geometry, not from game code.
SEE_THROUGH = 0x00400000

# Surface type (material bits 8-15) of plain collision with no surface of its own: map edges,
# rail and post boxes, and the tall boxes around some props that stop bodies only (open.json).
PLAIN_TYPE = 0x08

# Surface type of a water surface: the river on Rockslide, the creek on Silent Canyon, the sea
# on Getaway and Tripwire, the river on Bad Habit. Its bed (type 0x40) lies up to a metre under
# it. Read from the geometry (one level sheet over a lower floor, the whole sea of Tripwire is
# one triangle), not from game code.
WATER_TYPE = 0x3C
OPEN_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "open.json")
_open = None


def open_boxes(map_id, path=None):
    """Boxes (x0, x1, y0, y1, z0, z1) of a map that stop bodies but not eyes or bullets."""
    global _open
    if path is not None:
        with open(path) as f:
            doc = json.load(f)
    else:
        if _open is None:
            try:
                with open(OPEN_FILE) as f:
                    _open = json.load(f)
            except (IOError, OSError, ValueError):
                _open = {}
        doc = _open
    vols = doc.get("maps", {}).get(map_id, {}).get("volumes", [])
    return [tuple(float(c) for c in v["box"]) for v in vols]

_EPS = 1e-7
_cache = {}


def _unpack(s, typecode):
    a = array.array(typecode)
    a.frombytes(zlib.decompress(base64.b64decode(s)))
    if sys.byteorder != "little":
        a.byteswap()
    return a


class LosMesh(object):
    """Collision triangles of one map in a 2 m column grid."""

    def __init__(self, data):
        self.map_id = data["map_id"]
        self.cell = float(data["cell"])
        self.x0, self.z0 = float(data["x0"]), float(data["z0"])
        self.nx, self.nz = int(data["nx"]), int(data["nz"])
        # flat arrays keep a map at about 1 MB in memory; a triangle is v0, edge 1, edge 2 (9 floats)
        self.tri = _unpack(data["tri"], "f")
        self.mat = _unpack(data["mat"], "I")
        self.offs = _unpack(data["offs"], "I")
        self.idx = _unpack(data["idx"], "I")
        self.ylo = _unpack(data["ylo"], "f")
        self.yhi = _unpack(data["yhi"], "f")
        self.see_through = bytearray(1 if m & SEE_THROUGH else 0 for m in self.mat)
        self.tylo = self.tyhi = None
        self.height_test(True)
        self.sight_skip = self.see_through     # what sight() passes through; see open_volumes
        self.opened = 0                        # triangles open_volumes took out of sight tests
        self._wet = None                       # column -> its water triangles; see water_y

    def height_test(self, on):
        """fast_cast (FTB220): the height span of every triangle, tested before the intersection
        arithmetic. A line at eye height passes most of what stands in a column (a counter
        below it, a roof above it) on two comparisons. The answers are the same either way;
        off, the spans are endless and the test never rejects. 8 bytes a triangle."""
        lo, hi = array.array("f"), array.array("f")
        if on:
            t = self.tri
            for j in range(0, len(t), 9):
                y0 = t[j + 1]
                y1, y2 = y0 + t[j + 4], y0 + t[j + 7]
                lo.append(min(y0, y1, y2) - 0.01)
                hi.append(max(y0, y1, y2) + 0.01)
        else:
            n = len(self.tri) // 9
            lo.extend([float("-inf")] * n)
            hi.extend([float("inf")] * n)
        self.tylo, self.tyhi = lo, hi
        return on

    @classmethod
    def load(cls, map_id, data_dir=None):
        """Load (and cache) the mesh for a map id such as "poppy-field". Raises FileNotFoundError if missing."""
        key = (map_id, data_dir)
        if key not in _cache:
            path = os.path.join(data_dir or DATA_DIR, map_id + ".json")
            try:
                with open(path) as f:
                    _cache[key] = cls(json.load(f))
            except FileNotFoundError as exc:
                raise FileNotFoundError(
                    f"Line-of-sight mesh not found at {path}. "
                    "Extract it from your own UCUS-98645 ISO first: "
                    "python scripts/extract_game_data.py --iso <path-to-UCUS-98645.iso>"
                ) from exc
        return _cache[key]

    @staticmethod
    def available(map_id, data_dir=None):
        return os.path.isfile(os.path.join(data_dir or DATA_DIR, map_id + ".json"))

    # ---- queries -------------------------------------------------------
    def visible(self, a, b, fences_block=False):
        """True when the segment from a to b (two points in the air) crosses no solid surface.

        Railings and fences (see SEE_THROUGH) do not block unless fences_block is True.
        """
        return self._cast(a, b, True, None if fences_block else self.see_through) is None

    def sight(self, a, b):
        """visible() for eyes and bullets: the boxes given to open_volumes do not block either.

        Body tests (steps, sweeps, clutter) keep to visible() and first_hit().
        """
        return self._cast(a, b, True, self.sight_skip) is None

    def open_volumes(self, boxes, slack=0.3):
        """Leave the plain collision triangles that lie wholly inside one of the boxes
        (x0, x1, y0, y1, z0, z1) out of sight(). An empty list puts every one back.
        Returns the number of triangles left out."""
        if not boxes:
            self.sight_skip, self.opened = self.see_through, 0
            return 0
        skip = bytearray(self.see_through)
        n = 0
        tri, mat = self.tri, self.mat
        for k in range(len(mat)):
            if (mat[k] >> 8) & 0xFF != PLAIN_TYPE or skip[k]:
                continue
            j = 9 * k
            xs = (tri[j], tri[j] + tri[j + 3], tri[j] + tri[j + 6])
            ys = (tri[j + 1], tri[j + 1] + tri[j + 4], tri[j + 1] + tri[j + 7])
            zs = (tri[j + 2], tri[j + 2] + tri[j + 5], tri[j + 2] + tri[j + 8])
            for x0, x1, y0, y1, z0, z1 in boxes:
                if (x0 - slack <= min(xs) and max(xs) <= x1 + slack and y0 - slack <= min(ys) and
                        max(ys) <= y1 + slack and z0 - slack <= min(zs) and max(zs) <= z1 + slack):
                    skip[k] = 1
                    n += 1
                    break
        self.sight_skip = skip if n else self.see_through
        self.opened = n
        return n

    def water_y(self, x, z):
        """Height of the water surface over (x, z), or None where there is no water."""
        wet = self._wet
        if wet is None:
            wet = {}
            mat, idx, offs = self.mat, self.idx, self.offs
            for c in range(self.nx * self.nz):
                ks = tuple(idx[q] for q in range(offs[c], offs[c + 1]) if (mat[idx[q]] >> 8) & 0xFF == WATER_TYPE)
                if ks:
                    wet[c] = ks
            self._wet = wet
        if not wet:
            return None
        ix, iz = int((x - self.x0) // self.cell), int((z - self.z0) // self.cell)
        if not (0 <= ix < self.nx and 0 <= iz < self.nz):
            return None
        t = self.tri
        best = None
        for k in wet.get(iz * self.nx + ix, ()):
            j = 9 * k
            e1x, e1z, e2x, e2z = t[j + 3], t[j + 5], t[j + 6], t[j + 8]
            det = e1x * e2z - e1z * e2x
            if abs(det) < 1e-9:
                continue
            px, pz = x - t[j], z - t[j + 2]
            u = (px * e2z - pz * e2x) / det
            v = (e1x * pz - e1z * px) / det
            if u < -1e-6 or v < -1e-6 or u + v > 1.0 + 1e-6:
                continue
            y = t[j + 1] + u * t[j + 4] + v * t[j + 7]
            if best is None or y > best:
                best = y
        return best

    def in_water(self, x, y, z, over=1.5, under=30.0):
        """True when feet at (x, y, z) stand in water: the water surface is over them or level
        with them (the feet no more than `over` above it, no more than `under` below it). A deck
        or a bridge over the water is not in it."""
        wy = self.water_y(x, z)
        return wy is not None and wy - under <= y <= wy + over

    def visible_from_feet(self, a, b, eye_a=EYE_STAND, eye_b=EYE_STAND):
        """Sight test between two feet positions with eye heights added (see EYE)."""
        return self.visible((a[0], a[1] + eye_a, a[2]), (b[0], b[1] + eye_b, b[2]))

    def first_hit(self, a, b):
        """(t, (x, y, z), material) for the first surface along a -> b, t in 0..1, or None."""
        r = self._cast(a, b, False, None)
        if r is None:
            return None
        t, k = r
        p = tuple(a[i] + (b[i] - a[i]) * t for i in range(3))
        return t, p, self.mat[k]

    def ground_y(self, x, z, near_y, reach=20.0, depth=200.0):
        """Highest surface under (x, z) at or below near_y + reach, or None (looks depth units down)."""
        r = self.first_hit((x, near_y + reach, z), (x, near_y + reach - depth, z))
        return None if r is None else r[1][1]

    # ---- core ----------------------------------------------------------
    def _cast(self, a, b, any_hit, skip):
        ax, ay, az = a[0], a[1], a[2]
        dx, dy, dz = b[0] - ax, b[1] - ay, b[2] - az
        cell = self.cell
        nx, nz = self.nx, self.nz
        fx = (ax - self.x0) / cell
        fz = (az - self.z0) / cell
        gx = (b[0] - self.x0) / cell
        gz = (b[2] - self.z0) / cell
        ix, iz = int(math.floor(fx)), int(math.floor(fz))
        ex, ez = int(math.floor(gx)), int(math.floor(gz))
        # 2D DDA over the columns the segment crosses, with the t range spent in each
        sx = 1 if gx > fx else -1
        sz = 1 if gz > fz else -1
        ddx, ddz = gx - fx, gz - fz
        if ddx != 0.0:
            tdx = abs(1.0 / ddx)
            tmx = ((ix + 1 - fx) if sx > 0 else (fx - ix)) * tdx
        else:
            tdx = tmx = 2.0
        if ddz != 0.0:
            tdz = abs(1.0 / ddz)
            tmz = ((iz + 1 - fz) if sz > 0 else (fz - iz)) * tdz
        else:
            tdz = tmz = 2.0
        tri, offs, idx, ylo, yhi = self.tri, self.offs, self.idx, self.ylo, self.yhi
        tylo, tyhi = self.tylo, self.tyhi
        seen = set()
        best_t, best_k = 2.0, -1
        t_in = 0.0
        steps = abs(ex - ix) + abs(ez - iz) + 1
        for _ in range(steps):
            t_out = min(tmx, tmz, 1.0)
            if 0 <= ix < nx and 0 <= iz < nz:
                o = iz * nx + ix
                c0, c1 = offs[o], offs[o + 1]
                if c1 > c0:
                    y_in = ay + dy * t_in
                    y_out = ay + dy * t_out
                    if y_in > y_out:
                        y_in, y_out = y_out, y_in
                    if y_in <= yhi[o] and y_out >= ylo[o]:
                        for k in idx[c0:c1]:
                            if y_in > tyhi[k] or y_out < tylo[k] or k in seen:
                                continue             # not at this height in this column (FTB220); it may be in another
                            seen.add(k)
                            if skip is not None and skip[k]:
                                continue
                            j = 9 * k
                            v0x, v0y, v0z, e1x, e1y, e1z, e2x, e2y, e2z = tri[j:j + 9]
                            px = dy * e2z - dz * e2y
                            py = dz * e2x - dx * e2z
                            pz = dx * e2y - dy * e2x
                            det = e1x * px + e1y * py + e1z * pz
                            if -_EPS < det < _EPS:
                                continue
                            inv = 1.0 / det
                            tx, ty, tz = ax - v0x, ay - v0y, az - v0z
                            u = (tx * px + ty * py + tz * pz) * inv
                            if u < 0.0 or u > 1.0:
                                continue
                            qx = ty * e1z - tz * e1y
                            qy = tz * e1x - tx * e1z
                            qz = tx * e1y - ty * e1x
                            v = (dx * qx + dy * qy + dz * qz) * inv
                            if v < 0.0 or u + v > 1.0:
                                continue
                            t = (e2x * qx + e2y * qy + e2z * qz) * inv
                            if 1e-4 < t < 1.0 - 1e-4 and t < best_t:
                                if any_hit:
                                    return t, k
                                best_t, best_k = t, k
                if best_k >= 0 and best_t <= t_out:
                    return best_t, best_k
            if t_out >= 1.0:
                break
            t_in = t_out
            if tmx < tmz:
                ix += sx
                tmx += tdx
            else:
                iz += sz
                tmz += tdz
        if best_k >= 0:
            return best_t, best_k
        return None
