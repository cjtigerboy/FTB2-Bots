"""A body on a floor the nav has a cell for is not sent back into a spawn room (switch room_level, FTB343).

room_floor.back_to_floor (FTB290) sends a body that is over a spawn room's walked cells, on no
walked cell within a step and on no walkable nav cell at its height, back down to the nearest
walked cell up to FALL (30) under it. It asks nav.node_at, which only gives walkable cells. On
Tripwire the deck at 71 over the oil-rig room at 55 has cells the game's grid marks not
walkable beside a rail's end ((-37, 1158) and (-37, 1168): the rail at x -34 runs through them),
and node_at gave the ground's cell at 10 there. A body that stepped onto the deck there (the
decks rule takes the step when the walkway carries on beyond it) was "off the walked floor":
exit_point gave the room cell 16 under it, exit_step refused every step toward it (the mesh's
floor there is the deck's), and the room walk reset the stuck watch on every pass, so no
fail-safe ever ran. Route check, Tripwire, (-6, 71, 1308) to (-46, 71, 1068), seed 1: stood at
(-41, 71, 1171) until the walk ended.

on_level(nav, x, y, z): a cell of any of the nav's grids at (x, z), walkable or not, has its
height within NEAR of y. back_to_floor leaves such a body to the plan and the fail-safes. The
room the FTB290 fix was made for has no cell at the body's height there (the deck's is 7 over it).
"""
NEAR = 3.5            # room_floor.NAV_NEAR


def _on():
    try:
        from brain import switches
        return switches.on("room_level")
    except ImportError:
        return True


def on_level(nav, x, y, z):
    """True when the nav has a cell (walkable or not) at (x, z) within NEAR of y."""
    if not _on():
        return False
    try:
        for g in nav.grids:
            lx, lz = g.local(x, z)
            if g.inside(lx, lz) and abs(g.h[lz * g.width + lx] - y) <= NEAR:
                return True
    except (AttributeError, TypeError, IndexError):
        return False
    return False
