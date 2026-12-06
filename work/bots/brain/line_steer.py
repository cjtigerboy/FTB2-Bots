"""A bot keeps to its path's line (switch line_steer, FTB299; with steady_steer).

steady_steer counts a waypoint as reached within REACH_STEADY (1.2 m) or once the body is past
it, and then aims along the line from the body to the next one. A body that reached a corner
from the side (by a rail, a post or a wall end) walks a line beside the path's own, and the
straight lines the planner found walkable are not that line: route check on d0b032a, Frosty's
Revenge, a body that took the top of the ramp at (724, 682) 7 units north of it walked west along
the rail beside the ramp to the wall at (648, 40, 693), and stood there.

adjust(), after steady_steer's direction:
- Off the leg being walked by 0.3 m or more, on a level leg (both ends and the aim point within
  0.65 m of the body's height), the bot aims LOOK_AHEAD along the path from its foot on the leg
  (the nearest point of the leg) when the lines there at chest and knee height are clear: it
  walks back onto the path's line.
- When that makes no way for 0.6 s on one leg, the leg is left to steady_steer, and the bot
  first walks back to the leg's start (the corner it cut), for at most BACK_S (3 s) and only
  while that makes way (0.3 m in 0.6 s).
- On a level leg where the body makes no way for 0.6 s, the wobble put on the waypoints at both
  ends of the leg (PathFollower._nudge, up to 0.45 m) is taken off once: the line goes back to
  the cells the planner found.
- On a stair, slope or climb leg, a body off the leg that makes no way for 0.6 s walks back to
  the leg's start once.
- A level waypoint steady_steer counts as reached this tick from within REACH_STEADY (or past
  it) with the knee and chest lines to it (at the body's middle and both its sides) not clear (a
  wall, not a ledge the body climbs) is not reached, when the path's own leg to it is clear at
  the knee and the body is off that leg by 0.3 m or more: the bot walks to it. A thin wall or a
  post between the body and the corner takes the body round the wrong side (route check, Bad
  Habit: a waypoint by a 4-unit gap past a crate wall's end counted reached from behind the wall,
  and the body stood at the wall's west face). When that makes no way for 0.6 s, or after 3 s,
  the waypoint is left as reached.
"""
from .interface import Vec3

OFF_M = 0.3           # off the leg by this much counts as off the line
LEVEL_M = 0.65        # a leg and an aim point within this of the body's height (not a stair, climb or drop)
CHEST_M = 1.0         # the chest line's height over the floor
KNEE_M = 0.45         # the knee line's height over the floor
NO_WAY_S = 0.6        # this long without 0.3 m of way made is no way
WAY_M = 0.3
BACK_M = 0.4          # back at the corner within this
SIDE_M = 0.25         # the body's side lines, off its middle (inside its 0.5 m radius)
REACH_S = 3.0         # at most this long walking to one such waypoint
BACK_S = 3.0          # at most this long walking back to a leg's start
REACH_M = 1.5         # a waypoint counted as reached from this near (steady_steer's REACH_STEADY, 1.2, and a passed one)


def _on():
    try:
        from . import switches
        return switches.on("line_steer")
    except ImportError:
        return True


def aim(path, index, start, pos, look):
    """(foot of pos on the leg path[index - 1] (or start) to path[index], the point `look` metres
    along the path from the foot), or (None, None)."""
    here = path[index]
    prev = path[index - 1] if index > 0 else start
    if prev is None:
        return None, None
    ux, uy = here.x - prev.x, here.y - prev.y
    l2 = ux * ux + uy * uy
    t = 0.0 if l2 <= 1e-9 else max(0.0, min(1.0, ((pos.x - prev.x) * ux + (pos.y - prev.y) * uy) / l2))
    foot = Vec3(prev.x + ux * t, prev.y + uy * t, prev.z + (here.z - prev.z) * t)
    left, a, j = look, foot, index
    while j < len(path):
        b = path[j]
        d = a.dist2d(b)
        if d >= left:
            k = left / d if d > 0 else 0.0
            return foot, Vec3(a.x + (b.x - a.x) * k, a.y + (b.y - a.y) * k, a.z + (b.z - a.z) * k)
        left -= d
        a, j = b, j + 1
    return foot, path[-1]


