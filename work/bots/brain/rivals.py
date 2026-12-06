"""Rivals: a bot the player keeps killing goes after him for a while (switch rivalries, FTB488).

Player request, 2026-11-19: in a real lobby the guy you keep dropping starts coming for you. A
bot killed by the player (the room host's soldier: object ids under HUMAN_BELOW, his own when he
hosts) keeps a decaying count of those deaths (half of it gone every HALF_S). At RIVAL_AT he
becomes this bot's rival for RIVAL_S (own dice), until it has got him back GETBACKS times (one or
two), or the game (the brain) ends. While the rivalry lasts:

  - where he was: only what this bot knows the honest way: where it saw him (its own noticed
    contact), where it heard his shots (within its hearing radius, blurred as the noise is), and
    where it fell to him. Never his live position from the wire;
  - hunt gets a 'rival' pick near that spot (or a flank point beside the way there), while the
    spot is under FRESH_S old; with a lane the pick is free when lanes.answers() says so, else it
    goes on the lane as any other pick;
  - once a life, a bot with lanes takes the flank lane that runs nearest that spot, when the lane
    caps allow it (lanes.switch_for);
  - in a fight with him it backs off less (the caution roll is scaled by CAUTION);
  - a kill of him raises the taunt chance of that kill (voice.kill boost; taunt_moments' gaps,
    caps and alive-only rule stay).

Nothing here touches aim, reaction, accuracy or the trigger. Its dice are its own (seeded from the
bot's id and a label), so the brain's stream is unchanged; with the switch off nothing happens.
"""
import math
import random
import zlib

from . import switches

HUMAN_BELOW = 100        # the room host's soldier block: the player's own soldier when he hosts
HALF_S = 600.0           # half of the death count fades in this long
RIVAL_AT = 2.5           # three deaths to him a few minutes apart (or four spread over a game)
RIVAL_S = (150.0, 270.0) # how long a rivalry lasts at most
GETBACKS = (1, 2)        # it ends after this many kills of him (drawn per rivalry)
FRESH_S = 90.0           # a known spot older than this sends nobody anywhere
NEAR_M = 8.0             # the pick lies this near the spot
FLANK_FROM_M = 30.0      # past this a flank point beside the way is drawn half the time
WEIGHT = 3.0             # + 2 x aggression (hunt's other picks weigh about 1-4)
CAUTION = 0.5            # the back-off roll in a fight with him: caution x this
TAUNT_BOOST = 2.2        # the kill taunt's chance for a kill of him
LABEL = zlib.crc32(b'rivals')


def _on():
    return switches.on('rivalries')


def is_player(pid):
    return isinstance(pid, int) and 0 <= pid < HUMAN_BELOW


class Book:
    def __init__(self, pid):
        self.rng = random.Random((int(pid) * 7919) ^ LABEL)
        self.score = 0.0
        self.score_t = None
        self.rival = None
        self.until = 0.0
        self.need = 1
        self.got = 0
        self.spot = None         # (Vec3, time): where he was known to be
        self.lane_life = None    # the life a flank lane was taken for
        self.log = []


def book(brain):
    b = getattr(brain, 'rival_book', None)
    if b is None:
        b = brain.rival_book = Book(getattr(brain.me, 'player_id', 0))
    return b


def _team_of(brain, pid):
    for p in brain.snap.players:
        if p.player_id == pid:
            return p.team
    return None


def _enemy(brain, pid):
    t = _team_of(brain, pid)
    return t is not None and t != brain.me.team


def _end(b, why):
    b.log.append('rival: soldier %s no longer (%s)' % (b.rival, why))
    b.rival, b.spot, b.score, b.score_t = None, None, 0.0, None


def active(brain):
    """The rival's id, or None."""
    if not _on():
        return None
    b = getattr(brain, 'rival_book', None)
    if not isinstance(b, Book) or b.rival is None:
        return None
    if brain.now >= b.until:
        _end(b, 'time up')
        return None
    return b.rival


