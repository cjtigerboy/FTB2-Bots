"""Team tactics (FTB416-425): the one place the brain and its states call for them.

Each tactic lives in its own file behind its own switch; this file only hands the calls on, so
the hooks in the shared files stay one line each. Nothing here touches aim, the cone or reaction
times. Every tactic draws from its own random generator (tactic_rng), never from the brain's,
so with every switch off the brain plays exactly as before.

    observe(brain)          after perception, each tick: events and memories
    shape(brain, want)      after the state picked its Desire, before it becomes the Intent
    leave_hunt(ctx)         hunt asks: another state now? (a trade)
    leave_hold(ctx)         hold asks: another state now? (a trade, a sniper moving on)
    lean(ctx, p)            hunt's persona lean for a pick (score mood)
    hold_until(ctx, until)  hold's end time (score mood)
    job(brain, task)        the role's objective job, adjusted (retake stack, body block)
"""
import random
import zlib

from . import switches

_ORDER = ('last_seen', 'trade_in', 'buddies', 'score_mood', 'sniper_move', 'hit_react',
          'drop_shot', 'bomb_play', 'body_block', 'clutch')


def tactic_rng(brain, label):
    """A generator of the tactic's own, kept on the brain (seeded from the brain generator's state
    the first time a tactic asks, the bot's id and the tactic's name; nothing is drawn from the
    brain's own stream)."""
    key = '_tac_rng_' + label
    r = getattr(brain, key, None)
    if r is None:
        pid = int(getattr(getattr(brain, 'me', None), 'player_id', 0) or 0)
        seed = getattr(brain, '_tac_seed', None)
        if seed is None:
            seed = brain._tac_seed = zlib.crc32(repr(brain.rng.getstate()).encode())
        r = random.Random(seed ^ zlib.crc32(label.encode()) ^ (pid * 7919))
        setattr(brain, key, r)
    return r


def state_of(brain, label, factory):
    key = '_tac_' + label
    st = getattr(brain, key, None)
    if st is None:
        st = factory()
        setattr(brain, key, st)
    return st


def _mods():
    from . import body_block, bomb_play, buddies, clutch, drop_shot, hit_react, last_seen, score_mood, \
        sniper_move, trade_in
    return {'last_seen': last_seen, 'trade_in': trade_in, 'buddies': buddies, 'score_mood': score_mood,
            'sniper_move': sniper_move, 'hit_react': hit_react, 'drop_shot': drop_shot,
            'bomb_play': bomb_play, 'body_block': body_block, 'clutch': clutch}


_M = None


def _live():
    global _M
    if _M is None:
        _M = _mods()
    return [(n, _M[n]) for n in _ORDER if switches.on(_M[n].SWITCH)]


def observe(brain):
    for _, m in _live():
        f = getattr(m, 'observe', None)
        if f is not None:
            f(brain)


def shape(brain, want):
    if brain.me is None or not brain.me.alive:
        return
    for _, m in _live():
        f = getattr(m, 'shape', None)
        if f is not None:
            f(brain, want)


def leave_hunt(ctx):
    for _, m in _live():
        f = getattr(m, 'leave_hunt', None)
        nxt = f(ctx) if f is not None else None
        if nxt:
            return nxt
    return None


def leave_hold(ctx):
    for _, m in _live():
        f = getattr(m, 'leave_hold', None)
        nxt = f(ctx) if f is not None else None
        if nxt:
            return nxt
    return None


def lean(ctx, p):
    for _, m in _live():
        f = getattr(m, 'lean', None)
        if f is not None:
            p = f(ctx, p)
    return p


def hold_until(ctx, until):
    for _, m in _live():
        f = getattr(m, 'hold_until', None)
        if f is not None:
            until = f(ctx, until)
    return until


def job(brain, task):
    for _, m in _live():
        f = getattr(m, 'job', None)
        if f is not None:
            task = f(brain, task)
    return task