def _path_no(f):
    """A number for the follower's path, new with each path. Not id(f.path): a freed path's id
    is given to a later list, and the marks of the old path then held for the new one (the same
    seed played two different matches: brain\tests\test_sim, test_roles)."""
    if getattr(f, "_ls_path", None) is not f.path:
        f._ls_path = f.path
        f._ls_no = getattr(f, "_ls_no", 0) + 1
    return f._ls_no


def _unnudge(f, pos, now, key):
    mark = getattr(f, "_ls_way", None)
    if mark is None or mark[0] != key or pos.dist2d(mark[2]) > WAY_M:
        f._ls_way = (key, now, pos)
        return
    if now - mark[1] <= NO_WAY_S or getattr(f, "_ls_plain", None) == key:
        return
    f._ls_plain = key
    for j in (f.index - 1, f.index):
        if 0 <= j < len(f.path) - 1:
            p = f.path[j]
            c = f.map.nearest_walkable(p)
            if c.dist2d(p) < 0.75 and abs(c.z - p.z) < 0.6:
                f.path[j] = c
    f._ls_way = (key, now, pos)


def _slope(f, pos, now, d, key, foot, prev):
    """A stair, slope or climb leg: steady_steer's direction, but a body off the leg that makes
    no way walks back to the leg's start once (the corner it cut)."""
    if getattr(f, "_ls_sback", None) == key:
        if pos.dist2d(prev) > BACK_M and abs(prev.z - pos.z) < 2.0:
            return Vec3(prev.x - pos.x, prev.y - pos.y, 0.0).normalized()
        f._ls_sback = (key, "done")
        return d
    if getattr(f, "_ls_sback", None) == (key, "done") or pos.dist2d(foot) < OFF_M:
        return d
    mark = getattr(f, "_ls_smark", None)
    if mark is None or mark[0] != key or pos.dist2d(mark[2]) > WAY_M:
        f._ls_smark = (key, now, pos)
    elif now - mark[1] > NO_WAY_S:
        f._ls_sback = key
    return d


def _back_way(f, pos, now, key):
    """The walk back to a leg's start goes on: under BACK_S in all, and way made within NO_WAY_S
    (replay run1 bot 3, Silent Canyon: a body that made no way back stood turning to and fro
    against its leg for 40 s)."""
    mark = getattr(f, "_ls_bmark", None)
    if mark is None or mark[0] != key:
        f._ls_bmark = mark = (key, now, pos, now)
    if now - mark[3] > BACK_S:
        return False
    if pos.dist2d(mark[2]) > WAY_M:
        f._ls_bmark = (key, now, pos, mark[3])
        return True
    return now - mark[1] <= NO_WAY_S


def _body_clear(m, a, b, h=None):
    """The lines from a to b at height h (the knee) at the body's middle and at both its sides
    (SIDE_M off the line) are clear: a ray at the middle passes a wall's end that the body's side
    does not."""
    h = KNEE_M if h is None else h
    ux, uy = b.x - a.x, b.y - a.y
    n = (ux * ux + uy * uy) ** 0.5
    if n < 1e-6:
        return True
    px, py = -uy / n * SIDE_M, ux / n * SIDE_M
    for k in (0.0, 1.0, -1.0):
        if not m.line_of_sight(Vec3(a.x + px * k, a.y + py * k, a.z + h), Vec3(b.x + px * k, b.y + py * k, b.z + h)):
            return False
    return True


def _corner_on():
    try:
        from . import switches
        return switches.on("corner_reach")
    except ImportError:
        return True


def _corner_short(f, pos, w, i0):
    """FTB304 (switch corner_reach): a corner counted as reached (within reach or past its plane)
    from where the line on to the next waypoint is not clear for the body (knee and chest, its
    middle and both sides), while the corner's own leg on is clear at the knee: the body cut the
    corner short of a wall's or a fence's end, and is walked to the corner. Route check, Rift:
    the corner (2285, 2975) south of a chest-high fence's end counted as passed at (2289.7,
    2988.6) north of it; the leg on to (2405, 2995) ran into the fence, the body slid along it to
    (2299.9, 2994.8), and every new plan did the same."""
    if not _corner_on() or i0 + 1 >= len(f.path):
        return False
    n = f.path[i0 + 1]
    if abs(n.z - pos.z) > LEVEL_M:
        return False
    if _body_clear(f.map, pos, n) or _body_clear(f.map, pos, n, CHEST_M):
        return False                             # the way on is clear: the corner counts
    return f.map.line_of_sight(Vec3(w.x, w.y, w.z + KNEE_M), Vec3(n.x, n.y, n.z + KNEE_M))


