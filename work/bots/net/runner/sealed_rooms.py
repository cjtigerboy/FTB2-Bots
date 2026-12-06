"""Rooms of the nav the body never walks into are taken out (switch sealed_rooms).

work/nav/data/sealed.json lists, per map, the parts of the nav that only steps through a wall
join to the rest, none of which the step rule walks (or climbs) in, with the modes that have a
spawn in the part (work/nav/tools/build_sealed.py has the rule). Frosty's Revenge: the two door
buildings, (213 to 373, 978 to 1008) and (1133 to 1303, 938 to 968), 50 and 53 cells: the
planner went in through the south wall at (303, 968 to 978) and the body stood at it. The Free
for All and Target spawns in them walk out through one-sided walls; in Demolition nothing is in
them.

apply(nav, mode): the cells of every listed room without a spawn of `mode` (a nav key: DEM,
SUP, ...) stop being walkable, as closed_stalls does with its boxes, so a plan to a point in a
room goes to the nearest cell outside it. Once per nav; returns how many cells.
"""
import json
import os

from . import floors as FLOORS

_lists = {}          # (map id, folder) -> [{"cells": [...], "spawn_modes": [...]}], or None


def _on():
    try:
        from brain import switches
        return switches.on("sealed_rooms")
    except ImportError:
        return True


def _entry(map_id, data_dir=None):
    key = (map_id, data_dir)
    if key not in _lists:
        rooms = None
        try:
            with open(os.path.join(data_dir or FLOORS._data_dir(), "sealed.json")) as f:
                d = json.load(f)
            if d.get("format") == 1:
                rooms = [{"cells": [int(c) for c in r["cells"]], "spawn_modes": list(r.get("spawn_modes") or [])}
                         for r in d["maps"][map_id]["rooms"]]
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            rooms = None
        _lists[key] = rooms
    return _lists[key]


def apply(nav, mode="DEM", data_dir=None):
    """Takes the cells of the map's sealed rooms (without a spawn of mode) out of the nav."""
    if nav is None or not _on():
        return 0
    done = getattr(nav, "_sealed_applied", None)
    if done is not None:
        return done
    took = []
    for r in _entry(getattr(nav, "map_id", None), data_dir) or ():
        if mode in r["spawn_modes"]:
            continue
        for n in r["cells"]:
            try:
                g = nav._split(n)[0]
            except Exception:
                continue
            o = n - g.base
            if 0 <= o < g.size and g.walk[o]:
                if not isinstance(g.walk, bytearray):
                    g.walk = bytearray(g.walk)
                g.walk[o] = 0
                took.append(n)
    try:
        nav._sealed_applied = len(took)
        nav._sealed_cells = frozenset(took)
        nav._comp = None
    except AttributeError:
        pass
    return len(took)


def apply_bot(bot):
    """The runner's nav and the brain's nav of one bot, for the mode being played. Never raises."""
    try:
        mode = "DEM"
        try:
            from . import maps as MAPS
            mode = MAPS.NAV_KEYS.get(bot.match.current().mode, "DEM")
        except Exception:
            pass
        brain_nav = getattr(getattr(getattr(bot.world, "world", None), "_m", None), "nav", None)
        for nav in {id(x): x for x in (getattr(bot, "nav", None), brain_nav) if x is not None}.values():
            apply(nav, mode)
    except Exception as e:
        try:
            bot.link.note("sealed_rooms: %s" % e)
        except Exception:
            pass
