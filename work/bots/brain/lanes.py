"""Lanes: the routes across a map, who walks which, and how a lane shapes where a bot goes
(Clayton, 2026-11-16: "They need to utilize all lanes of the map too"; his Market Day session
spent 72 % of bot time within 30 m of the two bases).

The routes. routes(map, team, other): the team's lanes from its spawn area to the enemy's. They
come from the stored lane data of the map (brain/lane_data.py, brain/data/lanes: built by
brain/tools/make_lanes.py and checked against the collision mesh; both teams walk the same
lanes, in opposite directions, so lane 1 is lane 1 for everyone). A map without data has no
lanes and its bots play as with the switch off; only a map without an id (the test grids) gets
routes planned at first use (up to MAX_ROUTES, each through a different part of the middle).

The deal. At a round start the whole team is dealt lanes at once (deal()): no lane takes more
than about 40 % of the team, no lane stays empty while the team has as many bots as lanes, a
team smaller than that fills the short lanes first, and personas lean (rushers to the shortest
lane, flankers to the outer ones, snipers to the longest views) without being locked. A bot
keeps its lane for the round. It changes only on a real event (EVENTS): the bomb planted or
dropped elsewhere, its lane's teammates all dead, last alive, it carries the bomb, it walked its
lane to the far end without meeting anyone ("lane clear": it sweeps back along another lane),
the fail-safe's "another route" stage, or a role asking for a lane.

The corridor. shape() is hunt's hook: a bot with a lane picks its travel goals on that lane,
ahead of where it is, outside the base areas: "push" is the next stretch, a post or a roam is a
stop point of the lane (the hunt's own pick is kept when it already lies in the corridor). At
the far end the bot turns and sweeps back to the middle. A fight draws a bot wherever it is; a
far noise, an old fight or a teammate away from the bot and from its lane does not (answers()),
a bot off its lane does not camp there (off_lane()), and nobody creeps out of his own base
(in_base()). guard_point() puts defenders on the lanes that lead to their site instead of on
the base; via() takes a bomb carrier, the bots after an enemy carrier and the bots after the
lying bomb down their lanes.

Flank lanes (switch flank_lanes, docs/changes/FTB124.md part 11). Some maps also store wide
outer lanes through ground no main lane comes near (lane_data: kind 'flank', after the main
lanes). Clayton, 2026-11-17: now and then one or two go wide to hit from behind or the side, and
someone on the other team sees it coming. A team of FLANK_MIN_TEAM or more may send one bot down
them, two from FLANK_TWO, one per flank lane: flankers lean that way, and otherwise a bot goes
wide by chance; the main lanes are filled first. A carrier now and then takes a flank lane that
passes his site (a sneak plant), and a spare defender of a lane watches a flank lane that comes to
his site (counter-flank). The other teams' flankers meet on the same lanes, as both teams walk them.
A bot whose role turns flanker asks for one within the same caps
(pick 'outer'); no other event moves a bot onto a flank lane. Switched off, they are not loaded.

Every point handed out is a stop point of the lane or a walkable point with a clear line (knee
and chest height) from one, so it has a path and nothing of the collision mesh in its last metres.

Random numbers: lanes never draw from the bot's own stream. Each life gets brain.lane_rng,
seeded from the player id, the life number and the label 'lanes'; the deal rolls on a seed made
from the team's player ids and the round count. The hunt's and the guard's own picks are still
drawn first, so with lanes on or off the bot's own stream is drawn the same at each pick.

For the other parts of the bot (docs/net-interface.md, "Lanes"):
    lanes.claim_for(brain)                 hook in BotBrain.on_spawn; sets brain.route, brain.lane_index
    lanes.shape(brain, kind, point, bad)   hook in hunt: the pick, moved onto the bot's lane
    lanes.answers(brain, pos)              hook in hunt: is a noise there this bot's business
    lanes.in_base(brain)                   hook in hunt: still in its own base area (no sneaking)
    lanes.off_lane(brain)                  hook in hold: away from its lane (no camping there)
    lanes.guard_point(brain, task, spot)   hook in objective: where a defender stands
    lanes.via(brain, task)                 hook in objective: the next point on the way to the bomb's business
    lanes.table(map, team)                 {player id: lane index}, the team's lane table (a copy)
    lanes.count(map, team, other)          how many lanes the team has on this map
    lanes.pick(map, team, other, kind)     a lane index by type: 'shortest', 'outer', 'long_sight'
    lanes.switch_for(brain, kind=None, lane=None, reason='', force=False)
                                           move this bot to another lane (a type, a lane index, or
                                           with neither the least walked lane that is not its own)
"""
import math
import random
import zlib

from . import lane_data, regular_habits, switches

