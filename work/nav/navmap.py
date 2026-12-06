"""FTB2-Bots — Created by Clayton Collins (@cjtigerboy), MIT License.

Navigation loader for the SOCOM FTB2 multiplayer maps.

Standard library only. Data files live in work/nav/data (built by tools/build_nav.py).

    from navmap import NavMap, list_maps
    nav = NavMap.load("fort")
    path = nav.find_path((x0, y0, z0), (x1, y1, z1))      # list of (x, y, z) waypoints or None
    seen = nav.line_of_sight((x0, y0, z0), (x1, y1, z1))  # True / False

Coordinates are the game's world units: x and z horizontal, y up, 10 units = 1 metre.
Positions passed in and returned are feet positions (y = ground height).
A node is an int that identifies one walkable 1 m cell on one grid (floor) of the map.
See docs/nav-interface.md for the full interface.
"""
import array
import base64
import heapq
import json
import math
import os
import random
import zlib

DATA_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")

MAX_STEP = 12.0        # max height change between neighbouring cells (units)
MAX_STEP_STEEP = 25.0  # same, when either cell is a stair/steep kind (6 or 7)
MAX_STEP_RUN = 80.0    # same, along a steep run (ship ladder, steep stairs); these count as climbs
MAX_DROP = 30.0        # one way step down off a ledge (units)
STEEP_KINDS = (6, 7)
EYE_STAND = 15.0
EYE_CROUCH = 10.0
EYE_PRONE = 3.0
_SQRT2 = math.sqrt(2.0)
_NEIGH = ((1, 0), (-1, 0), (0, 1), (0, -1), (1, 1), (1, -1), (-1, 1), (-1, -1))


def list_maps(data_dir=None):
    """Summary of the available maps (list of dicts from index.json)."""
    path = os.path.join(data_dir or DATA_DIR, "index.json")
    try:
        with open(path) as f:
            return json.load(f)
    except FileNotFoundError as exc:
        raise FileNotFoundError(
            f"Navigation data not found at {path}. "
            "Extract it from your own UCUS-98645 ISO first: "
            "python scripts/extract_game_data.py --iso <path-to-UCUS-98645.iso>"
        ) from exc


def _unpack(s):
    return zlib.decompress(base64.b64decode(s))


class Grid(object):
    """One floor of a map: a 1 m cell grid with a height per cell."""

    def __init__(self, d, base):
        self.index = d["index"]
        self.name = d["name"]
        self.ix0, self.iz0 = d["ix0"], d["iz0"]
        self.width, self.rows = d["width"], d["rows"]
        self.cell = d["cell"]
        self.x_min, self.z_min = d["x_min"], d["z_min"]
        self.y_min, self.y_step = d["y_min"], d["y_step"]
        self.base = base
        self.size = self.width * self.rows
        h = array.array("H")
        h.frombytes(_unpack(d["height"]))
        if array.array("H", [1]).tobytes() != b"\x01\x00":
            h.byteswap()
        self.h = [self.y_min + self.y_step * v for v in h]
        self.kind = _unpack(d["kind"])
        self.flags = _unpack(d["flags"])
        self.open = _unpack(d["open"])
        self.clear = _unpack(d["clear"])
        self.walk = bytes(f & 1 for f in self.flags)
        self.run_x = bytes((f >> 2) & 1 for f in self.flags)
        self.run_z = bytes((f >> 3) & 1 for f in self.flags)

    def local(self, x, z):
        """World x, z to local cell (lx, lz); may be out of range."""
        return (int((x - self.x_min) / self.cell) - self.ix0,
                int((z - self.z_min) / self.cell) - self.iz0)

    def inside(self, lx, lz):
        return 0 <= lx < self.width and 0 <= lz < self.rows


