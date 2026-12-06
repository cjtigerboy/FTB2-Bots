"""FTB419 bomb play (switch retake_stack): the escort, the cover of a lying bomb, the guards of a
planted bomb and the retake were all there (FTB127 roles). What is added: a retake goes in
together. A bot sent to retake the enemy's planted bomb (rusher) or to defuse it, with no
teammate within WITH_M of it, first waits at a stack spot STACK_M out on its own side, until a
teammate joins it or the fuse has run STACK_S; then it goes in as before. A lone bot (the last
alive) never waits."""
import math

from .interface import Vec3
from .objectives import Task
from .tactics import state_of

SWITCH = 'retake_stack'
WITH_M = 12.0
STACK_M = 20.0         # the stack spot, this far from the bomb toward the bot
STACK_S = 10.0         # of the 30 s fuse (the defuse still has 20 s)
NOTES = ('retake the bomb', 'disarm')

_planted = {}          # obj_id -> when this process first saw it planted (match clock)


def reset():
    _planted.clear()


def job(brain, task):
    if task is None or task.note not in NOTES or brain.last_alive():
        return task
    now, me = brain.now, brain.me
    t0 = _planted.get(task.obj_id)
    if t0 is None or now < t0 or now - t0 > 60.0:
        _planted[task.obj_id] = t0 = now
    if now - t0 >= STACK_S:
        return task
    bomb = task.pos
    d = me.pos.dist2d(bomb)
    if d <= STACK_M * 0.8:
        return task                              # already close: in, as before
    mates = [p for p in brain.snap.players if p.alive and p.team == me.team and p.player_id != me.player_id]
    if any(p.pos.dist2d(me.pos) < WITH_M for p in mates):
        return task                              # a teammate with us: go
    st = state_of(brain, 'bomb_play', dict)
    spot = st.get(task.obj_id)
    if spot is None:
        a = bomb.yaw_to(me.pos)
        spot = brain.map.nearest_walkable(Vec3(bomb.x + math.cos(a) * STACK_M, bomb.y + math.sin(a) * STACK_M, bomb.z))
        st[task.obj_id] = spot
    if spot is None:
        return task
    return Task('hold', spot, task.obj_id + '#stack', 3.0, True, 'stack for the retake')
