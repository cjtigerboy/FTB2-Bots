"""The inside of a base's tent is out of the nav (switch closed_tents, FTB237).

Every Demolition base has a tent with its crates in the map's solid geometry (runner/targets.py).
On 20 of the 24 tents of the 12 maps the nav grid still has walkable cells inside it, and they are
joined to the floor outside only because the mesh mask (FTB169) keeps the tent node's own cell
(an objective keeps its cell) and gives back a corridor of filled cells through the crates to
reach it. Bots planned into the tent and stood in the crates: Market Day (FTB236), Rockslide
(sweep card run-20261117-112128: a SEAL defender 34 s at (1581, 1400), just inside its own tent's
crate wall).

work/nav/tools/build_tents.py finds, per map, the cells inside each tent that are joined only that
way (they leave the main two-way part when no point inside the tent keeps a cell) and lists them
in work/nav/data/tents.json, with a judge: a map's list is used only when the plant stand points
are unchanged, its route check walks no fewer routes, and no defender cover spot, tent node or
plant spot ends up on a cell no body can be in or off the main part.

- apply(): the listed cells come out of the nav (runner's and brain's), before the mesh mask.
- closed(): a spawn or objective point on a listed cell keeps no cell of its own in the mesh mask
  (levels.mask_mesh_blocked), so a plan to it goes to the nearest cell the nav keeps.
"""
import json
import os

from . import floors as FLOORS

NEAR_XZ = 5.0        # a point is on a listed cell within half a cell across ...
NEAR_Y = 12.0        # ... and this much up or down
_lists = {}          # (map id, folder) -> ((x, y, z), ...) or None


def _on():
    try:
        from brain import switches
        return switches.on("closed_tents")
    except ImportError:
        return True


def load(map_id, data_dir=None):
    """The listed cell centres of a map, or None when it has none or the judge left it out."""
    key = (map_id, data_dir)
    if key not in _lists:
        cells = None
        try:
            with open(os.path.join(data_dir or FLOORS._data_dir(), "tents.json")) as f:
                d = json.load(f)
            e = d["maps"][map_id]
            if d.get("format") == 1 and e.get("use"):
                cells = tuple((float(c[0]), float(c[1]), float(c[2])) for c in e["cells"])
        except (OSError, ValueError, KeyError, TypeError, IndexError, AttributeError):
            cells = None
        _lists[key] = cells
    return _lists[key]


def closed(nav, x, y, z, data_dir=None):
    """True when (x, y, z) lies on one of the map's listed tent cells (switch on)."""
    if nav is None or not _on():
        return False
    for cx, cy, cz in load(getattr(nav, "map_id", None), data_dir) or ():
        if abs(x - cx) <= NEAR_XZ and abs(z - cz) <= NEAR_XZ and abs(y - cy) <= NEAR_Y:
            return True
    return False


def apply(nav, data_dir=None):
    """Takes the map's listed tent cells out of the nav. Once per nav; returns how many."""
    if nav is None or not _on():
        return 0
    done = getattr(nav, "_tents_applied", None)
    if done is not None:
        return done
    took = []
    for cx, cy, cz in load(getattr(nav, "map_id", None), data_dir) or ():
        n = nav.node_at(cx, cy, cz)
        if n is None:
            continue
        x, y, z = nav.pos(n)
        if abs(x - cx) > 0.5 or abs(z - cz) > 0.5 or abs(y - cy) > 0.5:
            continue                                 # the grid has changed under the list
        for g in nav.grids:
            if g.base <= n < g.base + g.size:
                if g.walk[n - g.base]:
                    if not isinstance(g.walk, bytearray):
                        g.walk = bytearray(g.walk)
                    g.walk[n - g.base] = 0
                    took.append(n)
                break
    try:
        nav._tents_applied = len(took)
        nav._tent_cells = frozenset(took)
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
            bot.link.note("closed_tents: %s" % e)
        except Exception:
            pass
