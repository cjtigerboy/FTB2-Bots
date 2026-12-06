"""Map knowledge (FTB431, switch map_knowledge).

Regulars knew each map's classic spots: the crossings every route runs through and the posts
people sat on. A bot hunting checks those spots first (the ones on the enemy's side that lie on
or near its way), looks at one as it comes into view while it walks (the look only: it holds the
look on the spot, nothing is aimed at a man it has not seen), and now and then goes to one of
its own side's spots and holds it (hunt's usual 'post' arrival roll).

Spread (B3.11 retune): one bot per spot per team. A spot a teammate is heading for, stands at or
held in the last CLAIM_S, or with a living teammate within MATE_M, is not offered; the spot picks
weigh less than the usual destinations, and no spot lies within BASE_KEEP_M of a base's edge.

The table is built per map, mode and side from data the bots already have, once:
* the stored lanes (brain/data/lanes, through lanes.routes): stop points outside both bases;
  a point scores by how many of the side's routes pass within CROSS_M of it (a choke or a
  crossing scores high, one lane's own ground low);
* the map's points of interest (the nav's hold and sniper points): +POI_BONUS near one.
The best spots, at least SEP_M apart, up to MOST per half: the side's own half (the share of the
way from its base to theirs in OWN_SHARE) and the enemy's half (THEIR_SHARE).
The learned weights (brain/data/learned/<map>.json) hold 0 to 8 cells a map, too few to rank
spots by, so they are not used.

Sniper relocation and the 3D layout of the maps are other features; this only picks spots.

Hooks (brain/states/hunt.py): options() in HuntState._pick_destination (before the role's
filter), look() after hunt sets its look.
"""
import math
import random
import zlib

from . import lanes
from .interface import Vec3, wrap_angle

CROSS_M = 10.0            # a route this close to a point passes through it
POI_BONUS = 1.0
SEP_M = 15.0              # chosen spots keep this far apart
MOST = 6
OWN_SHARE = (0.30, 0.50)  # share of the way from the side's base to the other's
THEIR_SHARE = (0.50, 0.80)
WAY_M = 15.0              # an enemy spot this close to the bot's lane counts as on its way
CHECK_W = 0.8             # hunt weight of the nearest unchecked enemy spot
HOLD_W = 0.25             # hunt weight of one of its own side's spots (+ HOLD_PATIENCE x patience)
HOLD_PATIENCE = 0.5
CLAIM_S = 20.0            # a spot a teammate heads for, stands at or held lately is his this long
MATE_M = 12.0             # a living teammate this close to a spot has it
BASE_KEEP_M = 12.0        # spots keep this far beyond the lanes' base edge (no sitting at the base mouth)
LOOK_M = (8.0, 40.0)      # a spot this far away is looked at on the way
LOOK_OFF = math.radians(75.0)   # ... when this close to the way the bot walks
LOOK_S = (1.2, 2.8)       # held this long
LOOK_EVERY_S = 0.5        # how often a walking bot looks for a spot to check (a sight line each)
CHECKED_M = 9.0           # walked this close to a spot: checked
RECHECK_S = 40.0          # a checked spot is not looked at again for this long
EYE_M = 1.5
LABEL = zlib.crc32(b'map_knowledge')

_tables = {}              # (map key, team) -> {'own': [Vec3], 'theirs': [Vec3]}
_claims = {}              # (map key, team) -> {(half, index): (player id, until)}


def reset():
    _tables.clear()
    _claims.clear()


def _centroid(pts):
    n = float(len(pts))
    return Vec3(sum(p.x for p in pts) / n, sum(p.y for p in pts) / n, sum(p.z for p in pts) / n)


def _share(p, home, away):
    a, b = p.dist2d(home), p.dist2d(away)
    return a / max(1e-6, a + b)


