"""Floor the body walks that the nav grid has wrong or not at all (switch fill_cells, FTB306).

The game's grid stores one height per cell and leaves some floor out. On Thin Ice the ramp from
the floor at 28 up to the rooms at 34 (x 700 to 744, z 1240 to 1252) is stored at 53, the height
of nothing the mesh has there, so plans went up over it and back down, and a body that walked the
ramp anyway was turned back to the plan (route check, the SEAL side's spawn to its tent, stop at
(724, 27, 1246)). runner/floors.py (mesh_floors) puts right whole patches that make a new way
through; this file takes the rest from the body's own walk:

work/nav/tools/build_fill.py lists, per map in work/nav/data/fill.json:
- cells: [grid, lx, lz, height]: a walkable cell whose stored height has no collision floor
  within 6 of it, entered by the body (floor within a step, sweep clear both ways) from a cell
  whose height is right, within 4 cells; and holes, runs of up to 3 cells the grid left out
  between two kept cells that the body walks through both ways.
- climb: [grid, lx, lz, height] (FTB308, switch climb_heights): climb and floor-change cells stored
  more than 2 from every floor at their centre, put on the nearest one (Frosty's parapets).
- cuts: [grid, lx, lz, lx2, lz2]: joins the planner would now make to or from those cells that
  the body's sweep does not walk both ways (a fence beside the ramp).
- settle: [grid, lx, lz, height] (FTB319, switch over_floor): plain cells stored more than 3 over
  the floor at their centre and more than 1.5 over every floor in their footprint, put on the
  centre's floor (Siege (833, 1418) at 42.2 over 38.9); settle_cuts: the joins to them the sweep
  does not walk both ways.

apply() writes the heights (and makes the hole cells walkable), takes the steep-run marks off
them, gives the links of changed cells their new heights (as floors.py does) and closes the cuts
the way runner/walls.py closes its steps. One call from bot_runner.mask_paths (apply_bot), for
the runner's and the brain's nav, after closed_tents and before sealed_rooms and the mesh mask.
"""
import json
import os

from . import floors as FLOORS
from . import walls as WALLS

_data = {}           # data file path -> {map id: entry} or {}


def _on():
    try:
        from brain import switches
        return switches.on("fill_cells")
    except ImportError:
        return True


def _air_on():
    try:
        from brain import switches
        return switches.on("air_cells")
    except ImportError:
        return True


def _land_on():
    try:
        from brain import switches
        return switches.on("land_heights")
    except ImportError:
        return True


def _void_on():
    try:
        from brain import switches
        return switches.on("void_cells")
    except ImportError:
        return True


def _settle_on():
    try:
        from brain import switches
        return switches.on("over_floor")
    except Exception:
        return True


def _climb_on():
    try:
        from brain import switches
        return switches.on("climb_heights")
    except ImportError:
        return True


def _path(data_dir=None):
    here = os.path.dirname(os.path.abspath(__file__))
    return os.path.join(data_dir or os.path.normpath(os.path.join(here, "..", "..", "..", "nav", "data")), "fill.json")


def load(map_id, data_dir=None):
    """The map's entry {"cells": [...], "cuts": [...]}, or None when it has none or is not used."""
    p = _path(data_dir)
    if p not in _data:
        try:
            with open(p) as f:
                d = json.load(f)
            _data[p] = d.get("maps", {}) if d.get("format") == 1 else {}
        except (OSError, ValueError, AttributeError):
            _data[p] = {}
    e = _data[p].get(map_id)
    if not isinstance(e, dict) or not e.get("use"):
        return None
    return e