def _unreach(f, pos, now, i0):
    """The direction to the waypoint steady_steer just counted as reached through a wall, or None."""
    if i0 is None or not (0 <= i0 < f.index <= len(f.path)) or i0 == len(f.path) - 1:
        return None
    w = f.path[i0]
    key = (_path_no(f), i0)
    if abs(w.z - pos.z) > LEVEL_M or pos.dist2d(w) > REACH_M or pos.dist2d(w) < BACK_M \
            or getattr(f, "_ls_reach_done", None) == key:
        return None
    if _body_clear(f.map, pos, w) or _body_clear(f.map, pos, w, CHEST_M):
        if not _corner_short(f, pos, w, i0):
            return None                          # clear, or only a low ledge or rail in the way (the body climbs those)
    else:
        p = f.path[i0 - 1] if i0 > 0 else getattr(f, "_start", None)
        if p is None or not f.map.line_of_sight(Vec3(p.x, p.y, p.z + KNEE_M), Vec3(w.x, w.y, w.z + KNEE_M)):
            return None                          # the path's own leg to it is not clear: the waypoint is no better
    p = f.path[i0 - 1] if i0 > 0 else getattr(f, "_start", None)
    if p is None:
        return None
    ux, uy = w.x - p.x, w.y - p.y
    l2 = ux * ux + uy * uy
    t = 0.0 if l2 <= 1e-9 else max(0.0, min(1.0, ((pos.x - p.x) * ux + (pos.y - p.y) * uy) / l2))
    if pos.dist2d(Vec3(p.x + ux * t, p.y + uy * t, pos.z)) < OFF_M:
        return None                              # on the leg: the body is where the path goes
    first = getattr(f, "_ls_rfirst", None)
    if first is None or first[0] != key:
        f._ls_rfirst = first = (key, now)
    mark = getattr(f, "_ls_rmark", None)
    if mark is None or mark[0] != key or pos.dist2d(mark[2]) > WAY_M:
        f._ls_rmark = (key, now, pos)
    elif now - mark[1] > NO_WAY_S:
        f._ls_reach_done = key
        return None
    if now - first[1] > REACH_S:
        f._ls_reach_done = key
        return None
    f.index = i0
    return Vec3(w.x - pos.x, w.y - pos.y, 0.0).normalized()


def adjust(f, pos, now, d, i0=None):
    """The direction to walk this tick, from steady_steer's direction d (i0: the index before it)."""
    if not _on() or not f.has_path():
        return d
    back = _unreach(f, pos, now, i0)
    if back is not None:
        return back
    key = (_path_no(f), f.index)
    foot, ahead = aim(f.path, f.index, getattr(f, "_start", None), pos, f.LOOK_AHEAD)
    if ahead is None:
        return d
    here = f.path[f.index]
    prev = f.path[f.index - 1] if f.index > 0 else f._start
    if abs(here.z - prev.z) > LEVEL_M or abs(ahead.z - pos.z) > LEVEL_M:
        return _slope(f, pos, now, d, key, foot, prev)
    _unnudge(f, pos, now, key)
    if pos.dist2d(foot) < OFF_M:
        return d
    if not f.map.line_of_sight(Vec3(pos.x, pos.y, pos.z + 1.0), Vec3(ahead.x, ahead.y, ahead.z + 1.0)) \
            or not f.map.line_of_sight(Vec3(pos.x, pos.y, pos.z + KNEE_M), Vec3(ahead.x, ahead.y, ahead.z + KNEE_M)):
        return d
    if getattr(f, "_ls_off", None) == key:
        if getattr(f, "_ls_back", None) == key and pos.dist2d(prev) > BACK_M and _back_way(f, pos, now, key):
            return Vec3(prev.x - pos.x, prev.y - pos.y, 0.0).normalized()
        f._ls_back = None
        return d
    mark = getattr(f, "_ls_mark", None)
    if mark is None or mark[0] != key or pos.dist2d(mark[2]) > WAY_M:
        f._ls_mark = (key, now, pos)
    elif now - mark[1] > NO_WAY_S:
        f._ls_off = f._ls_back = key
        f._ls_bmark = (key, now, pos, now)
        return d
    v = Vec3(ahead.x - pos.x, ahead.y - pos.y, 0.0)
    return v.normalized() if (v.x or v.y) else d
