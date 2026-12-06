"""Offline route check: can a bot walk from spawns to objectives with the runner's own rules?

Dev tool. For each map it takes round-start spawns, respawn groups and named objective points of
every mode, picks pairs, plans with the brain's PathFollower and walks the plan with the runner's
step rule (runner/levels.py), wall slide and climb moves (runner/climb.py), at running speed,
on the nav as the runner uses it (mesh_paths applied).
A route counts when the walker gets within 4 m of the goal on the goal's floor in time (goals such
as the tents sit inside crates the bots must not walk into). The runner's fail-safe is stood in
for: a side step and a new plan after 1.5 s without 1 m of progress (on the ground and, with
goal_progress, along the path), a new plan after 4.5 s, and
the route is given up after 9 s (the runner drops the goal there).

Usage: python route_check.py [--routes 80] [--seed 1] [--off climb_moves,...] [--on sweep_steps,...] [map_id ...]
Prints one line per map and a total; --fails lists where the failed routes stopped, --list every
failed route.
"""
import argparse
import itertools
import math
import os
import random
import sys
import types

HERE = os.path.dirname(os.path.abspath(__file__))
NAV = os.path.abspath(os.path.join(HERE, ".."))
BOTS = os.path.abspath(os.path.join(HERE, "..", "..", "bots"))
for p in (NAV, BOTS, os.path.join(BOTS, "net")):
    if p not in sys.path:
        sys.path.insert(0, p)

from navmap import NavMap, list_maps            # noqa: E402
from brain_map import BrainMap                  # noqa: E402
from brain.interface import Vec3                # noqa: E402
from brain.navigation import PathFollower       # noqa: E402
from brain import switches                      # noqa: E402
from runner import levels as LEVELS             # noqa: E402
from runner import climb as CLIMB               # noqa: E402
from runner import floors as FLOORS             # noqa: E402
from runner import runs as RUNS                 # noqa: E402
from runner import slides as SLIDES             # noqa: E402
from runner import seams as SEAMS               # noqa: E402
from runner import links as LINKS               # noqa: E402
from runner import walls as WALLS               # noqa: E402
from runner import rooms as ROOMS               # noqa: E402
from runner import stalls as STALLS             # noqa: E402
from runner import tents as TENTS               # noqa: E402
from runner import sealed_rooms as SEALED       # noqa: E402
from runner import fill_cells as FILL           # noqa: E402

RUN_SPEED = 58.0        # units / s, the runner's forward speed
DT = 0.05
UNITS = 10.0
WATCH_M = 1.0           # the runner's fail-safe: under this much progress ...
WATCH_STAGES = (1.5, 4.5, 9.0)   # ... for this long: side step and plan again, plan again, give up
SIDE_S = 0.6            # a side step lasts 0.4 to 0.8 s in the runner


class _Link(object):
    def note(self, text):
        pass


