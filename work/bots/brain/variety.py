"""FTB516-520 round variety: a team that does not move as one pack, and players who do not run
the same opening every round.

    staggered_start (FTB516) at the start of a life, players leave spawn at different times:
                    some at once, most after a beat, a few after several seconds. A rusher
                    (spawn_rush) still goes at once, and a bot that gets hurt goes now.
    opening_spread  (FTB517) teammates call their destinations; in the opening OPENING_S of a
                    life a pick that lands within SPREAD_M of a teammate's call (or a teammate
                    standing there) is drawn again, and 'group' weighs GROUP_OPEN.
    mate_spacing    (FTB518) the same for the rest of the life, with MATE_M and GROUP_LATER.
    round_variety   (FTB519) the openings a bot took in its last life weigh REPEAT_W, so a
                    player is not at the same corner every round.
    lane_spacing    (FTB521) a bot walking right behind a teammate (within GAP_M, the mate nearer
                    the bot's own goal) stops for a moment and checks around, as players do, so
                    lane-mates walk apart instead of in a line. At most WAITS a life.
    home_areas      (FTB520) each player has a favourite part of each map (one of the map's
                    points of interest, fixed per player and map) and leans to it now and then.

Hooks: states/respawn.py (on_spawn, depart, hurt), states/hunt.py (weigh, crowded, claim).
Random numbers: its own generator per bot (LABEL, player id); home spots from (LABEL, id, map).
"""
import random
import zlib

from . import switches

LABEL = zlib.crc32(b'variety')
OPENING_S = 40.0         # the opening of a life
SPREAD_M = 14.0          # opening picks closer than this to a teammate's call are drawn again
MATE_M = 9.0             # later in the life
GROUP_OPEN = 0.1
GROUP_LATER = 0.5
REPEAT_M = 20.0
REPEAT_W = 0.35
CLAIM_S = 30.0
HOME_W = 0.9
HOME_OPEN_W = 0.25       # the home spot in the opening (so the opening still changes round to round)
HOME_NEAR_M = 10.0
GAP_M = 9.0
GAP_Z_M = 2.5            # FTB543 spacing_levels: ignore teammates on another deck/floor
WAIT_S = (2.0, 5.0)
WAITS = 5
WAIT_ODDS = {'rusher': 0.4, 'tryhard': 0.6}      # others 0.85
CHECK_S = 1.0
# staggered starts: (share, low s, high s) of the extra wait before leaving spawn
START_MIX = ((0.30, 0.0, 0.6), (0.45, 1.0, 3.5), (0.25, 3.5, 8.0))
START_MAX_S = 10.0

_claims = {}             # (map key, team) -> {player id: (point, until)}; 'clock' -> last time


def reset():
    _claims.clear()


def _rng(brain):
    r = getattr(brain, '_var_rng', None)
    if r is None:
        pid = int(getattr(brain.me, 'player_id', 0) or 0)
        r = brain._var_rng = random.Random(LABEL ^ (pid * 2654435761 & 0xffffffff))
    return r


def _team_claims(brain):
    from . import lanes
    c = _claims.setdefault((lanes._key(brain.map), lanes._team(brain.me.team)), {})
    if brain.now < c.get('clock', -1e9) - 5.0:
        c.clear()                        # the clock went back: a new match
    c['clock'] = max(brain.now, c.get('clock', -1e9))
    return c


def _opening(brain):
    t = getattr(brain, '_var_life_at', None)
    return t is not None and brain.now - t < OPENING_S


# ---- respawn.py -------------------------------------------------------------------------------

def on_spawn(brain):
    """A new life: last life's openings become the ones to avoid; note the health to watch."""
    brain._var_last = list(getattr(brain, '_var_open', []) or [])
    brain._var_open = []
    brain._var_life_at = brain.now
    brain._var_hp = getattr(brain.me, 'health', 1.0)
    brain._var_waits, brain._var_wait_until, brain._var_check_at = 0, -1.0, -1.0


def depart(brain, delay):
    """The extra wait before leaving spawn (staggered_start). A rusher keeps its own."""
    if not switches.on('staggered_start') or getattr(brain, 'rush_point', None) is not None \
            or getattr(brain, 'rushing', False):
        return delay
    r = _rng(brain)
    x, acc = r.random(), 0.0
    for share, lo, hi in START_MIX:
        acc += share
        if x <= acc:
            break
    return min(START_MAX_S, delay + r.uniform(lo, hi))


def hurt(brain):
    """Shot while still in spawn: go now."""
    return switches.on('staggered_start') and getattr(brain.me, 'health', 1.0) < getattr(brain, '_var_hp', 1.0) - 0.01


# ---- hunt.py ----------------------------------------------------------------------------------

HOME_SEP_M = 15.0        # FTB540 home_spots: candidate areas keep this far apart
HOME_STEP = 3            # every third route point (about 9 m) is a candidate


def home_candidates(brain):
    """FTB540 (switch home_spots): the map's areas outside both bases: map_knowledge spots, then
    lane stop points, thinned HOME_SEP_M apart. Empty when the map has no lanes."""
    from . import lanes, map_knowledge
    try:
        team, other = lanes._sides(brain)
        tab = map_knowledge.table(brain.map, team, other)
        pts = list(tab.get('own', [])) + list(tab.get('theirs', []))
        rs = lanes.routes(brain.map, team, other) or []
        home = lanes._centroid(brain.map.spawn_points(team))
        away = lanes._centroid(brain.map.spawn_points(other))
    except Exception:
        return []
    edge = lanes.BASE_EDGE_M
    for r in rs:
        for p in r[::HOME_STEP]:
            if p.dist2d(home) > edge and p.dist2d(away) > edge:
                pts.append(p)
    out = []
    for p in pts:
        if all(p.dist2d(q) >= HOME_SEP_M for q in out):
            out.append(p)
    return out


