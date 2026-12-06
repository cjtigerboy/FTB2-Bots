"""Hand-made links: ways a player has that the nav's cells cannot carry (FTB230, switch link_climbs).

work/nav/data/links.json lists them per map. An entry joins two cells with a link and says how
the body crosses: "window" with the height of the sill ("top"): up to the sill, through the
opening, down on the far side (runner/climb.py does the move). "closed" lists the grid steps the
link replaces, as pairs of cell positions; the planner's neighbours and the smoothing's straight
lines leave them out, both ways, so the only way across is the link, at the opening itself.
A link may join two neighbour cells and close their own step: the planner keeps the step, the
straight lines and the body's walk leave it out, and the body crosses by the move.

Thin Ice, the house's second-story window on the SEAL side. The game's grid has two pairs of
climb cells there, at x 1174 and x 1184, and steps of 0.5 m between them: a path crossed the
wall anywhere in a 2 m band, at grid heights that run through the sill. The collision mesh has
the opening at x 1176 to 1190 (1.4 m wide, sill at 93, lintel at 117, the wall 0.4 m thick at
z 1053 to 1057). One link, from the roof cell in front of the opening to the room cell behind
it, and the four steps across the wall line closed.

Silent Canyon, the building at x -93 to -38, z 464 to 584 (FTB232, switch sill_windows). Its
three windows are climb cells of the game's grid: (-43, 469) and (-43, 479), (-43, 549) and
(-43, 559) in the east wall, (-83 to -63, 579) in the north wall. The grid has them 0.4 m over
the ground outside, a plain step, and the cells reach to the outer face of the wall, so they
hold the wall itself (a slab 0.2 m thick from floor to roof; the openings are 1.2 to 1.5 m wide
with the sill 1.1 m over the ground and the lintel 1.5 m over the sill). The body's clutter
test is not made for a climb cell, so a body walked in through the wall anywhere along a cell,
and the way back out was refused at the sill: a body that went in stood in the wall slab for
minutes. An entry may name the switch it comes with ("switch") and the place the body crosses
at ("through", x and z: the middle of the opening, on the wall's line), and step_closed() gives
the body's step rule the closed steps, so a body crosses such a wall by the move or not at all.

One call from bot_runner.mask_paths (apply_bot), for the runner's and the brain's nav, before
the mesh mask; step_closed() is asked by levels.step_height.
"""
import json
import os

from . import floors as FLOORS
from . import slides as SLIDES

LEVEL = 6.0          # a listed position names the walkable cell there within this height
_lists = {}          # (map id, folder) -> [entry, ...] or None


def _on(name="link_climbs"):
    try:
        from brain import switches
        return switches.on(name)
    except ImportError:
        return True


def load(map_id, data_dir=None):
    """The hand-made links of a map as a list of entries, or None."""
    key = (map_id, data_dir)
    if key not in _lists:
        out = None
        try:
            with open(os.path.join(data_dir or FLOORS._data_dir(), "links.json")) as f:
                d = json.load(f)
            if d.get("format") == 1:
                out = []
                for e in d["maps"][map_id]["links"]:
                    out.append({"from": tuple(float(v) for v in e["from"][:3]),
                                "to": tuple(float(v) for v in e["to"][:3]),
                                "kind": str(e.get("kind", "window")),
                                "top": float(e["top"]) if e.get("top") is not None else None,
                                "switch": str(e["switch"]) if e.get("switch") else None,
                                "through": tuple(float(v) for v in e["through"][:2]) if e.get("through") else None,
                                "closed": [tuple(float(v) for v in c[:6]) for c in e.get("closed", ())]})
        except (OSError, ValueError, KeyError, TypeError, AttributeError, IndexError):
            out = None
        _lists[key] = out
    return _lists[key]


def _cell(nav, p):
    n = nav.node_at(p[0], p[1], p[2])
    if n is None or abs(nav.pos(n)[1] - p[1]) > LEVEL:
        return None
    return n


def _close(nav, closed, moves=()):
    base_nb, base_wl = nav.neighbors, nav._walk_line
    cut = closed.difference(moves)       # FTB232: a link between two neighbour cells stays a planned step

    def neighbors(node, use_ladders=True, allow_drops=True):
        return [(m, c) for m, c in base_nb(node, use_ladders, allow_drops) if (node, m) not in cut]

    def walk_line(a, b):
        return base_wl(a, b) and not SLIDES._line_enters(nav, a, b, closed)

    nav.neighbors, nav._walk_line = neighbors, walk_line


def apply(nav, data_dir=None):
    """Adds the listed links of the nav's map and closes the steps they replace. Once per nav;
    returns how many links were added. An entry whose cells are not found is left out whole."""
    if nav is None or not _on():
        return 0
    done = getattr(nav, "_links_applied", None)
    if done is not None:
        return done
    n, moves, closed, through = 0, {}, set(), {}
    for e in load(getattr(nav, "map_id", None), data_dir) or ():
        if e.get("switch") and not _on(e["switch"]):
            continue                     # the entry comes with a switch of its own (FTB232)
        a, b = _cell(nav, e["from"]), _cell(nav, e["to"])
        cut = [(_cell(nav, c[:3]), _cell(nav, c[3:])) for c in e["closed"]]
        if a is None or b is None or a == b or any(p is None or q is None for p, q in cut):
            continue
        dy = nav.pos(b)[1] - nav.pos(a)[1]
        for p, q, d in ((a, b, dy), (b, a, -dy)):
            have = list(nav.links.get(p, ()))
            if not any(m == q for m, _, _ in have):
                have.append((q, d, False))
            nav.links[p] = have
            moves[(p, q)] = (e["kind"], e["top"])
            if e.get("through"):
                through[(p, q)] = e["through"]
        for p, q in cut:
            closed.add((p, q))
            closed.add((q, p))
        n += 1
    if n:
        if closed:
            _close(nav, closed, moves)
        nav._link_moves, nav._link_closed, nav._link_through = moves, closed, through
        nav._comp = None
    try:
        nav._links_applied = n
        nav._ledge_links = None          # climb.py lists the ledges at links again
    except AttributeError:
        pass
    return n


def step_closed(nav, x, y, z, nx, nz):
    """sill_windows (FTB232). The step from (x, y, z) to (nx, nz) crosses a grid step a link
    closes: the body does not walk it either way (the planner already leaves it out)."""
    closed = getattr(nav, "_link_closed", None)
    if not closed or not _on("sill_windows"):
        return False
    try:
        a, b = nav.node_at(x, y, z), nav.node_at(nx, y, nz)
    except Exception:
        return False
    return a != b and (a, b) in closed


def apply_bot(bot):
    """The runner's nav and the brain's nav of one bot. Never raises: map data must not stop a bot."""
    try:
        brain_nav = getattr(getattr(getattr(bot.world, "world", None), "_m", None), "nav", None)
        for nav in {id(x): x for x in (getattr(bot, "nav", None), brain_nav) if x is not None}.values():
            apply(nav)
    except Exception as e:
        try:
            bot.link.note("link_climbs: %s" % e)
        except Exception:
            pass
