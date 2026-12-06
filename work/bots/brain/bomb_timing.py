"""Smarter bomb timing (FTB434; switch bomb_timing).

Three things a decent 2013 Demolition player did with the bomb, each now and then, by persona
and skill, on the existing lanes (brain/lanes.py) and objective jobs (brain/objectives.py). The
fuse rules stay as they are: 30 s from the plant, 5 s to plant and to defuse, and the runner's
own checks (net/runner/objectives.py) still decide whether a plant or defuse may start.

Late plant (deliver): a carrier near the enemy site who knows of defenders on it (seen by him in
the last few seconds) sometimes holds back where he is for 8-18 s instead of walking into them:
until a teammate reaches the site, the defenders are gone from his memory, or the round clock
says go (time left for the walk, the plant and the whole fuse, with a margin). Patient, sharper
carriers wait more often, aggressive ones rarely.

Ninja defuse (disarm): a defuser going to our planted bomb, with enemies he knows of near it and
teammates there to keep them busy, sometimes comes in from the side: to a point beside the bomb
off the enemies' line, crouched and slow, and straight in from there. Only when the fuse leaves
time for the long way (crouch pace, the 5 s defuse and a margin); otherwise he runs in as before.
Sneaky, sharper players do it more.

Fake push (deliver and hunt): when a carrier sets off, now and then two teammates nearest to
another lane go loud down that lane toward the enemy site (upright, full speed) while the carrier
holds a few seconds, then he goes on down his own lane. What the decoys draw is whatever the other
team hears and sees of them. They make no shots: bots fire only at an enemy in view, and gunfire
at nothing is not something to fake on the wire.

Each part draws from a random stream of its own per bot.
"""
import math
import random
import zlib

from .interface import Stance, Vec3

LABEL = zlib.crc32(b'bomb_timing')
FUSE_S = 30.0
PLANT_S = 5.0
DEFUSE_S = 5.0

WAIT_NEAR_M = 40.0          # late plant: rolled once a carry, this near the site
SITE_M = 15.0               # "on site": this near the site or the bomb
SEEN_S = 6.0                # an enemy seen this long ago still counts
WAIT_S = (8.0, 18.0)
WAIT_MARGIN_S = 8.0
RUN_MPS = 4.5               # straight run, for the clock sums
CROUCH_MPS = 2.2

NINJA_FAR_M = 10.0          # ninja: only from farther than this
NINJA_SIDE_M = 8.0          # side point: this far beside the bomb, off the enemies' line
NINJA_BACK_M = 2.0          # ... and this far on the far side from them
NINJA_IN_M = 3.0            # at the side point: straight in
MATES_M = 30.0
NINJA_MARGIN_S = 3.0

FAKE_FAR_M = 60.0           # fake push: decided when the carrier is still this far out
FAKE_MATES = 3              # living teammates needed
FAKE_LEAD_S = (5.0, 9.0)    # the carrier holds this long
FAKE_FOR_S = 25.0
FAKE_SITE_M = (38.0, 50.0)  # decoys go to their lane's point this far from the enemy site

_fakes = {}                 # team value -> {'carrier', 'lane', 'fakers', 'start', 'until', 'done'}


def reset():
    _fakes.clear()


def _rng(brain, part):
    key = '_bt_rng_' + part
    r = getattr(brain, key, None)
    if r is None:
        pid = int(getattr(brain.me, 'player_id', 0))
        r = random.Random(LABEL ^ zlib.crc32(part.encode()) ^ (pid * 7919))
        setattr(brain, key, r)
    return r


def _p(brain, name, default=0.5):
    return float(getattr(brain.persona, name, default))


def _level(brain):
    return float(getattr(brain.skill, 'level', 0.5))


def known_near(brain, point, radius, within=SEEN_S):
    """Enemies this bot noticed in the last `within` s, last seen within radius of point."""
    now = brain.now
    return [c for c in brain.perception.contacts.values()
            if c.noticed and now - c.last_seen <= within and c.pos.dist2d(point) <= radius]


def _mates(brain):
    me = brain.me
    return [p for p in brain.snap.players if p.alive and p.team == me.team and p.player_id != me.player_id]


