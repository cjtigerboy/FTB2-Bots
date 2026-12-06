"""No walking into a block's corner inside a map cell that the block straddles (switch edge_solid, FTB344).

The upward twin of edge_air (FTB320). The grid gives each 10-unit cell one height, and where a
block's edge runs on a slant through a cell stored at the lower floor, the step rule takes that
floor for the whole cell: a body walked into the part of the cell where the block stands and
was inside it, with no floor within a step of its feet and the block's top over its head. Route
check, Surge, (972, 80, 575) to (372, 10, 925), walker seed 2: the body stepped at 120 from
(838, 834) to (837, 836) into the corner of the 140 block whose edge runs from (840, 837) to
(870, 845), stood inside it, was side-stepped along inside it to (855, 840), and stayed there.

refuses(): the step ends where the collision mesh has no floor within STEP of the cell's height
h but has an upward face from STEP to HEAD over it (the body would be inside something), and the
body's own point has a floor within STEP of its height (a body already inside may step out).
Only a step that keeps the body's height (down at most LEVEL): Frosty's ramp, a step from its
foot down into its side is left to line_rise (FTB309), whose test needs the smoothed line out of
the side unwalked.
A low ceiling with floor under it (a deck, a doorway) is a floor and is not refused.
"""
from . import edge_air as EA

STEP = EA.STEP         # the game's step (sweep.STEP)
HEAD = 25.0            # a face this far over the cell's height is over the body's head, not around it
LEVEL = 1.0            # only a step that keeps the body's height (a step down into a ramp's side is line_rise's, FTB309)
_cache = {}


def _on():
    try:
        from brain import switches
        return switches.on("edge_solid")
    except ImportError:
        return True


def _inside(mesh, x, h, z):
    key = (id(mesh), int(x // 1), int(z // 1), int(h // 1))
    k = _cache.get(key)
    if k is None:
        k = EA._kind(mesh, x, h, z) == "none" and \
            mesh.ground_y(x, z, h + HEAD, reach=0.0, depth=HEAD - STEP) is not None
        if len(_cache) > 400000:
            _cache.clear()
        _cache[key] = k
    return k


def refuses(nav, mesh, x, y, z, nx, h, nz):
    """True when a step from (x, y, z) to (nx, nz) at cell height h walks into a solid block."""
    if mesh is None or not _on() or not hasattr(mesh, "ground_y"):
        return False
    try:
        return h >= y - LEVEL and _inside(mesh, nx, h, nz) and EA._kind(mesh, x, y, z) == "floor"
    except Exception:
        return False
