"""A standing body keeps a body's width from walls (FTB235, switch push_out).

The game moves a real player's body as a sphere of radius 5 (sweep.SPHERE) and pushes it out of
walls. A bot's body is where the runner puts it, and the step rule lets it walk up to a wall:
the step is tested along the move's centre line, 2.5 units past it (sweep.CLOSE), and nothing
to the side. So a bot that stops (a hold where a fight ended, a shot from where it stood, a
corner it waits at) can stand with half its body in the wall. Cards on 19577e5 to 9deac9c, 9
maps: of the samples where a bot stood still, a wall was within 5 units at knee height in
17 % of the fighting ones, 10 % of the holds and 20 % of the looks around; Cutoff, a hold of
32 s at (164, 0, 300) with a slanted wall 1 to 2 units from the body.

While the body stands (no stick), every EVERY seconds the mesh is asked at knee height and at
chest height in WAYS directions out to RADIUS. Each hit pushes the body away from it by what it
lacks of RADIUS; the sum gives the way out. The body is moved that way, at most MOVE units at a
time, when the runner's own step rule takes the step, the floor stays within LIFT, the cell is
not one no body can be in, and the nearest wall is then farther than before. A low crate under
knee height is not a wall here (a body stands at it, plants at it). Walls on both sides (a
passage narrower than a body) cancel out and the body stays.
"""
import math

from . import levels as LEVELS
from . import sweep as SW

RADIUS = SW.SPHERE        # a body's half width (movement_sphere_radius)
HEIGHTS = (LEVELS.KNEE, 11.0)   # knee and chest over the feet
WAYS = 16
EVERY = 0.25              # seconds between looks while the body stands
MOVE = 2.5                # most a body is moved at one look (units)
BALANCED = 0.5            # a way out shorter than this: walls on both sides, stay
LIFT = 3.0                # most a push may raise or lower the body (units)
NEAR_GOAL = 30.0          # no push this near a "move" goal's point (a carrier at its stand point)


def _on():
    try:
        from brain import switches
        return switches.on("push_out")
    except ImportError:
        return True


def hits(mesh, x, y, z):
    """[(angle, distance)] of the walls within RADIUS of (x, y, z) at knee or chest height,
    one per direction (the nearer of the two heights)."""
    out = []
    for k in range(WAYS):
        a = 2.0 * math.pi * k / WAYS
        ca, sa = math.cos(a), math.sin(a)
        best = None
        for h in HEIGHTS:
            yy = y + h
            if mesh.visible((x, yy, z), (x + ca * RADIUS, yy, z + sa * RADIUS)):
                continue
            lo, hi = 0.0, RADIUS
            for _ in range(5):                   # to 0.16 units
                m = 0.5 * (lo + hi)
                if mesh.visible((x, yy, z), (x + ca * m, yy, z + sa * m)):
                    lo = m
                else:
                    hi = m
            if best is None or hi < best:
                best = hi
        if best is not None:
            out.append((a, best))
    return out


def nearest(hs):
    return min(d for _, d in hs) if hs else RADIUS


def push(nav, mesh, x, y, z):
    """(x, y, z) a little out of the walls the body stands in, or None (no wall within RADIUS,
    walls on both sides, or the step out is not taken)."""
    if mesh is None:
        return None
    try:
        hs = hits(mesh, x, y, z)
    except Exception:
        return None
    if not hs:
        return None
    vx = vz = 0.0
    for a, d in hs:
        vx -= math.cos(a) * (RADIUS - d)
        vz -= math.sin(a) * (RADIUS - d)
    n = math.hypot(vx, vz)
    if n < BALANCED:
        return None
    before = nearest(hs)
    s = min(MOVE, RADIUS - before + 0.25, n)
    nx, nz = x + vx / n * s, z + vz / n * s
    try:
        ny = LEVELS.step_height(nav, x, y, z, nx, nz, mesh)
        if ny is None or abs(ny - y) > LIFT:
            return None                          # a push slides along the floor: no stairs, no ledges
        if LEVELS.solid_at(nav, mesh, nx, ny, nz) and not LEVELS.solid_at(nav, mesh, x, y, z):
            return None                          # never into a cell no body can be in
        after = nearest(hits(mesh, nx, ny, nz))
    except Exception:
        return None
    if after <= before + 0.1:
        return None
    return nx, ny, nz


def wanted(goal):
    """False while the objective needs the body where it is: planting, defusing, the use
    animation, or the last steps to a "move" goal's point (a carrier's stand point at the
    crates, the bomb)."""
    if goal is None:
        return True
    if getattr(goal, "busy", False) or getattr(goal, "kind", "none") in ("plant", "defuse", "use"):
        return False
    return True


def near_goal(goal, pos):
    if goal is None or getattr(goal, "kind", "none") != "move" or getattr(goal, "point", None) is None:
        return False
    p = goal.point
    return math.hypot(p[0] - pos[0], p[2] - pos[2]) < NEAR_GOAL


def standing(bot, now):
    """The runner's hook for a standing body: at most every EVERY seconds, the push out. True
    when the body was moved."""
    if not _on() or getattr(bot, "pos", None) is None or getattr(bot, "nav", None) is None:
        return False
    if now - getattr(bot, "push_t", -99.0) < EVERY:
        return False
    bot.push_t = now
    goal = getattr(getattr(bot, "demo", None), "last_goal", None)
    if not wanted(goal) or near_goal(goal, bot.pos):
        return False
    mesh = getattr(getattr(bot, "world", None), "mesh", None)
    p = push(bot.nav, mesh, bot.pos[0], bot.pos[1], bot.pos[2])
    if p is None:
        return False
    bot.pos = p
    if hasattr(bot, "stat"):
        bot.stat("push_out")
    return True