# ------------------------------------------------------------------ late plant and fake lead
def deliver(brain, task, want):
    """The objective state's hook for the carrier's walk (note 'deliver'): may hold him where
    he is (want.move_to = None). True while holding."""
    me, now = brain.me, brain.now
    site = task.pos
    d = me.pos.dist2d(site)
    st = getattr(brain, '_bt_carry', None)
    life = getattr(brain, 'lives', 0)
    if st is None or st['life'] != life:
        st = brain._bt_carry = {'life': life, 'rolled': False, 'until': None, 'fake': False}
    _maybe_fake(brain, st, d)
    hold = None
    fk = _fakes.get(getattr(me.team, 'value', me.team))
    if fk is not None and fk['carrier'] == me.player_id and now < fk['start'] + fk['lead']:
        hold = 'fake lead'
    if hold is None:
        hold = _late(brain, st, site, d)
    if hold is None:
        return False
    want.move_to = None
    want.look_at = site + (0.0, 0.0, 1.0)
    want.note = 'deliver'
    return True


def _need(d):
    return FUSE_S + PLANT_S + d / RUN_MPS + WAIT_MARGIN_S


def _late(brain, st, site, d):
    now = brain.now
    left = float(getattr(brain.snap.match, 'time_left', 0.0) or 0.0)
    if st['until'] is not None:
        on_site = any(p.pos.dist2d(site) <= SITE_M for p in _mates(brain))
        gone = not known_near(brain, site, SITE_M, SEEN_S * 2.0)
        clock = left > 0.0 and left <= _need(d)
        if now >= st['until'] or on_site or gone or clock or d > WAIT_NEAR_M * 1.5:
            st['until'] = None
            return None
        return 'late plant'
    if st['rolled'] or d > WAIT_NEAR_M:
        return None
    if not known_near(brain, site, SITE_M):
        return None
    st['rolled'] = True
    rng = _rng(brain, 'late')
    chance = 0.1 + 0.35 * _p(brain, 'patience', 0.3) + 0.25 * _level(brain) - 0.25 * _p(brain, 'aggression')
    if rng.random() >= max(0.05, min(0.55, chance)):
        return None
    wait = rng.uniform(*WAIT_S)
    if left > 0.0:
        spare = left - _need(d)
        if spare < 6.0:
            return None
        wait = min(wait, spare)
    st['until'] = now + wait
    return 'late plant'


def _maybe_fake(brain, st, d):
    from . import lanes
    if st['fake'] or d < FAKE_FAR_M or getattr(brain, 'route', None) is None or not lanes._usable(brain):
        st['fake'] = True if d < FAKE_FAR_M else st['fake']
        return
    st['fake'] = True
    me, now = brain.me, brain.now
    team_key = getattr(me.team, 'value', me.team)
    old = _fakes.get(team_key)
    if old is not None and now < old['until'] and old['start'] <= now:
        return
    mates = _mates(brain)
    if len(mates) < FAKE_MATES:
        return
    rng = _rng(brain, 'fake')
    chance = 0.15 + 0.2 * _level(brain) + 0.1 * _p(brain, 'objective_focus')
    if rng.random() >= chance:
        return
    team, other = lanes._sides(brain)
    rs = lanes.routes(brain.map, team, other)
    fl = lanes.flanks(brain.map, team)
    rest = [i for i in range(len(rs)) if i != brain.lane_index and i not in fl]
    if not rest:
        return
    lane = rng.choice(rest)
    escort = min(mates, key=lambda p: (p.pos.dist2d(me.pos), p.player_id))
    pick = sorted((p for p in mates if p.player_id != escort.player_id),
                  key=lambda p: (lanes._lane_distance(rs[lane], p.pos), p.player_id))[:2]
    if len(pick) < 2:
        return
    _fakes[team_key] = {'carrier': me.player_id, 'lane': lane, 'fakers': {p.player_id for p in pick},
                        'start': now, 'until': now + FAKE_FOR_S, 'done': set(),
                        'lead': rng.uniform(*FAKE_LEAD_S)}
    lanes._note(brain, brain.lane_index, 'fake push on lane %d' % lane)


