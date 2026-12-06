"""FTB424 body-blocking (switch body_block): once our bomb is planted, one of its guards stands
right on it, crouched, so an enemy coming to defuse has to deal with him first. The others keep
their guard spots (FTB127). The blocker is the defender with the lowest id; everyone still clears
the blast with LEAVE_S of fuse left (the guard job does that first). The block spot is a
clear-ring point (map.random_point keeps its wall clearance) within BLOCK_M of the bomb; with
none there the bot guards as before. Attackers already go for a planted bomb (retake, defuse)."""
from .interface import Stance
from .objectives import Task
from .tactics import state_of, tactic_rng

SWITCH = 'body_block'
BLOCK_M = 2.0


def _blocker(brain):
    from .role_table import table
    me = brain.me
    alive = {p.player_id for p in brain.snap.players if p.alive and p.team == me.team}
    alive.add(me.player_id)
    held = [p for p in table(me.team).holders('defender') if p in alive]
    return bool(held) and min(held) == me.player_id


def job(brain, task):
    if task is None or task.note != 'guard the bomb' or not _blocker(brain):
        return task
    obj = task.obj_id.split('#')[0]
    st = state_of(brain, 'body_block', dict)
    spot = st.get(obj)
    if spot is None:
        bomb = _bomb_pos(brain, obj)
        if bomb is None:
            return task
        p = brain.map.random_point(tactic_rng(brain, 'body_block'), near=bomb, radius=BLOCK_M)
        spot = p if p is not None and p.dist2d(bomb) <= BLOCK_M + 0.5 else False
        st[obj] = spot
    if not spot:
        return task
    return Task('hold', spot, obj + '#block', 1.0, False, 'block the bomb')


def _bomb_pos(brain, obj):
    for o in brain.snap.match.objectives:
        if o.obj_id == obj:
            return o.pos
    return None


def shape(brain, want):
    if brain.state.name == 'objective' and want.note == 'block the bomb' and want.move_to is None \
            and want.target_id is None:
        want.stance = Stance.CROUCH
