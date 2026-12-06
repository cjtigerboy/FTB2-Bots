"""Lane data: the stored routes of each map, how they are built and how they are checked.

A lane is an ordered list of points from the SEAL spawn area to the Mercenary one (the
Mercenaries walk it the other way), stored per map in brain/data/lanes/<map id>.json:

    {"map": "morocco-market", "base_m": 30.0,
     "sets": [{"seal": [x, y, z], "terr": [x, y, z],
               "lanes": [{"length": 151.0, "points": [[x, y, z, stop], ...]}, ...]}],
     "modes": {"DEM": 0, "SUP": 0, ...}}

Points are brain metres (x east, y north, z up), mostly 1 to 3 m apart. stop = 1 marks a point a bot
may be sent to: 2 m of nav clearance and nothing of the collision mesh at knee height (no
crates, no pocket inside clutter). stop = 0 points only carry the lane through a door or an
alley narrower than that. Modes whose spawn areas are the same share one set.

Rules (checked by check(), by brain/tests/test_lane_data.py and by the builder itself; a lane
that fails is not written):
* both ends lie inside the base areas (BASE_M around the middle of each spawn area);
* every point is on a walkable cell the collision mesh does not fill, and every stretch between
  two points is clear of the mesh at knee and chest height (knee not on stairs);
* any two lanes of a set share less than SHARE of their length outside the base areas
  (within SHARE_M of each other on the same floor);
* a lane has stop points outside the base areas;
* no stretch between two stored points is longer than GAP_M;
* every stretch is walked both ways (the Mercenaries walk a lane the other way): on the nav as
  the bots have it (the runner's floors, slides, joins and links, then its mesh mask) the planner's
  own path from either point to the other is no longer than DETOUR times the stretch plus
  DETOUR_M. A slide, a drop or a ledge nobody climbs fails it.

build() needs the runner's nav and mesh helpers (net/runner: levels.py, floors.py, slides.py,
seams.py, links.py) and the map's collision mesh;
load() needs neither. Rebuild with brain/tools/make_lanes.py when nav or mesh data change.
"""
import json
import math
import os
import sys

BASE_M = 30.0            # the base area around the middle of a spawn area
SHARE = 0.30             # two lanes share less than this of their length outside the bases
SHARE_M = 5.0            # ... counted where they run within this of each other
FLOOR_M = 2.5            # ... on the same floor
MAX_LANES = 4
MAX_RATIO = 1.9          # a lane is at most this many times the shortest way
VIA_STEP = 7             # cells between the via points tried
STEP = 3                 # cells between stored points
GAP_M = 8.0              # stored points are never further apart than this
STOP_CLEAR = 2           # cells of nav clearance a stop point needs
DETOUR = 2.0             # a stretch is walked both ways within this many times its length ...
DETOUR_M = 4.0           # ... plus this
FLANK_FAR_M = 25.0       # flank lanes: playable ground further than this from every lane ...
FLANK_MIN_M2 = 300.0     # ... in a patch this big (20 m squares joined side by side) ...
FLANK_BLOCK_M = 20.0
FLANK_RATIO = 2.3        # ... gets a lane through it when that is at most this many times the shortest way
MAX_FLANKS = 2
MAX_RAISED = 2           # flank lanes over raised ground (a roof, a room upstairs, a plateau), besides MAX_FLANKS
FLANK_UP_M = 4.0         # ground this far above the lanes next to it is a floor of its own (a roof, a room
FLANK_UP_M2 = 60.0       # ... upstairs, a plateau), and a patch of it this big may get a flank lane of its own (MAX_RAISED)
FLANK_SAMPLES = 16       # single cells tried through a patch after its middle, ends and sides
FLANK_SHARE = 0.6        # a flank lane runs within SHARE_M of any other lane for less than this of its length
KNEE, CHEST = 6.0, 12.0  # units above the floor for the mesh rays
SIDES = ('seal', 'terr')

_HERE = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(_HERE, 'data', 'lanes')
_files = {}


# ----------------------------------------------------------------------- load
ROUTES_DIR = os.path.join(_HERE, 'data', 'learned', 'routes')


