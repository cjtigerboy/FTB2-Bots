"""FTB2-Bots — Created by Clayton Collins (@cjtigerboy), MIT License.

Full 3D walkable layout of a map, standard library only.

Data files live in work/nav/data3d (built by tools/build_nav3d.py from the collision triangles in
work/nav/los/data). Every spot a soldier can stand on, on every level, is a span: a 0.5 m column
with a floor height, the head room over it, its surface (floor, slope, water) and its distance in
0.5 m steps to the nearest wall, rail or edge. Only spans joined to a spawn inside the play area
are kept, so a missing span is solid (a wall, a prop) or out of play.

    from nav3d import Nav3D
    n3 = Nav3D.load("villa")
    n3.floor_y(x, y, z)                 # floor at our level under x, z (None: wall / no floor)
    n3.wall_m(x, y, z)                  # metres to the nearest wall or edge on our level
    n3.free_ahead(x, y, z, dx, dz, 30)  # (units the body walks along dx, dz before a wall/ledge/drop, why)
    n3.levels(x, z)                     # every floor height in the column

Coordinates are the game's world units: x and z horizontal, y up, 10 units = 1 metre.
"""
import array
import base64
import json
import math
import os
import zlib

DATA_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data3d")
REACH_Y = 12.0          # a floor counts as ours within this height (the runner's step rule)
_cache = {}

WALL, LEDGE, DROP, OPEN = "wall", "ledge", "drop", "open"


def _unpack(s, code):
    a = array.array(code)
    a.frombytes(zlib.decompress(base64.b64decode(s)))
    if array.array("H", [1]).tobytes() != b"\x01\x00":
        a.byteswap()
    return a