def fake_push(brain, hunt):
    """Hunt's hook: a decoy of the team's fake push gets its loud run down the fake lane."""
    from . import lanes
    me, now = brain.me, brain.now
    fk = _fakes.get(getattr(me.team, 'value', me.team))
    if fk is None or me.player_id not in fk['fakers'] or me.player_id in fk['done'] \
            or not fk['start'] <= now < fk['until'] or getattr(brain, 'route', None) is None:
        return False
    fk['done'].add(me.player_id)
    if brain.lane_index != fk['lane'] and not lanes.switch_for(brain, lane=fk['lane'], reason='fake push', force=True):
        return False
    sites = [o.pos for o in getattr(brain.snap.match, 'objectives', None) or ()
             if getattr(o, 'obj_id', '').startswith('guard_') and o.owner != me.team]
    route = brain.route
    if sites:
        want = _rng(brain, 'fake').uniform(*FAKE_SITE_M)
        j = min(range(len(route)), key=lambda i: (abs(route[i].dist2d(sites[0]) - want), i))
    else:
        j = int(len(route) * 0.65)
    p = brain.map.nearest_walkable(route[j])
    hunt.dest, hunt.dest_kind = p, 'push'
    hunt.leg_started, hunt.ahead, hunt.fails, hunt.nopath_since = now, None, 0, None
    hunt.sneaking = False
    hunt.leg_len = me.pos.dist2d(p)
    brain.lane_dir = 1
    return True


# ------------------------------------------------------------------------ ninja defuse
def disarm(brain, task, want):
    """The objective state's hook for the walk to our planted bomb (note 'disarm'): may send
    the defuser round by a side point, crouched. True while it does."""
    me, now = brain.me, brain.now
    bomb = task.pos
    st = getattr(brain, '_bt_plant', None)
    key = (round(bomb.x), round(bomb.y))
    if st is None or st['key'] != key:
        st = brain._bt_plant = {'key': key, 't': now, 'rolled': False, 'side': None}
    left = FUSE_S - (now - st['t'])
    d = me.pos.dist2d(bomb)
    if st['side'] is not None:
        side = st['side']
        ds = me.pos.dist2d(side)
        straight = d / RUN_MPS + DEFUSE_S + NINJA_MARGIN_S
        if ds <= NINJA_IN_M or d <= NINJA_IN_M * 2.0 or left < straight + 2.0:
            st['side'] = None
            if ds <= NINJA_IN_M or d <= NINJA_IN_M * 2.0:
                _sneak(brain, want, bomb)
                return True
            return False
        _sneak(brain, want, side)
        return True
    if st['rolled'] or d <= NINJA_FAR_M:
        return False
    enemies = known_near(brain, bomb, SITE_M, 8.0)
    if not enemies:
        return False
    if not any(p.pos.dist2d(bomb) <= MATES_M for p in _mates(brain)):
        return False                       # nobody there to keep them busy
    st['rolled'] = True
    rng = _rng(brain, 'ninja')
    chance = 0.25 + 0.45 * _p(brain, 'sneak', 0.2) + 0.2 * _level(brain)
    if rng.random() >= min(0.8, chance):
        return False
    side = _side_point(brain, bomb, enemies)
    if side is None:
        return False
    long_way = (me.pos.dist2d(side) + side.dist2d(bomb)) / CROUCH_MPS + DEFUSE_S + NINJA_MARGIN_S
    if long_way > left:
        return False
    st['side'] = side
    _sneak(brain, want, side)
    return True


def _side_point(brain, bomb, enemies):
    tx = sum(c.pos.x for c in enemies) / len(enemies)
    ty = sum(c.pos.y for c in enemies) / len(enemies)
    ux, uy = bomb.x - tx, bomb.y - ty
    n = math.hypot(ux, uy)
    if n < 0.5:
        return None
    ux, uy = ux / n, uy / n
    me = brain.me.pos
    cands = []
    for s in (1.0, -1.0):
        c = Vec3(bomb.x - uy * NINJA_SIDE_M * s + ux * NINJA_BACK_M, bomb.y + ux * NINJA_SIDE_M * s + uy * NINJA_BACK_M, bomb.z)
        try:
            w = brain.map.nearest_walkable(c)
        except Exception:
            continue
        if w is None or w.dist2d(c) > 4.0:
            continue
        cands.append((w.dist2d(me), w))
    if not cands:
        return None
    return min(cands, key=lambda t: t[0])[1]


def _sneak(brain, want, point):
    want.move_to = point
    want.speed = 0.6
    want.stance = Stance.CROUCH
    want.note = 'disarm'
    brain._bt_sneak_t = brain.now


def sneaking(brain):
    """The runner's hook: this tick's walk is a ninja defuse (it keeps the crouch)."""
    return brain is not None and getattr(brain, '_bt_sneak_t', None) == getattr(brain, 'now', None)
