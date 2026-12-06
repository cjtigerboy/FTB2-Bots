"""FTB428 varied pace (switch pace_mood).

Real players do not play every round the same: one round they run out and push, the next they
hang back and hold. Each bot draws a pace for the round when it spawns: 'rush', 'normal' or
'slow', weighted by its persona (aggression toward rush, patience toward slow) and away from
the pace it played the last two rounds (VARIETY), so a lobby's rhythm changes round to round.

The pace scales three things, all inside the limits that are already there:
    depart(ctx, delay)        how soon it leaves spawn (respawn.py), never past DEPART_MAX_S
    hold_for(ctx, secs, cap)  how long it holds a spot (hold.py), never past the hold's own cap
                              (10-20 s, campers and snipers 30-45 s), so nobody stalls
    weigh(ctx, options)       how often hunt picks a push toward the enemy over a post

Hooks: brain.py on_spawn (roll), states/respawn.py, states/hold.py, states/hunt.py: one call each.
Random numbers: its own generator per bot (LABEL and the player id), never the brain's stream.
"""
import random
import zlib

LABEL = zlib.crc32(b'pace_mood')
KINDS = ('rush', 'normal', 'slow')
DEPART = {'rush': 0.3, 'normal': 1.0, 'slow': 1.2}     # times the spawn stagger
DEPART_EXTRA = {'rush': (0.0, 0.0), 'normal': (0.0, 0.0), 'slow': (0.3, 1.0)}
DEPART_MAX_S = 10.0
HOLD = {'rush': 0.6, 'normal': 1.0, 'slow': 1.25}
PUSH = {'rush': 1.6, 'normal': 1.0, 'slow': 0.65}      # times hunt's 'push' weight
POST = {'rush': 0.7, 'normal': 1.0, 'slow': 1.35}      # times hunt's 'post' weight
VARIETY = (0.5, 0.25)    # a pace played last round, and the round before as well, weighs this much


def _rng(brain):
    r = getattr(brain, '_pace_rng', None)
    if r is None:
        pid = int(getattr(brain.me, 'player_id', 0) or 0)
        r = brain._pace_rng = random.Random(LABEL ^ (pid * 104729))
    return r


def weights(persona, history=()):
    w = {'rush': 0.2 + 1.6 * persona.aggression, 'normal': 1.0, 'slow': 0.2 + 1.4 * persona.patience}
    if history:
        last = history[-1]
        twice = len(history) >= 2 and history[-2] == last
        w[last] *= VARIETY[1] if twice else VARIETY[0]
    return [w[k] for k in KINDS]


def roll(brain):
    """brain.on_spawn hook: this round's pace."""
    hist = getattr(brain, '_pace_hist', None)
    if hist is None:
        hist = brain._pace_hist = []
    kind = _rng(brain).choices(KINDS, weights=weights(brain.persona, hist[-2:]))[0]
    hist.append(kind)
    del hist[:-4]
    brain.pace = kind
    return kind


def kind(ctx):
    return getattr(ctx, 'pace', None) or 'normal'


def depart(ctx, delay):
    """Seconds to wait at spawn, from the stagger respawn.py worked out."""
    k = kind(ctx)
    lo, hi = DEPART_EXTRA[k]
    extra = _rng(ctx).uniform(lo, hi) if hi > 0 else 0.0
    return max(min(delay, 0.3), min(max(DEPART_MAX_S, delay), delay * DEPART[k] + extra))


def hold_for(ctx, secs, cap):
    """A hold's length, scaled and kept under the hold's own cap."""
    if secs <= 0.0:
        return secs
    return min(cap, secs * HOLD[kind(ctx)])


def weigh(ctx, options):
    """hunt's options (weight, kind, point) with push and post weighed by the pace."""
    k = kind(ctx)
    if k == 'normal':
        return options
    out = []
    for w, kd, pt in options:
        if kd == 'push':
            w *= PUSH[k]
        elif kd == 'post':
            w *= POST[k]
        out.append((w, kd, pt))
    return out
