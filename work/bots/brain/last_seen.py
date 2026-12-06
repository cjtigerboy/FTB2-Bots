"""FTB416 last-known spot (switch last_seen_aim): a bot remembers where it last saw an enemy it
had noticed and, while it walks or holds, keeps its view on that spot for a while (pre-aim),
the way players watch the corner a man ducked behind, instead of looking away at once.

It is a look only: the point is where the man was last SEEN (never where he is now), no fire,
no lock, no target; the aim model turns the view at its usual pace. Not every bot does it (a
roll per life, more often for better players), and the memory fades after KEEP_S."""
import math

from .interface import Vec3, wrap_angle
from .tactics import state_of, tactic_rng

SWITCH = 'last_seen_aim'
KEEP_S = (7.0, 12.0)          # how long a spot is watched after the man was lost
NEAR_M, FAR_M = 3.0, 45.0     # spots closer or farther are not watched
FRONT = math.radians(110.0)   # walking, the spot must be within this of the way the bot goes
STATES = ('hunt', 'hold', 'investigate', 'objective')
EYE_H = 1.2


class _St:
    def __init__(self):
        self.lives = -1
        self.roll = 1.0
        self.spot = None          # (pos, last_seen, player_id, keep)


def _st(brain):
    st = state_of(brain, 'last_seen', _St)
    if st.lives != brain.lives:
        st.lives = brain.lives
        st.spot = None
        st.roll = tactic_rng(brain, 'last_seen').random()
    return st


def observe(brain):
    st = _st(brain)
    if not brain.me.alive:
        st.spot = None
        return
    now = brain.now
    best = st.spot
    for c in brain.perception.contacts.values():
        if c.noticed and c.visible and best is not None and c.player_id == best[2]:
            best = None                          # back in sight: the fight has him
        elif c.noticed and not c.visible and (best is None or c.last_seen > best[1]):
            best = (c.pos, c.last_seen, c.player_id, tactic_rng(brain, 'last_seen').uniform(*KEEP_S))
    if best is not None:
        if now - best[1] > best[3]:
            best = None
        else:
            alive = {p.player_id: p.alive for p in brain.snap.players}
            if not alive.get(best[2], False):
                best = None                      # he is dead: nothing to watch
    st.spot = best


def wants(brain, force=False):
    """The spot to watch now, or None."""
    st = _st(brain)
    if st.spot is None:
        return None
    if not force and st.roll > 0.45 + 0.45 * brain.skill.level:
        return None
    pos = st.spot[0]
    d = brain.me.pos.dist2d(pos)
    if not NEAR_M <= d <= FAR_M:
        return None
    return pos


def shape(brain, want, force=False):
    if brain.state.name not in STATES or want.target_id is not None or want.fire or want.interact \
            or want.look_at is not None:
        return
    from . import clutch
    pos = wants(brain, force=force or clutch.active(brain))
    if pos is None:
        return
    me = brain.me
    moving = want.move_to is not None or (want.move_dir is not None and want.move_dir.length2d() > 0.1)
    if moving and abs(wrap_angle(me.pos.yaw_to(pos) - brain.move_heading())) > FRONT:
        return                                   # nobody walks backwards to watch a corner
    want.look_at = Vec3(pos.x, pos.y, pos.z + EYE_H)
    want.look_yaw = None
