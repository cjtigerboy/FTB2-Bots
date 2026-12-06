"""Closed boxes a body cannot walk into (switch closed_stalls, FTB236).

Market Day, the SEAL tent (the Mercenaries' plant target, nav point seal_tent): a covered stall
over the crates east of the SEAL base's west spawns, x 667 to 735, z 1368 to 1400, floor 46. The
collision mesh closes it on every side from knee height (about 50) to its roof (70.6). Sight and
bullets pass between its posts (FTB217 open_stalls); a body does not (player report, 2026-11-16:
"stalls: shootable between posts"). Planters stand outside it at the crates (plant_at_target).
The nav grid has 18 walkable cells inside it. The mesh mask (FTB169) kept the tent node's own
cell (an objective keeps its cell), so the inside stayed joined to the floor outside. Bots got
inside: from the solid cells at its north-west corner (x 667 to 675, z 1362 to 1367) any step is
allowed (out of a cell no body can be in), and the wall slide took the body along the north wall
and into it (160 of 672 test walks from that corner). Sweep cards on 1eb79aa and 1e363a9: 17.6
and 26.5 s a run in the box, every Market Day run. The Mercenary tent (nav point terrorist_tent,
x 1206 to 1276, z 112 to 141, floor 32, 21 cells with the solid post cell at its east door) is
the same kind of closed room; its node sat in the main part of the nav.

Two parts:
- apply(): the walkable cells inside each box listed in work/nav/data/stalls.json are taken out
  of the nav (runner's and brain's), so no plan or goal goes in; the walks from the corner
  end outside. Once per nav object, before the mesh mask.
- closed(): the mesh mask keeps no cell for a spawn or objective point inside a box (levels.
  mask_mesh_blocked); a plan to the point goes to the nearest cell the nav keeps, outside.

Tried and left out: refusing a step out of clutter that brings the nearest wall closer. With
the cells out it stopped no walk into the tent the nav change did not, and it cost 3 of 960
routes elsewhere (one each on Cutoff, Siege and Tripwire) and added fail-safe side steps.
"""
import json
import os

from . import floors as FLOORS

_lists = {}          # (map id, folder) -> [box] or None


def _on():
    try:
        from brain import switches
        return switches.on("closed_stalls")
    except ImportError:
        return True


def _entry(map_id, data_dir=None):
    key = (map_id, data_dir)
    if key not in _lists:
        boxes = None
        try:
            with open(os.path.join(data_dir or FLOORS._data_dir(), "stalls.json")) as f:
                d = json.load(f)
            if d.get("format") == 1:
                boxes = [dict(name=b.get("name", "box"), x=tuple(map(float, b["x"])), y=tuple(map(float, b["y"])),
                              z=tuple(map(float, b["z"]))) for b in d["maps"][map_id]["boxes"]]
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            boxes = None
        _lists[key] = boxes
    return _lists[key]


def inside(box, x, y, z):
    return box["x"][0] <= x <= box["x"][1] and box["z"][0] <= z <= box["z"][1] and box["y"][0] <= y <= box["y"][1]


def closed(nav, x, y, z, data_dir=None):
    """True when (x, y, z) lies in one of the nav's map's closed boxes (switch on)."""
    if nav is None or not _on():
        return False
    return any(inside(b, x, y, z) for b in (_entry(getattr(nav, "map_id", None), data_dir) or ()))


def apply(nav, data_dir=None):
    """Takes the walkable cells inside the map's listed boxes out of the nav. Once per nav;
    returns how many cells."""
    if nav is None or not _on():
        return 0
    done = getattr(nav, "_stalls_applied", None)
    if done is not None:
        return done
    boxes = _entry(getattr(nav, "map_id", None), data_dir) or ()
    took = []
    for g in nav.grids:
        for o in range(g.size):
            if g.walk[o]:
                x, y, z = nav.pos(g.base + o)
                if any(inside(b, x, y, z) for b in boxes):
                    if not isinstance(g.walk, bytearray):
                        g.walk = bytearray(g.walk)
                    g.walk[o] = 0
                    took.append(g.base + o)
    try:
        nav._stalls_applied = len(took)
        nav._stall_cells = frozenset(took)
        nav._comp = None
    except AttributeError:
        pass
    return len(took)


def apply_bot(bot):
    """The runner's nav and the brain's nav of one bot. Never raises: map data must not stop a bot."""
    try:
        brain_nav = getattr(getattr(getattr(bot.world, "world", None), "_m", None), "nav", None)
        for nav in {id(x): x for x in (getattr(bot, "nav", None), brain_nav) if x is not None}.values():
            apply(nav)
    except Exception as e:
        try:
            bot.link.note("closed_stalls: %s" % e)
        except Exception:
            pass