MAX_ROUTES = 4
VIA_OFFSETS = (0.0, -0.35, 0.35, -0.7, 0.7)   # share of the spawn-to-spawn distance, sideways
SPREAD_M = 15.0
OVERLAP = 0.6
CAP = 3                     # per lane when nothing says how big the team is
SHARE_CAP = 0.4             # no lane takes more than about this share of a team
FOCUS_SHARE = 0.5           # FTB525 lane_focus: the round's focus lane takes about this share of the team
FOCUS_NEW = 0.85            # ... and is another lane than last round's this often
FOCUS_LABEL = 0x5f0c525
_focus_last = {}            # (map key, team's first id) -> last round's focus lane
LEAN = 0.7                  # how often a persona's leaning counts in the deal
AHEAD_M = 30.0
PUSH_NEAR_M = 4.0           # a push goal is picked this close to the lane point
CORRIDOR_M = 12.0           # a hunt pick this close to the lane, ahead, is kept
SPOT_M = 6.0                # a post or roam goal is picked this close to a stop point
ROAM_AHEAD_M = (15.0, 45.0)
BASE_M = lane_data.BASE_M
BASE_EDGE_M = BASE_M + 8.0  # travel goals stay this far from the middle of either spawn area
CLEAR_BASE_AT = 2           # enemies left alive at which hunters go into their base to finish it
TURN_BACK = 0.4             # a bot sweeping back turns forward again at this share of its lane
OFF_LANE_M = 25.0           # further from its lane than this, a bot looks for its place on it afresh
GUARD_OUT_M = 32.0          # a defender stands where its lane is this far from the site
GUARD_REACH_M = 60.0        # ... if the lane comes that close to the site at all
GUARD_FAR_M = 70.0          # ... and not further out than this
GUARD_BOMB_M = 30.0         # ... and (guard_pullback) this much nearer the site than where the bomb lies
OWN_M = 9.0                 # a lane point with no other lane this close is the lane's own
VIA_MIN_M = 45.0            # a bot closer to the place it is sent than this goes straight for it
VIA_NOTES = ('deliver', 'stop carrier', 'grab')
VIA_SAME_M = 3.0            # (via_hold) a bot gone straight for a place keeps on straight (same job) while it moves less than this
BOMB_MOVED_M = 12.0
ANSWER_M = 30.0             # a noise or an old fight this close to the bot or to its lane is its business
BOMB_LANE_M = 20.0
QUIET_LANE_M = 36.0         # a 'quiet' pick (brain/quiet.py) this close to the lane is kept
FLANK_CAP = 1               # flank lanes (flank_lanes): bots one flank lane takes in a deal or a claim
FLANK_MIN_TEAM = 4          # a team this big may send flankers: one, or two from FLANK_TWO bots on
FLANK_TWO = 6
FLANK_CHANCE = 0.35         # a round's chance that a bot who does not lean to it takes a flank lane,
FLANK_CHANCE_TWO = 0.2      # and that a second one does (where the team may send two)
SNEAK_CHANCE = 0.3          # a carrier's chance to take a flank lane that passes his site (a sneak plant)
SNEAK_SITE_M = 30.0
KINDS = ('shortest', 'outer', 'long_sight')
LEANING = {'rusher': 'shortest', 'flanker': 'outer', 'sniper': 'long_sight'}
EVENTS = ('spawn', 'bomb', 'lane mates dead', 'last alive', 'carrier', 'lane clear', 'failsafe')
WANDER_KINDS = ('roam', 'quiet', 'home', 'post')   # FTB526 wide_roam: picks that may stay off the lane
WANDER_M = 30.0             # ... when within this of it
WANDER = 0.4                # ... this often
FREE_KINDS = ('heat', 'group')     # an old fight, a teammate: free picks when answers() says so
SIGHT_STEP = 3              # every third route point (about 9 m) looks down the route
EYE_M = 1.5
LOG_KEEP = 20
LABEL = zlib.crc32(b'lanes')

_routes = {}          # (map key, team) -> [route, ...]
_stops = {}           # (map key, team) -> [[stop flag per point], ...]
_claims = {}          # (map key, team) -> the team's table (see _table)
_facts = {}           # (map key, team) -> {'length': [...], 'side': [...], 'sight': [...], ...}
_people = {}          # player id -> persona key (what the deal knows about teammates)
_flank = {}           # (map key, team) -> set of the flank lanes' indices (flank_lanes, FTB124 part 11)
_tokens = [0]


def _plain(m):
    """The map under the per-bot wrappers: the runner's route wrapper bends find_path with a
    detour of the bot's own, and a team's routes must not depend on who asked first."""
    for _ in range(6):
        try:
            inner = vars(m).get('world')
        except TypeError:
            break
        if inner is None:
            break
        m = inner
    return m


def _map_id(m):
    return getattr(m, 'map_id', None) or getattr(getattr(m, 'nav', None), 'map_id', None)


def _key(m):
    """Map and mode (the spawn areas differ by mode). Maps without an id (test grids) get a
    token of their own on first use."""
    map_id = _map_id(m)
    if map_id is not None:
        return (map_id, str(getattr(m, 'mode', '')))
    base = _plain(m)
    tok = getattr(base, '_lanes_token', None)
    if tok is None:
        _tokens[0] += 1
        tok = ('grid', _tokens[0])
        try:
            base._lanes_token = tok
        except (AttributeError, TypeError):
            return id(base)
    return tok


def _team(team):
    return getattr(team, 'value', team)


def reset():
    """Forget every route, table and lane fact (tests and sims that run match after match)."""
    _routes.clear()
    _stops.clear()
    _claims.clear()
    _facts.clear()
    _people.clear()
    _focus_last.clear()
    _flank.clear()


def _centroid(pts):
    n = float(len(pts))
    return type(pts[0])(sum(p.x for p in pts) / n, sum(p.y for p in pts) / n, sum(p.z for p in pts) / n)


def _sample(path, step=3.0):
    out = []
    for a, b in zip(path, path[1:]):
        d = a.dist2d(b)
        k = max(1, int(d / step))
        for i in range(k):
            t = i / float(k)
            out.append(type(a)(a.x + (b.x - a.x) * t, a.y + (b.y - a.y) * t, a.z + (b.z - a.z) * t))
    out.append(path[-1])
    return out


# --------------------------------------------------------------------- routes
def _stored(m, team, home, away):
    """The map's stored lanes for this team, or None (no data, or the spawn areas are not the
    ones the lanes were built for)."""
    map_id = _map_id(m)
    if map_id is None:
        return None
    from . import switches
    data = lane_data.load(map_id, str(getattr(m, 'mode', '')), flanks=switches.on('flank_lanes'),
                          player=switches.on('learned_routes'))
    if not data or not data['lanes']:
        return None
    mine, theirs = (data['seal'], data['terr']) if _team(team) == 'seal' else (data['terr'], data['seal'])
    if math.hypot(mine[0] - home.x, mine[1] - home.y) > 5.0 or math.hypot(theirs[0] - away.x, theirs[1] - away.y) > 5.0:
        return None
    vec = type(home)
    rs, stops = [], []
    for lane in data['lanes']:
        pts = lane if _team(team) == 'seal' else lane[::-1]
        rs.append([vec(p[0], p[1], p[2]) for p in pts])
        stops.append([bool(p[3]) for p in pts])
    kinds = data.get('kinds') or []
    _flank[(_key(m), _team(team))] = {i for i, k in enumerate(kinds) if k in ('flank', 'player')}   # FTB327: the player's ways are dealt as flank lanes are
    return rs, stops


