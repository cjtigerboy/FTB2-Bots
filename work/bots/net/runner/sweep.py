"""Step test along the move itself (switch sweep_steps, FTB146).

mesh_steps (FTB123) asks whether the 1 m cell ahead holds anything at knee height: two crossing
rays through the cell centre, either one hitting counts. That keeps bots out of crates the nav
grid lacks, but it also closes every cell a wall or a door jamb cuts through and every cell of a
steep ramp (the ray starts at the bot's height and runs into the rising ground). Offline route
check, 80 routes a map: 776 of 960 walkable with it, 910 without (Getaway 48 against 76).

The game moves a soldier as a sphere of radius 5 that steps over anything up to step_height
(6.5 units, dynamics.rdr). blocked() does the same along the line of the step: the ground is
followed in short pieces from the bot's feet to the far side of the sphere, and a piece is
closed when something stands in it higher than a step. Ramps and stairs pass (the ground under
the ray rises with them), doorways pass when the line through them is free, crate sides, barrels
and walls stop the step. Railings and fences count as solid here.
"""
import math

SPHERE = 5.0        # movement_sphere_radius
STEP = 6.5          # step_height
LIFT = STEP + 0.5   # the ray runs this far above the ground
CLOSE = 2.5         # FTB233: from a place that reads as clutter, the reach past the step (a body's visible half width)
PIECE = 2.5         # length of one piece of the sweep (units)
DOWN = 30.0         # how far below the feet the ground is looked for


def ground(mesh, x, y, z, reach=STEP):
    """Collision ground under (x, z) no higher than reach above y, or None."""
    try:
        return mesh.ground_y(x, z, y, reach=reach, depth=reach + DOWN)
    except Exception:
        return None


def blocked(mesh, x, y, z, nx, nz, margin=SPHERE):
    """True when something taller than a step stands between the feet at (x, y, z) and a
    sphere's reach (margin) past (nx, nz), False when the way is free, None when the mesh has
    no ground under the bot to follow (the caller falls back to the cell test)."""
    dx, dz = nx - x, nz - z
    d = math.hypot(dx, dz)
    if d < 1e-6:
        return False
    g = ground(mesh, x, y, z, reach=STEP * 2.0)
    if g is None or abs(g - y) > STEP * 2.0:
        return None
    ux, uz = dx / d, dz / d
    total = d + margin
    n = max(1, int(math.ceil(total / PIECE)))
    px, pz = x, z
    for i in range(1, n + 1):
        t = total * i / n
        qx, qz = x + ux * t, z + uz * t
        if not mesh.visible((px, g + LIFT, pz), (qx, g + LIFT, qz), fences_block=True):
            return True
        h = ground(mesh, qx, g, qz, reach=LIFT)
        if h is None:
            return False                 # the ground ends (a ledge, a hole in the mesh): the nav decides
        if h > g + STEP:
            return True                  # FTB233: a top between a step and the ray (a crate 6.6 high)
        g, px, pz = h, qx, qz
    return False
