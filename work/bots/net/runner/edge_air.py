"""No walking off a ledge's edge inside a cell that straddles it (switch edge_air, FTB320).

Surge, B2 sweep card run-20261118-063907: bodies at 120 over the floor at 100 by (-958 to -895,
685 to 705), 20 over the surface and at the edge of the solid. A 2 m terrace edge runs there on a
diagonal; the grid's cells along it are 10 units wide and one height each, so a cell whose centre
is on the 120 top has half its footprint over the 100 floor. The step rule takes the cell's height
for every point in it, and the body walked out over the drop at 120. air_steps (FTB293) only
looks at a lower cell under the step; here the cell under the step is the 120 one.

refuses(): the step ends where the collision mesh has no floor within STEP of the cell's height h
but has floor more than STEP_UP under it (within DEEP; a ramp's side 0.8 m over the floor beside it is walked as before: refusing it kept a Frosty walker off the ramp at (226 to 292, 409)), and the body's own point has floor within
STEP of its height (a body already over the drop may step on, back to floor). With the step
refused, the wall slide runs along the edge. begin(): a refused step out over such a drop, when the
bot's path goes to the lower floor and the nav has a walkable cell on it there, is a drop move
(climb._start) down to it: climb.edge sees no drop inside one cell, so without it the body stood
at the edge until it came to the cell's side (Frosty's Revenge (411, 15, 1244), 5 s).
"""
STEP = 6.5            # the game's step (sweep.STEP)
STEP_UP = 12.0        # the runner's step up or down (levels.STEP_UP): a ramp's side over a floor less than this under it is not a drop
DEEP = 60.0           # a lower floor within this under the cell height makes the point a drop
PAST = 3.0            # a drop lands this far past the refused step, clear of the edge
_cache = {}


def _on():
    try:
        from brain import switches
        return switches.on("edge_air")
    except ImportError:
        return True


def _kind(mesh, x, y, z):
    """'floor' (a face within STEP of y), 'drop' (none, but one more than STEP_UP under, within DEEP), or 'none'."""
    key = (id(mesh), int(x // 1), int(z // 1), int(y // 1))
    k = _cache.get(key)
    if k is not None:
        return k
    if mesh.ground_y(x, z, y, reach=STEP, depth=2 * STEP) is not None:
        k = "floor"
    else:
        low = mesh.ground_y(x, z, y - STEP, reach=0.0, depth=DEEP)
        k = "drop" if low is not None and low < y - STEP_UP else "none"
    if len(_cache) > 400000:
        _cache.clear()
    _cache[key] = k
    return k


def refuses(nav, mesh, x, y, z, nx, h, nz):
    """True when a step from (x, y, z) to (nx, nz) at cell height h walks out over a drop."""
    if mesh is None or not _on() or not hasattr(mesh, "ground_y"):
        return False
    try:
        if _kind(mesh, nx, h, nz) != "drop":
            return False
        return _kind(mesh, x, y, z) == "floor"
    except Exception:
        return False


def begin(bot, now, nx, nz):
    """A refused step toward (nx, nz) out over a drop the path goes down: start the drop. True when started."""
    mesh = getattr(getattr(bot, "world", None), "mesh", None)
    nav = getattr(bot, "nav", None)
    if mesh is None or nav is None or not _on() or not hasattr(mesh, "ground_y"):
        return False
    try:
        from . import climb as CL
        x, y, z = bot.pos
        if _kind(mesh, nx, y, nz) != "drop" or _kind(mesh, x, y, z) != "floor":
            return False
        d = ((nx - x) ** 2 + (nz - z) ** 2) ** 0.5
        if d < 1e-6:
            return False
        tx, tz = nx + (nx - x) / d * PAST, nz + (nz - z) / d * PAST
        low = mesh.ground_y(tx, tz, y - STEP, reach=0.0, depth=DEEP)
        if low is None or y - low > CL.DROP_MAX:
            return False
        b = nav.node_at(tx, low, tz)
        if b is None or abs(nav.pos(b)[1] - low) > STEP or not CL._wants_level(bot, y, low):
            return False
        CL._start(bot, now, "drop", (tx, low, tz), CL.drop_seconds(y - low))
        try:
            bot.stat("edge_drop")
        except Exception:
            pass
        return True
    except (AttributeError, TypeError, IndexError, ValueError):
        return False