def write(nav, entry):
    """Writes an entry into a nav object; returns how many cells changed."""
    changed = set()
    plain = list(entry.get("cells", ()))
    if _settle_on():                             # FTB319: cells stored over their floor go onto it
        plain += list(entry.get("settle", ()))
    climb = list(entry.get("climb", ())) if _climb_on() else []
    if _land_on():
        climb += list(entry.get("land", ()))     # FTB317: landing cells on their floor
    for i, rec in enumerate(plain + list(climb)):
        mark = i < len(plain)                    # climb cells keep their steep-run marks
        try:
            gi, lx, lz, y = int(rec[0]), int(rec[1]), int(rec[2]), float(rec[3])
            g = nav.grids[gi]
        except (ValueError, TypeError, IndexError):
            continue
        if not g.inside(lx, lz):
            continue
        o = lz * g.width + lx
        for name in ("walk", "clear", "run_x", "run_z"):
            arr = getattr(g, name)
            if not isinstance(arr, bytearray):
                setattr(g, name, bytearray(arr))
        if not g.walk[o]:
            g.walk[o] = 1
            g.clear[o] = 1               # beside cells the grid left out: little room
        g.h[o] = y
        for dz in ((-1, 0, 1) if mark else ()):
            for dx in (-1, 0, 1):
                if g.inside(lx + dx, lz + dz):
                    g.run_x[(lz + dz) * g.width + lx + dx] = 0
                    g.run_z[(lz + dz) * g.width + lx + dx] = 0
        changed.add(g.base + o)
    gone = set()
    out_recs = list(entry.get("air", ())) if _air_on() else []
    if _void_on():
        out_recs += list(entry.get("void", ()))     # FTB316: cells over nothing
    if out_recs:
        for rec in out_recs:     # FTB307 air: over a lower floor; FTB316 void: over nothing
            try:
                gi, lx, lz = int(rec[0]), int(rec[1]), int(rec[2])
                g = nav.grids[gi]
            except (ValueError, TypeError, IndexError):
                continue
            if not g.inside(lx, lz):
                continue
            o = lz * g.width + lx
            if not isinstance(g.walk, bytearray):
                g.walk = bytearray(g.walk)
            if g.walk[o]:
                g.walk[o] = 0
                gone.add(g.base + o)
        links = getattr(nav, "links", None)
        if gone and links:                   # no link into or out of a cell taken out
            for a in list(links):
                if a in gone:
                    del links[a]
                else:
                    links[a] = [l for l in links[a] if l[0] not in gone]
        if gone:
            nav._comp = None
    if changed:
        FLOORS._relink(nav, changed)
        nav._comp = None
    cut = set()
    for rec in list(entry.get("cuts", ())) + (list(entry.get("settle_cuts", ())) if _settle_on() else []):
        try:
            g = nav.grids[int(rec[0])]
            a = g.base + int(rec[2]) * g.width + int(rec[1])
            b = g.base + int(rec[4]) * g.width + int(rec[3])
        except (ValueError, TypeError, IndexError):
            continue
        cut.add((a, b))
        cut.add((b, a))
    if cut:
        before = getattr(nav, "_wall_steps", None) or set()
        WALLS.close(nav, cut)
        nav._wall_steps = set(before) | cut
    return len(changed) + len(gone)


def apply(nav, data_dir=None):
    """Writes the map's list into the nav. Once per nav; returns how many cells changed."""
    if nav is None or not _on():
        return 0
    done = getattr(nav, "_fill_applied", None)
    if done is not None:
        return done
    entry = load(getattr(nav, "map_id", None), data_dir)
    n = write(nav, entry) if entry else 0
    try:
        nav._fill_applied = n
    except AttributeError:
        pass
    return n


def apply_bot(bot):
    """The runner's nav and the brain's nav of one bot. Never raises: map data must not stop a bot."""
    try:
        brain_nav = getattr(getattr(getattr(bot.world, "world", None), "_m", None), "nav", None)
        for nav in {id(x): x for x in (getattr(bot, "nav", None), brain_nav) if x is not None}.values():
            apply(nav)
    except Exception as e:
        try:
            bot.link.note("fill_cells: %s" % e)
        except Exception:
            pass
