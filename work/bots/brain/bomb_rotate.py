"""Rotations (FTB430; switch bomb_rotate).

In a 2013 lobby the defence moved with the bomb: "they got it", "bomb's coming left", "it's
planted". Players on their own half who were not in a fight turned toward the lane the bomb was
on, a second or a few after the news, and one or two stayed where they were in case it was a
feint.

What a bot goes by is what the game tells everyone: who holds the bomb (the bomb state's
holder), where it lay when he took it, where it was planted, and where this bot itself last saw
the carrier (perception contacts; no wallhack). From that, the lane (brain/lanes.py) nearest the
bomb is "its" lane. An event is the pickup, the carrier seen nearer another lane on our half, or
the plant. On each event every bot draws a reaction of 1-4 s (sharper bots react faster). When
it is up, a bot that is not fighting (no target, not under fire), not carrying, on its own half
of the map and on another lane, switches to the bomb's lane and walks to that lane's approach to
its site (APPROACH_M from it), unless it would be the last of its lane there, fewer than KEEP
(one or two, drawn per event for the team) of its teammates would stay on their own half off
the bomb's lane, or as many have rotated already as stay (about half go): then it stays.

Hooks: hunt's update (steer: a fresh destination) and the objective state's hold for a defender
(guard_moved: the guard spot is picked again, on the new lane).
"""
import random
import zlib

from .interface import ObjectiveKind

LABEL = zlib.crc32(b'bomb_rotate')
REACT_S = (1.0, 4.0)
STALE_S = 20.0              # an event older than this when the bot is free again is let go
KEEP = (1, 2)               # teammates left off the bomb's lane on the own half
APPROACH_M = (32.0, 55.0)   # the rotate goal: this far out from the site along the bomb's lane

_teams = {}                 # team value -> {event key: set of bots that rotated}


def reset():
    _teams.clear()


def _rng(brain):
    r = getattr(brain, '_rot_rng', None)
    if r is None:
        pid = int(getattr(brain.me, 'player_id', 0))
        r = brain._rot_rng = random.Random(LABEL ^ (pid * 7919))
    return r


def _sites(brain):
    """(own site, enemy site) from the DEFEND objectives, or None."""
    team = brain.me.team
    own = other = None
    for o in getattr(brain.snap.match, 'objectives', None) or ():
        if o.kind == ObjectiveKind.DEFEND:
            if o.owner == team:
                own = o.pos
            else:
                other = o.pos
    if own is None or other is None:
        return None
    return own, other


def bomb_hint(brain):
    """(kind, carrier or None, where) of the bomb as this bot knows it, when it threatens our
    site: planted at our base, or carried by an enemy. None otherwise."""
    team = brain.me.team
    objs = getattr(brain.snap.match, 'objectives', None) or ()
    for o in objs:
        if o.kind == ObjectiveKind.DISARM and o.for_team == team and o.state != 'done':
            return 'planted', None, o.pos
    players = {p.player_id: p for p in brain.snap.players}
    for o in objs:
        if o.kind == ObjectiveKind.PICKUP and o.carrier is not None:
            holder = players.get(o.carrier)
            if holder is None or holder.team == team or o.carrier == brain.me.player_id:
                return None
            c = brain.perception.contacts.get(o.carrier)
            if c is not None and c.noticed and brain.now - c.last_seen < 8.0:
                return 'carried', o.carrier, c.pos
            return 'picked', o.carrier, o.pos
    return None


def _lane_of(brain, point):
    from . import lanes
    team, other = lanes._sides(brain)
    rs = lanes.routes(brain.map, team, other)
    if not rs:
        return None, rs
    fl = lanes.flanks(brain.map, team)
    main = [i for i in range(len(rs)) if i not in fl] or list(range(len(rs)))
    return min(main, key=lambda i: (lanes._lane_distance(rs[i], point), i)), rs


