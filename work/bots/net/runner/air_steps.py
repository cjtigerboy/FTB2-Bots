"""No walking off a ledge into the air (switch air_steps, FTB293).

Siege, sweep card run-20261117-173022: bot 09 stood 34 s from 17:33:39 at (610 to 616, 82, 959
to 979), watchdog 3 ("goal unreachable") and three brain resets there. It had walked east along
the walkway at 87 to 82 and off its end at (606, 952): the floor there is at 60, 22 lower. The
step rule's deck rule (levels.step_height, switch decks) keeps a body at its height where the
cell under it is on another level and the nav's floor at that height carries on within 8 m
ahead: that is meant for a walkway under a deck the nav has over it. Under the walkway's end the
cell is the one 22 below, and the walkway carries on further along, so the body walked on in the
air at 82, where every step but two was refused.

refuses(): the cell under the step's end is more than the runner's step (12) under the body
and the collision mesh has no floor there from a step (6.5) over the body to a step under it.
A deck over the body (the cell over it) and a floor the mesh has at the body's height (a
bridge the nav does not have) stay as before. With the step refused, the climb moves
(runner\\climb.py) take the drop down to the lower cell when the plan goes there.
"""
STEP = 6.5            # the game's step (sweep.STEP)
STEP_UP = 12.0        # the runner's step up or down (levels.STEP_UP)


def _on():
    try:
        from brain import switches
        return switches.on("air_steps")
    except ImportError:
        return True


def refuses(nav, mesh, nx, y, nz):
    """True when a step to (nx, nz) at height y would stand in the air over a lower cell."""
    if mesh is None or not _on():
        return False
    try:
        n = nav.node_at(nx, y, nz)
        if n is None or nav.pos(n)[1] > y - STEP_UP:
            return False
        return mesh.ground_y(nx, nz, y, reach=STEP, depth=STEP) is None
    except Exception:
        return False
