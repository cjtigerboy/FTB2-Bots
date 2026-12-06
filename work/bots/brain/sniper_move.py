"""FTB421 sniper relocation (switch sniper_relocate): a sniper that gets a kill or two from one
spot moves on (as real snipers did, so they are not farmed): its hold ends, it does not sit
within MOVE_M of that spot again for AVOID_S, and hunt takes it to another post.

A sniper: the role (FTB127) is sniper or camper, or the persona is, or the primary weapon is a
sniper rifle. How many kills before it moves is rolled per spot: one or two."""
from .interface import EventKind, Slot
from .tactics import state_of, tactic_rng

SWITCH = 'sniper_relocate'
SPOT_M = 8.0          # kills within this of each other count as from one spot
MOVE_M = 15.0         # no hold this close to a burned spot ...
AVOID_S = 60.0        # ... for this long


class _St:
    def __init__(self):
        self.lives = -1
        self.kills = []        # positions of this life's kills
        self.need = 2
        self.burned = []       # (pos, until)
        self.move = False


def _st(brain):
    st = state_of(brain, 'sniper_move', _St)
    if st.lives != brain.lives:
        st.lives, st.kills, st.move = brain.lives, [], False
        st.need = tactic_rng(brain, 'sniper_move').choice((1, 2, 2))
    return st


def is_sniper(brain):
    roles = getattr(brain, 'roles', None)
    if roles is not None and roles.role in ('sniper', 'camper'):
        return True
    if brain.persona.key in ('sniper', 'camper'):
        return True
    w = brain.me.weapons.get(Slot.PRIMARY) if brain.me is not None else None
    return w is not None and brain.weapon_meta(w.item).get('cls') == 'sniper'


def observe(brain):
    st = _st(brain)
    now, me = brain.now, brain.me
    st.burned = [(p, u) for p, u in st.burned if u > now]
    if not me.alive:
        return
    for ev in brain.snap.events:
        if ev.kind != EventKind.KILL or not is_sniper(brain):
            continue
        st.kills.append(me.pos)
        here = [k for k in st.kills if k.dist2d(me.pos) < SPOT_M]
        if len(here) >= st.need:
            st.burned.append((me.pos, now + AVOID_S))
            st.kills = [k for k in st.kills if k.dist2d(me.pos) >= SPOT_M]
            st.need = tactic_rng(brain, 'sniper_move').choice((1, 2, 2))
            st.move = True
            hunt = brain.states.get('hunt')
            if hunt is not None and hasattr(hunt, 'bad'):
                hunt.bad.append((me.pos, now + AVOID_S))
                hunt.dest = None


def burned(brain, pos=None):
    st = _st(brain)
    pos = pos or brain.me.pos
    return any(pos.dist2d(p) < MOVE_M for p, _ in st.burned)


def leave_hold(ctx):
    st = _st(ctx)
    if st.move or burned(ctx):
        st.move = False
        return 'hunt'
    return None
