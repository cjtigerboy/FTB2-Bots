"""A step out of clutter lands where the body has a way on (switch clutter_exit, FTB302).

The step rule lets a body out of clutter (FTB169): from a place that is enclosed, off the nav or
in a cell no body can be in, a step the sweep finds blocked is still taken, so a body inside a
crate or a thin wall is never held there. It does not ask where the step lands. Live run on
6e26445, Market Day (player report 2026-11-17): a bot stood 53 s at (866, 8, 898), inside the
thin side wall of a cloth stall, every way refused; route check walker from that spot, seed 2:
the first step out (south, 3 units) landed in the corner where the stall's side meets its angled
end (866.24, 7.34, 895.11), which reads as open ground, and there the sweep finds wall within
the body's reach on every step, straight back included. The body stood there for good.

traps(): for a step out of clutter or out of a taken cell, the step rule is asked for WAYS steps
of STRIDE round the landing (at the landing's floor), leaving out those within BACK_DEG of
straight back; fewer than MIN_WAYS taken is a trap, and the step is refused (at the stall corner
the only step taken was back north toward the wall).
The body then takes another of the ways out of clutter (the slide's turns, the watchdog's side
step). The steps round the landing are asked without this test (no look further on).
"""
import math

WAYS = 8
STRIDE = 1.9          # a body's step at a run, one tick
MIN_WAYS = 1
BACK_DEG = 60.0      # a step within this of straight back is the way it came, not a way on

_inside = [False]


def _on():
    try:
        from brain import switches
        return switches.on("clutter_exit")
    except ImportError:
        return True


def ways(nav, mesh, x, y, z, step_height, back=None):
    """Steps of WAYS round (x, y, z) the step rule takes (none within BACK_DEG of the angle back)."""
    n = 0
    for k in range(WAYS):
        a = 2.0 * math.pi * k / WAYS
        if back is not None and abs((a - back + math.pi) % (2.0 * math.pi) - math.pi) < math.radians(BACK_DEG):
            continue
        if step_height(nav, x, y, z, x + STRIDE * math.cos(a), z + STRIDE * math.sin(a), mesh) is not None:
            n += 1
    return n


def traps(nav, mesh, x, y, z, nx, ny, nz, step_height):
    """True when a step out of clutter to (nx, ny, nz) lands where the body takes fewer than MIN_WAYS steps on."""
    if _inside[0] or not _on():
        return False
    _inside[0] = True
    try:
        back = math.atan2(z - nz, x - nx)
        return ways(nav, mesh, nx, ny, nz, step_height, back) < MIN_WAYS
    except Exception:
        return False
    finally:
        _inside[0] = False
