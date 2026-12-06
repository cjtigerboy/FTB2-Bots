"""A body in the air off a spawn room's walked floor comes back down onto it (switch room_air, FTB340).

Tripwire, B3 card run-20261118-110756, bots 01 and 06: spawned in the oil-rig room, walked out
along nav/data/rooms.json (FTB234) over the steep slope east of the deck rail and down to the
low ground under the deck, and stood still 97 s and 86 s at (89 to 104, 10, 1566 to 1587). There
the mesh has no floor within two steps under the body (the deck at 71 over it, the sea at -27
under it), the room's own cell under it is empty and the nav has no cell there. room_floor.
back_to_floor (FTB290) gave the nearest walked cell, (100, 10, 1587) and (107, 12, 1572), but
exit_step refused every step toward it: a step lands on a walked cell or the nav's floor, never
in the air. The room walk resets the fail-safe's mark, so nothing moved the body.

step(): a body already in the air (no walked cell of its own under it, no mesh floor within two
steps under its feet, not on the nav's floor) may step toward the room walk's next place through
the air, its height eased toward that place's height. A step from the air is no worse than
staying in it, and the walk is back on its walked cells within REACH (FTB290's 10 units).
"""
STEP = 6.5           # the game's step (runner/sweep.py STEP)


def _on():
    try:
        from brain import switches
        return switches.on("room_air")
    except ImportError:
        return True


def _own_cell(rooms, x, z):
    for r in rooms:
        lx, lz = r.key(x, z)
        if 0 <= lx < r.width and 0 <= lz < r.rows and r.h[lz * r.width + lx] is not None:
            return True
    return False


def in_air(nav, rooms, mesh, x, y, z, nav_floor):
    """True when the body at (x, y, z) has no walked cell of its own, no mesh floor within two
    steps under its feet (or a step over them) and is not on the nav's floor."""
    if mesh is None or not rooms or _own_cell(rooms, x, z) or nav_floor(nav, x, y, z):
        return False
    try:
        return mesh.ground_y(x, z, y, reach=STEP, depth=2.0 * STEP) is None
    except Exception:
        return False


def step(nav, rooms, mesh, x, y, z, to, left, after, nav_floor):
    """Height for a step from the air toward `to` that gets closer, or None."""
    if not _on() or to is None or after >= left or not in_air(nav, rooms, mesh, x, y, z, nav_floor):
        return None
    return y + (to[1] - y) * min(1.0, max(0.0, left - after) / max(left, 1e-6))