def _home(brain):
    from . import lanes
    key = (lanes._key(brain.map), getattr(brain.me, 'player_id', 0))
    cache = getattr(brain, '_var_home', None)
    if cache is not None and cache[0] == key:
        return cache[1]
    pool = home_candidates(brain) if switches.on('home_spots') else []
    if not pool:
        pool = list(brain.map.points_of_interest() or [])
    spot = None
    if pool:
        seed = zlib.crc32(repr(key).encode()) ^ LABEL
        spot = random.Random(seed).choice(pool)
    brain._var_home = (key, spot)
    return spot


def weigh(brain, hunt, options):
    """Group less, avoid last life's openings, add the home spot."""
    opening = _opening(brain)
    out = []
    last = getattr(brain, '_var_last', None) or []
    for w, kind, point in options:
        if kind == 'group':
            if opening and switches.on('opening_spread'):
                w *= GROUP_OPEN
            elif not opening and switches.on('mate_spacing'):
                w *= GROUP_LATER
        if opening and last and switches.on('round_variety') and kind not in ('rival', 'door') \
                and any(point.dist2d(q) < REPEAT_M for q in last):
            w *= REPEAT_W
        out.append((w, kind, point))
    if switches.on('home_areas'):
        home = _home(brain)
        if home is not None:
            w = HOME_OPEN_W if opening else HOME_W
            if opening and last and switches.on('round_variety') and any(home.dist2d(q) < REPEAT_M for q in last):
                w *= REPEAT_W
            out.append((w, 'home', hunt._near(brain, home, HOME_NEAR_M)))
    return out


def crowded(brain, point):
    """A teammate is headed there or standing there (opening_spread / mate_spacing)."""
    if point is None:
        return False
    opening = _opening(brain)
    if opening and not switches.on('opening_spread'):
        return False
    if not opening and not switches.on('mate_spacing'):
        return False
    radius = SPREAD_M if opening else MATE_M
    pid, now = brain.me.player_id, brain.now
    for k, v in _team_claims(brain).items():
        if k == 'clock' or k == pid:
            continue
        q, until = v
        if now < until and q.dist2d(point) < radius:
            return True
    from .perception import is_enemy
    me, mode = brain.me, brain.snap.match.mode
    for p in brain.snap.players:
        if p.alive and p.player_id != me.player_id and not is_enemy(me.team, p.team, mode) \
                and p.pos.dist2d(point) < radius * 0.6:
            return True
    return False


def claim(brain, point):
    """This bot's call on its destination; an opening pick is remembered for next life."""
    if point is None:
        return
    if switches.on('opening_spread') or switches.on('mate_spacing'):
        _team_claims(brain)[brain.me.player_id] = (point, brain.now + CLAIM_S)
    if _opening(brain):
        opened = getattr(brain, '_var_open', None)
        if opened is None:
            opened = brain._var_open = []
        if len(opened) < 4:
            opened.append(point)


def trail_wait(brain, hunt):
    """hunt.py hook: True while the bot lets the teammate in front of it get ahead (lane_spacing)."""
    if not switches.on('lane_spacing'):
        return False
    now = brain.now
    if now < getattr(brain, '_var_wait_until', -1.0):
        return True
    if now < getattr(brain, '_var_check_at', -1.0) or getattr(brain, '_var_waits', 0) >= WAITS:
        return False
    brain._var_check_at = now + CHECK_S
    dest = getattr(hunt, 'dest', None)
    if dest is None or getattr(brain, 'rushing', False) or brain.late_round() or brain.last_alive():
        return False
    from .perception import is_enemy
    from .interface import ObjectiveKind
    me, mode = brain.me, brain.snap.match.mode
    levels = switches.on('spacing_levels')
    if levels:
        if getattr(me, 'carrying', None):
            return False
        if getattr(getattr(brain, 'state', None), 'name', '') == 'objective':
            return False
        for o in getattr(brain.snap.match, 'objectives', ()) or ():
            if o.kind == ObjectiveKind.DISARM:
                return False
    mine = me.pos.dist2d(dest)
    if mine < 2.0 * GAP_M:
        return False
    route = getattr(brain, 'route', None)
    if route:                                # not in or by a base: a team leaves its base at once
        from .lanes import BASE_EDGE_M
        if me.pos.dist2d(route[0]) < BASE_EDGE_M or me.pos.dist2d(route[-1]) < BASE_EDGE_M:
            return False
    for p in brain.snap.players:
        if p.alive and p.player_id != me.player_id and not is_enemy(me.team, p.team, mode) \
                and p.pos.dist2d(me.pos) < GAP_M and p.pos.dist2d(dest) < mine - 1.0:
            if levels and abs(p.pos.z - me.pos.z) > GAP_Z_M:
                continue
            r = _rng(brain)
            if r.random() < WAIT_ODDS.get(getattr(brain.persona, 'key', ''), 0.85):
                brain._var_waits = getattr(brain, '_var_waits', 0) + 1
                brain._var_wait_until = now + r.uniform(*WAIT_S)
                return True
            return False
    return False
