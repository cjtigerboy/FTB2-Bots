"""FTB425 late-round clutch (switch clutch_play): the last bot alive on its team, with enemies
left, plays slower and smarter. It already never holds or camps (last_alive), and the roles send
it to the bomb or the defuse (FTB127). Added: travelling with no fight on, it walks (CLUTCH_SPEED)
once it nears where the enemy was last heard or seen (NEAR_M), instead of running in, and it
always watches the last spot it saw a man (last_seen_aim). Not in the last LATE_S of a round,
not with the bomb in hand, and never in a fight."""
from .interface import GameMode, RoundPhase
from .perception import is_enemy

SWITCH = 'clutch_play'
CLUTCH_SPEED = 0.6
NEAR_M = 35.0
LATE_S = 40.0
STATES = ('hunt', 'investigate')


def active(brain):
    from . import switches
    if not switches.on(SWITCH):
        return False
    snap = brain.snap
    if snap is None or snap.match.mode == GameMode.FREE_FOR_ALL or snap.match.phase != RoundPhase.LIVE:
        return False
    if not brain.last_alive():
        return False
    me = snap.me
    return any(p.alive and is_enemy(me.team, p.team, snap.match.mode) for p in snap.players)


def shape(brain, want):
    if brain.state.name not in STATES or want.target_id is not None or want.move_to is None:
        return
    if brain.me.carrying or not active(brain):
        return
    tl = getattr(brain.snap.match, 'time_left', 0.0) or 0.0
    if 0.0 < tl < LATE_S:
        return
    me, now = brain.me, brain.now
    near = False
    s = brain.perception.best_suspect(me, now)
    if s is not None and me.pos.dist2d(s.pos) < NEAR_M:
        near = True
    c = brain.perception.last_lost(now, within=15.0)
    if c is not None and me.pos.dist2d(c.pos) < NEAR_M:
        near = True
    if near and not brain.perception.under_fire(now, 3.0):
        want.speed = min(want.speed, CLUTCH_SPEED)