def build(m, team, other):
    """{'own': [...], 'theirs': [...]}: the side's classic spots on its own half and on theirs."""
    rs = lanes.routes(m, team, other)
    out = {'own': [], 'theirs': []}
    if not rs:
        return out
    try:
        home, away = _centroid(m.spawn_points(team)), _centroid(m.spawn_points(other))
    except Exception:
        return out
    stops = lanes._stops.get((lanes._key(m), lanes._team(team))) or []
    try:
        pois = list(m.points_of_interest() or [])
    except Exception:
        pois = []
    edge = lanes.BASE_EDGE_M + BASE_KEEP_M
    scored = []
    seen = set()
    for k, r in enumerate(rs):
        flags = stops[k] if k < len(stops) else None
        for i in range(0, len(r), 2):
            p = r[i]
            if flags is not None and i < len(flags) and not flags[i]:
                continue
            if p.dist2d(home) <= edge or p.dist2d(away) <= edge:
                continue
            cell = (int(p.x // 3.0), int(p.y // 3.0))
            if cell in seen:
                continue
            seen.add(cell)
            through = sum(1 for o in rs if any(q.dist2d(p) < CROSS_M and abs(q.z - p.z) < 2.5 for q in o[::2]))
            score = through + (POI_BONUS if any(q.dist2d(p) < 8.0 for q in pois) else 0.0)
            scored.append((score, _share(p, home, away), p))
    scored.sort(key=lambda t: (-t[0], abs(t[1] - 0.5), t[2].x, t[2].y))
    for name, (lo, hi) in (('own', OWN_SHARE), ('theirs', THEIR_SHARE)):
        got = out[name]
        for score, share, p in scored:
            if lo <= share <= hi and all(p.dist2d(q) >= SEP_M for q in got):
                got.append(p)
                if len(got) >= MOST:
                    break
    return out


def table(m, team, other):
    key = (lanes._key(m), lanes._team(team))
    t = _tables.get(key)
    if t is None:
        try:
            t = build(m, team, other)
        except Exception:
            t = {'own': [], 'theirs': []}
        _tables[key] = t
    return t


class _Mind:
    def __init__(self, seed):
        self.rng = random.Random(seed)
        self.life = None
        self.checked = {}         # spot index in 'theirs' -> time checked
        self.look = None          # (spot, until)
        self.next_look = 0.0
        self.next_claim = 0.0


def _mind(brain):
    m = brain.__dict__.get('_map_knowledge')
    if m is None:
        pid = int(getattr(brain.me, 'player_id', 0) or 0)
        m = brain.__dict__['_map_knowledge'] = _Mind(LABEL ^ (pid * 7919))
    if m.life != brain.lives:
        m.life, m.checked, m.look = brain.lives, {}, None
    return m


def _spots(brain):
    if not lanes._usable(brain):
        return None
    team, other = lanes._sides(brain)
    return table(brain.map, team, other)


def _on_way(brain, p):
    route = getattr(brain, 'route', None)
    if not route:
        return True
    return lanes._lane_distance(route, p) <= WAY_M


def _mark(brain, mind, theirs, now):
    pos = brain.me.pos
    for i, p in enumerate(theirs):
        if p.dist2d(pos) < CHECKED_M:
            mind.checked[i] = now


def _team_claims(brain):
    team, _ = lanes._sides(brain)
    c = _claims.setdefault((lanes._key(brain.map), lanes._team(team)), {})
    if brain.now < c.get('clock', -1e9) - 5.0:
        c.clear()                          # the clock went back: a new match, the old claims go
    c['clock'] = max(brain.now, c.get('clock', -1e9))
    return c


def _claim(brain, t, now):
    """This bot's claims: the spot its hunt is heading for and the one it stands at."""
    claims = _team_claims(brain)
    pid = brain.me.player_id
    hunt = getattr(brain, 'states', {}).get('hunt')
    dest = getattr(hunt, 'dest', None) if brain.state is hunt else None
    for half in ('own', 'theirs'):
        for i, p in enumerate(t[half]):
            if p.dist2d(brain.me.pos) < CHECKED_M or (dest is not None and p.dist2d(dest) < lanes.SPOT_M + 2.0):
                claims[(half, i)] = (pid, now + CLAIM_S)


def _free(brain, half, i, p, now):
    """No teammate is at this spot, heading to it or held it lately."""
    c = _team_claims(brain).get((half, i))
    if c is not None and c[0] != brain.me.player_id and c[1] - CLAIM_S <= now < c[1]:   # (a later clock: an old match's)
        return False
    me = brain.me
    for q in brain.snap.players:
        if q.alive and q.team == me.team and q.player_id != me.player_id and q.pos.dist2d(p) < MATE_M:
            return False
    return True


def options(brain):
    """Hunt's extra destination options [(weight, kind, point)]: the nearest enemy spot on its way
    it has not checked this life, and now and then one of its own side's spots to hold."""
    t = _spots(brain)
    if not t:
        return []
    mind, now, me = _mind(brain), brain.now, brain.me
    out = []
    theirs = t['theirs']
    _mark(brain, mind, theirs, now)
    _claim(brain, t, now)
    todo = [p for i, p in enumerate(theirs) if i not in mind.checked and _on_way(brain, p)
            and _free(brain, 'theirs', i, p, now)]
    if todo:
        out.append((CHECK_W, 'spot', min(todo, key=lambda p: p.dist2d(me.pos))))
    own = [p for i, p in enumerate(t['own']) if _on_way(brain, p) and _free(brain, 'own', i, p, now)]
    if own and not brain.late_round() and not brain.last_alive():
        p = getattr(getattr(brain, 'roles', None), 'lean', None) or brain.persona
        out.append((HOLD_W + HOLD_PATIENCE * getattr(p, 'patience', 0.5), 'post', mind.rng.choice(own)))
    return out


def look(brain, want):
    """While walking: hold the look on an enemy spot that comes into view ahead (the look only)."""
    t = _spots(brain)
    if not t or not t['theirs'] or want.look_yaw is None:
        return
    mind, now, me = _mind(brain), brain.now, brain.me
    theirs = t['theirs']
    if now >= mind.next_claim:
        mind.next_claim = now + LOOK_EVERY_S
        _claim(brain, t, now)               # where it is heading and standing: its teammates pick others
    if mind.look is not None:
        spot, until = mind.look
        if now < until:
            want.look_yaw = me.pos.yaw_to(spot)
            return
        mind.look = None
    if now < mind.next_look:
        return
    mind.next_look = now + LOOK_EVERY_S
    _mark(brain, mind, theirs, now)
    heading = brain.move_heading()
    eye = me.eye()
    for i, p in sorted(enumerate(theirs), key=lambda ip: ip[1].dist2d(me.pos)):
        if now - mind.checked.get(i, -1e9) < RECHECK_S:
            continue
        d = p.dist2d(me.pos)
        if not LOOK_M[0] <= d <= LOOK_M[1]:
            continue
        if abs(wrap_angle(me.pos.yaw_to(p) - heading)) > LOOK_OFF:
            continue
        try:
            clear = brain.map.line_of_sight(eye, Vec3(p.x, p.y, p.z + EYE_M))
        except Exception:
            clear = False
        if not clear:
            continue
        mind.checked[i] = now
        mind.look = (p, now + mind.rng.uniform(*LOOK_S))
        want.look_yaw = me.pos.yaw_to(p)
        return
