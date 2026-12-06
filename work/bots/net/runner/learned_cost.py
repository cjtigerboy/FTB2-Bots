"""Doubtful spots cost more to plan through; nothing leaves the nav (switch learned_cost, FTB284).

Player report, 2026-11-17: bots look lost or keep changing their minds where they get stuck. The
reference mod weights doubtful cells x1.1 in its path cost instead of removing them; FTB166's
removal of learned cells broke routes (Rockslide: 256 of 1,190 spawn/objective pairs).

Two sources of doubt, both per CELL_U game-unit square (2 m, as manager/stats.py counts them):
  - learned from runs: brain/data/learned/<map>.json, written by rig/learn_cells.py from many
    runs' stuck seconds and fail-safe stages. A spot that stuck bots in two runs or more is
    doubtful: x1.1, plus 0.1 a further run, at most MAX_W.
  - learned in the match: a fail-safe stage 2 or more (another goal, unreachable, reset) adds
    STAGE_W at the bot's cell for every nav of the map, a reset move RESET_W; at most MAX_W.

A step into a doubtful cell costs its weight times as much (weights >= 1, so the planner's
estimate stays below the true cost). A smoothing line that crosses a cell of LINE_W or more,
other than the cells of its two ends, is refused, so the string pulling does not cut back
across the spot the plan went round. Components, plan starts and the cells themselves are
unchanged.
"""
import json
import math
import os

CELL_U = 20.0          # game units: 2 m cells, as manager/stats.py
MAX_W = 1.5            # no spot costs more than this
STAGE_W = 0.1          # a fail-safe stage 2+ this match adds this at the bot's cell
RESET_W = 0.2          # a reset move adds this
LINE_W = 1.2           # smoothing lines do not cross a cell this doubtful
DATA_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
                        "brain", "data", "learned")

FILE_W = {}            # map id -> {(cx, cz): weight} from the learned file (loaded once)
MATCH_W = {}           # map id -> {(cx, cz): added weight} learned this match
NAVS = {}              # map id -> navs wrapped (held weakly)


def _on():
    try:
        from brain import switches
        return switches.on("learned_cost")
    except ImportError:
        return True


def cell(x, z):
    return (int(math.floor(x / CELL_U)), int(math.floor(z / CELL_U)))


def reset_match():
    """A new match (or a test): forget what this match learned; the file stays."""
    MATCH_W.clear()
    for ws in NAVS.values():
        for nav in list(ws):
            _refresh(nav)


def load_file(mid, data_dir=None):
    if mid in FILE_W:
        return FILE_W[mid]
    got = {}
    try:
        with open(os.path.join(data_dir or DATA_DIR, "%s.json" % mid)) as f:
            data = json.load(f)
        for k, w in data.get("weights", {}).items():
            cx, cz = (int(v) for v in k.split(","))
            got[(cx, cz)] = max(1.0, min(MAX_W, float(w)))
    except (OSError, ValueError, KeyError, TypeError):
        got = {}
    FILE_W[mid] = got
    return got


def weight(mid, key):
    w = FILE_W.get(mid, {}).get(key, 1.0) + MATCH_W.get(mid, {}).get(key, 0.0)
    return min(MAX_W, w)


def _cells_of(nav):
    """(cx, cz) -> nodes of that cell, built once per nav."""
    got = getattr(nav, "_lc_cells", None)
    if got is None:
        got = {}
        for g in nav.grids:
            for o in range(g.size):
                if g.walk[o]:
                    x, _, z = nav.pos(g.base + o)
                    got.setdefault(cell(x, z), []).append(g.base + o)
        nav._lc_cells = got
    return got


def _refresh(nav):
    """Node weights from the cell weights; the kept neighbour lists are dropped (FTB213 keeps
    them until the component table changes, and a weight change does not change it)."""
    mid = getattr(nav, "map_id", None)
    cells = _cells_of(nav)
    keys = set(FILE_W.get(mid, {})) | set(MATCH_W.get(mid, {}))
    nw = {}
    for k in keys:
        w = weight(mid, k)
        if w > 1.0:
            for n in cells.get(k, ()):
                nw[n] = w
    nav._lc_nodes = nw
    for st in getattr(nav, "_nb_kept", ()):
        st["lists"].clear()


def apply(nav, data_dir=None):
    """Wrap nav.neighbors and nav._walk_line once (on top of the cuts and lines under them)."""
    if not _on() or nav is None or getattr(nav, "_lc_on", False):
        return
    mid = getattr(nav, "map_id", None)
    if mid is None:
        return
    nav._lc_on = True
    load_file(mid, data_dir)
    import weakref
    NAVS.setdefault(mid, weakref.WeakSet()).add(nav)
    _refresh(nav)
    inner_nb, inner_wl = nav.neighbors, nav._walk_line

    def neighbors(node, use_ladders=True, allow_drops=True):
        out = inner_nb(node, use_ladders, allow_drops)
        nw = nav._lc_nodes
        if not nw:
            return out
        return [(m, c * nw[m]) if m in nw else (m, c) for m, c in out]

    def walk_line(a, b):
        if not inner_wl(a, b):
            return False
        return not _line_doubtful(nav, mid, a, b)

    nav.neighbors, nav._walk_line = neighbors, walk_line


def _line_doubtful(nav, mid, a, b):
    if not nav._lc_nodes:
        return False
    ax, _, az = nav.pos(a)
    bx, _, bz = nav.pos(b)
    ends = {cell(ax, az), cell(bx, bz)}
    n = max(1, int(math.hypot(bx - ax, bz - az) / (CELL_U / 2.0)))
    for i in range(1, n):
        t = i / float(n)
        k = cell(ax + (bx - ax) * t, az + (bz - az) * t)
        if k not in ends and weight(mid, k) >= LINE_W:
            return True
    return False


def note(nav, x, z, amount):
    """In the match: a bot met trouble at (x, z); every nav of the map learns it."""
    if not _on() or nav is None:
        return
    mid = getattr(nav, "map_id", None)
    if mid is None:
        return
    k = cell(x, z)
    got = MATCH_W.setdefault(mid, {})
    got[k] = min(MAX_W - 1.0, got.get(k, 0.0) + amount)
    for nv in list(NAVS.get(mid, ())) or [nav]:
        if getattr(nv, "_lc_on", False):
            _refresh(nv)
