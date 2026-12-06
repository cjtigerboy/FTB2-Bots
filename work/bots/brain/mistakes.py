"""Rare human mistakes, scaled by skill (switch human_mistakes, FTB334).

Player report, 2026-11-18: real lobbies had players who threw a bad nade, reloaded at the wrong
moment or ran out into the open. Three slips, each rare, each drawn from a generator of its own,
each more likely the worse the player (Skill.mistake_rate: about 0.14 for the worst bot of a
room, 0.015 for the best):

  - a run into the open: on taking on a new man at mid range, the bot stands up and runs
    straight at him for a moment instead of strafing or holding its spot (RUSH_S); one chance
    per man per life, at most one run a life;
  - a wasted reload: the moment a man drops out of view, the bot reloads a magazine that is
    still half full or more, at once, while he may still be right there;
  - a bad nade: the frag lands short or wide of where it was meant to go. Never closer than
    SELF_M to the thrower or MATE_M to a teammate: then the throw goes as planned.

Nothing here touches aim, the trigger or what a Hit does.
"""
import hashlib
import math
import random

RUSH_PER_MR = 0.8          # chance of a run into the open per new man in a fight, per unit of mistake_rate
RUSH_MAX = 0.12
RUSH_RANGE_M = (8.0, 40.0)
RUSH_S = (1.2, 2.5)
RELOAD_PER_MR = 0.8        # chance of a wasted reload per man lost from view, per unit of mistake_rate
RELOAD_MAX = 0.12
RELOAD_FULL = 0.5          # only a magazine at least this full is a wasted reload
NADE_PER_MR = 2.0          # chance of a bad nade per frag thrown, per unit of mistake_rate
NADE_MAX = 0.28
SHORT = (0.40, 0.65)       # a short throw lands this share of the way
WIDE_DEG = (18.0, 35.0)    # a wide throw is this far off to one side
SELF_M = 10.0
MATE_M = 8.0
UNITS = 10.0               # game units per metre


def on():
    from . import switches
    return switches.on("human_mistakes")


def own_rng(holder, source, label):
    """A generator of our own for `label`, kept on `holder` (the brain or the bot) and seeded from
    `source` (its generator) without drawing from it. Not fightfeel.own_rng: that one fixes the
    bot's seed at its first use, so asking it first here would move every other feature's draws."""
    cache = holder.__dict__.setdefault("_mistake_rngs", {})
    r = cache.get(label)
    if r is None:
        seed = hashlib.sha1(repr(source.getstate()).encode("ascii")).hexdigest()
        r = cache[label] = random.Random("%s:%s" % (seed, label))
    return r


def chance(mistake_rate, per, top):
    return max(0.0, min(top, (mistake_rate or 0.0) * per))


def rush(ctx, dist_m, enemy_id=None):
    """A new man to fight at dist_m: seconds of running straight at him, or 0.0. Asked once per
    man per life (taking the same man on again is no new chance), at most one run a life."""
    if not on():
        return 0.0
    me = ctx.me
    if me.carrying or me.health < 0.5 or not RUSH_RANGE_M[0] <= dist_m <= RUSH_RANGE_M[1]:
        return 0.0
    life = getattr(ctx, "lives", None)
    seen = getattr(ctx, "_mistake_rush", None)
    if seen is None or seen[0] != life:
        seen = ctx._mistake_rush = (life, set(), [False])
    if seen[2][0] or enemy_id in seen[1]:
        return 0.0
    seen[1].add(enemy_id)
    r = own_rng(ctx, ctx.rng, "mistake-rush")
    if r.random() >= chance(ctx.skill.mistake_rate, RUSH_PER_MR, RUSH_MAX):
        return 0.0
    seen[2][0] = True
    return r.uniform(*RUSH_S)


def waste_reload(ctx, weapon):
    """The man just dropped out of view: True when this bot reloads its half-full magazine at once."""
    if not on() or weapon is None or weapon.ammo_reserve <= 0 or weapon.mag_size <= 0:
        return False
    if weapon.ammo_in_mag < weapon.mag_size * RELOAD_FULL or weapon.ammo_in_mag >= weapon.mag_size:
        return False
    r = own_rng(ctx, ctx.rng, "mistake-reload")
    return r.random() < chance(ctx.skill.mistake_rate, RELOAD_PER_MR, RELOAD_MAX)


def bad_throw(holder, source, mistake_rate, start, target, mates=()):
    """Where a frag thrown from `start` at `target` (game units, x y z) really goes: now and then
    short or wide. `holder` keeps our generator, seeded from `source` (the bot's generator,
    never drawn from); `mates` the teammates' positions. Returns (target, kind) with kind None
    for a good throw."""
    if not on():
        return target, None
    r = own_rng(holder, source, "mistake-nade")
    if r.random() >= chance(mistake_rate, NADE_PER_MR, NADE_MAX):
        return target, None
    sx, sz = start[0], start[2]
    dx, dz = target[0] - sx, target[2] - sz
    d = math.hypot(dx, dz)
    if d <= 0.0:
        return target, None
    a = math.atan2(dz, dx)
    if r.random() < 0.6:
        kind, k = "short", r.uniform(*SHORT)
    else:
        kind, k = "wide", 1.0
        a += math.radians(r.uniform(*WIDE_DEG)) * r.choice((-1.0, 1.0))
    x, z = sx + math.cos(a) * d * k, sz + math.sin(a) * d * k
    if math.hypot(x - sx, z - sz) < SELF_M * UNITS:
        return target, None
    if any(math.hypot(x - m[0], z - m[2]) < MATE_M * UNITS for m in mates):
        return target, None
    return (x, target[1], z), kind
