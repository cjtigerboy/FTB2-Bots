"""Quiet ground: a hunting bot now and then goes to a part of the map its team has not been to
this match (switch roam_quiet, FTB124 part 9).

Player report, 2026-11-17: "Theres a lot of areas I can see currently that bots dont even really
traverse or play around at". The rig runs of 11-16 (rig\\coverage_audit.py) had the bots walk
over 52 to 94 % of each map's reachable ground; whole flanks of Frosty's Revenge, Thin Ice,
Cutoff, Bad Habit and Surge saw nobody, and lanes (three corridors) made it less.

Each bot keeps a count of where its team has been: once a second the 5 m tile of itself and of
every living teammate (a teammate's place is on the map for a real player too). Hunt adds one
pick, 'quiet': of QUIET_TRIES random walkable points the one whose tile and neighbours the
team has been in least, QUIET_NEAR_M to QUIET_FAR_M away, not in the enemy's base and not in
its own. A bot with a lane looks only within QUIET_LANE_M of its lane (beside its corridor, not
across the map), and lanes.shape keeps such a pick. Its weight leans on sneaking and patience
(flankers, sneakers and campers go more, rushers less); late in a round there is no quiet pick.

The bot's own random stream is not touched: the points come from a generator seeded from the
bot's id, its life count and a label. With the switch off hunt is as before."""
import collections
import math
import random
import zlib

from . import switches

TILE_M = 5.0
EVERY_S = 1.0
QUIET_TRIES = 16
QUIET_NEAR_M = 20.0
QUIET_FAR_M = 120.0
QUIET_LANE_M = 35.0
OWN_BASE_M = 25.0
ENEMY_BASE_M = 38.0
WEIGHT = 1.5             # + 1.5 x sneak + 1.0 x patience, x1.5 for a flanker
LABEL = zlib.crc32(b'quiet')


def _on():
    return switches.on('roam_quiet')


def _tile(p):
    return (int(math.floor(p.x / TILE_M)), int(math.floor(p.y / TILE_M)))


def _book(brain):
    """The team's visits on this map: {tile: seconds}."""
    key = getattr(brain.map, 'map_id', None) or id(brain.map)
    book = getattr(brain, 'quiet_book', None)
    if book is None or book[0] != key:
        book = brain.quiet_book = (key, collections.Counter(), [None])
    return book


def observe(brain):
    """Brain's tick hook: once a second, the tiles of this bot and its living teammates."""
    if not _on():
        return
    try:
        _, seen, last = _book(brain)
        now = brain.now
        if last[0] is not None and 0.0 <= now - last[0] < EVERY_S:
            return
        last[0] = now
        me = brain.me
        if me.alive:
            seen[_tile(me.pos)] += 1
        for p in brain.snap.players:
            if p.team == me.team and p.player_id != me.player_id and getattr(p, 'alive', True) \
                    and getattr(p, 'pos', None) is not None:
                seen[_tile(p.pos)] += 1
    except Exception:
        pass


def _rng(brain):
    lives = getattr(brain, 'lives', 0)
    r = getattr(brain, 'quiet_rng', None)
    if r is None or r[0] != lives:
        r = brain.quiet_rng = (lives, random.Random((brain.me.player_id * 7919 + lives * 104729) ^ LABEL))
    return r[1]


def _crowd(seen, p):
    k = _tile(p)
    return seen.get(k, 0) * 2 + sum(seen.get((k[0] + dx, k[1] + dy), 0)
                                    for dx in (-1, 0, 1) for dy in (-1, 0, 1) if dx or dy)


def _centroid(pts):
    if not pts:
        return None
    from .interface import Vec3
    return Vec3(sum(p.x for p in pts) / len(pts), sum(p.y for p in pts) / len(pts), 0.0)


def option(brain, persona):
    """Hunt's 'quiet' pick: (weight, 'quiet', point), or None (switch off, late round, nothing
    found)."""
    if not _on():
        return None
    try:
        if brain.late_round():
            return None
        _, seen, _ = _book(brain)
        rng = _rng(brain)
        me = brain.me
        from .interface import Team
        other = Team.MERC if me.team == Team.SEAL else Team.SEAL
        own = _centroid(brain.map.spawn_points(me.team))
        away = _centroid(brain.map.spawn_points(other))
        route = getattr(brain, 'route', None)
        best = None
        for i in range(QUIET_TRIES):
            if route:
                anchor = route[rng.randrange(len(route))]
                p = brain.map.random_point(rng, near=anchor, radius=QUIET_LANE_M)
                if min(q.dist2d(p) for q in route[::2]) > QUIET_LANE_M:
                    continue
            else:
                p = brain.map.random_point(rng)
            d = me.pos.dist2d(p)
            if not QUIET_NEAR_M <= d <= QUIET_FAR_M:
                continue
            if own is not None and p.dist2d(own) < OWN_BASE_M:
                continue
            if away is not None and p.dist2d(away) < ENEMY_BASE_M:
                continue
            score = (_crowd(seen, p), d)
            if best is None or score < best[0]:
                best = (score, p)
        if best is None:
            return None
        w = WEIGHT + 1.5 * persona.sneak + 1.0 * persona.patience
        if persona.key == 'flanker':
            w *= 1.5
        return (w, 'quiet', best[1])
    except Exception:
        return None
