"""A body walking out of a spawn room stays on the walked floor (switch room_floor, FTB290).

Tripwire, sweep card run-20261117-155446 (bot 05): spawned in the oil-rig room at (-177, 55, 1278),
the body walked out along nav/data/rooms.json (FTB234) and up the steep face at x 148 to 160,
z 1485 to 1516 (it rises about 8 units for every 2.5 across x). Where the mesh had no floor
within a step of the body, rooms.exit_step eased the height toward the next place, and Room.at
took a neighbour cell within a step: the body stood at 64 over a walked cell at about 48. There
it was on no walked cell (exit_point None) and on no floor of the nav (the deck's cell is 7 over
it); nothing moved it for 32 s, until the brain reset put it on the deck at (133, 71, 1518).

- cell_height(): the height of the walked cell under (x, z), for a step where the mesh has no
  floor within a step: up to a step over the body and down to DROP (two steps, a small fall)
  under it, FALL for a body off the walked floor (drop_for). exit_step takes it instead of a height in the air; the
  eased height stays only for a step onto the nav.
- back_to_floor(): a body over a room's walked cells, on no walked cell within a step of its
  height and on no floor of the nav, goes back to the nearest walked cell within REACH, from a
  step over it to FALL under it (a body on another floor stays the nav's). exit_point gives that
  cell when it finds no room cell.
"""
import math

STEP = 6.5           # the game's step (runner/sweep.py STEP)
DROP = 13.0          # a step from the walked floor goes down at most this far (two steps, a small fall)
FALL = 30.0          # a body off the walked floor comes down onto it from at most this far over it
REACH = 4            # walked cells this many lattice cells round the body are looked at (10 units)
FAR = 65535          # a cell with no walked way out (rooms.FAR)
NAV_NEAR = 3.5       # on the nav's floor: a walkable cell this close in height (rooms._nav_floor)


def _on():
    try:
        from brain import switches
        return switches.on("room_floor")
    except ImportError:
        return True


def _nav_floor(nav, x, y, z):
    try:
        n = nav.node_at(x, y, z)
        return n is not None and abs(nav.pos(n)[1] - y) <= NAV_NEAR
    except Exception:
        return False


def cell_height(rooms, x, y, z, drop=None):
    """The walked cell's own height under (x, z) when it is at most a step over y and at most
    `drop` (DROP, a small fall) under it, else None."""
    if not _on():
        return None
    drop = DROP if drop is None else drop
    for r in rooms:
        lx, lz = r.key(x, z)
        if 0 <= lx < r.width and 0 <= lz < r.rows:
            o = lz * r.width + lx
            h = r.h[o]
            if h is not None and r.out[o] < FAR and y - drop <= h <= y + STEP:
                return h
    return None


def drop_for(rooms, x, y, z):
    """How far a step from (x, y, z) may go down onto a walked cell: DROP from a walked cell, FALL
    from off the walked floor."""
    try:
        return DROP if any(r.at(x, y, z) is not None for r in rooms) else FALL
    except Exception:
        return DROP


def back_to_floor(nav, rooms, x, y, z):
    """(x, y, z) of the nearest walked cell to go back to, or None (switch off, the body on the
    nav's floor, or no walked cell near)."""
    if not _on() or _nav_floor(nav, x, y, z):
        return None
    from . import room_level
    if room_level.on_level(nav, x, y, z):
        return None                              # FTB343: on a floor the nav has a cell for (Tripwire's deck)
    best = None
    for r in rooms:
        lx, lz = r.key(x, z)
        for dz in range(-REACH, REACH + 1):
            for dx in range(-REACH, REACH + 1):
                cx, cz = lx + dx, lz + dz
                if not (0 <= cx < r.width and 0 <= cz < r.rows):
                    continue
                o = cz * r.width + cx
                h = r.h[o]
                if h is None or r.out[o] >= FAR or not y - FALL <= h <= y + STEP:
                    continue
                px, pz = r.centre(cx, cz)
                key = (math.hypot(px - x, pz - z), r.out[o])
                if best is None or key < best[0]:
                    best = (key, (px, h, pz))
    return best[1] if best is not None else None
