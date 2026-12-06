"""A way out from under a low top (switch low_tops, FTB291).

Market Day, sweep card run-20261117-171751: two bots stood 44 and 16 alive seconds at (900, 10,
902), against the west wall of the closed box at x 900 to 912, z 894 to 903 (bot 08 34 s from
17:22:59, watchdog 3 and three brain resets there; each reset's move to the cell at (891, 907)
was walked straight back). They were not in the box: that spot is under the awning along the
box's west wall, a sloped sheet 11.7 over the floor at the wall (x 899.9), rising to the west,
from z 894 to 903.4. A step in from the north passed (the sweep's ray at 0.7 m runs under the
sheet), and there every step out was refused: the sweep follows the highest ground within two
steps over the feet, and from there that is the sheet's top, so its rays ran into the sheet and
the box in every direction.

judge(): when a body stands under a top more than a step over its floor and within the sweep's
reach over its height (the sweep reads that top as its ground), a step to as much room or more
(or out from under it) is free when the floor stays within a step and the straight lines from
the floor at knee (6) and chest (11) height to a body's reach past the step's end are clear; the
sweep is not asked there. Anywhere else nothing changes. A step in under such a top is not
refused: on Rockslide the nav's own way from the Mercenary tent's cell runs under the tent's
eaves, and refusing those steps cost 5 of 80 routes (all from that cell).
"""
import math


STEP = 6.5            # the game's step (sweep.STEP)
LOW = 2.0 * STEP      # the sweep's reach over the feet: a top within it is read as ground
SAME = 0.05           # headroom compared with this slack
HEIGHTS = (6.0, 11.0) # knee and chest over the floor
PAST = 2.5            # a body's reach past the step's end (sweep.CLOSE)


def _on():
    try:
        from brain import switches
        return switches.on("low_tops")
    except ImportError:
        return True


def floor(mesh, x, y, z):
    """The mesh's floor under (x, z) within a step over y (and down to two steps under), or None."""
    try:
        return mesh.ground_y(x, z, y, reach=STEP, depth=2.0 * STEP)
    except Exception:
        return None


def headroom(mesh, x, f, z, y=None):
    """Height over the floor f of the lowest top at (x, z) more than a step over it and within the
    sweep's reach over the body's height y (the sweep reads it as the ground), else None."""
    lo = f + STEP + 0.05
    hi = (y if y is not None else f) + LOW
    if hi <= lo:
        return None
    try:
        if mesh.visible((x, lo, z), (x, hi, z)):
            return None
        for _ in range(14):
            m = 0.5 * (lo + hi)
            if mesh.visible((x, f + STEP + 0.05, z), (x, m, z)):
                lo = m
            else:
                hi = m
    except Exception:
        return None
    return hi - f


def judge(nav, mesh, x, y, z, nx, nz, ny=None):
    """False: the step is free (from under a low top to as much room or more, the floor within a
    step, the knee and chest lines clear). None: no say (the other rules decide)."""
    if mesh is None or not _on():
        return None
    f0 = floor(mesh, x, y, z)
    if f0 is None:
        return None
    r0 = headroom(mesh, x, f0, z, y)
    if r0 is None:
        return None
    f1 = floor(mesh, nx, y, nz)
    if f1 is None or abs(f1 - f0) > STEP:
        return None
    r1 = headroom(mesh, nx, f1, nz, ny if ny is not None else f1)
    if r1 is not None and r1 < r0 - SAME:
        return None
    d = math.hypot(nx - x, nz - z)
    if d < 1e-6:
        return False
    px, pz = nx + (nx - x) / d * PAST, nz + (nz - z) / d * PAST
    try:
        if all(mesh.visible((x, f0 + h, z), (px, f0 + h, pz)) for h in HEIGHTS):
            return False
    except Exception:
        return None
    return None
