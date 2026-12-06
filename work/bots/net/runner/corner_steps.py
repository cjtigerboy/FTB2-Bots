"""A step never crosses a wall itself, even in a corner (switch corner_steps, FTB239).

FTB233's step rule (levels._sweep_refuses) refuses a step from open ground when something
taller than a step stands within CLOSE past it, unless something stands as close behind the
body too: that is a gap between two crate stacks, where the cell test decides and the way
along the gap stays open. In a corner both are true, and the cell test lets a step through a
wall that runs inside one nav cell. Market Day, sweep cards run-20261117-130724 and
run-20261117-152418: a bot in the corner between the long wall at x 912 and the closed box at
x 900 to 912, z 894 to 903 stepped through the box's north wall at z 903.4 and stood inside it
31 s and 32 s, the box and the corner in the same nav cell (901, 10, 907).

refuses(): both ends of the step are in one nav cell (between two cells the cell test and
wall_cuts see the wall) and the step's own line runs into a wall: the sweep along the step with no reach past
it, or the straight line from the feet to the step's end at knee and at chest height (the
sweep follows the highest ground within two steps over the feet, and beside a tent's wall on
Rockslide, x 1046, z 220, that is a top 12.8 over the feet, so its line passes over the wall).
Out of clutter stays allowed: levels asks this only for a body on open ground, where FTB233
would leave the step to the cell test, and where the sweep read the step as free.
"""
from . import sweep as SWEEP


def _on():
    try:
        from brain import switches
        return switches.on("corner_steps")
    except ImportError:
        return True


HEIGHTS = (6.0, 11.0)     # knee (levels.KNEE) and chest over the feet


def refuses(nav, mesh, x, y, z, nx, nz, sweep=True):
    """True when the step from (x, y, z) to (nx, nz) itself crosses a wall (switch on). sweep:
    also the sweep with no reach past the step (False where the sweep already found it free)."""
    if mesh is None or not _on():
        return False
    try:
        if nav.node_at(x, y, z) != nav.node_at(nx, y, nz):
            return False                     # between two cells the cell test sees the wall
        if all(not mesh.visible((x, y + h, z), (nx, y + h, nz)) for h in HEIGHTS):
            return True
        return sweep and bool(SWEEP.blocked(mesh, x, y, z, nx, nz, 0.0))
    except Exception:
        return False