class Walker(object):
    """The parts of the runner's bot that movement uses, without the network."""

    def __init__(self, nav, world, start, seed=1):
        self.nav = nav
        self.world = world
        self.pos = tuple(start)
        self.alive = True
        self.stick = (0, 0)
        self.speed = 0.0
        self.move = Vec3()
        self.wants_fire = False
        self.raised = False
        self.stuck_mark = None
        self.link = _Link()
        self.stats = {}
        self.brain = types.SimpleNamespace(nav=PathFollower(world, random.Random(seed)))
        self.rng = random.Random(seed * 7919 + 13)
        self.yaw = 0.0
        self.watch_stage = 0
        self.side = None            # (until, direction) while a side step owns the move
        self.gave_up = False

    def stat(self, key, n=1):
        self.stats[key] = self.stats.get(key, 0) + n

    def path_left(self):
        f = self.brain.nav
        if getattr(f, "goal", None) is None or not f.has_path():
            return None
        return f.remaining(Vec3(self.pos[0] / UNITS, self.pos[2] / UNITS, self.pos[1] / UNITS))

    def path_progress(self):
        """bot_runner.path_progress: the way left along the path has dropped by WATCH_M."""
        left0, restarted = getattr(self, "left_mark", (None, False))
        left = self.path_left()
        if left is None or left0 is None:
            return True
        if left > left0 + WATCH_M and not restarted:
            self.left_mark = (left, True)
            return False
        return left <= left0 - WATCH_M

    def watchdog(self, now):
        """The runner's staged fail-safe (bot_runner.watchdog), as far as one fixed goal allows:
        stage 1 a side step to the open side and a new plan, stage 2 a new plan (the runner
        picks another goal there), stage 3 the goal counts as unreachable."""
        mark = self.stuck_mark
        moved = mark is not None and math.hypot(self.pos[0] - mark[1], self.pos[2] - mark[2]) >= WATCH_M * UNITS
        if moved and switches.on("goal_progress") and not self.path_progress():
            moved = False                        # moving, but no shorter way to go (FTB158)
        if mark is None or moved:
            self.left_mark = (self.path_left(), False)
            self.stuck_mark = (now, self.pos[0], self.pos[2])
            self.watch_stage = 0
            return
        if self.watch_stage >= len(WATCH_STAGES) or now - mark[0] < WATCH_STAGES[self.watch_stage]:
            return
        self.watch_stage += 1
        self.stat("watchdog_%d" % self.watch_stage)
        self.brain.nav.clear()
        if self.watch_stage == 1:
            mesh = getattr(self.world, "mesh", None)
            x, y, z = self.pos
            best = None
            for sgn in self.rng.sample((1.0, -1.0), 2):
                a = self.yaw + sgn * math.pi / 2.0
                room = 0
                for d in (10.0, 20.0):
                    if LEVELS.step_height(self.nav, x, y, z, x + math.cos(a) * d, z + math.sin(a) * d, mesh) is None:
                        break
                    room += 1
                if room and (best is None or room > best[0]):
                    best = (room, a)
            self.side = (now + SIDE_S, best[1] if best is not None else self.yaw + math.pi)
        elif self.watch_stage == 3:
            self.gave_up = True

    def step(self, goal, now):
        """One integrate pass toward goal (brain Vec3). Returns False when there is nowhere to go."""
        if CLIMB.advance(self, now, DT):
            return True
        to = ROOMS.exit_point(self.nav, self.pos[0], self.pos[1], self.pos[2])
        if to is not None:                     # spawn_rooms, as the runner does: walk out of the room
            self.stat("room_steps")
            d = math.atan2(to[2] - self.pos[2], to[0] - self.pos[0])
            nx, nz = self.pos[0] + math.cos(d) * RUN_SPEED * DT, self.pos[2] + math.sin(d) * RUN_SPEED * DT
            ny = ROOMS.exit_step(self.nav, self.pos[0], self.pos[1], self.pos[2], to, nx, nz, getattr(self.world, "mesh", None))
            if ny is not None:
                self.pos = (nx, ny, nz)
            self.stuck_mark = None
            return True
        if switches.on("watchdog"):
            self.watchdog(now)
        me = Vec3(self.pos[0] / UNITS, self.pos[2] / UNITS, self.pos[1] / UNITS)
        f = self.brain.nav
        f.set_goal(goal, me, now)
        d = f.steer(me, now)
        if self.side is not None:
            if now < self.side[0]:
                d = Vec3(math.cos(self.side[1]), math.sin(self.side[1]), 0.0)
            else:
                self.side = None
        if d.x == 0.0 and d.y == 0.0:
            return f.has_path() or now < f.failed_until
        if self.side is None:
            self.yaw = math.atan2(d.y, d.x)
        nx, nz = self.pos[0] + d.x * RUN_SPEED * DT, self.pos[2] + d.y * RUN_SPEED * DT
        mesh = getattr(self.world, "mesh", None)
        ny = LEVELS.step_height(self.nav, self.pos[0], self.pos[1], self.pos[2], nx, nz, mesh)
        if ny is None and CLIMB.begin(self, now, nx, nz):
            return True
        if ny is not None:
            self.pos = (nx, ny, nz)
        else:
            slid = LEVELS.slide_step(self.nav, self.pos[0], self.pos[1], self.pos[2],
                                     nx - self.pos[0], nz - self.pos[2], mesh)
            if slid is not None:
                self.pos = slid
        return True


