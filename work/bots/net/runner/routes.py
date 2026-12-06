"""Route variety for the runner, behind the brain's MapQuery.find_path.

The nav graph always returns the single shortest path, so a bot took the same corridor (the
cave on Silent Canyon) every life. For longer trips this wrapper sometimes routes through an
intermediate waypoint off to one side of the straight line, chosen once per life:
- how often depends on the persona (rushers mostly go direct, flankers/campers/snipers detour);
- the side alternates with the previous life, so two lives in a row never take the same flank;
- detours are only used when they cost at most MAX_DETOUR times the direct length.
Short trips (fights, checking a noise) always go direct.

FTB225 (switch spread_detours): a detour is three path searches (the direct way, to the waypoint,
on from it), 30 to 150 ms in one step of one bot, and the fleet is one thread, so every bot stood
still for that long. Now find_path runs the direct search alone and returns it; the two legs are
searched one a step by detour_step(), which the brain's follower calls while it walks, and the
detour replaces the direct path two steps later (about 0.2 s, under a metre walked).

FTB347 (switch path_vary; Clayton, 2026-11-18: "we need greater variation in bot path choice"):
the plan is drawn per trip instead of per life. Every new long trip (a goal VARY_NEW_M or more from
the last one) draws again whether it detours (the persona's chance plus VARY_ADD), which side,
how far out (VARY_OFFSET, so some ways bend only a little) and where along. The draws come from
the router's own generator, seeded from the runner's generator state (read, not advanced).
"""

import math
import random
import zlib

DETOUR_CHANCE = {"rusher": 0.25, "tryhard": 0.4, "objective": 0.4, "newbie": 0.3, "noobtuber": 0.5,
                 "support": 0.5, "sneaker": 0.7, "flanker": 0.85, "camper": 0.7, "sniper": 0.75}
MIN_TRIP = 25.0       # metres; shorter trips go direct
MAX_DETOUR = 1.8      # a detour may be at most this many times the direct path length
CAMPER_DETOUR = 2.0   # FTB330: a way round a marked camper's lane may be this much longer
VARY_ADD = 0.15       # FTB347: a trip detours this much more often than the persona's per-life chance
VARY_MAX = 0.9
VARY_OFFSET = (0.12, 0.45)
VARY_ALONG = (0.3, 0.7)
VARY_NEW_M = 8.0      # a goal this far from the last trip's is a new trip
VARY_LABEL = zlib.crc32(b'path_vary')


def path_length(path):
    return sum(math.hypot(b.x - a.x, b.y - a.y) for a, b in zip(path, path[1:]))