def _player_lanes(map_id, mode, home, away, routes_dir=None):
    """FTB327: the lanes learned from the player's walks for this mode (rig/mine_routes.py), or [].
    Looked up through the learned file's own mode table, and only for the same pair of bases, so
    a renumbered lane file can never put a player lane under the wrong mode."""
    path = os.path.join(routes_dir or ROUTES_DIR, '%s.json' % map_id)
    data = _files.get(path)
    if data is None:
        try:
            with open(path, encoding='utf-8') as fh:
                data = json.load(fh)
        except (OSError, ValueError):
            data = {}
        _files[path] = data
    try:
        s = data['sets'][str(data['modes'][str(mode)])]
        if _d2(s['seal'], home) > 3.0 or _d2(s['terr'], away) > 3.0:
            return []
        return [lane for lane in s['lanes'] if lane.get('kind') == 'player']
    except (KeyError, TypeError, AttributeError, IndexError):
        return []


def load(map_id, mode, data_dir=None, flanks=False, player=False, routes_dir=None):
    """The stored set for a map and mode ('SUP', 'DEM', ...): {'seal': (x, y, z), 'terr': ...,
    'lanes': [[(x, y, z, stop), ...], ...], 'kinds': ['main' | 'flank' | 'player', ...]} or None
    when there is no data. Flank lanes (wide outer ways, FTB124 part 11) are left out unless flanks
    is True; lanes learned from the player's walks (FTB327, brain/data/learned/routes) come last,
    only when player is True."""
    path = os.path.join(data_dir or DATA_DIR, '%s.json' % map_id)
    data = _files.get(path)
    if data is None:
        try:
            with open(path, encoding='utf-8') as fh:
                data = json.load(fh)
        except (OSError, ValueError):
            data = {}
        _files[path] = data
    i = (data.get('modes') or {}).get(str(mode))
    if i is None:
        return None
    try:
        s = data['sets'][i]
        keep = [lane for lane in s['lanes'] if flanks or lane.get('kind', 'main') != 'flank']
        if player:
            keep += _player_lanes(map_id, mode, s['seal'], s['terr'], routes_dir)
        return {'seal': tuple(s['seal']), 'terr': tuple(s['terr']),
                'lanes': [[tuple(p) for p in lane['points']] for lane in keep],
                'kinds': [lane.get('kind', 'main') for lane in keep]}
    except (KeyError, IndexError, TypeError, AttributeError):
        return None


def forget():
    _files.clear()


# ---------------------------------------------------------------------- tools
def levels():
    """The runner's mesh helpers (mesh_blocked, cluttered, on_stairs, mask_mesh_blocked)."""
    net = os.path.normpath(os.path.join(_HERE, '..', 'net'))
    if os.path.isdir(net) and net not in sys.path:
        sys.path.insert(0, net)
    from runner import levels as lv
    return lv


def dress(nav, mode='DEM'):
    """A nav as the bots have it before the mesh mask (bot_runner.mask_paths, in its order):
    floors under arches and decks, no plan up steep runs, slides and tall ledges down only, joins
    between grids, hand-made links, no plan through walls, no cells in closed stalls or tents,
    cells at a wrong height put right (fill_cells, where the tree has it), no sealed rooms. Each
    is behind its own switch and works once per nav. mode: the nav key of the mode (sealed rooms
    are per mode)."""
    levels()
    from runner import floors, runs, slides, seams, links, walls, stalls, tents, sealed_rooms
    floors.apply(nav)
    runs.apply(nav)
    slides.apply(nav)
    seams.apply(nav)
    links.apply(nav)
    walls.apply(nav)
    stalls.apply(nav)
    tents.apply(nav)
    try:                                    # wrong-height cells put right, small holes filled (FTB306)
        from runner import fill_cells
    except ImportError:                     # (a tree before it)
        fill_cells = None
    if fill_cells is not None:
        fill_cells.apply(nav)
    sealed_rooms.apply(nav, mode)


def _d2(a, b):
    return math.hypot(a[0] - b[0], a[1] - b[1])


def length(points):
    return sum(_d2(a, b) for a, b in zip(points, points[1:]))


def _outside(points, home, away):
    return [p for p in points if _d2(p, home) > BASE_M and _d2(p, away) > BASE_M]


