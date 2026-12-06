"""Steep runs of the nav grid that the collision mesh does not carry (switch mesh_runs, FTB231).

work/nav marks a cell as part of a "steep run" when the grid's height changes by 0.8 m or more
on both sides of it along one axis, the same way (build_nav.py, flag bits 2 and 3), and the
planner then takes a step of up to 8 m between two cells of a run, as a climb (navmap.neighbors,
MAX_STEP_RUN). It was meant for ship ladders and steep stairs. What the grids hold instead is
the edge of every deck, container stack and upper floor that has cells on top and cells at its
foot: ground at 0.8 m, a deck cell at 6.9 m, the next one at 10.9 m, and the wall between them
is a run. On the 12 maps 1,068 such steps are in the data and the collision mesh carries 6 of
them (the top of three stairs). The planner sent bots up walls: on Tripwire they stood at the
foot of the container stack by the Mercenary spawn and at the deck over the east stair's
landing, up to 8 at a time, and planned the same way again.

work/nav/data/runs.json lists, per map, the cells whose run mark along x or along z is taken
off (work/nav/tools/build_runs.py makes it: a run step stays when the mesh's ground can be
followed from the lower cell to the upper one in pieces no higher than a step and ends at the
upper cell's height). apply() clears those marks on the nav object. The nav's own rules do the
rest: with no run, a step past the plain limit is taken only downward and only up to 3 m, as a
drop, and the top of a wall is not reached from its foot.

One call from bot_runner.mask_paths (apply_bot), for the runner's and the brain's nav, after the
floors (which re-height cells and take the marks off round them) and before the slides.
"""
import json
import os

from . import floors as FLOORS
from . import sweep as SWEEP

PIECES = 4           # pieces the 1 m between two cell centres is followed in
NEAR = 13.0          # the lower cell stands on a mesh floor this close to its grid height
_lists = {}          # (map id, folder) -> {"x": (node, ...), "z": (node, ...)} or None


def _on():
    try:
        from brain import switches
        return switches.on("mesh_runs")
    except ImportError:
        return True


def _entry(map_id, data_dir=None):
    key = (map_id, data_dir)
    if key not in _lists:
        entry = None
        try:
            with open(os.path.join(data_dir or FLOORS._data_dir(), "runs.json")) as f:
                d = json.load(f)
            if d.get("format") == 1:
                m = d["maps"][map_id]
                entry = {"x": tuple(int(n) for n in (m.get("x") or ())),
                         "z": tuple(int(n) for n in (m.get("z") or ()))}
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            entry = None
        _lists[key] = entry
    return _lists[key]


def apply(nav, data_dir=None):
    """Takes the listed run marks off the nav's cells. Once per nav; returns how many marks."""
    if nav is None or not _on():
        return 0
    done = getattr(nav, "_runs_applied", None)
    if done is not None:
        return done
    e = _entry(getattr(nav, "map_id", None), data_dir)
    n = take_off(nav, e) if e else 0
    try:
        nav._runs_applied = n
    except AttributeError:
        pass
    return n


def take_off(nav, marks):
    """Clears the run marks of the cells in marks ({"x": nodes, "z": nodes}); returns how many."""
    n = 0
    for name, nodes in (("run_x", marks["x"]), ("run_z", marks["z"])):
        for node in nodes:
            try:
                g, lx, lz = nav._split(node)
            except Exception:
                continue
            run = getattr(g, name)
            if not isinstance(run, bytearray):
                run = bytearray(run)
                setattr(g, name, run)
            o = lz * g.width + lx
            if run[o]:
                run[o] = 0
                n += 1
    if n:
        nav._comp = None                 # reach was worked out with the runs in
    return n


def apply_bot(bot):
    """The runner's nav and the brain's nav of one bot. Never raises: map data must not stop a bot."""
    try:
        brain_nav = getattr(getattr(getattr(bot.world, "world", None), "_m", None), "nav", None)
        for nav in {id(x): x for x in (getattr(bot, "nav", None), brain_nav) if x is not None}.values():
            apply(nav)
    except Exception as e:
        try:
            bot.link.note("mesh_runs: %s" % e)
        except Exception:
            pass


# ---- what the tools use (build_runs.py, build_floors.py) -------------------------------------

def carried(mesh, pa, pb):
    """The collision mesh carries a walk from the lower cell pa up to pb: its ground, followed
    from pa's floor in PIECES pieces, rises or falls by no more than a step a piece with the
    line over it free, and ends within a step of pb's grid height."""
    g = SWEEP.ground(mesh, pa[0], pa[1], pa[2], reach=NEAR)
    if g is None or abs(g - pa[1]) > NEAR:
        return False
    px, pz = pa[0], pa[2]
    for i in range(1, PIECES + 1):
        qx = pa[0] + (pb[0] - pa[0]) * i / PIECES
        qz = pa[2] + (pb[2] - pa[2]) * i / PIECES
        h = SWEEP.ground(mesh, qx, g, qz, reach=SWEEP.STEP)
        if h is None or g - h > NEAR:
            return False
        try:
            if not mesh.visible((px, g + SWEEP.LIFT, pz), (qx, max(g, h) + SWEEP.LIFT, qz), fences_block=True):
                return False
        except Exception:
            return False
        g, px, pz = h, qx, qz
    return abs(g - pb[1]) <= SWEEP.STEP


def run_steps(nav):
    """Every step the planner takes only because of a run mark: [(grid, low offset, high
    offset, axis)], axis "x" or "z". As navmap.neighbors reads it: straight, past the limit of
    the two cells' kinds, no more than MAX_STEP_RUN, a mark on either cell."""
    import navmap as NM
    out = []
    for g in nav.grids:
        w = g.width
        for o in range(g.size):
            if not g.walk[o]:
                continue
            lx, lz = o % w, o // w
            for axis, no, ok in (("x", o + 1, lx + 1 < w), ("z", o + w, lz + 1 < g.rows)):
                if not ok or not g.walk[no]:
                    continue
                run = g.run_x if axis == "x" else g.run_z
                if not (run[o] or run[no]):
                    continue
                dy = abs(g.h[no] - g.h[o])
                lim = NM.MAX_STEP_STEEP if (g.kind[o] in NM.STEEP_KINDS or g.kind[no] in NM.STEEP_KINDS) else NM.MAX_STEP
                if dy <= lim or dy > NM.MAX_STEP_RUN:
                    continue
                out.append((g, o, no, axis) if g.h[o] <= g.h[no] else (g, no, o, axis))
    return out


def false_marks(nav, mesh):
    """The run marks to take off: {"x": [node, ...], "z": [...]}, and how many run steps the
    mesh carries and does not. A cell keeps its mark along an axis when one carried step along
    that axis uses it."""
    keep, drop = {"x": set(), "z": set()}, {"x": set(), "z": set()}
    real = false = 0
    for g, lo, hi, axis in run_steps(nav):
        a, b = g.base + lo, g.base + hi
        if carried(mesh, nav.pos(a), nav.pos(b)):
            real += 1
            keep[axis].update((a, b))
        else:
            false += 1
            drop[axis].update((a, b))
    marks = {}
    for axis in ("x", "z"):
        name = "run_x" if axis == "x" else "run_z"
        marks[axis] = sorted(n for n in drop[axis] - keep[axis] if _marked(nav, n, name))
    return marks, real, false


def _marked(nav, node, name):
    g, lx, lz = nav._split(node)
    return bool(getattr(g, name)[lz * g.width + lx])
