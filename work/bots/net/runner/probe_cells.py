"""Nav cells the live game says no body stands on leave with the mesh mask (switch probe_cells, FTB359).

The collision mesh we extracted lacks some of the game's collision. The live floor probe
(work/bots/plugin/floorprobe.py, FTB358) drops the host soldier from 2 m over sampled nav cells
and records where the game lets it land. On Market Day it pushed the soldier 2.2 m up out of an
object at (861, 5, 837) and set it on a top 1.1 m over (1281, 32, 147): our mesh holds nothing
over either cell, the nav calls both walkable, the mesh mask kept them, and bots could stand
inside. work/nav/tools/build_probe.py lists per map in work/nav/data/probe.json:

- solid: [grid, lx, lz]: every usable drop came to rest more than 7.5 over the cell, not at the
  drop height itself, with nothing in our mesh between a step over the cell and the landing.
- void: [grid, lx, lz]: every usable drop came to rest more than 7.5 under it.

cells(nav) gives those cells' nodes; levels.mask_mesh_blocked takes them out with the cells the
mesh fills, so a spawn or objective cut off by them keeps its corridor (FTB169) like any other.
"""
import json
import os

_data = {}           # data file path -> {map id: entry} or {}


def _on():
    try:
        from brain import switches
        return switches.on("probe_cells")
    except ImportError:
        return True


def _path(data_dir=None):
    here = os.path.dirname(os.path.abspath(__file__))
    return os.path.join(data_dir or os.path.normpath(os.path.join(here, "..", "..", "..", "nav", "data")), "probe.json")


def load(map_id, data_dir=None):
    """The map's entry, or None when it has none or is not used."""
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


def cells(nav, data_dir=None):
    """The walkable nodes of the map's solid and void cells (empty with the switch off)."""
    if nav is None or not _on():
        return set()
    try:
        e = load(getattr(nav, "map_id", None), data_dir)
        if not e:
            return set()
        out = set()
        for rec in list(e.get("solid", ())) + list(e.get("void", ())):
            try:
                g = nav.grids[int(rec[0])]
                lx, lz = int(rec[1]), int(rec[2])
            except (ValueError, TypeError, IndexError):
                continue
            if g.inside(lx, lz):
                o = lz * g.width + lx
                if g.walk[o]:
                    out.add(g.base + o)
        return out
    except Exception:
        return set()
