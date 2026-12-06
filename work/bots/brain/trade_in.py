"""FTB417 trading kills (switch trade_in): when a teammate drops close by, one of the two
nearest bots pushes in at once, at a run, to trade the kill or get him up, instead of carrying
on with what it was doing. The revive itself is the existing job (FTB201): a bot in reach of
the downed mate takes that first. The push is the existing investigate state, pointed at the
place the mate fell (a strong, fresh lead) and walked upright at full speed.

Not for a bot in a fight, the bomb carrier, or one on an urgent objective job. The roles' trade
push (FTB127, after a kill on each side) is a different thing and stays as it was."""
from .interface import EventKind, Stance
from .perception import is_enemy
from .tactics import state_of, tactic_rng

SWITCH = 'trade_in'
RANGE_M = 30.0        # a mate down farther away is not this bot's trade
NEAREST = 2           # only the two nearest teammates go
GO_S = 10.0           # the push is fresh this long
WEIGHT = 3.0          # the lead it leaves (a hit marker is 2.0, a heard shot up to 1.0)


class _St:
    def __init__(self):
        self.go = None        # (pos, until)
        self.fresh = False


def observe(brain):
    st = state_of(brain, 'trade_in', _St)
    snap, me, now = brain.snap, brain.me, brain.now
    if not me.alive:
        st.go, st.fresh = None, False
        return
    if st.go is not None and now >= st.go[1]:
        st.go, st.fresh = None, False
    for ev in snap.events:
        if ev.kind != EventKind.TEAMMATE_DOWN or ev.pos is None:
            continue
        if me.carrying or brain.state.name == 'engage':
            continue
        if brain.state.name == 'objective' and brain.objective_urgent():
            continue
        d = me.pos.dist2d(ev.pos)
        if d > RANGE_M:
            continue
        mode = snap.match.mode
        nearer = sum(1 for p in snap.players if p.alive and p.player_id != me.player_id
                     and not is_enemy(me.team, p.team, mode) and p.pos.dist2d(ev.pos) < d)
        if nearer >= NEAREST:
            continue
        rng = tactic_rng(brain, 'trade_in')
        if rng.random() > 0.5 + 0.4 * brain.persona.aggression:
            continue
        st.go, st.fresh = (ev.pos, now + GO_S), True
        brain.perception._add_suspect(ev.pos, now, WEIGHT)


def active(brain):
    st = state_of(brain, 'trade_in', _St)
    return st.go is not None and brain.now < st.go[1]


def _leave(ctx):
    st = state_of(ctx, 'trade_in', _St)
    if st.fresh and active(ctx):
        st.fresh = False
        return 'investigate'
    return None


leave_hunt = _leave
leave_hold = _leave


def shape(brain, want):
    if brain.state.name == 'investigate' and active(brain) and want.move_to is not None:
        want.speed = 1.0                     # running in, not creeping
        want.stance = Stance.STAND