class NavMap(object):
    def __init__(self, data):
        self.map_id = data["map_id"]
        self.folder = data["folder"]
        self.code = data["code"]
        self.meters_per_unit = data["meters_per_unit"]
        self.grids = []
        base = 0
        for gd in data["grids"]:
            g = Grid(gd, base)
            self.grids.append(g)
            base += g.size
        self.node_count = base
        self._modes = data["modes"]
        self.links = {}  # node -> list of (node, dy, vertical); always stored both ways
        for ga, xa, za, gb, xb, zb, dy, vert in data["links"]:
            a = self.node_from_cell(ga, xa, za)
            b = self.node_from_cell(gb, xb, zb)
            if a is not None and b is not None:
                if not any(n == b for n, _, _ in self.links.get(a, ())):
                    self.links.setdefault(a, []).append((b, dy, bool(vert)))
                if not any(n == a for n, _, _ in self.links.get(b, ())):
                    self.links.setdefault(b, []).append((a, -dy, bool(vert)))
        self._comp = None

    # ---- loading -------------------------------------------------------
    @classmethod
    def load(cls, map_id, data_dir=None):
        """Load a map by id (see list_maps()), folder name or internal code such as MP58."""
        data_dir = data_dir or DATA_DIR
        key = map_id.lower()
        for m in list_maps(data_dir):
            if key in (m["map_id"], m["folder"].lower(), (m["code"] or "").lower(), m["island"].lower()):
                with open(os.path.join(data_dir, m["map_id"] + ".json")) as f:
                    return cls(json.load(f))
        raise KeyError("unknown map: %r" % (map_id,))

    # ---- nodes ---------------------------------------------------------
    def _split(self, node):
        for g in self.grids:
            if node < g.base + g.size:
                o = node - g.base
                return g, o % g.width, o // g.width
        raise ValueError(node)

    def node_from_cell(self, grid, ix, iz):
        """Node for a game cell reference (grid index, x cell, z cell); None if not walkable."""
        g = self.grids[grid]
        lx, lz = ix - g.ix0, iz - g.iz0
        if g.inside(lx, lz) and g.walk[lz * g.width + lx]:
            return g.base + lz * g.width + lx
        return None

    def cell(self, node):
        """(grid index, x cell, z cell) in the game's own cell numbering."""
        g, lx, lz = self._split(node)
        return g.index, lx + g.ix0, lz + g.iz0

    def pos(self, node):
        """World (x, y, z) of the centre of a node, y on the ground."""
        g, lx, lz = self._split(node)
        return (g.x_min + (lx + g.ix0 + 0.5) * g.cell,
                g.h[lz * g.width + lx],
                g.z_min + (lz + g.iz0 + 0.5) * g.cell)

    def grid_of(self, node):
        return self._split(node)[0].index

    def kind(self, node):
        g, lx, lz = self._split(node)
        return g.kind[lz * g.width + lx]

    def clearance(self, node):
        """Cells (metres) to the nearest non walkable cell on the same grid, capped at 15."""
        g, lx, lz = self._split(node)
        return g.clear[lz * g.width + lx]

    def openness(self, node):
        """The game's own 1..15 value for the cell (bigger in wide open areas)."""
        g, lx, lz = self._split(node)
        return g.open[lz * g.width + lx]

    def node_at(self, x, y, z):
        """Walkable node under a world position, or None. With several floors, the closest in height wins."""
        best, bd = None, 1e18
        for g in self.grids:
            lx, lz = g.local(x, z)
            if g.inside(lx, lz):
                o = lz * g.width + lx
                if g.walk[o]:
                    d = abs(g.h[o] - y)
                    if d < bd:
                        best, bd = g.base + o, d
        return best

    def nearest_node(self, x, y, z, max_radius=40):
        """Closest walkable node to a world position (searches up to max_radius cells out), or None."""
        best, bd = None, 1e18
        for g in self.grids:
            cx, cz = g.local(x, z)
            fx = (x - g.x_min) / g.cell - g.ix0
            fz = (z - g.z_min) / g.cell - g.iz0
            for r in range(0, max_radius + 1):
                if best is not None and (r - 1) * g.cell > bd:
                    break
                for lz in range(cz - r, cz + r + 1):
                    if not 0 <= lz < g.rows:
                        continue
                    edge = lz == cz - r or lz == cz + r
                    xs = range(cx - r, cx + r + 1) if edge else (cx - r, cx + r)
                    for lx in xs:
                        if 0 <= lx < g.width:
                            o = lz * g.width + lx
                            if g.walk[o]:
                                dx = (lx + 0.5 - fx) * g.cell
                                dz = (lz + 0.5 - fz) * g.cell
                                dy = g.h[o] - y
                                d = math.sqrt(dx * dx + dz * dz + dy * dy)
                                if d < bd:
                                    best, bd = g.base + o, d
        return best

    def is_walkable(self, x, y, z, tolerance=20.0):
        """True when a walkable cell lies under the position within tolerance units of height."""
        n = self.node_at(x, y, z)
        return n is not None and abs(self.pos(n)[1] - y) <= tolerance

    def height_at(self, x, z, near_y=None):
        """Ground height at x, z (the floor closest to near_y when given), or None off the walkable area."""
        n = self.node_at(x, near_y if near_y is not None else -1e9, z)
        return None if n is None else self.pos(n)[1]

    def random_node(self, rng=None, grid=None, min_clearance=0):
        """A random walkable node (optionally on one grid, optionally away from walls)."""
        rng = rng or random
        grids = [self.grids[grid]] if grid is not None else self.grids
        for _ in range(100000):
            g = rng.choice(grids)
            o = rng.randrange(g.size)
            if g.walk[o] and g.clear[o] >= min_clearance:
                return g.base + o
        return None

    def random_node_near(self, x, y, z, radius, rng=None, tries=60):
        """A random walkable node within radius units of a world position (same connected area), or None."""
        rng = rng or random
        home = self.nearest_node(x, y, z)
        if home is None:
            return None
        comp = self.component(home)
        for _ in range(tries):
            ang = rng.uniform(0.0, 2.0 * math.pi)
            r = radius * math.sqrt(rng.random())
            n = self.node_at(x + r * math.cos(ang), y, z + r * math.sin(ang))
            if n is not None and self.component(n) == comp and abs(self.pos(n)[1] - y) < radius:
                return n
        return home

    def link_points(self):
        """World positions of the hops between grids (doorways, stair heads, ladder ends)."""
        return [self.pos(a) for a in sorted(self.links)]

    # ---- graph ---------------------------------------------------------
    def neighbors(self, node, use_ladders=True, allow_drops=True):
        """List of (node, cost) reachable in one step. Cost is in world units.

        Steps down off a ledge (up to MAX_DROP) are one way, so the graph is directed when
        allow_drops is on.
        """
        g, lx, lz = self._split(node)
        w, walk, h, kind, clear = g.width, g.walk, g.h, g.kind, g.clear
        o = lz * w + lx
        y0 = h[o]
        steep0 = kind[o] in STEEP_KINDS
        out = []
        for dx, dz in _NEIGH:
            nx, nz = lx + dx, lz + dz
            if not (0 <= nx < w and 0 <= nz < g.rows):
                continue
            no = nz * w + nx
            if not walk[no]:
                continue
            dy = abs(h[no] - y0)
            lim = MAX_STEP_STEEP if (steep0 or kind[no] in STEEP_KINDS) else MAX_STEP
            if dx and dz:
                if not (walk[lz * w + nx] and walk[nz * w + lx]):
                    continue
                lim *= _SQRT2
                c = g.cell * _SQRT2
            else:
                c = g.cell
            if dy > lim:
                # steep run: only straight along the run, never diagonal
                if dx and dz:
                    continue
                run = g.run_x if dx else g.run_z
                if dy <= MAX_STEP_RUN and (run[o] or run[no]):
                    if not use_ladders and dy > MAX_STEP_STEEP:
                        continue
                    c += dy
                elif allow_drops and dy <= MAX_DROP and h[no] < y0:
                    c += dy + 10.0
                else:
                    continue
            c += dy * 0.5
            if clear[no] <= 1:
                c += 3.0
            out.append((g.base + no, c))
        for b, dy, vert in self.links.get(node, ()):
            if vert and not use_ladders:
                continue
            pb = self.pos(b)
            x0 = g.x_min + (lx + g.ix0 + 0.5) * g.cell
            z0 = g.z_min + (lz + g.iz0 + 0.5) * g.cell
            out.append((b, 5.0 + math.hypot(pb[0] - x0, pb[2] - z0) + abs(dy) * 2.0))
        return out

    def is_climb(self, a, b):
        """True when stepping between two neighbouring nodes is a ladder style climb."""
        for n, dy, vert in self.links.get(a, ()):
            if n == b:
                return vert
        return abs(self.pos(a)[1] - self.pos(b)[1]) > MAX_STEP_STEEP

    def _components(self):
        if self._comp is None:
            comp = {}
            cid = 0
            for g in self.grids:
                for o in range(g.size):
                    n = g.base + o
                    if g.walk[o] and n not in comp:
                        comp[n] = cid
                        stack = [n]
                        while stack:
                            c = stack.pop()
                            for m, _ in self.neighbors(c, True, False):
                                if m not in comp:
                                    comp[m] = cid
                                    stack.append(m)
                        cid += 1
            # links are listed in both directions in the data, so this is symmetric
            self._comp = comp
        return self._comp

    def component(self, node):
        """Id of the connected area a node belongs to (same id = a path exists both ways).

        One way drops off ledges are ignored here; find_path still uses them.
        """
        return self._components().get(node)

    def reachable(self, a, b):
        """True when a path exists between two world positions."""
        na = self.nearest_node(*a)
        nb = self.nearest_node(*b)
        return na is not None and nb is not None and self.component(na) == self.component(nb)

    # ---- path finding --------------------------------------------------
    def find_path_nodes(self, start, goal, use_ladders=True, allow_drops=True, max_expand=400000):
        """A* between two nodes. Returns the node list (start..goal) or None."""
        if start is None or goal is None:
            return None
        if start == goal:
            return [start]
        gx, _, gz = self.pos(goal)
        pos = self.pos

        def heur(n):
            x, _, z = pos(n)
            dx, dz = abs(x - gx), abs(z - gz)
            return (dx + dz) + (_SQRT2 - 2.0) * min(dx, dz)

        openq = [(heur(start), 0.0, start)]
        cost = {start: 0.0}
        came = {}
        done = set()
        expanded = 0
        while openq:
            _, gc, n = heapq.heappop(openq)
            if n in done:
                continue
            if n == goal:
                path = [n]
                while n in came:
                    n = came[n]
                    path.append(n)
                path.reverse()
                return path
            done.add(n)
            expanded += 1
            if expanded > max_expand:
                return None
            for m, c in self.neighbors(n, use_ladders, allow_drops):
                nc = gc + c
                if nc < cost.get(m, 1e18):
                    cost[m] = nc
                    came[m] = n
                    heapq.heappush(openq, (nc + heur(m), nc, m))
        return None

    def _walk_line(self, a, b):
        """True when the straight line between two nodes on one grid stays on walkable, connected cells."""
        ga, ax, az = self._split(a)
        gb, bx, bz = self._split(b)
        if ga is not gb:
            return False
        g = ga
        w, walk, h, kind, clear = g.width, g.walk, g.h, g.kind, g.clear
        n = max(abs(bx - ax), abs(bz - az)) * 2
        if n == 0:
            return True
        px, pz = ax, az
        prev = h[az * w + ax]
        for i in range(1, n + 1):
            t = i / float(n)
            cx = int(math.floor(ax + 0.5 + (bx - ax) * t))
            cz = int(math.floor(az + 0.5 + (bz - az) * t))
            if cx == px and cz == pz:
                continue
            o = cz * w + cx
            if not walk[o]:
                return False
            if cx != px and cz != pz and not (walk[pz * w + cx] and walk[cz * w + px]):
                return False
            lim = MAX_STEP_STEEP if kind[o] in STEEP_KINDS else MAX_STEP
            if abs(h[o] - prev) > lim * _SQRT2:
                return False
            if clear[o] <= 1 and clear[pz * w + px] > 1 and i < n:
                return False  # do not let shortcuts scrape along walls
            prev = h[o]
            px, pz = cx, cz
        return True

    def smooth(self, nodes):
        """Drop intermediate nodes where a straight walkable line exists (string pulling)."""
        if len(nodes) < 3:
            return list(nodes)
        out = [nodes[0]]
        i = 0
        while i < len(nodes) - 1:
            j = min(len(nodes) - 1, i + 40)
            while j > i + 1 and not self._walk_line(nodes[i], nodes[j]):
                j -= 1
            out.append(nodes[j])
            i = j
        return out

    def find_path(self, start, goal, smooth=True, use_ladders=True, allow_drops=True, max_snap=40):
        """Path between two world positions as a list of (x, y, z) waypoints, or None.

        Start and goal snap to the nearest walkable cell (within max_snap cells).
        With smooth=True the waypoints are corner points joined by straight walkable lines;
        with smooth=False there is one waypoint per 1 m cell.
        """
        a = self.nearest_node(start[0], start[1], start[2], max_snap)
        b = self.nearest_node(goal[0], goal[1], goal[2], max_snap)
        nodes = self.find_path_nodes(a, b, use_ladders, allow_drops)
        if nodes is None:
            return None
        if smooth:
            nodes = self.smooth(nodes)
        return [self.pos(n) for n in nodes]

    @staticmethod
    def path_length(points):
        """Length of a waypoint list in world units."""
        return sum(math.sqrt(sum((p[k] - q[k]) ** 2 for k in range(3))) for p, q in zip(points, points[1:]))

    # ---- line of sight -------------------------------------------------
    def line_of_sight(self, a, b, eye_a=EYE_STAND, eye_b=EYE_STAND, step=5.0):
        """Approximate sight test between two feet positions (eye heights added on top).

        Uses the grid heights: the line is blocked where the ground rises above it and where it
        crosses cells that are not walkable and have no known height (walls, buildings, map edge).
        It errs on the side of "cannot see". Pass eye_a=None to test between two points in the air.
        """
        if eye_a is None or eye_b is None:
            eye_a = eye_b = 0.0  # a and b are already eye / chest points
        na = self.nearest_node(a[0], a[1], a[2], 6)
        nb = self.nearest_node(b[0], b[1], b[2], 6)
        if na is None or nb is None:
            return False
        grids = [self._split(na)[0]]
        gb = self._split(nb)[0]
        if gb is not grids[0]:
            grids.append(gb)
        ax, ay, az = a[0], a[1] + eye_a, a[2]
        bx, by, bz = b[0], b[1] + eye_b, b[2]
        dist = math.sqrt((bx - ax) ** 2 + (bz - az) ** 2)
        n = int(dist / step)
        for i in range(1, n):
            t = i / float(n)
            x = ax + (bx - ax) * t
            y = ay + (by - ay) * t
            z = az + (bz - az) * t
            ok = False
            for g in grids:
                lx, lz = g.local(x, z)
                if g.inside(lx, lz):
                    o = lz * g.width + lx
                    if g.flags[o] and y >= g.h[o] + 1.0:
                        ok = True
                        break
            if not ok:
                return False
        return True

    # ---- mission data --------------------------------------------------
    def modes(self):
        """Mode keys available for this map: DEFAULT, DEM, EXT, FFA, INT, SUP, TAG, TAR, TOW."""
        return sorted(self._modes)

    def game_type(self, mode):
        return self._modes[mode]["game_type"]

    def spawns(self, mode, side=None, group=None, alt=None):
        """Spawn records for a mode as dicts (x, y, z, face_dx, face_dz, side, alt, group, slot, ...)."""
        m = self._modes[mode]
        f = m["spawn_fields"]
        out = []
        for rec in m["spawns"]:
            s = dict(zip(f, rec))
            if side is not None and s["side"] != side:
                continue
            if group is not None and s["group"] != group:
                continue
            if alt is not None and s["alt"] != alt:
                continue
            out.append(s)
        return out

    def points(self, mode):
        """Named objective points for a mode (bomb, flags, targets, control points, hostages...)."""
        return list(self._modes[mode]["points"])

    def point(self, mode, name):
        for p in self._modes[mode]["points"]:
            if p["name"] == name:
                return p
        return None

    def zones(self, mode):
        """Named zones for a mode (extraction "Safety" zones, flag capture zones)."""
        return list(self._modes[mode]["zones"])