def _event(brain):
    """The current event key and its lane, or (None, None)."""
    hint = bomb_hint(brain)
    if hint is None:
        return None, None
    sites = _sites(brain)
    if sites is None:
        return None, None
    kind, carrier, where = hint
    lane, _ = _lane_of(brain, where)
    if lane is None:
        return None, None
    own, other = sites
    if kind == 'carried' and where.dist2d(own) > where.dist2d(other):
        kind = 'picked'                  # still on his half: the lane it was picked up near holds
        prev = getattr(brain, '_rot_key', None)
        if prev is not None and prev[0] in ('picked', 'carried') and prev[1] == carrier:
            return prev, prev[2]
    return (kind, carrier, lane), lane


def _free(brain):
    me = brain.me
    if getattr(me, 'carrying', False) or not getattr(me, 'alive', True):
        return False
    if brain.perception.pick_target(me) is not None or brain.perception.under_fire(brain.now, 2.0):
        return False
    return True


def step(brain):
    """A rotate goal (brain point) when this bot rotates now, else None."""
    from . import lanes
    if not lanes._usable(brain) or getattr(brain, 'route', None) is None:
        return None
    key, lane = _event(brain)
    if key is None:
        return None
    now = brain.now
    if key != getattr(brain, '_rot_key', None):
        rng = _rng(brain)
        lvl = float(getattr(brain.skill, 'level', 0.5))
        lo, hi = REACT_S
        brain._rot_key = key
        brain._rot_due = now + lo + (hi - lo) * rng.random() * (1.0 - 0.5 * lvl)
        brain._rot_done = False
        return None
    if getattr(brain, '_rot_done', True) or now < brain._rot_due:
        return None
    if now - brain._rot_due > STALE_S:
        brain._rot_done = True
        return None
    if not _free(brain):
        return None                      # fighting: the news waits until he is free
    brain._rot_done = True
    sites = _sites(brain)
    own, other = sites
    me = brain.me
    if me.pos.dist2d(own) > me.pos.dist2d(other):
        return None                      # on their half: an attacker, not a defender
    if brain.lane_index == lane:
        return None                      # already on that lane
    team = me.team
    tab = _teams.setdefault(getattr(team, 'value', team), {})
    if len(tab) > 64:
        tab.clear()
    went = tab.setdefault(key, set())
    keep_n = KEEP[zlib.crc32(repr(key).encode()) % len(KEEP)]
    held = lanes._table(brain.map, team)['held']
    stay = [p for p in lanes._mates(brain) if p.player_id not in went and p.pos.dist2d(own) <= p.pos.dist2d(other)
            and (held.get(p.player_id) or (None,))[0] != lane]
    mine = [p for p in stay if (held.get(p.player_id) or (None,))[0] == brain.lane_index]
    if len(stay) < keep_n or not mine or len(went) >= len(stay):
        lanes._note(brain, brain.lane_index, 'rotate: stays on its lane')
        return None
    if not lanes.switch_for(brain, lane=lane, reason='rotate', force=True):
        return None
    went.add(me.player_id)
    route = brain.route
    want = _rng(brain).uniform(*APPROACH_M)
    j = min(range(len(route)), key=lambda i: (abs(route[i].dist2d(own) - want), i))
    return lanes._spot(brain, route[j], lanes.PUSH_NEAR_M)


def steer(brain, hunt):
    """Hunt's hook: a rotation gives the hunt a fresh destination."""
    p = step(brain)
    if p is None:
        return False
    hunt.dest = brain.map.nearest_walkable(p)
    hunt.dest_kind = 'rotate'
    hunt.leg_started = brain.now
    hunt.ahead = None
    hunt.fails = 0
    hunt.nopath_since = None
    hunt.sneaking = False
    hunt.leg_len = brain.me.pos.dist2d(hunt.dest) if hunt.dest is not None else 0.0
    return True


def guard_moved(brain, task):
    """The objective state's hook for a defender's hold: True when it rotated (pick the guard
    spot again; lanes.guard_point puts it on the new lane)."""
    if getattr(task, 'note', '') != 'defend':
        return False
    return step(brain) is not None