def observe(brain):
    """Brain's tick hook: deaths to the player, getbacks, and where he was seen or heard."""
    if not _on() or brain.snap is None:
        return
    try:
        b, me, now = book(brain), brain.me, brain.now
        from .interface import EventKind
        for ev in brain.snap.events:
            pid = ev.source_id
            if ev.kind == EventKind.KILLED and is_player(pid) and _enemy(brain, pid):
                if b.score_t is not None:
                    b.score *= 0.5 ** (max(0.0, now - b.score_t) / HALF_S)
                b.score += 1.0
                b.score_t = now
                if b.rival == pid:
                    b.spot = (me.pos, now)
                elif b.rival is None and b.score >= RIVAL_AT:
                    b.rival, b.got = pid, 0
                    b.until = now + b.rng.uniform(*RIVAL_S)
                    b.need = b.rng.choice(GETBACKS)
                    b.spot = (me.pos, now)
                    b.lane_life = None
                    b.log.append('rival: soldier %d has killed us %.1f (decayed): after him for %.0f s'
                                 % (pid, b.score, b.until - now))
            elif ev.kind == EventKind.KILL and pid is not None and pid == b.rival:
                b.got += 1
                if b.got >= b.need:
                    _end(b, 'got him back %d' % b.got)
            elif ev.kind == EventKind.SHOT_HEARD and pid is not None and pid == b.rival \
                    and ev.pos is not None and me.alive:
                d = me.pos.dist(ev.pos)
                if d <= brain.skill.hearing_radius:
                    s = 1.5 + d * (0.22 - 0.14 * brain.skill.level)
                    from .interface import Vec3
                    b.spot = (Vec3(ev.pos.x + b.rng.gauss(0.0, s), ev.pos.y + b.rng.gauss(0.0, s), ev.pos.z), now)
        rid = active(brain)
        if rid is None or not me.alive:
            return
        c = brain.perception.contacts.get(rid)
        if c is not None and c.noticed and c.visible:
            b.spot = (c.pos, now)
        _flank_lane(brain, b)
    except Exception:
        pass


def lines(brain):
    """Log lines since the last call (the runner notes them)."""
    b = getattr(brain, 'rival_book', None)
    if not isinstance(b, Book) or not b.log:
        return []
    out, b.log = b.log, []
    return out


def _spot(brain, b):
    if b.spot is None or brain.now - b.spot[1] > FRESH_S:
        return None
    return b.spot[0]


def _flank_lane(brain, b):
    """Once a life: the flank lane that runs nearest his spot, if it is nearer than our own."""
    if b.lane_life == getattr(brain, 'lives', 0) or getattr(brain, 'route', None) is None \
            or brain.state.name == 'respawn' or not switches.on('flank_lanes'):
        return
    spot = _spot(brain, b)
    if spot is None:
        return
    b.lane_life = getattr(brain, 'lives', 0)
    from . import lanes
    team, other = lanes._sides(brain)
    rs = lanes.routes(brain.map, team, other)
    fl = [i for i in lanes.flanks(brain.map, team) if i < len(rs)]
    if not fl:
        return
    near = lambda r: min(q.dist2d(spot) for q in r[::2])
    best = min(fl, key=lambda i: (near(rs[i]), i))
    if near(rs[best]) + 10.0 < near(brain.route) and lanes.switch_for(brain, lane=best, reason='rival'):
        b.log.append('rival: flank lane %d toward soldier %d' % (best, b.rival))


def option(brain, persona):
    """Hunt's 'rival' pick: (weight, 'rival', point), or None."""
    if active(brain) is None:
        return None
    try:
        b = book(brain)
        spot = _spot(brain, b)
        if spot is None:
            return None
        me, rng = brain.me, b.rng
        d = me.pos.dist2d(spot)
        target = spot
        if d > FLANK_FROM_M and rng.random() < 0.5:
            from .interface import Vec3
            ang = me.pos.yaw_to(spot) + rng.choice((-1.0, 1.0)) * math.pi / 2.0
            reach = d * rng.uniform(0.25, 0.4)
            target = Vec3((me.pos.x + spot.x) / 2.0 + math.cos(ang) * reach,
                          (me.pos.y + spot.y) / 2.0 + math.sin(ang) * reach, spot.z)
        point = brain.map.random_point(rng, near=target, radius=NEAR_M)
        return (WEIGHT + 2.0 * persona.aggression, 'rival', point)
    except Exception:
        return None


def free(brain, point):
    """Hunt's hook: a rival pick the lane leaves alone (lanes.answers)."""
    from . import lanes
    return lanes.answers(brain, point)


def caution(brain, target_id):
    """Engage's hook: the back-off roll's scale in a fight with target_id."""
    return CAUTION if target_id is not None and target_id == active(brain) else 1.0


def taunt_boost(brain, victim):
    """Runner's hook: the kill taunt's chance scale for a kill of `victim`."""
    try:
        return TAUNT_BOOST if brain is not None and victim == active(brain) else 1.0
    except Exception:
        return 1.0