def flank_most(size):
    """How many of a team of `size` may be out on flank lanes at once (not counting a carrier's
    sneak or a defender watching one)."""
    return 0 if size < FLANK_MIN_TEAM else (2 if size >= FLANK_TWO else 1)


def flanks(m, team):
    """The indices of the team's flank lanes (wide outer ways, switch flank_lanes), a set."""
    return _flank.get((_key(m), _team(team)), set())


def _planned(m, home, away):
    """Routes planned on the spot for a test grid: each through a different part of the middle,
    kept when it really differs from the ones before."""
    plain = _plain(m)
    out = []
    dx, dy = away.x - home.x, away.y - home.y
    L = math.hypot(dx, dy)
    if L < 10.0:
        return out
    nx, ny = -dy / L, dx / L
    mid = type(home)(home.x + dx * 0.5, home.y + dy * 0.5, home.z)
    for off in VIA_OFFSETS:
        via = plain.nearest_walkable(type(home)(mid.x + nx * off * L, mid.y + ny * off * L, mid.z))
        try:
            a = plain.find_path(home, via)
            b = plain.find_path(via, away)
        except Exception:
            continue
        if not a or not b:
            continue
        pts = _sample(list(a) + list(b)[1:])
        if not pts:
            continue
        middle = pts[len(pts) // 2]
        if any(middle.dist2d(r[len(r) // 2]) < SPREAD_M for r in out):
            continue
        if any(sum(1 for p in pts if min(p.dist2d(q) for q in r[::3]) < 4.0) > OVERLAP * len(pts) for r in out):
            continue
        out.append(pts)
        if len(out) >= MAX_ROUTES:
            break
    return out


def routes(m, team, other):
    key = (_key(m), _team(team))
    if key in _routes:
        return _routes[key]
    out, stops = [], []
    try:
        home, away = _centroid(m.spawn_points(team)), _centroid(m.spawn_points(other))
    except Exception:
        _routes[key], _stops[key] = out, stops
        return out
    stored = _stored(m, team, home, away)
    if stored is not None:
        out, stops = stored
    elif _map_id(m) is None:                   # a test grid; a real map has lanes only from its data
        out = _planned(m, home, away)
        for r in out:
            flags = []
            for p in r:
                try:
                    c = m.clearance(p)
                except Exception:
                    c = None
                flags.append(c is None or c >= 2)
            stops.append(flags)
    _routes[key], _stops[key] = out, stops
    return out


def count(m, team, other):
    return len(routes(m, team, other))


def next_point(route, pos):
    """AHEAD_M along the route beyond the route point nearest to pos."""
    i = min(range(len(route)), key=lambda k: route[k].dist2d(pos))
    return route[_ahead(route, i, AHEAD_M, 1)]


def _ahead(route, i, metres, direction):
    """The index `metres` along the route from index i, forwards (1) or backwards (-1)."""
    d, j = 0.0, i
    while 0 <= j + direction < len(route) and d < metres:
        d += route[j].dist2d(route[j + direction])
        j += direction
    return j


# ------------------------------------------------------------------ lane types
def facts(m, team, other):
    """Per route: its length (m), its side (m to the left (+) or right (-) of the straight line
    between the spawn areas, over the middle third), its sight (m a walker sees down the route
    ahead of him, on average), the first (near) and last (far) point index outside the base
    areas, and per point whether the route has it to itself (own: no other route within OWN_M)."""
    key = (_key(m), _team(team))
    if key in _facts:
        return _facts[key]
    rs = routes(m, team, other)
    out = {'length': [], 'side': [], 'sight': [], 'near': [], 'far': [], 'own': []}
    fl = flanks(m, team)
    out['flank'] = [i in fl for i in range(len(rs))]
    for k, r in enumerate(rs):
        out['length'].append(sum(a.dist2d(b) for a, b in zip(r, r[1:])))
        a, b = r[0], r[-1]
        dx, dy = b.x - a.x, b.y - a.y
        L = math.hypot(dx, dy) or 1.0
        third = r[len(r) // 3: max(len(r) // 3 + 1, 2 * len(r) // 3)]
        out['side'].append(sum((-(p.x - a.x) * dy + (p.y - a.y) * dx) / L for p in third) / len(third))
        seen, n = 0.0, 0
        for i in range(0, len(r) - 1, SIGHT_STEP):
            far = 0.0
            eye = type(r[i])(r[i].x, r[i].y, r[i].z + EYE_M)
            for j in range(i + SIGHT_STEP, len(r), SIGHT_STEP):
                q = type(r[j])(r[j].x, r[j].y, r[j].z + EYE_M)
                try:
                    if not m.line_of_sight(eye, q):
                        break
                except Exception:
                    break
                far = r[i].dist2d(r[j])
            seen += far
            n += 1
        out['sight'].append(seen / max(1, n))
        outside = [i for i, p in enumerate(r) if p.dist2d(a) > BASE_EDGE_M and p.dist2d(b) > BASE_EDGE_M]
        out['near'].append(outside[0] if outside else len(r) // 2)
        out['far'].append(outside[-1] if outside else len(r) // 2)
        # a main lane's ground of its own counts only the other main lanes: a flank lane
        # (flank_lanes) may run beside it near the bases (Silent Canyon's shortest lane)
        rest = [q for i, o in enumerate(rs) if o is not r and (k in fl or i not in fl) for q in o[::2]]
        out['own'].append([all(p.dist2d(q) > OWN_M for q in rest) for p in r])
    _facts[key] = out
    return out


def _outer(f):
    """The outer lanes: the one furthest out to each side."""
    n = len(f['side'])
    left = max(range(n), key=lambda i: f['side'][i])
    right = min(range(n), key=lambda i: f['side'][i])
    return [left, right] if left != right else [left]


def pick(m, team, other, kind):
    """A route index by type, or None when the team has no routes here:
    'shortest'    the shortest route (rushers, point)
    'outer'       the route furthest out to a side (flankers)
    'long_sight'  the route with the longest views down it (snipers, overwatch)."""
    f = facts(m, team, other)
    n = len(f['length'])
    if n == 0:
        return None
    fl = f.get('flank') or [False] * n
    main = [i for i in range(n) if not fl[i]] or list(range(n))     # (a flank lane only for 'outer')
    if kind == 'shortest':
        return min(main, key=lambda i: f['length'][i])
    if kind == 'outer':
        wide = [i for i in range(n) if fl[i]]
        if wide:
            return max(wide, key=lambda i: abs(f['side'][i]))
        return max(range(n), key=lambda i: abs(f['side'][i]))
    if kind == 'long_sight':
        return max(main, key=lambda i: f['sight'][i])
    raise ValueError('lane kind %r (one of %s)' % (kind, ', '.join(KINDS)))


def _leaning(persona_key, f, rng):
    """The lanes a persona leans to, best first ([] for none)."""
    kind = LEANING.get(persona_key)
    n = len(f['length'])
    if kind is None or n == 0:
        return []
    fl = f.get('flank') or [False] * n
    main = [i for i in range(n) if not fl[i]] or list(range(n))     # flank lanes: only the outer leaning
    if kind == 'shortest':
        return [min(main, key=lambda i: f['length'][i])]
    if kind == 'long_sight':
        return [max(main, key=lambda i: f['sight'][i])]
    out = _outer(f)
    rng.shuffle(out)
    wide = [i for i in range(n) if fl[i]]
    if wide:                                   # flank lanes are the widest ways there are
        rng.shuffle(wide)
        out = wide + [i for i in out if i not in wide]
    return out


# ------------------------------------------------------------------ the table
def _table(m, team):
    """The team's table: 'held' {player id: (lane, time)}, the round's 'deal' {player id: lane},
    who has 'used' his dealt lane, the 'guards' {player id: lane} and the round count."""
    return _claims.setdefault((_key(m), _team(team)),
                              {'held': {}, 'deal': {}, 'used': set(), 'guards': {}, 'epoch': 0})


def _prune(tab, now, present):
    """Claims from a match before this one (its clock is ahead of ours) and from players who
    are no longer in the room do not count. True when the clock started again."""
    held = tab['held']
    again = False
    if now is not None and any(t is not None and t > now for _, t in held.values()):
        again = True
        held.clear()
        tab['deal'], tab['used'], tab['guards'], tab['epoch'] = {}, set(), {}, 0
    if present is not None:
        for pid in [p for p in held if p not in present]:
            del held[pid]
            tab['guards'].pop(pid, None)
    return again


def _load(held, n_routes):
    load = [0] * n_routes
    for r, _ in held.values():
        if r is not None and r < n_routes:
            load[r] += 1
    return load


def cap_for(size, n_lanes):
    """Bots one lane may take in a team of `size`: about 40 %, and never less than an even split."""
    if n_lanes <= 0:
        return 0
    return max(1, int(math.ceil(size / float(n_lanes))), int(round(SHARE_CAP * size)))


def deal(roster, personas, f, seed, map_key=None):
    """Lanes for a whole team at a round start: {player id: lane}. roster: the team's player
    ids; personas: {player id: persona key}; f: the lanes' facts; seed: a number. The same
    inputs give the same deal."""
    n = len(f['length'])
    ids = sorted(roster)
    if n == 0 or not ids:
        return {}
    rng = random.Random(seed)
    order = ids[:]
    rng.shuffle(order)
    size = len(ids)
    fl = {i for i, x in enumerate(f.get('flank') or ()) if x}
    main = [i for i in range(n) if i not in fl] or list(range(n))
    if len(main) == n:
        fl = set()
    by_length = sorted(main, key=lambda i: (f['length'][i], i))
    lanes_open = by_length[:size] if size < len(main) else main     # a thin team: the short lanes
    cap = cap_for(size, len(lanes_open))
    load = dict((i, 0) for i in lanes_open)
    most = flank_most(size)
    for i in fl:
        load[i] = 0
    out = {}

    def fillable(lane):
        # the main lanes can all still get a bot when this one goes to `lane`
        empty = sum(1 for i in lanes_open if load[i] == 0 and i != lane)
        return empty <= size - len(out) - 1

    def flank_room(lane):
        return sum(load[i] for i in fl) < most and load[lane] < FLANK_CAP

    for pid in order:                          # leanings first, while they leave every lane fillable
        wants = _leaning(personas.get(pid, ''), f, rng)
        lean = bool(wants) and rng.random() < LEAN
        fav = regular_habits.lane_wish(pid, f, seed, map_key) if switches.on('regular_habits') else None
        if fav is not None:                    # FTB487: a regular's favorite lane on this map
            wants, lean = [fav], True
        if not lean:
            continue
        for lane in wants:
            if lane not in load or (lane in fl and not flank_room(lane)) or (lane not in fl and load[lane] >= cap):
                continue
            if fillable(lane):
                out[pid] = lane
                load[lane] += 1
                break
    for chance in (FLANK_CHANCE, FLANK_CHANCE_TWO) if fl else ():
        # now and then a bot who does not lean that way goes wide too, and a big team a second
        free = [pid for pid in order if pid not in out]
        room = [i for i in sorted(fl) if flank_room(i) and fillable(i)]
        if not free or not room or rng.random() >= chance:
            break
        lane = room[rng.randrange(len(room))]
        out[free[rng.randrange(len(free))]] = lane
        load[lane] += 1
    tie = lanes_open[:]
    rng.shuffle(tie)
    if switches.on('lane_focus') and len(lanes_open) >= 2 and size >= 4:
        # FTB525: this round the team leans on one lane (left, middle or right), seldom the
        # same one twice running; every lane still gets someone
        frng = random.Random(seed ^ FOCUS_LABEL)
        key = (map_key, ids[0])
        last = _focus_last.get(key)
        pool = [i for i in lanes_open if i != last] if last in lanes_open and frng.random() < FOCUS_NEW else lanes_open
        focus = pool[frng.randrange(len(pool))]
        _focus_last[key] = focus
        want = int(math.ceil(size * FOCUS_SHARE))
        for pid in order:
            if pid in out or load[focus] >= want:
                continue
            if fillable(focus):
                out[pid] = focus
                load[focus] += 1
    for pid in order:                          # everyone else: the emptiest lane
        if pid in out:
            continue
        lane = min(tie, key=lambda i: load[i])
        out[pid] = lane
        load[lane] += 1
    return out


def claim(m, team, player_id, persona_key, seed, n_routes, now=None, present=None, short_first=None,
          cap=None, prefer=None, flank=()):
    """One bot's lane outside a round deal (a room with respawns, a bot that joined after the
    deal): the least walked lane, at most `cap` per lane. seed: a number (or a random.Random)
    for the tie-break. short_first: the lanes from shortest to longest, given when the team has
    fewer bots than lanes (the short lanes fill first, so two thin teams still meet). prefer:
    lanes the bot leans to, taken while they have room. flank: the flank lanes, taken only as a
    leaning and by FLANK_CAP bots."""
    tab = _table(m, team)
    held = tab['held']
    held.pop(player_id, None)
    _prune(tab, now, present)
    if n_routes <= 0:
        return None
    cap = CAP if cap is None else cap
    load = _load(held, n_routes)
    rng = seed if hasattr(seed, 'shuffle') else random.Random(seed)
    order = list(range(n_routes))
    rng.shuffle(order)
    if short_first:
        order = [i for i in short_first if i < n_routes]
    elif persona_key == 'flanker' and prefer is None:
        order.sort(key=lambda i: -abs(i - (n_routes - 1) / 2.0))     # the outer routes first
    plain = [i for i in order if i not in flank] or order
    best = min(plain, key=lambda i: (load[i] >= cap, load[i]))
    if prefer and not short_first:
        low = min(load)
        for lane in prefer:
            if lane in flank and load[lane] >= FLANK_CAP:
                continue
            if 0 <= lane < n_routes and load[lane] < cap and (low > 0 or load[lane] == 0 or load.count(0) == 0):
                best = lane
                break
    held[player_id] = (best, now)
    return best


def release(m, team, player_id):
    tab = _claims.get((_key(m), _team(team)))
    if tab is not None:
        tab['held'].pop(player_id, None)


def table(m, team):
    """{player id: route index}: who on the team walks which route (a copy)."""
    tab = _claims.get((_key(m), _team(team)))
    return {} if tab is None else {pid: r for pid, (r, _) in tab['held'].items()}


def coverage(m, team):
    """{route index: walkers} for the team's table (for logs and audits)."""
    out = {}
    for r in table(m, team).values():
        out[r] = out.get(r, 0) + 1
    return out


# ------------------------------------------------------------- the brain's side
def _sides(brain):
    from .interface import Team
    team = brain.me.team
    return team, (Team.MERC if team == Team.SEAL else Team.SEAL)


def _usable(brain):
    from . import switches
    from .interface import GameMode, Team
    return switches.on('lanes') and brain.snap is not None and brain.me is not None \
        and brain.snap.match.mode != GameMode.FREE_FOR_ALL and brain.me.team in (Team.SEAL, Team.MERC)


def _note(brain, lane, reason):
    log = getattr(brain, 'lane_log', None)
    if log is None:
        log = brain.lane_log = []
    log.append((brain.now, lane, reason))
    del log[:-LOG_KEEP]


def _alive(p):
    return getattr(p, 'alive', True)


def _objectives(brain):
    """The match's objectives; none for a snapshot that carries no objectives (a stub, a mode
    without them)."""
    return getattr(brain.snap.match, 'objectives', None) or ()


def _mates(brain):
    """Living teammates (not this bot)."""
    me = brain.me
    return [p for p in brain.snap.players if _alive(p) and p.team == me.team and p.player_id != me.player_id]


def _bomb(brain):
    """Where the bomb matters now: (position, 'planted' | 'lying') or None."""
    from .interface import ObjectiveKind
    for o in _objectives(brain):
        if o.kind == ObjectiveKind.DISARM and o.state != 'done':
            return o.pos, 'planted'
    for o in _objectives(brain):
        if o.kind == ObjectiveKind.PICKUP and o.carrier is None and o.state != 'done':
            return o.pos, 'lying'
    return None


def _set_lane(brain, rs, lane, reason):
    brain.route, brain.lane_index = rs[lane], lane
    brain.lane_at, brain.lane_dir = None, 1
    _note(brain, lane, reason)


def claim_for(brain):
    """This life's route across the map, or None (free for all, no routes, lanes switched off).
    Sets brain.route (the route's points) and brain.lane_index (its index in the team's routes)."""
    brain.route, brain.lane_index = None, None
    brain.lane_at, brain.lane_dir, brain.lane_shared, brain.lane_carrier = None, 1, False, False
    brain.lane_bomb, brain.lane_mates, brain.lane_via = None, frozenset(), None
    me = brain.me
    seed = (me.player_id * 7919 + getattr(brain, 'lives', 0) * 104729) ^ LABEL
    brain.lane_rng = random.Random(seed)
    if not _usable(brain):
        return None
    team, other = _sides(brain)
    try:
        rs = routes(brain.map, team, other)
        f = facts(brain.map, team, other)
    except Exception:
        return None
    if not rs:
        return None
    n = len(rs)
    persona = getattr(brain.persona, 'key', '')
    _people[me.player_id] = persona
    regular_habits.note_player(me.player_id, getattr(brain, 'bot_name', '') or getattr(me, 'name', ''))   # FTB487
    map_key = _map_id(brain.map) or str(_key(brain.map))
    roster = sorted({p.player_id for p in brain.snap.players if p.team == team} | {me.player_id})
    present = {p.player_id for p in brain.snap.players} | {me.player_id}
    tab = _table(brain.map, team)
    _prune(tab, brain.now, present)
    size = len(roster)
    nm = sum(1 for x in (f.get('flank') or [False] * n) if not x) or n       # (flank lanes do not count)
    short = sorted(range(n), key=lambda k: (f['length'][k], k)) if size < nm else None

    def alone():
        prefer = _leaning(persona, f, random.Random(seed + 1))
        fav = regular_habits.lane_wish(me.player_id, f, seed, map_key) if switches.on('regular_habits') else None
        if fav is not None:                             # FTB487: a regular's favorite lane first
            prefer = [fav] + [i for i in prefer if i != fav]
        return claim(brain.map, team, me.player_id, persona, seed, n, now=brain.now, present=present,
                     short_first=short, cap=cap_for(size, min(size, nm)),
                     prefer=prefer, flank=flanks(brain.map, team))

    if getattr(brain.snap.match, 'respawn', False):
        lane = alone()                                  # lives come and go: one claim per life
    else:
        if me.player_id in tab['used'] or not tab['deal']:
            # a new round: the whole team is dealt afresh
            tab['epoch'] += 1
            tab['deal'] = deal(roster, _people, f, (zlib.crc32(repr(roster).encode()) + tab['epoch'] * 104729) ^ LABEL,
                               map_key=map_key)
            tab['used'], tab['guards'] = set(), {}
            tab['held'].clear()
        lane = tab['deal'].get(me.player_id)
        if lane is None:
            lane = alone()                              # joined after the deal
        else:
            tab['held'][me.player_id] = (lane, brain.now)
        tab['used'].add(me.player_id)
    if lane is None:
        return None
    _set_lane(brain, rs, lane, 'spawn')
    brain.lane_mates = frozenset(pid for pid, v in tab['deal'].items() if v == lane and pid != me.player_id)
    brain.lane_shared = bool(brain.lane_mates)
    bomb = _bomb(brain)
    brain.lane_bomb = bomb[0] if bomb else None
    return brain.route



def switch_for(brain, kind=None, lane=None, reason='', force=False):
    """Move this bot to another route for the rest of this life: the route of a type (kind), a
    given route index (lane), or with neither the least walked route that is not its own (the
    fail-safe's "another route" stage). Refused (False) when the bot has no lane, the lane is
    its own, or the lane is full (the per-lane cap; force=True overrides). True when the bot's
    route changed."""
    if not _usable(brain) or getattr(brain, 'route', None) is None:
        return False
    team, other = _sides(brain)
    rs = routes(brain.map, team, other)
    if not rs:
        return False
    me, cur = brain.me, getattr(brain, "lane_index", None)
    tab = _table(brain.map, team)
    others = {p: v for p, v in tab['held'].items() if p != me.player_id}
    load = _load(others, len(rs))
    free = kind is None and lane is None
    if kind is not None:
        lane = pick(brain.map, team, other, kind)
    elif lane is None:
        fl = flanks(brain.map, team)
        rest = [i for i in range(len(rs)) if i != cur and i not in fl] or [i for i in range(len(rs)) if i != cur]
        if not rest:
            return False
        lane = min(rest, key=lambda i: (load[i], i))
    if lane is None or not 0 <= lane < len(rs) or lane == cur:
        return False
    if not force and not free and load[lane] >= cap_for(len(others) + 1, len(rs)):
        return False
    fl = flanks(brain.map, team)
    if not force and lane in fl and (load[lane] >= FLANK_CAP
                                     or sum(load[i] for i in fl) >= flank_most(len(others) + 1)):
        return False
    tab['held'][me.player_id] = (lane, brain.now)
    _set_lane(brain, rs, lane, reason or kind or 'switch')
    return True


# --------------------------------------------------------------- the corridor
def _at(brain):
    """Where on its lane the bot is: the index of the lane point nearest to it, looked for
    around the last known place first (lanes run close to each other and to themselves)."""
    route, pos = brain.route, brain.me.pos
    at = getattr(brain, 'lane_at', None)
    if at is not None and at < len(route):
        lo, hi = max(0, at - 8), min(len(route), at + 16)
        j = min(range(lo, hi), key=lambda k: route[k].dist2d(pos))
        if route[j].dist2d(pos) <= OFF_LANE_M:
            brain.lane_at = j
            return j
    j = min(range(len(route)), key=lambda k: route[k].dist2d(pos))
    brain.lane_at = j
    return j


def _lane_distance(route, pos):
    return min(p.dist2d(pos) for p in route[::2])


def _stop_near(stops, i, lo, hi, direction):
    """The stop point nearest to index i within [lo, hi], looking the bot's way first."""
    lo, hi = max(0, lo), min(len(stops) - 1, hi)
    i = max(lo, min(hi, i))
    for step in range(0, hi - lo + 1):
        for j in (i + step * direction, i - step * direction):
            if lo <= j <= hi and stops[j]:
                return j
    return i


def _reach(m, a, b):
    """b can be walked to from lane point a: same floor, nothing of the mesh between at knee
    and chest height."""
    if abs(a.z - b.z) > 1.5:
        return False
    try:
        return all(m.line_of_sight(type(a)(a.x, a.y, a.z + h), type(b)(b.x, b.y, b.z + h)) for h in (0.6, 1.2))
    except Exception:
        return False


def _spot(brain, anchor, radius):
    """A point near a stop point of the lane with a clear way from it; the stop point itself
    when nothing near passes."""
    for _ in range(4):
        try:
            p = brain.map.random_point(brain.lane_rng, near=anchor, radius=radius)
        except Exception:
            break
        if p is not None and _reach(brain.map, anchor, p):
            return p
    return anchor


def _events(brain, rs, f):
    """A lane change on a real event: last alive, the lane's teammates all dead, the bomb
    planted or dropped away from this lane."""
    me = brain.me
    tab = _table(brain.map, me.team)
    held = tab['held']
    mates = _mates(brain)
    pos = me.pos
    if not mates:
        if getattr(brain, 'lane_event', None) != 'last alive':
            brain.lane_event = 'last alive'
            if _lane_distance(brain.route, pos) > CORRIDOR_M:      # away from its own: the lane it is on
                near = min(range(len(rs)), key=lambda i: (_lane_distance(rs[i], pos), i))
                switch_for(brain, lane=near, reason='last alive', force=True)
        return
    brain.lane_event = None
    bomb = _bomb(brain)
    if bomb is not None:
        seen = getattr(brain, 'lane_bomb', None)
        if seen is None or bomb[0].dist2d(seen) > BOMB_MOVED_M:      # planted, or dropped somewhere new
            brain.lane_bomb = bomb[0]
            fl = flanks(brain.map, me.team)
            near = min([i for i in range(len(rs)) if i not in fl] or range(len(rs)),
                       key=lambda i: _lane_distance(rs[i], bomb[0]))
            if near != brain.lane_index and _lane_distance(brain.route, bomb[0]) > BOMB_LANE_M:
                switch_for(brain, lane=near, reason='bomb', force=True)
                return
    # the teammates dealt onto this lane all dead (not moved: a mate that took another lane for
    # his role is alive, and following him would leave the lane empty)
    living = {p.player_id for p in mates}
    if brain.lane_shared and not (getattr(brain, 'lane_mates', frozenset()) & living):
        on = {}
        fl = flanks(brain.map, me.team)
        for p in mates:
            v = held.get(p.player_id)
            if v is not None and v[0] not in fl:          # (a flanker goes alone)
                on[v[0]] = on.get(v[0], 0) + 1
        if on and brain.lane_index not in on:
            near = min(on, key=lambda i: (_lane_distance(rs[i], pos), i))
            switch_for(brain, lane=near, reason='lane mates dead', force=True)


def answers(brain, pos):
    """Hunt's hook for a noise (and shape()'s for an old fight or a teammate): True when the bot
    leaves its travel for it. A bot without a lane always does. A bot with one does when it is
    being shot at, when the place is within ANSWER_M of the bot or of its lane, when it is the
    last of its team, or when the round is being finished (late, or few enemies left). Anything
    else is another lane's business: the teammates there deal with it."""
    route = getattr(brain, 'route', None)
    if route is None or pos is None:
        return True
    try:
        me = brain.me
        if brain.perception.under_fire(brain.now) or me.pos.dist2d(pos) <= ANSWER_M:
            return True
        if _lane_distance(route, pos) <= ANSWER_M:
            return True
        if brain.late_round() or not _mates(brain):
            return True
        _, other = _sides(brain)
        return sum(1 for p in brain.snap.players if _alive(p) and p.team == other) <= CLEAR_BASE_AT
    except Exception:
        return True


def off_lane(brain):
    """Hold's hook: True when the bot stands away from its lane (it came over for a fight). It
    does not camp there; it goes back to its lane."""
    route = getattr(brain, 'route', None)
    if route is None:
        return False
    try:
        return _lane_distance(route, brain.me.pos) > CORRIDOR_M
    except Exception:
        return False


def in_base(brain):
    """Hunt's hook: True while a bot with a lane is still in its own base area. It leaves
    upright and at full speed; sneaking starts at the base edge."""
    route = getattr(brain, 'route', None)
    if route is None:
        return False
    try:
        return brain.me.pos.dist2d(route[0]) < BASE_EDGE_M
    except Exception:
        return False


def shape(brain, kind, point, bad=()):
    """Hunt's pick of a travel goal, moved onto the bot's lane. kind: hunt's name for the pick
    ('push', 'post', 'roam', 'flank', 'heat', 'group'); point: hunt's own pick, returned as it
    is when the bot has no lane, for fights and teammates, and when it already lies in the
    bot's corridor; bad: hunt's list of (point, until) that proved unreachable."""
    if getattr(brain, 'route', None) is None:
        return point
    try:
        return _shape(brain, kind, point, bad)
    except Exception:
        return point


def _shape(brain, kind, point, bad):
    team, other = _sides(brain)
    rs = routes(brain.map, team, other)
    f = facts(brain.map, team, other)
    _events(brain, rs, f)
    route, lane = brain.route, brain.lane_index
    stops = _stops[(_key(brain.map), _team(team))][lane]
    near, far, last = f['near'][lane], f['far'][lane], len(route) - 1
    at = _at(brain)
    turn = max(near, int(last * TURN_BACK))
    # their base is entered only to finish a round: late, or with few of them left
    enemies = sum(1 for p in brain.snap.players if _alive(p) and p.team == other)
    finish = brain.late_round() or enemies <= CLEAR_BASE_AT
    end = last - 2 if finish else far
    if brain.lane_dir > 0 and at >= end:
        # the far end and nobody met: this lane is clear. Sweep back to the middle along the
        # lane with the fewest living teammates on it (its own when there is no other).
        held = _table(brain.map, team)['held']
        on = [0] * len(rs)
        for p in _mates(brain):
            v = held.get(p.player_id)
            if v is not None and v[0] < len(rs):
                on[v[0]] += 1
        fl = flanks(brain.map, team)
        rest = [i for i in range(len(rs)) if i != lane and i not in fl]
        if rest and switch_for(brain, lane=min(rest, key=lambda i: (on[i], i)), reason='lane clear', force=True):
            route, lane = brain.route, brain.lane_index
            stops = _stops[(_key(brain.map), _team(team))][lane]
            near, far, last = f['near'][lane], f['far'][lane], len(route) - 1
            turn = max(near, int(last * TURN_BACK))
            at = _at(brain)
        brain.lane_dir = -1
    elif brain.lane_dir < 0 and at <= turn:
        brain.lane_dir = 1
    way = brain.lane_dir
    if kind in FREE_KINDS and point is not None and answers(brain, point) \
            and not (kind == 'group' and point.dist2d(route[0]) < BASE_EDGE_M):
        return point                           # (a teammate still in the base is no reason to stay)
    if kind == 'quiet' and point is not None and _lane_distance(route, point) <= QUIET_LANE_M:
        return point                           # beside its corridor (brain/quiet.py picks it so)
    rng = brain.lane_rng
    if switches.on('wide_roam') and kind in WANDER_KINDS and point is not None \
            and _lane_distance(route, point) <= WANDER_M and rng.random() < WANDER:
        return point                           # FTB526: a look round the ground beside the lane
    start = max(at, near) if way > 0 else at   # a bot still in its base aims beyond the base edge
    if kind == 'push':
        j = _ahead(route, start, AHEAD_M, way)
        j = min(j, last if finish else far) if way > 0 else max(j, turn)
        radius = PUSH_NEAR_M
    else:
        if point is not None:
            k = min(range(len(route)), key=lambda i: route[i].dist2d(point))
            if near <= k <= far and (k - at) * way >= -3 and route[k].dist2d(point) <= CORRIDOR_M \
                    and _reach(brain.map, route[k], point):
                return point                   # hunt's own pick is in the corridor, ahead
        j = _ahead(route, start, rng.uniform(*ROAM_AHEAD_M), way)
        j = max(near, min(far, j))
        radius = SPOT_M
    for _ in range(3):
        j = _stop_near(stops, j, near if j >= near else 0, far if j <= far else last, way)
        p = _spot(brain, route[j], radius)
        if not any(p.dist2d(b) < 6.0 for b, _ in bad):
            return p
        j = max(0, min(last, j + 4 * way))
    return p


def push_point(brain, fallback):
    """Hunt's "push" goal on the bot's lane (the same as shape(brain, 'push', fallback))."""
    return shape(brain, 'push', fallback)


def guard_point(brain, task, spot):
    """Where a defender of its own site stands: on its lane, where the lane is GUARD_OUT_M from
    the site, so the defenders watch the ways in instead of sitting on the base. One per lane
    there; further defenders of the same lane stand behind him (guard_pullback; without it they
    hold the lane's middle). With guard_pullback no guard stands within GUARD_BOMB_M of where the
    bomb lies, as seen from the site: that is where the teams meet. spot: the objective state's own
    pick, returned for any other task, without a lane, or when the lane does not lead to the site."""
    from . import switches
    if getattr(brain, 'route', None) is None or getattr(task, 'note', '') != 'defend' \
            or not switches.on('lane_guards'):
        return spot
    try:
        team, other = _sides(brain)
        f = facts(brain.map, team, other)
        route, lane = brain.route, brain.lane_index
        stops = _stops[(_key(brain.map), _team(team))][lane]
        near, far = f['near'][lane], f['far'][lane]
        if min(p.dist2d(task.pos) for p in route[:far + 1]) > GUARD_REACH_M:
            return spot
        guards = _table(brain.map, team)['guards']
        me = brain.me.player_id
        alive = {p.player_id for p in _mates(brain)}
        first = not any(v == lane and pid != me and pid in alive for pid, v in guards.items())
        if not first:
            # a counter to a flank: a second defender of a lane watches a flank lane to the site
            # that nobody watches yet (flank_lanes)
            for i in sorted(flanks(brain.map, team)):
                taken = any(v == i and pid != me and pid in alive for pid, v in guards.items())
                if not taken and min(p.dist2d(task.pos) for p in routes(brain.map, team, other)[i]) <= GUARD_REACH_M \
                        and switch_for(brain, lane=i, reason='counter-flank', force=True):
                    route, lane = brain.route, brain.lane_index
                    stops = _stops[(_key(brain.map), _team(team))][lane]
                    near, far = f['near'][lane], f['far'][lane]
                    first = True
                    break
        guards[me] = lane
        own = f['own'][lane]
        ok = [i for i in range(near, far + 1) if GUARD_OUT_M <= route[i].dist2d(task.pos)]
        if switches.on('guard_pullback'):
            # not out by the bomb: where it lies (the middle, at the start) is the fight, and a
            # guard standing there is in the open between the two teams
            bomb = getattr(brain, 'lane_bomb', None)
            if bomb is not None:
                cap = max(GUARD_OUT_M, task.pos.dist2d(bomb) - GUARD_BOMB_M)
                ok = [i for i in ok if route[i].dist2d(task.pos) <= cap] or ok[:1]
        # past the place where the lanes part, so each defender has a way in of his own
        j0 = next((i for i in ok if own[i] and route[i].dist2d(task.pos) <= GUARD_FAR_M), ok[0] if ok else near)
        if first:
            j = j0
        elif switches.on('guard_pullback'):
            j = brain.lane_rng.randint(near, max(near, j0))     # behind the first, on the way to the site
        else:
            j = int(len(route) * brain.lane_rng.uniform(0.38, 0.5))
        j = _stop_near(stops, max(near, min(far, j)), near, far, 1)
        return _spot(brain, route[j], PUSH_NEAR_M)
    except Exception:
        return spot


def via(brain, task):
    """The next point of a bot going somewhere for the mode (VIA_NOTES: the carrier to the site,
    a bot after the enemy's carrier or after the lying bomb): along its lane while the place is
    still far and the lane leads nearer to it, then straight for it, so a team arrives down
    every lane instead of in one file. A carrier first moves to the lane with the most living
    teammates. Any other task: its own point."""
    pos = task.pos
    note = getattr(task, 'note', '')
    if getattr(brain, 'route', None) is None or note not in VIA_NOTES:
        return pos
    try:
        team, other = _sides(brain)
        rs = routes(brain.map, team, other)
        if note == 'deliver' and not getattr(brain, 'lane_carrier', False):
            brain.lane_carrier = True
            held = _table(brain.map, team)['held']
            on = {}
            for p in _mates(brain):
                v = held.get(p.player_id)
                if v is not None:
                    on[v[0]] = on.get(v[0], 0) + 1
            sneak = None
            fl = flanks(brain.map, team)
            if fl and brain.lane_rng.random() < SNEAK_CHANCE:
                # a sneak plant: a flank lane that passes his site, if one does
                by = sorted(fl, key=lambda i: (_lane_distance(rs[i], pos), i))
                if _lane_distance(rs[by[0]], pos) <= SNEAK_SITE_M:
                    sneak = by[0]
            if sneak is not None:
                if sneak != brain.lane_index:
                    switch_for(brain, lane=sneak, reason='sneak plant', force=True)
            elif on:
                best = max(on, key=lambda i: (on[i], -i))
                if best != brain.lane_index and on[best] > on.get(brain.lane_index, 0):
                    switch_for(brain, lane=best, reason='carrier', force=True)
        me = brain.me
        d = me.pos.dist2d(pos)
        from . import switches
        held = getattr(brain, 'lane_via', None)
        if switches.on('via_hold') and held is not None and held[0] == note and held[1].dist2d(pos) < VIA_SAME_M:
            # once straight for this place, straight it stays: near the line the bot flipped
            # between the place and its lane point each tick, and the two paths may start in
            # opposite directions (Thin Ice, the Merc grabber on the ledge by his base, 11-17)
            return pos
        if d < VIA_MIN_M:
            brain.lane_via = (note, pos)
            return pos
        p = brain.route[_ahead(brain.route, _at(brain), AHEAD_M, 1)]
        if p.dist2d(pos) < d - 5.0:
            return p
        brain.lane_via = (note, pos)
        return pos
    except Exception:
        return pos
