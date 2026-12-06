"""Floors the nav grid holds at the wrong height (switch mesh_floors, FTB147).

A nav grid has one height for a cell. Where the ground passes under a rock arch, a gateway or a
deck the game's grid stores the top, with a rim of in-between heights round it. The game's own
path search never reads heights (its soldiers are carried by the collision mesh); ours does, so
a path there either climbs a cliff that is not there or does not exist. work/nav/tools/
build_floors.py finds those places in the mesh and lists them in work/nav/data/<map>.floors.json
as (node, height). apply() writes the heights into the nav and takes the "steep run" mark off
the cells and their neighbours, which was worked out from the old heights.

One call from bot_runner.mask_paths (apply_bot), for the runner's and the brain's nav.
"""
import json
import os

_lists = {}          # (map id, folder) -> ((node, height), ...) or None


def _on():
    try:
        from brain import switches
        return switches.on("mesh_floors")
    except ImportError:
        return True


def _data_dir():
    here = os.path.dirname(os.path.abspath(__file__))
    return os.path.normpath(os.path.join(here, "..", "..", "..", "nav", "data"))


def load(map_id, data_dir=None):
    """The (node, height) list of a map, or None when it has none or the file says not to use it."""
    key = (map_id, data_dir)
    if key not in _lists:
        cells = None
        try:
            with open(os.path.join(data_dir or _data_dir(), "%s.floors.json" % map_id)) as f:
                d = json.load(f)
            if d.get("format") == 1 and d.get("use"):
                c = d["cells"]
                cells = tuple((int(c[i]), float(c[i + 1])) for i in range(0, len(c) - 1, 2)) or None
        except (OSError, ValueError, KeyError, TypeError):
            cells = None
        _lists[key] = cells
    return _lists[key]


def write(nav, cells):
    """Writes (node, height) pairs into a nav object; returns how many cells changed."""
    n = 0
    for node, y in cells:
        try:
            g, lx, lz = nav._split(node)
        except Exception:
            continue
        o = lz * g.width + lx
        if not g.walk[o]:
            continue
        g.h[o] = y
        n += 1
        for name in ("run_x", "run_z"):
            run = getattr(g, name)
            if not isinstance(run, bytearray):
                run = bytearray(run)
                setattr(g, name, run)
            for dz in (-1, 0, 1):
                for dx in (-1, 0, 1):
                    if 0 <= lx + dx < g.width and 0 <= lz + dz < g.rows:
                        run[(lz + dz) * g.width + lx + dx] = 0
    if n:
        _relink(nav, {node for node, _ in cells})
        nav._comp = None                 # reach was worked out with the old heights
    return n


LEVEL = 6.5          # a link whose two ends are this close in height is a level join, not a ladder


def _relink(nav, nodes):
    """The links of re-heighted cells take the new height difference, and one that was a ladder
    only because the grid stored the wrong height (the foot of a ramp under its top) becomes a
    level join."""
    links = getattr(nav, "links", None)
    if not links:
        return
    for a in list(links):
        out = []
        for b, dy, vert in links[a]:
            if a in nodes or b in nodes:
                try:
                    dy = nav.pos(b)[1] - nav.pos(a)[1]
                except Exception:
                    out.append((b, dy, vert))
                    continue
                vert = bool(vert) and abs(dy) > LEVEL
            out.append((b, dy, vert))
        links[a] = out


def apply(nav, data_dir=None):
    """Writes the listed heights of the nav's map into it. Once per nav; returns how many cells changed."""
    if nav is None or not _on():
        return 0
    done = getattr(nav, "_floors_applied", None)
    if done is not None:
        return done
    cells = load(getattr(nav, "map_id", None), data_dir)
    n = write(nav, cells) if cells else 0
    try:
        nav._floors_applied = n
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
            bot.link.note("mesh_floors: %s" % e)
        except Exception:
            pass
