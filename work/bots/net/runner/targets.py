"""Where a Demolition bomb is planted: right at the base's target structure (FTB179).

Every base carries the same kind of structure in the map's solid geometry, the tent with its
crates, about 80 by 40 units (8 m by 4 m), next to or around the site's nav node. A real client
can plant only inside the marked zone drawn around it: the four plants of real players we have
(Silent Canyon, both bases) all lie 5 to 10 units from its outer wall. The host itself accepts a
plant wherever the holder stands (docs\\sp-data.md section 13), so the old "reach" rule let bots
plant in the open up to 9 m away, which no player can do.

Clayton (2026-11-16): a player plants from any side of the crates, facing them, no more than
about a foot away. ``target_spots(nav, mesh, node)`` finds the structure and returns stand points
on clear floor right at its outer wall, reachable from the bomb's start, each with the point of
the wall to face. The cells only say where the structure is; mesh rays from each point to its face
point find the wall itself, and the point is moved up to it (the body's centre 6.5 units from the
wall, or the nearest a body can stand). Points with no wall in front of them (the open side of the
tent) are left out. Found once per loaded map and kept on the nav object (the whole fleet shares
it).
"""
import math

STEP = 4.0              # sampling step, game units (10 per metre)
SEARCH = 100.0          # how far from the node the structure's solid cells are looked for
NEAR = 30.0             # the structure has a solid cell this near the node (Silent Canyon SEAL base: 14, the others under 10; Bad Habit has none: 44 is a room wall)
MIN_CELLS = 60          # smaller solid pieces are single crates and posts, not the structure
BOX_LONG, BOX_SHORT = 104.0, 64.0   # a piece no larger than this is the structure alone
PART = 60.0             # of a larger piece (the structure grown into a wall) only this near the node
WALL_MIN, WALL_MAX = 6.0, 9.0       # a stand point's centre is this far from the structure's nearest solid sample (body radius 5)
LEVEL = 15.0            # and on the node's floor
APART = 12.0            # stand points are at least this far apart
KEEP = 24               # at most this many per site (all round an 80 by 40 structure)
STAND = 6.5             # where the mesh rays find the wall: the body's centre this far from it (radius 5: a hand's width of air)
STAND_SNUG = 6.0        # plant_snug (FTB212): a little nearer, the walk ends up to 2.5 units from the point
AT_WALL = 10.0          # a point is at the crates when the wall in front of it is no farther than this
MIN_WALLED = 3          # with fewer such points the site keeps all its points
RAY_FAR = 24.0          # the wall is looked for this far along the line to the face point


