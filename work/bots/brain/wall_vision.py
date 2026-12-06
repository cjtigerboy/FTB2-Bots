"""Wall vision: look ahead along the way the bot walks and turn off walls (switch wall_vision, FTB395).

Player report, 2026-11-19: bots walk into walls and dead ends. The 3D layout (work/nav/nav3d.py,
FTB394) has every floor of the map on every level at 0.5 m; a missing span ahead is a wall, a prop
or the play edge. adjust() runs after the path follower's direction (steady_steer, line_steer):

- From the body, march PROBE_M along the wanted direction on the floor at the body's level.
- Clear for PROBE_M, or for as far as the aim point (the next waypoint) is: keep the direction.
- Blocked by a wall short of that (not a ledge or a drop: climbs and stairs are the path's own
  business): try headings TURNS off the wanted one, both sides, and take the one that walks
  furthest, weighed by how much of the wanted way it keeps (never more than MAX_TURN off). It
  must walk at least GAIN_M further than the wanted one, or the direction is kept.
- A turn is held HOLD_S so the stick does not flicker, then looked at again.

Doorways: the probe follows the body's centre line, so a door at least a body wide passes; the
body's sides are the runner's step rule's business (levels.slide_step), as before.
"""
import math

PROBE_M = 2.5          # how far ahead the bot looks
TOUCH_M = 0.6          # it only turns when the wall is this close (the planner's line goes round walls already)
GAIN_M = 0.5           # a turn must walk this much further than the wanted way
MAX_TURN = 75.0        # degrees
TURNS = (15.0, 30.0, 45.0, 60.0, 75.0)
HOLD_S = 0.4
NEAR_U = 6.0           # within this many units of a wall (body radius 5) the bot slides along it
PUSH = 0.15            # and leans this much off it
AIM_FREE_U = 15.0      # not when the waypoint is this close (a door, a corner the path rounds)
SLIDE = True
BODY = 1               # the body's side: a span ahead this close to a wall (0.25 m steps) counts as the wall
AHEAD_U = 10.0         # only when the floor straight ahead ends at a wall within this (units)
LEVEL_M = 0.65         # a leg whose ends differ more than this in height is not level
PROBE = True

_maps = {}


def _on():
    try:
        from . import switches
        return switches.on("wall_vision")
    except ImportError:
        return True


def layout(m):
    """The map's Nav3D (or None) for a BrainMap."""
    nav = getattr(m, "nav", None)
    mid = getattr(nav, "map_id", None)
    if mid is None:
        return None
    if mid not in _maps:
        n3 = None
        try:
            import os
            import sys
            here = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "nav"))
            if here not in sys.path:
                sys.path.insert(0, here)
            from nav3d import Nav3D
            if Nav3D.available(mid):
                n3 = Nav3D.load(mid)
        except Exception:
            n3 = None
        _maps[mid] = n3
    return _maps[mid]


def _free(n3, g, ux, uz, units):
    d, why = n3.free_ahead(g[0], g[1], g[2], ux, uz, units)
    return d, why


def adjust(follower, pos, d, now):
    """The direction to walk (a brain Vec3, z up) after wall vision; d as the follower gave it."""
    try:
        if not _on() or d is None or (d.x == 0.0 and d.y == 0.0):
            return d
        m = follower.map
        n3 = layout(m)
        if n3 is None or not hasattr(m, "to_game"):
            return d
        held = getattr(follower, "_wv_hold", None)
        if held is not None and now < held[0] and (held[1].x * d.x + held[1].y * d.y) > math.cos(math.radians(MAX_TURN + 10)):
            return held[1]
        g = m.to_game(pos)
        k = getattr(m, "k", 0.1)
        # by a wall and heading into it: walk along it instead (the wall distance field's normal)
        nx, nz, wd = n3.wall_normal(g[0], g[1], g[2])
        aim_u = None
        if follower.has_path():
            t = follower.path[follower.index]
            aim_u = math.hypot(t.x - pos.x, t.y - pos.y) / k
            # a climb, a drop or a stair leg goes at the "wall" on purpose: leave it to the path
            if abs(t.z - pos.z) > LEVEL_M:
                return d
            j = follower.index + 1
            if j < len(follower.path) and abs(follower.path[j].z - t.z) > LEVEL_M and aim_u < 30.0:
                return d
        if (nx or nz) and wd * n3.cs <= NEAR_U and (aim_u is None or aim_u > AIM_FREE_U) and SLIDE:
            into = d.x * nx + d.y * nz
            ahead_u, ahead_why = (n3.free_ahead(g[0], g[1], g[2], d.x, d.y, AHEAD_U, body=BODY) if into < -0.05
                                  else (AHEAD_U, "open"))
            if into < -0.05 and ahead_why == "wall" and ahead_u < AHEAD_U:   # a doorway ahead stays open
                tx, ty = d.x - into * nx + PUSH * nx, d.y - into * nz + PUSH * nz
                ln = math.hypot(tx, ty)
                if ln > 1e-6:
                    out = d.__class__(tx / ln, ty / ln, 0.0)
                    follower._wv_turns = getattr(follower, "_wv_turns", 0) + 1
                    return out
        want = PROBE_M / k
        if follower.has_path():
            t = follower.path[follower.index]
            aim = math.hypot(t.x - pos.x, t.y - pos.y) / k
            want = min(want, max(aim, 0.6 / k))
        # brain (x east, y north) -> game (x, z)
        if not PROBE:
            return d
        free0, why0 = _free(n3, g, d.x, d.y, want)
        if free0 >= want - 1e-6 or why0 != "wall" or free0 > TOUCH_M / k:
            return d
        base = math.atan2(d.y, d.x)
        best = None
        for deg in TURNS:
            for sgn in (1.0, -1.0):
                a = base + sgn * math.radians(deg)
                ux, uy = math.cos(a), math.sin(a)
                f, _ = _free(n3, g, ux, uy, want)
                score = f * (0.5 + 0.5 * math.cos(math.radians(deg)))
                if f >= free0 + GAIN_M / k and (best is None or score > best[0]):
                    best = (score, ux, uy)
        if best is None:
            return d
        out = d.__class__(best[1], best[2], 0.0)
        follower._wv_hold = (now + HOLD_S, out)
        follower._wv_turns = getattr(follower, "_wv_turns", 0) + 1
        return out
    except Exception:
        return d
