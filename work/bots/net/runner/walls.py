"""Planner steps through a wall (switch wall_cuts, FTB233).

The nav grid joins two neighbour cells whenever both are walkable and their heights are a step
apart. A wall thinner than a cell has walkable cells on both sides and none in it, so the
planner steps through it, and the smoothing's straight lines go through it as well. With the
body's step rule testing the cell ahead only (mesh_steps) a body went through too, at a corner
or where the wall crossed a cell's edge; with the step tested along the move (sweep_steps) the
body stops at the wall and the planner sends it the same way again. Frosty's Revenge, the
building at (1196 to 1240, 624 to 660): the plan out went from (1203, 628) to (1203, 618) across
the south wall (z 621.3 to 624.2, floor to roof) and the walker stood at (1199, 22, 626).

work/nav/data/walls.json lists, per map, the neighbour steps that the step test along the move
(runner/sweep.py, from one cell centre to the other, no reach past it) finds closed, either way
(a one-sided sheet of the mesh, a fence, is hit from one side only): something taller than a
step on the line is a wall, a fence or a crate side, never a ramp or a stair a body walks. work/nav/tools/build_walls.py makes it, on the nav as the runner has it before
the mask (floors, runs, slides, joins, links), and keeps a step open where it is the only way
between two parts of the nav (keep_ways). apply() leaves the listed steps out of the planner's
neighbours and the smoothing's straight lines, on the nav object.

One call from bot_runner.mask_paths (apply_bot), for the runner's and the brain's nav, after
the links and before the mesh mask.
"""
import json
import math
import os

from . import floors as FLOORS
from . import sweep as SWEEP

_lists = {}          # (map id, folder) -> frozenset of (node, node) both ways, or None


def _on():
    try:
        from brain import switches
        return switches.on("wall_cuts")
    except ImportError:
        return True


def _entry(map_id, data_dir=None):
    key = (map_id, data_dir)
    if key not in _lists:
        cut = None
        try:
            with open(os.path.join(data_dir or FLOORS._data_dir(), "walls.json")) as f:
                d = json.load(f)
            if d.get("format") == 1:
                flat = [int(n) for n in d["maps"][map_id]["steps"]]
                pairs = set()
                for a, b in zip(flat[0::2], flat[1::2]):
                    pairs.add((a, b))
                    pairs.add((b, a))
                cut = frozenset(pairs)
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            cut = None
        _lists[key] = cut
    return _lists[key]


def _line_enters(nav, a, b, cut):
    """The cells a straight line from a to b steps through (as navmap._walk_line walks them)
    take a listed step."""
    g, ax, az = nav._split(a)
    gb, bx, bz = nav._split(b)
    if gb is not g:
        return False
    n = max(abs(bx - ax), abs(bz - az)) * 2
    px, pz = ax, az
    for i in range(1, n + 1):
        t = i / float(n)
        cx = int(math.floor(ax + 0.5 + (bx - ax) * t))
        cz = int(math.floor(az + 0.5 + (bz - az) * t))
        if cx == px and cz == pz:
            continue
        if (g.base + pz * g.width + px, g.base + cz * g.width + cx) in cut:
            return True
        if cx != px and cz != pz:
            # a diagonal move: either corner path past a listed step counts (a wall along a cell edge)
            if (g.base + pz * g.width + px, g.base + pz * g.width + cx) in cut \
                    and (g.base + pz * g.width + px, g.base + cz * g.width + px) in cut:
                return True
        px, pz = cx, cz
    return False


def close(nav, cut):
    """The planner's neighbours and the smoothing's straight lines leave out the steps in cut
    ({(node, node)}, both ways), on this nav object."""
    base_nb, base_wl = nav.neighbors, nav._walk_line

    def neighbors(node, use_ladders=True, allow_drops=True):
        return [(m, c) for m, c in base_nb(node, use_ladders, allow_drops) if (node, m) not in cut]

    def walk_line(a, b):
        return base_wl(a, b) and not _line_enters(nav, a, b, cut)

    nav.neighbors, nav._walk_line, nav._wall_steps = neighbors, walk_line, cut
    nav._comp = None