class RouteVariety:
    def __init__(self, world, rng, persona):
        self.world = world
        self.rng = rng
        self.chance = DETOUR_CHANCE.get(persona, 0.5)
        self.side = rng.choice((-1, 1))
        state = rng.getstate() if hasattr(rng, 'getstate') else repr(rng)
        self.vary_rng = random.Random(zlib.crc32(repr(state).encode()) ^ VARY_LABEL)
        self.trip_goal = None
        self.new_life()

    def new_life(self):
        """Pick this life's plan: detour or not, and flip the flank side from last life."""
        self.side = -self.side
        self.detour = self.rng.random() < self.chance
        self.offset = self.rng.uniform(0.25, 0.45)     # sideways, as a share of the trip length
        self.along = self.rng.uniform(0.35, 0.65)      # where along the trip the waypoint sits
        self.last_route = None
        self.pending = None
        self.trip_goal = None

    overwatch = ()        # brain points this bot posts at (sniper spots of its side), set by the runner
    pending = None        # FTB225: a detour whose legs are still to be searched
    camper = None         # FTB330: (Vec3 at a marked camper's feet, until, clock), set by camper_answer

    def _camper_eye(self):
        c = self.camper
        if c is None:
            return None
        try:
            if c[2]() >= c[1]:
                self.camper = None
                return None
        except Exception:
            return None
        return type(c[0])(c[0].x, c[0].y, c[0].z + 0.5)

    def round_camper(self, start, goal, direct):
        """FTB330 camper_answer: a way that passes in a marked camper's clear line goes by a
        waypoint on the far side instead, when that way is less in his line."""
        from runner import camper_answer as CA
        eye = self._camper_eye() if CA.on() else None
        if eye is None or not direct:
            return None
        e0 = CA.exposure(self.world, eye, direct)
        if e0 == 0:
            return None
        best = None
        for off in (0.35, 0.6):
            wp = CA.away_waypoint(self.world, start, goal, eye, off)
            if wp is None:
                continue
            a = self.world.find_path(start, wp)
            b = self.world.find_path(wp, goal) if a else None
            if not a or not b:
                continue
            route = list(a) + list(b[1:] if b[0] == a[-1] else b)
            if path_length(route) > CAMPER_DETOUR * max(1.0, path_length(direct)):
                continue
            e = CA.exposure(self.world, eye, route)
            if e < e0 and (best is None or e < best[0]):
                best = (e, route)
        if best is None:
            return None
        self.last_route = best[1]
        return best[1]

    def __getattr__(self, name):
        return getattr(self.world, name)

    def points_of_interest(self):
        """Overwatch bots post at their side's sniper spots; everyone else at the map's points."""
        if self.overwatch:
            return list(self.overwatch)
        return self.world.points_of_interest()

    def direct_path(self, start, goal):
        """FTB176: the plain shortest path, for the follower's timed re-plan (no detour search)."""
        direct = self.world.find_path(start, goal)
        if self.camper is not None:
            return self.round_camper(start, goal, direct) or direct
        return direct

    def new_trip(self, goal):
        """FTB347: a fresh plan for a new trip (path_vary)."""
        g = self.trip_goal
        if g is not None and math.hypot(goal.x - g.x, goal.y - g.y) < VARY_NEW_M:
            return
        self.trip_goal = goal
        r = self.vary_rng
        self.detour = r.random() < min(VARY_MAX, self.chance + VARY_ADD)
        self.side = r.choice((-1, 1))
        self.offset = r.uniform(*VARY_OFFSET)
        self.along = r.uniform(*VARY_ALONG)

    def find_path(self, start, goal):
        self.pending = None
        if _vary_on():
            self.new_trip(goal)
        direct = self.world.find_path(start, goal)
        if self.camper is not None:
            round_ = self.round_camper(start, goal, direct)
            if round_:
                return round_
        d = math.hypot(goal.x - start.x, goal.y - start.y)
        if not direct or not self.detour or d < MIN_TRIP:
            return direct
        dx, dy = (goal.x - start.x) / d, (goal.y - start.y) / d
        px, py = -dy * self.side, dx * self.side
        mid = type(start)(start.x + dx * d * self.along + px * d * self.offset,
                          start.y + dy * d * self.along + py * d * self.offset, start.z)
        try:
            wp = self.world.nearest_walkable(mid)
        except Exception:
            return direct
        if _spread_on():
            self.pending = {"goal": goal, "wp": wp, "direct": path_length(direct), "a": None}
            return direct
        a = self.world.find_path(start, wp)
        b = self.world.find_path(wp, goal)
        return self._joined(a, b, path_length(direct)) or direct

    def _joined(self, a, b, direct_length):
        if not a or not b:
            return None
        route = list(a) + list(b[1:] if b[0] == a[-1] else b)
        if path_length(route) > MAX_DETOUR * max(1.0, direct_length):
            return None
        self.last_route = route
        return route

    def detour_step(self, pos, goal):
        """FTB225: one path search of a waiting detour per call. Returns the detour from pos
        once both legs are there and it is no more than MAX_DETOUR times the direct way; None
        while it waits, when there is none, or when the goal is another one by now."""
        p = self.pending
        if p is None:
            return None
        if math.hypot(goal.x - p["goal"].x, goal.y - p["goal"].y) > 0.5:
            self.pending = None
            return None
        if p["a"] is None:
            a = self.world.find_path(pos, p["wp"])
            if not a:
                self.pending = None
                return None
            p["a"] = list(a)
            return None
        self.pending = None
        return self._joined(p["a"], self.world.find_path(p["wp"], goal), p["direct"])


def _spread_on():
    try:
        from brain import switches
        return switches.on("spread_detours") and switches.on("steady_steer")
    except ImportError:
        return False


def _vary_on():
    try:
        from brain import switches
        return switches.on("path_vary")
    except ImportError:
        return False
