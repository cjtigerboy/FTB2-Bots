"""Slides: ground a soldier comes down and cannot go up (switch slide_ledges, FTB146).

Two kinds, both listed per map in work/nav/data/slides.json:

"down": cells on a slope steeper than the game's walk limit (dynamics.rdr: 40 degrees). A player
slides down such ground and cannot walk up it. The grid's heights there differ by 0.6 to 1.2 m
from cell to cell, which the nav takes as a walkable step both ways. apply() closes every step
that enters a listed cell from a lower cell (more than RISE below): the planner's neighbours and
the smoothing's straight lines leave those steps out, on this nav object only. Steps down the
slope, along it and off it stay. Rockslide: the slope under the rock arch, x 1284 to 1330,
z 804 to 854, from the platform at 11 down to -27 toward the Mercenary side, 41 to 64 degrees.
Clayton, who plays the map: SEALs walk up the rock walkway, climb the little wall into the arch
and slide down; it cannot be climbed from the Mercenary side.

Marked ledges taller than the game's high climb (2.65 m; tall_steps, from the nav itself, no
list): the runner has no climb that tall and drops down them (climb.TALL_DROP), so the step up
is closed for the planner on every map. Bad Habit has two of 3.2 m.

"cells": a ledge the game marks with climb cells (kind 6) that cannot be climbed in a match.
Pairs of node and the collision mesh's ground height under the cell. apply() makes them plain
cells at those heights; the nav's own rules do the rest: a step of more than 1.2 m between plain
cells is taken only downward, as a drop, and the runner (runner/climb.py) drops there and has no
climb to start at the foot. No map lists one today: the wall east of the Rockslide arch, listed
here at first, is the little wall SEALs climb, and it is a climb again.

One call from bot_runner.mask_paths (apply_bot), for the runner's and the brain's nav, before
the mesh mask, whose own cuts wrap the same two functions on top of these.
"""
import json
import math
import os

from . import climb as CLIMB
from . import floors as FLOORS

PLAIN = 1            # the grid's open cell kind
RISE = 2.0           # a step into a slide cell from this far below it is a step up the slide
_lists = {}          # (map id, folder) -> {"cells": ((node, height), ...), "down": (node, ...)} or None


def _on():
    try:
        from brain import switches
        return switches.on("slide_ledges")
    except ImportError:
        return True


def _entry(map_id, data_dir=None):
    key = (map_id, data_dir)
    if key not in _lists:
        entry = None
        try:
            with open(os.path.join(data_dir or FLOORS._data_dir(), "slides.json")) as f:
                d = json.load(f)
            if d.get("format") == 1:
                m = d["maps"][map_id]
                c = m.get("cells") or ()
                entry = {"cells": tuple((int(c[i]), float(c[i + 1])) for i in range(0, len(c) - 1, 2)),
                         "down": tuple(int(n) for n in (m.get("down") or ()))}
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            entry = None
        _lists[key] = entry
    return _lists[key]


def load(map_id, data_dir=None):
    """The marked ledges of a map that are drops, as ((node, height), ...), or None."""
    e = _entry(map_id, data_dir)
    return e["cells"] if e else None


def down_cells(map_id, data_dir=None):
    """The cells of a map on ground too steep to walk up, as (node, ...), or None."""
    e = _entry(map_id, data_dir)
    return e["down"] if e else None


def closed_steps(nav, cells):
    """{(from node, to node)}: the steps that enter one of the cells from a neighbouring cell
    of its grid more than RISE below it."""
    closed = set()
    for b in cells:
        try:
            g, lx, lz = nav._split(b)
        except Exception:
            continue
        w = g.width
        if not g.walk[lz * w + lx]:
            continue
        yb = g.h[lz * w + lx]
        for dz in (-1, 0, 1):
            for dx in (-1, 0, 1):
                nx, nz = lx + dx, lz + dz
                if (dx or dz) and 0 <= nx < w and 0 <= nz < g.rows and g.walk[nz * w + nx] \
                        and g.h[nz * w + nx] < yb - RISE:
                    closed.add((g.base + nz * w + nx, b))
    return closed