def walk_route(nav, world, a, b, seed=1, slack=2.5, extra=25.0):
    """(ok, seconds, walker). a and b are game positions."""
    na, nb = nav.nearest_node(*a), nav.nearest_node(*b)
    if na is None or nb is None:
        return None, 0.0, None
    a, b = nav.pos(na), nav.pos(nb)
    plan = nav.find_path(a, b)
    if plan is None:
        return None, 0.0, None
    limit = nav.path_length(plan) / RUN_SPEED * slack + extra
    w = Walker(nav, world, a, seed)
    goal = Vec3(b[0] / UNITS, b[2] / UNITS, b[1] / UNITS)
    now = 0.0
    while now < limit:
        now += DT
        w.step(goal, now)
        if w.gave_up:
            break
        if math.hypot(w.pos[0] - b[0], w.pos[2] - b[2]) <= 40.0 and abs(w.pos[1] - b[1]) <= 12.0 \
                and getattr(w, "climb", None) is None:
            return True, now, w
    return False, now, w


def route_points(nav):
    pts = []
    for mode in nav.modes():
        for side in (0, 1):
            for group in (0, 1, 2):
                sp = nav.spawns(mode, side=side, group=group)
                if sp:
                    pts.append((sp[0]["x"], sp[0]["y"], sp[0]["z"]))
        for p in nav.points(mode):
            pts.append((p["x"], p["y"], p["z"]))
    return list(dict.fromkeys((round(x), round(y), round(z)) for x, y, z in pts))


