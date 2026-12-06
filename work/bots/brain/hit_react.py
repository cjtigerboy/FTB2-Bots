"""FTB422 hit reactions (switch hit_react): a bot that gets clipped reacts instead of tanking it.
In a fight it jukes (its strafe turns the other way at once) or ducks (a crouch for a moment);
out of a fight it breaks sideways off the line the shot came from for a moment before the usual
answer (turning on the noise, investigate) takes over. Some hits get no reaction (players
froze too), and one reaction per REST_S at most.

No aim change here: the flinch the aim model already gives a hit is unchanged."""
import math

from .interface import EventKind, Stance, Vec3
from .tactics import state_of, tactic_rng

SWITCH = 'hit_react'
CHANCE = 0.7           # share of hits that get a reaction
REST_S = 1.2
DUCK_S = (0.35, 0.7)
BREAK_S = (0.4, 0.8)
FREE = ('hunt', 'hold', 'investigate')   # out-of-fight states a break may take over


class _St:
    def __init__(self):
        self.kind = None
        self.until = -1.0
        self.last = -100.0
        self.side = None       # a world direction for a break


def observe(brain):
    st = state_of(brain, 'hit_react', _St)
    me, now = brain.me, brain.now
    if not me.alive:
        st.kind = None
        return
    for ev in brain.snap.events:
        if ev.kind != EventKind.DAMAGE_TAKEN or now - st.last < REST_S:
            continue
        rng = tactic_rng(brain, 'hit_react')
        st.last = now
        if rng.random() > CHANCE or me.stance == Stance.PRONE:
            continue
        name = brain.state.name
        if name == 'engage':
            eng = brain.state
            if rng.random() < 0.6 and hasattr(eng, 'strafe_dir'):
                eng.strafe_dir = -eng.strafe_dir
                eng.strafe_started = now
                eng.strafe_flip_at = now + rng.uniform(0.4, 0.9)
                st.kind, st.until = 'juke', now + 0.4
            else:
                st.kind, st.until = 'duck', now + rng.uniform(*DUCK_S)
        elif name in FREE and ev.pos is not None:
            b = me.pos.yaw_to(ev.pos) + rng.choice((-1.0, 1.0)) * math.pi / 2.0
            st.side = Vec3(math.cos(b), math.sin(b), 0.0)
            st.kind, st.until = 'break', now + rng.uniform(*BREAK_S)


def shape(brain, want):
    st = state_of(brain, 'hit_react', _St)
    now = brain.now
    if st.kind is None or now >= st.until:
        st.kind = None
        return
    name = brain.state.name
    if st.kind == 'duck' and name == 'engage' and want.stance == Stance.STAND:
        want.stance = Stance.CROUCH
    elif st.kind == 'break' and name in FREE and not want.interact and st.side is not None:
        want.move_to = None
        want.move_dir = st.side
        want.stance = Stance.STAND