def apply(nav, data_dir=None):
    """Closes the listed steps of the nav's map. Once per nav; returns how many steps (one way)."""
    if nav is None or not _on():
        return 0
    done = getattr(nav, "_walls_applied", None)
    if done is not None:
        return done
    cut = _entry(getattr(nav, "map_id", None), data_dir)
    moves = getattr(nav, "_link_moves", None)
    if cut and moves:
        cut = cut.difference(moves)      # a hand-made link is crossed by its move (FTB230, FTB232)
    n = 0
    if cut:
        close(nav, cut)
        n = len(cut)
    try:
        nav._walls_applied = n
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
            bot.link.note("wall_cuts: %s" % e)
        except Exception:
            pass


# ---- what the tool uses (build_walls.py) -------------------------------------------------------

def _labels(adj):
    """{node: strongly connected set number} of a directed graph (Kosaraju, iterative)."""
    order, seen = [], set()
    for s in adj:
        if s in seen:
            continue
        seen.add(s)
        stack = [(s, iter(adj[s]))]
        while stack:
            v, it = stack[-1]
            for w in it:
                if w not in seen and w in adj:
                    seen.add(w)
                    stack.append((w, iter(adj[w])))
                    break
            else:
                stack.pop()
                order.append(v)
    rev = {}
    for v, ws in adj.items():
        for w in ws:
            if w in adj:
                rev.setdefault(w, []).append(v)
    lab = {}
    for k, s in enumerate(reversed(order)):
        if s in lab:
            continue
        lab[s] = k
        st = [s]
        while st:
            v = st.pop()
            for w in rev.get(v, ()):
                if w not in lab:
                    lab[w] = k
                    st.append(w)
    return lab


def keep_ways(nav, steps):
    """The steps of `steps` ([(a, b)], both ways meant) whose closing leaves every two cells
    that reached each other still reaching each other: a step that is the only way between two
    parts of the nav stays open (a doorway the line test meets at its jamb, a spawn room). One
    step is given back per pair of parts cut apart, and the parts worked out again, until none
    is. Returns (closed steps, steps given back)."""
    adj0 = {}
    for g in nav.grids:
        for o in range(g.size):
            if g.walk[o]:
                n = g.base + o
                adj0[n] = [m for m, _ in nav.neighbors(n)]
    lab0 = _labels(adj0)
    closed = set(steps)
    back = []
    while True:
        cut = set()
        for a, b in closed:
            cut.add((a, b))
            cut.add((b, a))
        adj = {n: [m for m in ms if (n, m) not in cut] for n, ms in adj0.items()}
        lab = _labels(adj)
        pairs = {}
        for a, b in sorted(closed):
            if a in lab0 and b in lab0 and lab0[a] == lab0[b] and lab.get(a) != lab.get(b):
                pairs.setdefault(frozenset((lab.get(a), lab.get(b))), (a, b))
        if not pairs:
            return sorted(closed), back
        for s in pairs.values():
            closed.discard(s)
            back.append(s)


def wall_steps(nav, mesh):
    """Every neighbour step of one grid, no more than a step high and not a hand-made link,
    that the sweep finds closed from either cell centre to the other: [(a, b)] with a < b."""
    out = []
    moves = getattr(nav, "_link_moves", None) or {}
    for g in nav.grids:
        for o in range(g.size):
            if not g.walk[o]:
                continue
            a = g.base + o
            pa = nav.pos(a)
            for b, _ in nav.neighbors(a):
                if b <= a or nav._split(b)[0] is not g:
                    continue
                pb = nav.pos(b)
                if abs(pb[1] - pa[1]) > SWEEP.STEP or (a, b) in moves:
                    continue
                if SWEEP.blocked(mesh, pa[0], pa[1], pa[2], pb[0], pb[2], 0.0) \
                        or SWEEP.blocked(mesh, pb[0], pb[1], pb[2], pa[0], pa[2], 0.0):
                    out.append((a, b))
    return out