def shared(a, b, home, away):
    """Share of lane a's points outside the bases that run within SHARE_M of lane b."""
    out = _outside(a, home, away)
    if not out:
        return 1.0
    cells = {}
    for q in b:
        cells.setdefault((int(q[0] // SHARE_M), int(q[1] // SHARE_M)), []).append(q)
    n = 0
    for p in out:
        cx, cy = int(p[0] // SHARE_M), int(p[1] // SHARE_M)
        hit = False
        for ix in (cx - 1, cx, cx + 1):
            for iy in (cy - 1, cy, cy + 1):
                for q in cells.get((ix, iy), ()):
                    if _d2(p, q) < SHARE_M and abs(p[2] - q[2]) < FLOOR_M:
                        hit = True
                        break
                if hit:
                    break
            if hit:
                break
        n += hit
    return n / float(len(out))


def distinct(a, b, home, away):
    return shared(a, b, home, away) < SHARE and shared(b, a, home, away) < SHARE


class _Ground:
    """One map's nav and mesh, with the checks a lane point and a stretch must pass."""

    def __init__(self, world):
        self.world = world
        self.nav = world.nav
        self.mesh = getattr(world, 'mesh', None)
        self.lv = levels()
        dress(self.nav)
        if self.mesh is not None:
            self.lv.mask_mesh_blocked(self.nav, self.mesh)     # as the bots' own paths see the map

    def metres(self, node):
        x, y, z = self.nav.pos(node)
        return (x * 0.1, z * 0.1, y * 0.1)

    def node(self, p):
        return self.nav.nearest_node(p[0] * 10.0, p[2] * 10.0, p[1] * 10.0)

    def stairs(self, node):
        return self.nav.kind(node) in self.lv.STAIR_KINDS

    def filled(self, node):
        x, y, z = self.nav.pos(node)
        # the runner's own test (levels.cell_solid: the centre cross, or no neighbour can move in);
        # mesh_blocked snaps to world 1 m cells and called cells beside a wall filled (FTB341)
        return self.mesh is not None and not self.stairs(node) and self.lv.cell_solid(self.nav, self.mesh, node)

    def stop(self, node):
        x, y, z = self.nav.pos(node)
        if self.nav.clearance(node) < STOP_CLEAR:
            return False
        return self.mesh is None or self.stairs(node) or not self.lv.cluttered(self.mesh, x, y, z)

    def clear(self, a, b):
        """The stretch between two nodes is free of the mesh at knee and chest height, or, where
        the floor changes height, the planner's own few steps between them are moves the runner
        makes (a ladder or a climb linked from the cell beside the stored one)."""
        if self._clear(a, b):
            return True
        ay, by = self.nav.pos(a)[1], self.nav.pos(b)[1]
        if abs(ay - by) < 3.0:
            return False
        try:
            path = self.nav.find_path_nodes(a, b)
        except Exception:
            path = None
        if not path or len(path) > 2 * STEP + 2 or path[0] != a or path[-1] != b:
            return False
        pts = [self.metres(n) for n in path]
        if sum(math.dist(p, q) for p, q in zip(pts, pts[1:])) > DETOUR * math.dist(pts[0], pts[-1]) + DETOUR_M:
            return False
        return all(self._clear(x, y) for x, y in zip(path, path[1:]))

    def _clear(self, a, b):
        if self.mesh is None:
            return True
        ax, ay, az = self.nav.pos(a)
        bx, by, bz = self.nav.pos(b)
        if (self.stairs(a) or self.stairs(b) or abs(ay - by) >= 3.0) and self.linked(a, b):
            return True                      # a step, stair, climb, drop or ladder the runner makes (FTB341)
        if self.stairs(a) or self.stairs(b):
            # the grid keeps stair cells under the treads: the body's chest is over the higher
            # end of the step (Thin Ice's boathouse stairs, whose cells lie 1 m under the mesh)
            top = max(ay, by) + CHEST
            return self.mesh.visible((ax, top, az), (bx, top, bz))
        heights = (CHEST,) if abs(ay - by) > 3.0 else (KNEE, CHEST)
        return all(self.mesh.visible((ax, ay + h, az), (bx, by + h, bz)) for h in heights)

    def linked(self, a, b):
        """b is one of a's own nav edges (the grid's or a link's)."""
        try:
            return any(m == b for m, _ in self.nav.neighbors(a))
        except Exception:
            return False

    def walk(self, a, b):
        try:
            return self.nav._walk_line(a, b)
        except Exception:
            return False

    def both_ways(self, a, b):
        """The planner's own path from a to b and from b to a stays near the stretch."""
        limit = DETOUR * math.dist(self.metres(a), self.metres(b)) + DETOUR_M     # (3D: a ladder's rise counts)
        for u, v in ((a, b), (b, a)):
            if u == v:
                continue
            try:
                path = self.nav.find_path_nodes(u, v)
            except Exception:
                path = None
            if not path:
                return False
            pts = [self.metres(n) for n in path]
            if sum(math.dist(p, q) for p, q in zip(pts, pts[1:])) > limit:
                return False
        return True


# ---------------------------------------------------------------------- build
def _vias(nav):
    out = []
    for g in nav.grids:
        for lz in range(0, g.rows, VIA_STEP):
            for lx in range(0, g.width, VIA_STEP):
                o = lz * g.width + lx
                if g.walk[o] and g.clear[o] >= STOP_CLEAR:
                    out.append(g.base + o)
    return out


def _coarse(gr, nodes):
    return [(int(p[0] // 3.0), int(p[1] // 3.0), int(p[2] // FLOOR_M)) for p in (gr.metres(n) for n in nodes)]


def _doubles_back(gr, first, second):
    a = set(_coarse(gr, first[:-6]))
    b = _coarse(gr, second[6:])
    return bool(b) and sum(1 for c in b if c in a) > 0.08 * min(len(first), len(second))


def _centre(gr, nodes):
    """Stored nodes of a path: every STEP cells, moved off the walls where the cells beside it
    are more open, with the cells between kept wherever the straight stretch does not hold."""
    nav = gr.nav
    picks = list(range(0, len(nodes) - 1, STEP)) + [len(nodes) - 1]
    moved = []
    for k, i in enumerate(picks):
        n = nodes[i]
        best, best_c = n, min(3, nav.clearance(n))
        if 0 < k < len(picks) - 1 and best_c < 3:
            g, lx, lz = nav._split(n)
            h0 = g.h[lz * g.width + lx]
            for dz in (-2, -1, 0, 1, 2):
                for dx in (-2, -1, 0, 1, 2):
                    x, z = lx + dx, lz + dz
                    if not g.inside(x, z):
                        continue
                    o = z * g.width + x
                    if not g.walk[o] or abs(g.h[o] - h0) > 5.0:
                        continue
                    c = min(3, g.clear[o])
                    if c > best_c and gr.walk(n, g.base + o):
                        best, best_c = g.base + o, c
        moved.append(best)
    def holds(a, b):
        return _d2(gr.metres(a), gr.metres(b)) <= GAP_M and gr.walk(a, b) and gr.clear(a, b)

    out = [moved[0]]
    for k in range(1, len(picks)):
        a, b = out[-1], moved[k]
        if holds(a, b):
            out.append(b)
            continue
        b = nodes[picks[k]]                       # the path's own cell
        if holds(a, b):
            out.append(b)
            continue
        out.extend(nodes[picks[k - 1] + 1: picks[k] + 1])     # cell by cell
    return out


def _valid(gr, nodes):
    if any(gr.filled(n) for n in nodes):
        return False
    return all(gr.clear(a, b) and gr.both_ways(a, b) for a, b in zip(nodes, nodes[1:]))


def build_set(world, home, away, log=None, flanks=None):
    """The lanes between two base points (brain metres): a list of node lists' points
    [(x, y, z, stop), ...], shortest first. flanks: a list that gets the flank lanes, if given."""
    gr = _Ground(world)
    nav = gr.nav
    a, b = gr.node(home), gr.node(away)
    if a is None or b is None:
        return []
    direct = nav.find_path_nodes(a, b)
    if not direct:
        return []
    base_home, base_away = home, away         # the shares are counted as check() counts them
    home, away = gr.metres(a), gr.metres(b)

    def pts(nodes):
        return [gr.metres(n) for n in nodes]

    best_len = length(pts(direct))
    seen, cands = set(), []

    def add(nodes):
        p = pts(nodes)
        key = tuple(sorted(set(_coarse(gr, nodes))))
        if key in seen:
            return
        seen.add(key)
        cands.append((length(p), nodes, p))

    add(direct)
    for via in _vias(nav):
        first = nav.find_path_nodes(a, via)
        if not first:
            continue
        second = nav.find_path_nodes(via, b)
        if not second or _doubles_back(gr, first, second):
            continue
        nodes = first + second[1:]
        if length(pts(nodes)) <= MAX_RATIO * best_len:
            add(nodes)
    cands.sort(key=lambda c: c[0])
    if log:
        log('%d different ways within %.1f x the shortest (%.0f m)' % (len(cands), MAX_RATIO, best_len))

    done = {}

    def finished(i):
        if i not in done:
            nodes = _centre(gr, cands[i][1])
            done[i] = (nodes, pts(nodes)) if _valid(gr, nodes) else None
        return done[i]

    def grow(start):
        chosen = []
        for i in [start] + [j for j in range(len(cands)) if j != start]:
            if len(chosen) >= MAX_LANES:
                break
            if any(not distinct(cands[i][2], cands[j][2], base_home, base_away) for j in chosen):
                continue
            f = finished(i)
            if f is None or not any(gr.stop(n) for n in f[0] if _outside([gr.metres(n)], base_home, base_away)):
                continue
            if any(not distinct(f[1], finished(j)[1], base_home, base_away) for j in chosen):
                continue
            chosen.append(i)
        return chosen

    # the shortest way first; also tries starting from the widest ways to either side, and keeps
    # the choice with the most lanes (then the shortest in total)
    dx, dy = away[0] - home[0], away[1] - home[1]
    L = math.hypot(dx, dy) or 1.0

    def side(i):
        p = cands[i][2]
        mid = p[len(p) // 3: max(len(p) // 3 + 1, 2 * len(p) // 3)]
        return sum((-(q[0] - home[0]) * dy + (q[1] - home[1]) * dx) / L for q in mid) / len(mid)

    starts = [0]
    if len(cands) > 2:
        order = sorted(range(len(cands)), key=side)
        starts += [order[0], order[-1]]
    best = []
    for s in starts:
        c = grow(s)
        if (len(c), -sum(cands[i][0] for i in c)) > (len(best), -sum(cands[i][0] for i in best)):
            best = c
    lanes = []
    for i in sorted(best, key=lambda i: cands[i][0]):
        nodes, p = finished(i)
        lanes.append([(round(q[0], 2), round(q[1], 2), round(q[2], 2), 1 if gr.stop(n) else 0)
                      for n, q in zip(nodes, p)])
    if flanks is not None:
        flanks.extend(_flanks(gr, a, b, best_len, [finished(i) for i in best], base_home, base_away, log))
    return lanes


def _reach(nav, start):
    seen, stack = {start}, [start]
    while stack:
        n = stack.pop()
        for m, _ in nav.neighbors(n):
            if m not in seen:
                seen.add(m)
                stack.append(m)
    return seen


def _flanks(gr, a, b, best_len, chosen, home, away, log=None):
    """Flank lanes (FTB124 part 11): wide outer ways through the biggest patches of playable ground
    that no lane comes near (FLANK_FAR_M), at most MAX_FLANKS, each at most FLANK_RATIO times
    the shortest way, distinct from the lanes and each other and passing the same checks."""
    nav = gr.nav
    play = _reach(nav, a) & _reach(nav, b)
    near = {}
    for _, p in chosen:
        for q in p:
            near.setdefault((int(q[0] // 10.0), int(q[1] // 10.0)), []).append(q)

    def lane_d(p):
        """Distance to the nearest lane point on this floor, and the height of the nearest lane
        point on any floor (2D)."""
        cx, cy = int(p[0] // 10.0), int(p[1] // 10.0)
        best, any_d, any_z = 1e9, 1e9, None
        for ix in range(cx - 3, cx + 4):
            for iy in range(cy - 3, cy + 4):
                for q in near.get((ix, iy), ()):
                    d = math.hypot(p[0] - q[0], p[1] - q[1])
                    if abs(p[2] - q[2]) < FLANK_UP_M:
                        best = min(best, d)
                    if d < any_d:
                        any_d, any_z = d, q[2]
        return best, any_z

    blocks = {}
    for n in play:
        p = gr.metres(n)
        d, z = lane_d(p)
        if d > FLANK_FAR_M:
            g = nav._split(n)[0]
            up = z is not None and p[2] - z >= FLANK_UP_M
            blocks.setdefault((int(p[0] // FLANK_BLOCK_M), int(p[1] // FLANK_BLOCK_M), up), []).append(
                (n, p, (g.cell / 10.0) ** 2))
    left, patches = set(blocks), []
    while left:
        k = left.pop()
        group, stack = [k], [k]
        while stack:
            q = stack.pop()
            for j in ((q[0] + 1, q[1], q[2]), (q[0] - 1, q[1], q[2]), (q[0], q[1] + 1, q[2]), (q[0], q[1] - 1, q[2])):
                if j in left:
                    left.discard(j)
                    group.append(j)
                    stack.append(j)
        cells = [c for j in group for c in blocks[j]]
        area = sum(c[2] for c in cells)
        if area >= (FLANK_UP_M2 if k[2] else FLANK_MIN_M2):
            patches.append((area, cells, k[2]))
    patches.sort(key=lambda t: -t[0])
    out, kept, raised = [], [p for _, p in chosen], 0
    for area, cells, up in patches:
        if (raised >= MAX_RAISED) if up else (len(out) - raised >= MAX_FLANKS):
            continue
        cx = sum(c[1][0] for c in cells) / len(cells)
        cy = sum(c[1][1] for c in cells) / len(cells)
        roomy = [c for c in cells if nav.clearance(c[0]) >= STOP_CLEAR] or cells
        tries = _flank_vias(roomy, cx, cy, home, away)
        why, p = None, None
        for vias in tries:
            got, why = _flank_way(gr, a, b, vias, best_len, home, away, kept)
            if got is not None:
                nodes, p = got
                why = None
                break
        if why:
            if log:
                log('  no flank lane through %.0f m2 of %sground around (%.0f, %.0f): %s' % (
                    area, 'raised ' if up else '', cx, cy, why))
            continue
        kept.append(p)
        raised += up
        out.append([(round(q[0], 2), round(q[1], 2), round(q[2], 2), 1 if gr.stop(n) else 0) for n, q in zip(nodes, p)])
        if log:
            log('  flank lane through %.0f m2 of %sground no lane came near, around (%.0f, %.0f): %.0f m' % (
                area, 'raised ' if up else '', cx, cy, length(p)))
    return out


def _centroid(pts):
    n = float(len(pts))
    return (sum(p[0] for p in pts) / n, sum(p[1] for p in pts) / n, sum(p[2] for p in pts) / n)


def build_map(map_id, load_map, log=None):
    """The whole file for one map: one set per different pair of spawn areas."""
    sets, modes = [], {}
    probe = load_map(map_id, 'SUP')
    for mode in sorted(probe.nav.modes()):
        if mode in ('FFA', 'DEFAULT'):
            continue
        world = load_map(map_id, mode)
        try:
            seal, terr = world.spawn_points('seal'), world.spawn_points('terr')
        except Exception:
            continue
        if not seal or not terr:
            continue
        home, away = _centroid(seal), _centroid(terr)
        for i, s in enumerate(sets):
            if _d2(s['seal'], home) < 3.0 and _d2(s['terr'], away) < 3.0:
                modes[mode] = i
                break
        else:
            if log:
                log('%s %s: SEAL base (%.0f, %.0f), Mercenary base (%.0f, %.0f)'
                    % (map_id, mode, home[0], home[1], away[0], away[1]))
            fl = []
            lanes = build_set(world, home, away, log, flanks=fl)
            modes[mode] = len(sets)
            sets.append({'seal': [round(v, 2) for v in home], 'terr': [round(v, 2) for v in away],
                         'lanes': [{'length': round(length(p), 1), 'points': [list(q) for q in p]} for p in lanes]
                         + [{'length': round(length(p), 1), 'kind': 'flank', 'points': [list(q) for q in p]} for p in fl]})
            if log:
                log('  %d lanes: %s' % (len(lanes), ', '.join('%.0f m' % length(p) for p in lanes)))
    return {'map': map_id, 'base_m': BASE_M, 'sets': sets, 'modes': modes}


def rebuild_set(map_id, mode, load_map, data_dir=None, log=None):
    """The map's stored file with only the set that serves `mode` built afresh (main and flank
    lanes); the other sets and the mode table stay as they are (make_lanes --map M --mode X)."""
    path = os.path.join(data_dir or DATA_DIR, '%s.json' % map_id)
    with open(path, encoding='utf-8') as fh:
        data = json.load(fh)
    i = data['modes'][mode]
    s = data['sets'][i]
    home, away = tuple(s['seal']), tuple(s['terr'])
    if log:
        log('%s %s (set %d, modes %s)' % (map_id, mode, i, ', '.join(sorted(k for k, v in data['modes'].items()
                                                                          if v == i))))
    fl = []
    lanes = build_set(load_map(map_id, mode), home, away, log, flanks=fl)
    s['lanes'] = ([{'length': round(length(p), 1), 'points': [list(q) for q in p]} for p in lanes]
                  + [{'length': round(length(p), 1), 'kind': 'flank', 'points': [list(q) for q in p]} for p in fl])
    if log:
        log('  %d lanes: %s; %d flank' % (len(lanes), ', '.join('%.0f m' % length(p) for p in lanes), len(fl)))
    return data


def _flank_vias(cells, cx, cy, home, away):
    """Ways to try through a patch: its middle; its two ends along the line between the bases
    (in at the end nearer this base, out at the other); its sides; then up to FLANK_SAMPLES single
    cells spread over it."""
    dx, dy = away[0] - home[0], away[1] - home[1]
    L = math.hypot(dx, dy) or 1.0
    along = lambda c: ((c[1][0] - home[0]) * dx + (c[1][1] - home[1]) * dy) / L
    side = lambda c: (-(c[1][0] - home[0]) * dy + (c[1][1] - home[1]) * dx) / L
    mid = min(cells, key=lambda c: (c[1][0] - cx) ** 2 + (c[1][1] - cy) ** 2)[0]
    first, last = min(cells, key=along)[0], max(cells, key=along)[0]
    out = [[mid], [first, last], [first, mid, last], [min(cells, key=side)[0]], [max(cells, key=side)[0]]]
    # then single cells spread over the patch (one per FLANK_BLOCK_M / 2 square, the squares
    # nearest its middle first): a patch the ways above miss may still have a way through
    half = FLANK_BLOCK_M / 2.0
    squares = {}
    for c in cells:
        k = (int(c[1][0] // half), int(c[1][1] // half))
        mx, my = (k[0] + 0.5) * half, (k[1] + 0.5) * half
        d = (c[1][0] - mx) ** 2 + (c[1][1] - my) ** 2
        if k not in squares or d < squares[k][0]:
            squares[k] = (d, c)
    spread = sorted(squares.values(), key=lambda t: ((t[1][1][0] - cx) ** 2 + (t[1][1][1] - cy) ** 2, t[1][0]))
    out += [[c[0]] for _, c in spread[:FLANK_SAMPLES]]
    seen, uniq = set(), []
    for v in out:
        if tuple(v) not in seen:
            seen.add(tuple(v))
            uniq.append(v)
    return uniq


def _flank_way(gr, a, b, vias, best_len, home, away, kept):
    """A flank lane a -> vias -> b: ((nodes, points), None) or (None, why not)."""
    nav = gr.nav
    stops = [a] + list(vias) + [b]
    legs = []
    for u, v in zip(stops, stops[1:]):
        leg = nav.find_path_nodes(u, v)
        if not leg:
            return None, 'no way through'
        legs.append(leg)
    for x, y in zip(legs, legs[1:]):
        if _doubles_back(gr, x, y):
            return None, 'no way through that does not double back'
    nodes = legs[0] + [n for leg in legs[1:] for n in leg[1:]]
    total = length([gr.metres(n) for n in nodes])
    if total > FLANK_RATIO * best_len:
        return None, '%.1f x the shortest' % (total / best_len)
    nodes = _centre(gr, nodes)
    p = [gr.metres(n) for n in nodes]
    if not _valid(gr, nodes):
        return None, 'fails the lane checks'
    if not any(gr.stop(n) for n in nodes if _outside([gr.metres(n)], home, away)):
        return None, 'no stop point'
    if any(shared(p, q, home, away) >= FLANK_SHARE for q in kept):
        return None, 'runs with another lane'
    return (nodes, p), None


def add_flanks(map_id, load_map, data_dir=None, log=None):
    """The map's stored file with its flank lanes made afresh against its stored lanes, which
    stay as they are (make_lanes --flanks)."""
    path = os.path.join(data_dir or DATA_DIR, '%s.json' % map_id)
    with open(path, encoding='utf-8') as fh:
        data = json.load(fh)
    by_set = {}
    for mode, i in sorted(data['modes'].items()):
        by_set.setdefault(i, mode)
    for i, mode in sorted(by_set.items()):
        s = data['sets'][i]
        main = [lane for lane in s['lanes'] if lane.get('kind', 'main') != 'flank']
        world = load_map(map_id, mode)
        gr = _Ground(world)
        home, away = tuple(s['seal']), tuple(s['terr'])
        a, b = gr.node(home), gr.node(away)
        fl = []
        if a is not None and b is not None:
            direct = gr.nav.find_path_nodes(a, b)
            if direct:
                if log:
                    log('%s %s: %d lanes' % (map_id, mode, len(main)))
                chosen = [(None, [tuple(q[:3]) for q in lane['points']]) for lane in main]
                fl = _flanks(gr, a, b, length([gr.metres(n) for n in direct]), chosen, home, away, log)
        s['lanes'] = main + [{'length': round(length(p), 1), 'kind': 'flank', 'points': [list(q) for q in p]} for p in fl]
    return data


def write(data, data_dir=None):
    folder = data_dir or DATA_DIR
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, '%s.json' % data['map'])
    with open(path, 'w', encoding='utf-8', newline='\n') as fh:
        fh.write('{"map": %s, "base_m": %s,\n "modes": %s,\n "sets": [\n' % (
            json.dumps(data['map']), json.dumps(data['base_m']), json.dumps(data['modes'], sort_keys=True)))
        for i, s in enumerate(data['sets']):
            fh.write('  {"seal": %s, "terr": %s, "lanes": [\n' % (json.dumps(s['seal']), json.dumps(s['terr'])))
            for j, lane in enumerate(s['lanes']):
                fh.write('    {"length": %s, %s"points": %s}%s\n' % (
                    json.dumps(lane['length']), '"kind": %s, ' % json.dumps(lane['kind']) if lane.get('kind') else '',
                    json.dumps(lane['points'], separators=(',', ':')), ',' if j < len(s['lanes']) - 1 else ''))
            fh.write('  ]}%s\n' % (',' if i < len(data['sets']) - 1 else ''))
        fh.write(' ]}\n')
    forget()
    return path


# ---------------------------------------------------------------------- check
def check(map_id, load_map, data_dir=None):
    """Every stored lane of a map against today's nav and mesh: a list of faults (empty = good)."""
    faults = []
    forget()
    probe = load_map(map_id, 'SUP')
    seen = {}
    for mode in sorted(probe.nav.modes()):
        s = load(map_id, mode, data_dir, flanks=True, player=True)
        if s is None:
            continue
        key = (s['seal'], s['terr'])
        if key in seen:
            continue
        seen[key] = mode
        world = load_map(map_id, mode)
        gr = _Ground(world)
        home, away = s['seal'], s['terr']
        try:
            now_home, now_away = _centroid(world.spawn_points('seal')), _centroid(world.spawn_points('terr'))
            if _d2(home, now_home) > 3.0 or _d2(away, now_away) > 3.0:
                faults.append('%s %s: the spawn areas moved since the lanes were built' % (map_id, mode))
        except Exception:
            faults.append('%s %s: no spawn areas' % (map_id, mode))
        for i, lane in enumerate(s['lanes']):
            name = '%s %s lane %d' % (map_id, mode, i)
            if _d2(lane[0], home) > BASE_M or _d2(lane[-1], away) > BASE_M:
                faults.append('%s: an end lies outside its base area' % name)
            nodes = [gr.node(p) for p in lane]
            for p, n in zip(lane, nodes):
                if n is None or _d2(gr.metres(n), p) > 0.8 or abs(gr.metres(n)[2] - p[2]) > 1.5:
                    faults.append('%s: (%.1f, %.1f, %.1f) is not on a walkable cell' % (name, p[0], p[1], p[2]))
                    nodes = None
                    break
            if nodes is None:
                continue
            for p, n in zip(lane, nodes):
                if gr.filled(n):
                    faults.append('%s: (%.1f, %.1f) is filled by the collision mesh' % (name, p[0], p[1]))
                if p[3] and not gr.stop(n):
                    faults.append('%s: stop (%.1f, %.1f) lacks clearance or stands in clutter' % (name, p[0], p[1]))
            for (p, a), (q, b) in zip(zip(lane, nodes), list(zip(lane, nodes))[1:]):
                if _d2(p, q) > GAP_M:
                    faults.append('%s: a gap of %.1f m at (%.1f, %.1f)' % (name, _d2(p, q), p[0], p[1]))
                if not gr.clear(a, b):
                    faults.append('%s: the mesh blocks (%.1f, %.1f) to (%.1f, %.1f)' % (name, p[0], p[1], q[0], q[1]))
                if not gr.both_ways(a, b):
                    faults.append('%s: (%.1f, %.1f) to (%.1f, %.1f) is not walked both ways' % (
                        name, p[0], p[1], q[0], q[1]))
            if not any(p[3] for p in _outside(lane, home, away)):
                faults.append('%s: no stop point outside the bases' % name)
            kinds = s.get('kinds') or ['main'] * len(s['lanes'])
            for j in range(i):
                if {'flank', 'player'} & {kinds[i], kinds[j]}:
                    f, o = (lane, s['lanes'][j]) if kinds[i] in ('flank', 'player') else (s['lanes'][j], lane)
                    if shared(f, o, home, away) >= FLANK_SHARE:
                        faults.append('%s (flank) shares %.0f %% of its length with lane %d' % (
                            name, 100 * shared(f, o, home, away), j))
                    continue
                if not distinct(lane, s['lanes'][j], home, away):
                    faults.append('%s shares %.0f %% of its length with lane %d' % (
                        name, 100 * max(shared(lane, s['lanes'][j], home, away),
                                        shared(s['lanes'][j], lane, home, away)), j))
    return faults