def _solid_cells(nav, mesh, node):
    from runner import levels
    cx, cy, cz = node
    n = int(SEARCH // STEP)
    solid = set()
    for iz in range(-n, n + 1):
        for ix in range(-n, n + 1):
            x, z = cx + ix * STEP, cz + iz * STEP
            h = nav.height_at(x, z, cy)
            if h is not None and abs(h - cy) > 25.0:
                continue                             # another floor
            if levels.mesh_blocked(mesh, x, h if h is not None else cy, z):
                solid.add((ix, iz))
    return solid


def _pieces(solid):
    seen, out = set(), []
    for c in sorted(solid):
        if c in seen:
            continue
        piece, todo = [], [c]
        seen.add(c)
        while todo:
            a = todo.pop()
            piece.append(a)
            for dx in (-1, 0, 1):
                for dz in (-1, 0, 1):
                    b = (a[0] + dx, a[1] + dz)
                    if b in solid and b not in seen:
                        seen.add(b)
                        todo.append(b)
        out.append(piece)
    return out


def _extent(piece):
    """Long and short side of the smallest rectangle around a piece (cells), in units."""
    pts = [(a * STEP, b * STEP) for a, b in piece]
    mx = sum(p[0] for p in pts) / len(pts)
    mz = sum(p[1] for p in pts) / len(pts)
    best = None
    for deg in range(0, 180, 5):
        ux, uz = math.cos(math.radians(deg)), math.sin(math.radians(deg))
        us = [(p[0] - mx) * ux + (p[1] - mz) * uz for p in pts]
        vs = [-(p[0] - mx) * uz + (p[1] - mz) * ux for p in pts]
        a, b = max(us) - min(us) + STEP, max(vs) - min(vs) + STEP
        if best is None or a * b < best[0] * best[1]:
            best = (max(a, b), min(a, b))
    return best


def find_structure(nav, mesh, node):
    """The solid cells (ix, iz steps from the node) of the base's structure, or [] if none is
    near the node, and every solid cell found."""
    solid = _solid_cells(nav, mesh, node)
    near = []
    for piece in _pieces(solid):
        if len(piece) < MIN_CELLS:
            continue
        d = min(math.hypot(a, b) for a, b in piece) * STEP
        if d <= NEAR:
            near.append((d, piece))
    if not near:
        return [], solid
    near.sort(key=lambda t: t[0])
    piece = near[0][1]
    long_side, short_side = _extent(piece)
    if long_side > BOX_LONG or short_side > BOX_SHORT:
        piece = [c for c in piece if math.hypot(c[0], c[1]) * STEP <= PART]
    return piece, solid


def _wall_dist(mesh, p, face):
    """Units from the floor point p to the first solid thing on the line to its face point, at
    knee height (mesh rays, halved down to half a unit), or None when nothing is there."""
    from runner import levels
    dx, dz = face[0] - p[0], face[1] - p[2]
    d = math.hypot(dx, dz)
    if d < 1e-6:
        return None
    ux, uz, h = dx / d, dz / d, p[1] + levels.KNEE
    a = (p[0], h, p[2])

    def clear(t):
        return mesh.visible(a, (p[0] + ux * t, h, p[2] + uz * t))
    if clear(RAY_FAR):
        return None
    lo, hi = 0.0, RAY_FAR
    while hi - lo > 0.5:
        mid = (lo + hi) / 2
        if clear(mid):
            lo = mid
        else:
            hi = mid
    return hi


def _ok(nav, mesh, x, z, cy, start):
    """The floor point under x, z when a body can stand there and walk there from the bomb's
    start: on the node's floor, walkable, not solid, not in a pocket. Else None."""
    from runner import levels
    try:
        h = nav.height_at(x, z, cy)
        if h is None or abs(h - cy) > LEVEL or not nav.is_walkable(x, h, z):
            return None
        if nav.node_at(x, h, z) is None or levels.cluttered(mesh, x, h, z, nav):
            return None
        if start is not None and not nav.reachable(tuple(start), (x, h, z)):
            return None
    except Exception:
        return None
    return (x, h, z)


def _snug(nav, mesh, p, face, cy, start):
    """The stand point moved along its line to the face point until the wall the mesh rays find
    is STAND units from the body's centre, or as near to that as a body can stand (the last nav
    cell beside a wall is often filled by it); the point as it was when the rays find no wall."""
    from brain import switches
    stand = STAND_SNUG if switches.on("plant_snug") else STAND
    d = _wall_dist(mesh, p, face)
    if d is None or abs(d - stand) < 0.5:
        return p
    dx, dz = face[0] - p[0], face[1] - p[2]
    n = math.hypot(dx, dz)
    t = d - stand
    while True:
        q = _ok(nav, mesh, p[0] + dx / n * t, p[2] + dz / n * t, cy, start)
        if q is not None:
            return q
        t -= 1.0
        if t < 0.5:
            return p


def _compute(nav, mesh, node, start):
    from runner import levels
    piece, solid = find_structure(nav, mesh, node)
    if not piece:
        return []
    cx, cy, cz = node
    wall = set(piece)
    reach = int(WALL_MAX // STEP) + 1
    cands = set()
    for a, b in piece:
        for dx in range(-reach, reach + 1):
            for dz in range(-reach, reach + 1):
                c = (a + dx, b + dz)
                if c not in solid:
                    cands.add(c)
    out = []
    for c in sorted(cands):
        dw = min(math.hypot(c[0] - a, c[1] - b) for a, b in wall
                 if abs(c[0] - a) <= reach and abs(c[1] - b) <= reach) * STEP
        if not WALL_MIN <= dw <= WALL_MAX:
            continue
        # a body's width from everything solid, not only from the structure
        if any((c[0] + dx, c[1] + dz) in solid for dx in (-1, 0, 1) for dz in (-1, 0, 1)):
            continue
        p = _ok(nav, mesh, cx + c[0] * STEP, cz + c[1] * STEP, cy, start)
        if p is None:
            continue
        # what the planter faces: the middle of the structure's solid cells nearest to it (the
        # nearest one alone where that middle is open air, at an inside corner)
        nearest = sorted(wall, key=lambda w: (w[0] - c[0]) ** 2 + (w[1] - c[1]) ** 2)[:3]
        face = (cx + sum(w[0] for w in nearest) / len(nearest) * STEP, cz + sum(w[1] for w in nearest) / len(nearest) * STEP)
        if not levels.mesh_blocked(mesh, face[0], p[1], face[1]):
            face = (cx + nearest[0][0] * STEP, cz + nearest[0][1] * STEP)
        out.append((dw, math.hypot(c[0], c[1]) * STEP, p, face))
    # nearest the wall first, then nearest the node; thinned so the spots spread along the walls
    out.sort(key=lambda t: (round(t[0]), t[1]))
    kept = []
    for _, _, p, face in out:
        if all(math.hypot(p[0] - q[0], p[2] - q[2]) >= APART for q, _ in kept):
            kept.append((p, face))
    # the cells are a metre wide, the wall is not on their edge: each point right up to the wall
    kept = [(_snug(nav, mesh, p, face, cy, start), face) for p, face in kept]
    # facing the crates (Clayton): where the rays find no wall in front, the point looks into the
    # open side of the tent or past a post; those go when enough points with a wall remain
    walled = [(p, face) for p, face in kept if (_wall_dist(mesh, p, face) or RAY_FAR) <= AT_WALL]
    if len(walled) >= MIN_WALLED:
        kept = walled
    kept.sort(key=lambda t: math.hypot(t[0][0] - cx, t[0][2] - cz))
    return kept[:KEEP]


def target_spots(nav, mesh, node, start=None):
    """Stand points at the target structure of the site with this nav node, nearest the node
    first, as ((x, y, z), (face x, face z)) in game units: where to stand and the point of the
    structure to look at. [] when the map's geometry has no structure there. Kept on the nav."""
    if mesh is None or node is None:
        return []
    cache = nav.__dict__.setdefault("_target_spots", {})
    key = (round(node[0]), round(node[2]))
    if key not in cache:
        try:
            cache[key] = _compute(nav, mesh, tuple(node), start)
        except Exception:
            cache[key] = []
    return list(cache[key])