class Nav3D(object):
    def __init__(self, d):
        self.map_id = d["map_id"]
        self.cs = float(d["cs"])
        self.x0, self.z0 = float(d["x0"]), float(d["z0"])
        self.nx, self.nz = int(d["nx"]), int(d["nz"])
        self.step = float(d["step"])
        count = _unpack(d["count"], "B")          # spans per column, every column
        cols = [c for c in range(len(count)) if count[c]]
        count = [count[c] for c in cols]
        self.y = [v / 10.0 for v in _unpack(d["y"], "i")]
        self.room = _unpack(d["room"], "B")
        self.flags = _unpack(d["flags"], "B")
        self.wall = _unpack(d["wall"], "B")
        self.first = {}
        k = 0
        for c, n in zip(cols, count):
            self.first[c] = (k, k + n)
            k += n
        self.n = k
        self.report = d.get("report", {})

    @classmethod
    def load(cls, map_id, data_dir=None):
        key = (map_id, data_dir)
        if key not in _cache:
            path = os.path.join(data_dir or DATA_DIR, map_id + ".json")
            try:
                with open(path) as f:
                    _cache[key] = cls(json.load(f))
            except FileNotFoundError as exc:
                raise FileNotFoundError(
                    f"3D navigation data not found at {path}. "
                    "Extract it from your own UCUS-98645 ISO first: "
                    "python scripts/extract_game_data.py --iso <path-to-UCUS-98645.iso>"
                ) from exc
        return _cache[key]

    @staticmethod
    def available(map_id, data_dir=None):
        return os.path.isfile(os.path.join(data_dir or DATA_DIR, map_id + ".json"))

    # ---- spans ---------------------------------------------------------
    def col(self, x, z):
        i, j = int(math.floor((x - self.x0) / self.cs)), int(math.floor((z - self.z0) / self.cs))
        if 0 <= i < self.nx and 0 <= j < self.nz:
            return j * self.nx + i
        return None

    def spans(self, x, z):
        c = self.col(x, z)
        r = self.first.get(c) if c is not None else None
        return range(r[0], r[1]) if r else range(0)

    def levels(self, x, z):
        return [self.y[s] for s in self.spans(x, z)]

    def span(self, x, y, z, reach=REACH_Y, near=True):
        """The span at our level under x, z; near: else the closest one in the 8 columns round
        it (a column is 0.5 m and one with any wall in it has no span, so a body by a wall
        stands next to its floor)."""
        best, bd = None, reach + 1e-6
        for s in self.spans(x, z):
            d = abs(self.y[s] - y)
            if d <= bd:
                best, bd = s, d
        if best is None and near:
            c = self.cs
            for ox, oz in ((c, 0), (-c, 0), (0, c), (0, -c), (c, c), (c, -c), (-c, c), (-c, -c)):
                for s in self.spans(x + ox, z + oz):
                    d = abs(self.y[s] - y)
                    if d <= bd:
                        best, bd = s, d
        return best

    def floor_y(self, x, y, z, reach=REACH_Y):
        s = self.span(x, y, z, reach)
        return None if s is None else self.y[s]

    def wall_m(self, x, y, z):
        s = self.span(x, y, z)
        return 0.0 if s is None else self.wall[s] * self.cs / 10.0

    def head_room(self, x, y, z):
        s = self.span(x, y, z)
        return None if s is None else float(self.room[s])

    def water(self, x, y, z):
        s = self.span(x, y, z)
        return s is not None and (self.flags[s] & 3) == 2

    # ---- wall vision ---------------------------------------------------
    def free_ahead(self, x, y, z, dx, dz, max_d, step=None, body=0):
        """March from (x, y, z) along (dx, dz) over the floor at our level, one step a time.

        Returns (distance in units, why): why is WALL (no floor at our level ahead: a wall, a
        prop, the play edge), LEDGE (floor ahead more than one step up), DROP (more than one step
        down) or OPEN (max_d reached). body > 0 also stops where the span ahead is closer than
        body steps to a wall (the body's own width)."""
        ln = math.hypot(dx, dz)
        if ln < 1e-9:
            return 0.0, OPEN
        dx, dz = dx / ln, dz / ln
        step = step or self.cs * 0.5
        s0 = self.span(x, y, z, near=False)
        if s0 is None:
            s0 = self.span(x, y, z)       # by a wall: start from the floor beside us
            if s0 is None:
                return 0.0, WALL
        cy = self.y[s0]
        c0 = self.col(x, z)
        d = 0.0
        while d < max_d:
            d2 = d + step
            px, pz = x + dx * d2, z + dz * d2
            c = self.col(px, pz)
            if c != c0:
                r = self.first.get(c) if c is not None else None
                if not r:
                    return d, WALL
                best, bd = None, 1e9
                for s in range(r[0], r[1]):
                    dd = abs(self.y[s] - cy)
                    if dd < bd:
                        best, bd = s, dd
                if bd > self.step:
                    up = any(0 < self.y[s] - cy for s in range(r[0], r[1]) if abs(self.y[s] - cy) == bd)
                    return d, (LEDGE if up else DROP)
                if body and self.wall[best] < body:
                    return d, WALL
                cy, c0 = self.y[best], c
            d = d2
        return max_d, OPEN

    def wall_normal(self, x, y, z, r=2):
        """(nx, nz, steps): the way out from the nearest wall at our level (unit, or 0, 0 in the
        open) and the wall distance in steps here. Central differences of the wall distance over
        r columns each way; a column with no floor at our level counts 0 (solid)."""
        s0 = self.span(x, y, z)
        if s0 is None:
            return 0.0, 0.0, 0
        h = self.y[s0]

        def w(ox, oz):
            best, bd = 0, self.step + 1e-6
            for s in self.spans(x + ox * self.cs, z + oz * self.cs):
                d = abs(self.y[s] - h)
                if d <= bd:
                    best, bd = self.wall[s] + 1, d
            return best

        gx = w(r, 0) - w(-r, 0)
        gz = w(0, r) - w(0, -r)
        ln = math.hypot(gx, gz)
        if ln < 1e-9:
            return 0.0, 0.0, self.wall[s0]
        return gx / ln, gz / ln, self.wall[s0]