def tall_steps(nav):
    """{(from node, to node)}: the steps up a marked ledge (a climb cell on either side) taller
    than the game's high climb. The runner has no climb that tall (climb.CLIMB_MAX) and drops
    down such a ledge; the nav joins the two cells both ways where they lie diagonally (its
    step limit there is 3.5 m). Bad Habit has two, 3.2 m, from a 1.5 to 2 m stack up to the
    upper floor at (333 to 343, 348 to 358) and (523 to 543, 418 to 428)."""
    closed = set()
    for g in nav.grids:
        w, h, kind, walk = g.width, g.h, g.kind, g.walk
        for o in range(g.size):
            if not walk[o]:
                continue
            a = g.base + o
            for b, _ in nav.neighbors(a, False, False):
                try:
                    gb, bx, bz = nav._split(b)
                except Exception:
                    continue
                if gb is not g:
                    continue
                ob = bz * w + bx
                if h[ob] - h[o] > CLIMB.CLIMB_MAX and CLIMB.CLIMB_KIND in (kind[o], kind[ob]):
                    closed.add((a, b))
    return closed


def _line_enters(nav, a, b, closed):
    """The cells a straight line from a to b steps through (as navmap._walk_line walks them)
    take a closed step."""
    g, ax, az = nav._split(a)
    _, bx, bz = nav._split(b)
    n = max(abs(bx - ax), abs(bz - az)) * 2
    px, pz = ax, az
    for i in range(1, n + 1):
        t = i / float(n)
        cx = int(math.floor(ax + 0.5 + (bx - ax) * t))
        cz = int(math.floor(az + 0.5 + (bz - az) * t))
        if cx == px and cz == pz:
            continue
        if (g.base + pz * g.width + px, g.base + cz * g.width + cx) in closed:
            return True
        px, pz = cx, cz
    return False


def _close(nav, closed):
    """The planner's neighbours and the smoothing's straight lines leave out the closed steps
    (on this nav object only)."""
    base_nb, base_wl = nav.neighbors, nav._walk_line

    def neighbors(node, use_ladders=True, allow_drops=True):
        return [(m, c) for m, c in base_nb(node, use_ladders, allow_drops) if (node, m) not in closed]

    def walk_line(a, b):
        return base_wl(a, b) and not _line_enters(nav, a, b, closed)

    nav.neighbors, nav._walk_line, nav._slide_steps = neighbors, walk_line, closed
    nav._comp = None


def apply(nav, data_dir=None):
    """Makes the listed ledge cells of the nav's map plain cells at their mesh height and closes
    the steps up the listed slope cells. Once per nav; returns how many cells it took up."""
    if nav is None or not _on():
        return 0
    done = getattr(nav, "_slides_applied", None)
    if done is not None:
        return done
    e = _entry(getattr(nav, "map_id", None), data_dir)
    n = 0
    if e and e["cells"]:
        cells = e["cells"]
        n = FLOORS.write(nav, cells)             # heights; steep run marks off; reach worked out again
        for node, _ in cells:
            try:
                g, lx, lz = nav._split(node)
            except Exception:
                continue
            o = lz * g.width + lx
            if g.walk[o] and g.kind[o] != PLAIN:
                if not isinstance(g.kind, bytearray):
                    g.kind = bytearray(g.kind)
                g.kind[o] = PLAIN
        nav._comp = None
    closed = tall_steps(nav)
    if e and e["down"]:
        slope = closed_steps(nav, e["down"])
        if slope:
            closed |= slope
            n += len(e["down"])
    if closed:
        _close(nav, closed)
    try:
        nav._slides_applied = n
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
            bot.link.note("slide_ledges: %s" % e)
        except Exception:
            pass
