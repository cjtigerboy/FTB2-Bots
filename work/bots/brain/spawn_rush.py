"""FTB437 spawn rushes (switch spawn_rush).

In a real lobby a couple of players on each side sprint out at the round start to a classic
early spot: the middle of a lane, a piece of high ground or a choke facing the enemy, to catch
the other team on its way out. Then they play on like everyone else.

At each round's spawn a bot rolls whether it rushes this round (CHANCE by persona, more on a
'rush' pace from brain/pace.py, less on a 'slow' one); a side sends at most TEAM_CAP. The spot
comes only from the map's own data, never from coordinates written here:
    * the bot's lane (brain/lanes.py, brain.route): a stop point between MID of the lane's
      length, on its own side of the middle; a sniper takes the highest such point (high ground)
    * without a lane: the map's points of interest (chokes, overlooks), the one nearest the
      middle between the spawns on the bot's own half
A rusher leaves spawn at once (depart), sprints there upright (hunt sets no sneak, and FTB426
footsteps is ignored while brain.rushing), and the rush ends on arrival, after RUSH_S, or with
any fight; hunt's own arrival rolls (hold or move on) then apply as for any destination.

Hooks: brain.py on_spawn (roll), states/respawn.py (depart), states/hunt.py (take the spot,
no sneak on the way, end the rush). Random numbers: its own generator per bot (LABEL, player id).
"""
import random
import zlib

from .interface import GameMode, Team, Vec3

LABEL = zlib.crc32(b'spawn_rush')
CHANCE = {'rusher': 0.6, 'flanker': 0.4, 'tryhard': 0.35, 'noobtuber': 0.3, 'sniper': 0.3,
          'newbie': 0.25, 'objective': 0.15, 'support': 0.15, 'sneaker': 0.1, 'camper': 0.05}
PACE = {'rush': 1.5, 'normal': 1.0, 'slow': 0.4}
TEAM_CAP = 3             # rushers a side sends in one round
ROUND_S = 20.0           # spawns this close together are one round start
MID = (0.3, 0.5)         # share of the lane's length where an early spot lies
RUSH_S = 40.0            # a rush that has not got there in this long is over
ARRIVE_M = 3.0
OWN_HALF = 1.1           # a point of interest counts when it is no further than this times as far from the enemy spawn

_taken = {}              # (map, team) -> {player id: spawn time} of this round's rushers


def reset():
    _taken.clear()


def _rng(brain):
    r = getattr(brain, '_rush_rng', None)
    if r is None:
        pid = int(getattr(brain.me, 'player_id', 0) or 0)
        r = brain._rush_rng = random.Random(LABEL ^ (pid * 15485863))
    return r


def _centroid(pts):
    if not pts:
        return None
    return Vec3(sum(p.x for p in pts) / len(pts), sum(p.y for p in pts) / len(pts), 0.0)


def _lane_spot(brain, r):
    route = getattr(brain, 'route', None)
    if not route or len(route) < 3:
        return None
    from . import lanes
    try:
        stops = lanes._stops.get((lanes._key(brain.map), lanes._team(brain.me.team)), [])[brain.lane_index]
    except (IndexError, TypeError, AttributeError):
        stops = None
    total = sum(a.dist2d(b) for a, b in zip(route, route[1:]))
    if total <= 0.0:
        return None
    run, window = 0.0, []
    for i in range(len(route)):
        if i:
            run += route[i - 1].dist2d(route[i])
        if MID[0] * total <= run <= MID[1] * total:
            window.append(i)
    if not window:
        return None
    pick = [i for i in window if stops and i < len(stops) and stops[i]] or window
    if getattr(brain.persona, 'key', '') == 'sniper':
        return route[max(pick, key=lambda i: route[i].z)]          # the high ground
    return route[r.choice(pick)]


def _poi_spot(brain):
    me = brain.me
    try:
        own = _centroid(brain.map.spawn_points(me.team))
        other = Team.MERC if me.team == Team.SEAL else Team.SEAL
        far = _centroid(brain.map.spawn_points(other))
        pois = list(brain.map.points_of_interest() or [])
    except Exception:
        return None
    if own is None or far is None or not pois:
        return None
    mid = Vec3((own.x + far.x) / 2.0, (own.y + far.y) / 2.0, 0.0)
    mine = [p for p in pois if p.dist2d(own) <= p.dist2d(far) * OWN_HALF and p.dist2d(own) > 20.0]
    return min(mine, key=lambda p: p.dist2d(mid)) if mine else None


def chance(persona_key, pace_kind=None):
    return CHANCE.get(persona_key, 0.15) * PACE.get(pace_kind or 'normal', 1.0)


def roll(brain):
    """brain.on_spawn hook: rush this round? Sets brain.rush_point (or None)."""
    brain.rush_point, brain.rushing, brain.rush_t = None, False, brain.now
    me, m = brain.me, brain.snap.match
    if m.mode == GameMode.FREE_FOR_ALL or me.team == Team.NONE or me.carrying:
        return None
    if getattr(m, 'respawn', False) and getattr(brain, 'lives', 1) > 1:
        return None                                # a respawn match: only the first life of it
    r = _rng(brain)
    if r.random() >= chance(getattr(brain.persona, 'key', ''), getattr(brain, 'pace', None)):
        return None
    key = (id(getattr(brain, 'map', None)), getattr(me.team, 'value', me.team))
    seen = _taken.get(key, {})
    if any(t > brain.now for t in seen.values()):
        seen = {}                                  # the clock went back: a new match
    seen = {pid: t for pid, t in seen.items() if brain.now - t < ROUND_S and pid != me.player_id}
    _taken[key] = seen
    if len(seen) >= TEAM_CAP:
        return None
    spot = _lane_spot(brain, r) or _poi_spot(brain)
    if spot is None:
        return None
    try:
        spot = brain.map.nearest_walkable(spot)
    except Exception:
        return None
    if spot is None:
        return None
    seen[me.player_id] = brain.now
    brain.rush_point = spot
    return spot


def depart(ctx, delay):
    """respawn.py hook: a rusher goes at once (a short beat to get its bearings)."""
    if getattr(ctx, 'rush_point', None) is None:
        return delay
    return min(delay, 0.3 + _rng(ctx).uniform(0.0, 0.4))


def take(ctx):
    """hunt.py hook (its pick): the rush spot, once; the rush starts."""
    p = getattr(ctx, 'rush_point', None)
    if p is None:
        return None
    ctx.rush_point = None
    ctx.rushing, ctx.rush_t = True, ctx.now
    return p


def check(ctx, hunt):
    """hunt.py hook (each tick): the rush ends on arrival, after RUSH_S, or off the rush leg."""
    if not getattr(ctx, 'rushing', False):
        return False
    if hunt.dest_kind != 'rush' or hunt.dest is None or ctx.me.pos.dist2d(hunt.dest) < ARRIVE_M \
            or ctx.now - getattr(ctx, 'rush_t', ctx.now) > RUSH_S:
        ctx.rushing = False
    return ctx.rushing
