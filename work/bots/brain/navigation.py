"""Walking a path the way a person does.

Asks MapQuery for a path, then steers along it with a little slop: waypoints
are nudged off the exact line, corners are cut early, and when the bot stops
making progress it sidesteps and plans again instead of grinding on a wall.
"""
import math
from typing import List, Optional

from .interface import Vec3


class PathFollower:
    REPLAN_SECONDS = 2.5
    REACH = 0.9

    def __init__(self, map_query, rng):
        self.map = map_query
        self.rng = rng
        self.goal: Optional[Vec3] = None
        self.path: List[Vec3] = []
        self.index = 0
        self.planned_at = -100.0
        self.failed_until = -100.0
        self._probe_pos: Optional[Vec3] = None
        self._probe_time = 0.0
        self._sidestep_until = -1.0
        self._sidestep = Vec3()

    def clear(self):
        self.goal = None
        self.path = []
        self.index = 0

    LOOK_AHEAD = 2.5      # steady_steer: aim this far along the path when the way there is clear
    REACH_STEADY = 1.2
    TAIL_M = 3.0          # steady_steer: a goal that moved less than this keeps the path, new tail
    REPLAN_MIN_S = 1.0    # steady_steer: at most one re-plan a second for the same goal
    SHORTER = 0.85        # steady_steer: a timed re-plan replaces the path only if this much shorter
    FAILED_BACKOFF_S = 3.0  # FTB172: a goal with no path is not planned again for this long
    REPLAN_CALM_S = 15.0  # FTB176: timed re-plan for an unchanged goal while the bot is on its path
    OFF_PATH_M = 3.0      # FTB176: further than this from the leg being walked counts as off the path

    CALM_MOVE_M = 2.5     # FTB176: metres made good in a REPLAN_SECONDS window to count as walking

    def _progressing(self, pos, now):
        """True when the bot covered CALM_MOVE_M or more in the last full REPLAN_SECONDS window."""
        t0 = getattr(self, "_calm_t", None)
        if t0 is None or now < t0:
            self._calm_t, self._calm_pos, self._calm_ok = now, pos, False
            return False
        if now - t0 >= self.REPLAN_SECONDS:
            self._calm_ok = pos.dist2d(self._calm_pos) >= self.CALM_MOVE_M
            self._calm_t, self._calm_pos = now, pos
        return self._calm_ok

    def _off_path(self, pos):
        """True when pos is more than OFF_PATH_M (2D) from the leg of the path being walked
        (the leg into the next waypoint or the one out of it)."""
        if not self.path or self.index >= len(self.path):
            return True
        i = self.index
        pts = [self.path[i - 1] if i > 0 else getattr(self, "_start", None), self.path[i],
               self.path[i + 1] if i + 1 < len(self.path) else None]
        best = None
        for a, b in zip(pts, pts[1:]):
            if a is None or b is None:
                continue
            ux, uy = b.x - a.x, b.y - a.y
            n = ux * ux + uy * uy
            t = 0.0 if n <= 1e-9 else max(0.0, min(1.0, ((pos.x - a.x) * ux + (pos.y - a.y) * uy) / n))
            d = math.hypot(pos.x - (a.x + ux * t), pos.y - (a.y + uy * t))
            best = d if best is None else min(best, d)
        if best is None:
            best = pos.dist2d(self.path[i])
        return best > self.OFF_PATH_M

    def set_goal(self, goal, pos, now, force=False):
        """Aim for `goal`. Replans when the goal has moved, on a timer, or when forced."""
        from . import switches
        if switches.on("steady_steer"):
            return self._set_goal_steady(goal, pos, now, force)
        moved = self.goal is None or self.goal.dist2d(goal) > 2.5
        stale = now - self.planned_at > self.REPLAN_SECONDS and self.goal is not None \
            and self.goal.dist2d(goal) > 0.5
        if not (moved or stale or force or not self.path):
            return
        if now < self.failed_until and not force and not moved:
            return
        self.goal = goal
        self.planned_at = now
        path = self.map.find_path(pos, goal)
        if not path:
            self.path = []
            self.failed_until = now + 1.5
            return
        self.path = [self._nudge(p, last=(i == len(path) - 1)) for i, p in enumerate(path)]
        from . import aim_floor
        self.path = aim_floor.keep(self.map, path, self.path)            # FTB309: no wobble off a ramp's side
        self.index = 0
        self._probe_pos, self._probe_time = pos, now

    def _set_goal_steady(self, goal, pos, now, force):
        """steady_steer: forward-only progress, nudges chosen once per path, a goal that moved a
        little keeps the path with a new tail, a timed re-plan only takes a clearly shorter path,
        and no more than one re-plan a second for the same goal."""
        if self.goal is None or not self.path or force:
            return self._plan(goal, pos, now)
        moved = self.goal.dist2d(goal)
        if moved > self.TAIL_M:
            return self._plan(goal, pos, now)
        if moved > 0.5 and self.has_path():
            last = self.path[-2] if len(self.path) > 1 and self.index < len(self.path) - 1 else pos
            if self.map.line_of_sight(_chest(last), _chest(goal)):
                self.path[-1] = goal                # same path, new tail
                self.goal = goal
                return
        step = getattr(self.map, "detour_step", None)
        if step is not None and self.has_path():
            route = step(pos, goal)                 # FTB225: a detour comes in over the next two ticks
            if route:
                self.path = [self._nudge(p, last=(i == len(route) - 1)) for i, p in enumerate(route)]
                self.index = 0
                self._start = pos
                return
        from . import switches
        every = max(self.REPLAN_MIN_S, self.REPLAN_SECONDS)
        finder = self.map.find_path
        if switches.on("calm_replans") and self.has_path():
            # FTB176: the timed re-plan for an unchanged goal ran every 2.5 s for every moving bot
            # (about 100 plans in 4 minutes, up to three searches each with a detour) and its
            # result was nearly always thrown away. Walking on its path it now comes every
            # REPLAN_CALM_S; off the path (pushed or slid away) or not getting on (under 1 m/s over
            # the last 2.5 s) at the old rate, so a bot whose plan is not working is treated as
            # before. It looks for the direct way only.
            if self._progressing(pos, now) and not self._off_path(pos):
                every = self.REPLAN_CALM_S
            finder = getattr(self.map, "direct_path", None) or finder
        if now - self.planned_at < every and self.has_path():
            return
        if now < self.failed_until and self.has_path():
            return
        old_left = self.remaining(pos) if self.has_path() else None
        path = finder(pos, goal)
        self.planned_at = now
        if not path:
            if not self.has_path():
                self.path = []
                self.failed_until = now + 1.5
            return
        new_len = sum(a.dist2d(b) for a, b in zip([pos] + list(path), list(path)))
        if old_left is not None and moved <= 0.5 and new_len > old_left * self.SHORTER:
            return                                  # keep the current path
        self.goal = goal
        self.path = [self._nudge(p, last=(i == len(path) - 1)) for i, p in enumerate(path)]
        from . import aim_floor
        self.path = aim_floor.keep(self.map, path, self.path)            # FTB309: no wobble off a ramp's side
        self.index = 0
        self._start = pos

    def _plan(self, goal, pos, now):
        if now - self.planned_at < self.REPLAN_MIN_S and self.goal is not None and self.goal.dist2d(goal) <= 0.5 \
                and self.has_path():
            return
        failed = getattr(self, "_failed_goal", None)
        if failed is not None and now < self.failed_until and failed.dist2d(goal) <= 0.5:
            return                                  # FTB172: no path a moment ago: back off
        self.goal = goal
        self.planned_at = now
        path = self.map.find_path(pos, goal)
        if not path:
            self.path = []
            self.failed_until = now + self.FAILED_BACKOFF_S
            self._failed_goal = goal
            return
        self._failed_goal = None
        self.path = [self._nudge(p, last=(i == len(path) - 1)) for i, p in enumerate(path)]
        from . import aim_floor
        self.path = aim_floor.keep(self.map, path, self.path)            # FTB309: no wobble off a ramp's side
        self.index = 0
        self._start = pos

    def _steer_steady(self, pos, now):
        from . import aim_floor
        """Forward-only waypoints (reached within REACH_STEADY or past the plane through the
        waypoint across the path) and a look-ahead aim LOOK_AHEAD along the path when the way
        there is clear. No stuck check here: the runner's fail-safe owns stuck recovery."""
        while self.index < len(self.path):
            here = self.path[self.index]
            prev = self.path[self.index - 1] if self.index > 0 else getattr(self, "_start", None)
            passed = False
            if prev is not None:
                ux, uy = here.x - prev.x, here.y - prev.y
                passed = bool(ux or uy) and (pos.x - here.x) * ux + (pos.y - here.y) * uy > 0.0 \
                    and abs(here.z - pos.z) < 0.8
            last = self.index == len(self.path) - 1
            if not last and not passed and _close(pos, here, self.REACH_STEADY) \
                    and abs(self.path[self.index + 1].z - pos.z) < 0.65 \
                    and not aim_floor.ok(self.map, pos, self.path[self.index + 1]):
                break                    # FTB309: no floor on the way to the next one from here: walk to this one
            if (not last and (_close(pos, here, self.REACH_STEADY) or passed)) or \
                    (last and (pos.dist2d(here) < 0.35 or (passed and pos.dist2d(here) < self.REACH_STEADY))):
                self.index += 1
                continue
            break
        if not self.has_path():
            return Vec3()
        target = self.path[self.index]
        # look-ahead: LOOK_AHEAD metres along the path from here, if the way there is clear
        left, a, j = self.LOOK_AHEAD, pos, self.index
        ahead = None
        while j < len(self.path):
            b = self.path[j]
            d = a.dist2d(b)
            if d >= left:
                t = left / d if d > 0 else 0.0
                ahead = Vec3(a.x + (b.x - a.x) * t, a.y + (b.y - a.y) * t, b.z)
                break
            left -= d
            a, j = b, j + 1
        if ahead is not None and abs(ahead.z - pos.z) < 0.8 and self.map.line_of_sight(_chest(pos), _chest(ahead)) \
                and aim_floor.ok(self.map, pos, ahead):          # FTB309: and floor under the line
            target = ahead
        return Vec3(target.x - pos.x, target.y - pos.y, 0.0).normalized()

    def _nudge(self, p, last):
        if last:
            return p
        q = Vec3(p.x + self.rng.uniform(-0.45, 0.45), p.y + self.rng.uniform(-0.45, 0.45), p.z)
        near = self.map.nearest_walkable(q)
        return Vec3(q.x, q.y, near.z) if near.dist2d(q) < 0.75 and abs(near.z - p.z) < 0.6 else p

    def has_path(self):
        return bool(self.path) and self.index < len(self.path)

    def remaining(self, pos):
        if not self.has_path():
            return 0.0
        total = pos.dist2d(self.path[self.index])
        for a, b in zip(self.path[self.index:], self.path[self.index + 1:]):
            total += a.dist2d(b)
        return total

    def arrived(self, pos, radius=1.2):
        return self.goal is not None and _close(pos, self.goal, radius)

    def steer(self, pos, now):
        """Unit direction to walk this tick (zero vector when there is nowhere to go)."""
        from . import switches
        if switches.on("steady_steer"):
            from . import line_steer
            i0 = self.index
            d = line_steer.adjust(self, pos, now, self._steer_steady(pos, now), i0)   # FTB299
            from . import wall_vision
            return wall_vision.adjust(self, pos, d, now)                              # FTB395
        if not self.has_path():
            return Vec3()

        # Skip waypoints already reached, and cut the corner when the next one is in plain view.
        while self.index < len(self.path) - 1:
            here = self.path[self.index]
            if _close(pos, here, self.REACH):
                self.index += 1
                continue
            nxt = self.path[self.index + 1]
            level = abs(nxt.z - pos.z) < 0.8
            if level and _close(pos, here, 2.5) and self.map.line_of_sight(_chest(pos), _chest(nxt)):
                self.index += 1
                continue
            break

        target = self.path[self.index]
        if self.index == len(self.path) - 1 and pos.dist2d(target) < 0.35:
            self.index += 1
            return Vec3()

        # Stuck check: barely moved over a second while trying to walk.
        if now - self._probe_time > 1.0:
            if self._probe_pos is not None and pos.dist2d(self._probe_pos) < 0.35:
                ang = self.rng.uniform(0.0, 2.0 * math.pi)
                self._sidestep = Vec3(math.cos(ang), math.sin(ang), 0.0)
                self._sidestep_until = now + self.rng.uniform(0.25, 0.55)
                self.planned_at = -100.0      # plan again on the next set_goal
                self.path = []
            self._probe_pos, self._probe_time = pos, now
        if now < self._sidestep_until:
            return self._sidestep

        return Vec3(target.x - pos.x, target.y - pos.y, 0.0).normalized()


def _close(a, b, radius):
    """Within `radius` on the ground and on the same floor."""
    return a.dist2d(b) <= radius and abs(a.z - b.z) < 2.0


def _chest(p):
    return Vec3(p.x, p.y, p.z + 1.0)