def check_map(map_id, routes=80, seed=1, match=False):
    for cache in ("_blocked", "_pocket", "_masked"):       # keyed by object id: start clean per map
        getattr(LEVELS, cache, {}).clear()
    nav = NavMap.load(map_id)
    world = BrainMap(nav, mode="DEM", vec3=Vec3)
    points = route_points(nav)
    cell = {p: nav.nearest_node(*p) for p in points}   # a point's height is its cell's, as the grid stored it
    pairs = list(itertools.permutations(points, 2))
    FLOORS.apply(nav)                                  # mesh_floors, as the runner does
    RUNS.apply(nav)                                    # mesh_runs, as the runner does
    SLIDES.apply(nav)                                  # slide_ledges, as the runner does
    SEAMS.apply(nav)                                   # wide_seams, as the runner does
    LINKS.apply(nav)                                   # link_climbs, as the runner does
    WALLS.apply(nav)                                   # wall_cuts, as the runner does
    STALLS.apply(nav)                                  # closed_stalls, as the runner does
    TENTS.apply(nav)                                   # closed_tents, as the runner does
    FILL.apply(nav)                                    # fill_cells (FTB306), as the runner does
    SEALED.apply(nav, "DEM")                           # sealed_rooms, as the runner does in Demolition
    if switches.on("mesh_paths") and hasattr(LEVELS, "mask_mesh_blocked"):
        LEVELS.mask_mesh_blocked(nav, world.mesh)      # as the runner does before its first path
    # FTB236, FTB237: a point inside a closed box or a tent (the node is in the crates) is
    # walked to and from the nearest cell the nav keeps, as a plan to it goes
    closed = [p for p in points if STALLS.closed(nav, *p) or TENTS.closed(nav, *p)]
    for p in closed:
        cell[p] = nav.nearest_node(*p)
    random.Random(seed).shuffle(pairs)
    # FTB231: a route starts and ends on the point's own cell at the height the nav now has for
    # it (Market Day: a spawn's cell was stored at 69, between the ground at 14 and a roof)
    spot = {p: (nav.pos(n) if n is not None else p) for p, n in cell.items()}
    pairs = [(spot[a], spot[b]) for a, b in pairs]
    res = {"closed": len(closed), "routes": 0, "ok": 0, "no_plan": 0, "climbs": 0, "fails": [], "stage1": 0, "seconds": 0.0, "metres": 0.0}
    clean = [bytes(g.walk) for g in nav.grids]
    for a, b in pairs[:routes]:
        if not match:
            # each route on the map as a match starts with it: what the fleet learns from refused
            # steps during a match (levels.REFUSED, cells taken out of the nav) is not carried over
            if hasattr(LEVELS, "reset_learned"):
                LEVELS.reset_learned()
            for g, w0 in zip(nav.grids, clean):
                if bytes(g.walk) != w0:
                    g.walk = bytearray(w0)
                    nav._comp = None
        ok, secs, w = walk_route(nav, world, a, b, seed)
        if ok is None:
            res["no_plan"] += 1
            res.setdefault("unplanned", []).append((a, b))
            continue
        res["routes"] += 1
        res["climbs"] += sum(v for k, v in w.stats.items() if k.startswith("climb_"))
        res["stage1"] += w.stats.get("watchdog_1", 0)
        if ok:
            res["ok"] += 1
            res["seconds"] += secs
            res["metres"] += nav.path_length(nav.find_path(nav.pos(nav.nearest_node(*a)),
                                                           nav.pos(nav.nearest_node(*b)))) / UNITS
        else:
            res["fails"].append((a, b, tuple(round(v) for v in w.pos)))
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("maps", nargs="*")
    ap.add_argument("--routes", type=int, default=80)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--off", default="", help="switches to turn off, comma separated")
    ap.add_argument("--on", default="", help="switches to turn on, comma separated")
    ap.add_argument("--fails", action="store_true")
    ap.add_argument("--list", action="store_true", help="every failed route: from, to, where it stopped")
    ap.add_argument("--match", action="store_true",
                    help="keep what the fleet learns from refused steps over all the routes, as one match does")
    a = ap.parse_args()
    switches.on("decks")
    for name in filter(None, a.off.split(",")):
        switches._values[name] = False
    for name in filter(None, a.on.split(",")):
        switches._values[name] = True
    total = [0, 0, 0, 0, 0.0, 0.0]
    for m in a.maps or [x["map_id"] for x in list_maps()]:
        r = check_map(m, a.routes, a.seed, a.match)
        total[0] += r["ok"]
        total[1] += r["routes"]
        total[2] += r["climbs"]
        total[3] += r["stage1"]
        total[4] += r["metres"]
        total[5] += r["seconds"]
        print("%-20s %3d of %3d routes walked, %3d climb moves, %3d fail-safe side steps, %.1f m/s, %d without a plan" % (
            m, r["ok"], r["routes"], r["climbs"], r["stage1"], r["metres"] / max(1e-6, r["seconds"]), r["no_plan"])
            + (", %d points in a closed box walked from the nearest cell" % r["closed"] if r.get("closed") else ""))
        if a.fails:
            stops = {}
            for _, _, at in r["fails"]:
                stops[at] = stops.get(at, 0) + 1
            for at, n in sorted(stops.items(), key=lambda t: -t[1])[:8]:
                print("      stopped %d x at %s" % (n, at))
        if a.list:
            for p, q, at in r["fails"]:
                print("      %s to %s stopped at %s" % (p, q, at))
            for p, q in r.get("unplanned", ()):
                print("      %s to %s no plan" % (p, q))
        sys.stdout.flush()
    print("%-20s %3d of %3d routes walked, %d climb moves, %d fail-safe side steps, %.1f m/s" % (
        "all", total[0], total[1], total[2], total[3], total[4] / max(1e-6, total[5])))


if __name__ == "__main__":
    main()
