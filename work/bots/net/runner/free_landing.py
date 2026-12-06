"""A climb, drop or window lands the body where it can step on (switch free_landing).

climb.begin lands a climb or a drop on the other cell's centre ("always a place to stand") and
climb.over on the first flat sample past the crest. Neither asks the step rule about the landing
point. Route check on 2883f133, Frosty's Revenge: the climb over the fence at (344, 30, 1214)
landed the body on the cell centre (343.45, 16.39, 1207.93), where the step rule's sweep (the
body's sphere against the mesh) takes 1 step of 8 (back up the way it came); 0.05 units east of
it every step south and east is taken. The body stood there for good (2 routes, both walker
seeds).

fix(bot, target): when the step rule takes fewer than MIN_WAYS of WAYS steps of STRIDE out of
the landing, the nearest point within REACH units (rings of RING) at the landing's floor height
(within LIFT) from which it takes at least MIN_WAYS steps, and more than from the landing, is
the landing instead (of a ring, the point with the most). Otherwise the landing is kept.

FTB315 (switch landing_level): a landing climb.over takes from the mesh can lie more than LIFT
off the nav's floor there (Frosty's Revenge, the parapet climb at (391, 15, 1247) lands at
(386.3, 22.5, 1256.1) on the mesh floor at 22.5, 0.7 from the wall; the nav's climb cell there is
at 24): then no ring point was at the landing's height, nothing was moved, and every step out was
refused (Demolition check, the StartBomb to the SEAL plant at (339, 22, 1317), walker seed 2). The
ring points are now also taken at the nav's floor under the landing (within LIFT), and the body
keeps its own height offset from it.
"""
import math

from . import levels as LEVELS

WAYS = 8
STRIDE = 1.9          # a body's step at a run, one tick
REACH = 5.0           # a body's half width: the most a landing is moved
RING = 1.0
MIN_WAYS = 3
LIFT = 1.0


def _on():
    try:
        from brain import switches
        return switches.on("free_landing")
    except ImportError:
        return True


def _level_on():
    try:
        from brain import switches
        return switches.on("landing_level")
    except ImportError:
        return True


def ways(nav, mesh, x, y, z):
    """How many of WAYS steps of STRIDE the step rule takes from (x, y, z)."""
    n = 0
    for k in range(WAYS):
        a = 2.0 * math.pi * k / WAYS
        if LEVELS.step_height(nav, x, y, z, x + math.cos(a) * STRIDE, z + math.sin(a) * STRIDE, mesh) is not None:
            n += 1
    return n


def fix(bot, target):
    """The landing to use for target (x, y, z). Never raises."""
    try:
        if not _on():
            return target
        nav = getattr(bot, "nav", None)
        mesh = getattr(getattr(bot, "world", None), "mesh", None)
        if nav is None or mesh is None:
            return target
        x, y, z = target
        n0 = ways(nav, mesh, x, y, z)
        if n0 >= MIN_WAYS:
            return target
        ref = [y]
        if _level_on():                          # FTB315: a mesh landing off the nav's height
            fy = LEVELS.floor_at(nav, x, y, z)
            if fy is not None and abs(fy - y) > LIFT:
                ref.append(fy)
        r = RING
        while r <= REACH + 1e-9:
            best = None
            for k in range(2 * WAYS):
                a = math.pi * k / WAYS
                px, pz = x + math.cos(a) * r, z + math.sin(a) * r
                py = LEVELS.floor_at(nav, px, y, pz)
                if py is None or min(abs(py - r) for r in ref) > LIFT:
                    continue
                n = ways(nav, mesh, px, py, pz)
                if n >= MIN_WAYS and n > n0 and (best is None or n > best[0]):
                    best = (n, (px, py if abs(py - y) <= LIFT else y + (py - ref[-1]), pz))
            if best is not None:
                try:
                    bot.stat("free_landing")
                except Exception:
                    pass
                return best[1]
            r += RING
        return target
    except Exception:
        return target
