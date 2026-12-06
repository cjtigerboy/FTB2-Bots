"""Panic and nerve (switch nerve, FTB436).

Player request, 2026-11-19: players got jumpy when shot, and the last man of a team played it
careful. Two parts, each drawn from generators of our own:

  - jumpy after a Hit: for JUMPY_S the bot is shaken. Its turn toward the shooter swings past him
    (SWING_DEG, settling over SWING_TAU_S), every round it fires carries SHAKE_DEG of extra
    error, and once per spell it may let off a short wild spray (SPRAY_S, SPRAY_SIGMA_DEG a
    round, after ATTENTION_S), duck for a moment (DUCK_S) or, in the fight state, break for
    cover close by (BREAK_*). The turn rate stays the game's, and the first round on him still
    waits for the line of sight and the bot's reaction: nothing comes sooner or lands more.
  - the lone survivor: the last bot alive on its team (brain.last_alive) walks crouched in
    spells (LONE_CROUCH_S, LONE_STAND_S) and does not make blind rushes (no FTB334 run into the
    open, no push from the first round of a fight). It still moves on: the last-alive rule (no
    hold, no camp) is untouched, and a bomb carrier or a late round stays on its feet.
    Checking corners is the corner-peek thread's (not built here).

Hooks: net\\runner\\bot_runner.py tick() in act(), swing() in integrate(), round_off() in
shoot_round(), stance() where the stance is chosen; brain\\states\\engage.py breaks() and alone().
"""
import math

from . import mistakes, switches

JUMPY_S = (1.0, 3.0)
SWING_DEG = (5.0, 11.0)      # the turn toward the shooter goes past him by this much ...
SWING_TAU_S = 0.4            # ... and comes back over about this long
SHAKE_DEG = 1.5              # extra error on every round while jumpy
ATTENTION_S = (0.25, 0.45)   # nothing before this after the Hit (as fightfeel.ATTENTION_S)
SPRAY = 0.30                 # chance a spell has a short wild spray (automatic guns, shooter in sight)
SPRAY_S = (0.3, 0.6)
SPRAY_SIGMA_DEG = (8.0, 12.0)
DUCK = 0.35                  # chance a spell has a duck
DUCK_S = (0.6, 1.2)
BREAK = 0.10                 # chance a Hit sends the bot to cover close by: this x (1 + caution)
BREAK_M = 15.0               # cover only this close (no run home)
LONE_CROUCH_S = (3.0, 6.0)
LONE_STAND_S = (2.5, 4.0)
LONE_SETTLE_S = 5.0          # not in the first seconds of a round (mates not reported yet)


def on():
    return switches.on("nerve")


def _rng(holder, source, label):
    return mistakes.own_rng(holder, source, label)


# --------------------------------------------------------------------------- runner side
def _state(bot):
    return bot.__dict__.setdefault("_nerve", {"hit_t": None, "until": -1.0, "t0": 0.0, "swing": 0.0,
                                               "spray": None, "duck": None, "lone": None})


def tick(bot, now):
    """Once a pass: a new Hit starts (or renews) a jumpy spell. True while its spray holds the trigger."""
    if not on():
        return False
    s = _state(bot)
    t = getattr(bot, "last_hit_t", None)
    if t is not None and t != s["hit_t"] and getattr(bot, "alive", True):
        s["hit_t"] = t
        r = _rng(bot, bot.rng, "nerve-hit")
        fresh = now >= s["until"]
        s["until"] = t + r.uniform(*JUMPY_S)
        s["t0"] = t
        s["swing"] = math.radians(r.uniform(*SWING_DEG)) * _turn_side(bot, r)
        if fresh:
            s["spray"] = s["duck"] = None
            x = r.random()
            if x < SPRAY and getattr(bot.trigger, "auto", False):
                a = t + r.uniform(*ATTENTION_S)
                s["spray"] = (a, a + r.uniform(*SPRAY_S), math.radians(r.uniform(*SPRAY_SIGMA_DEG)))
            elif x < SPRAY + DUCK:
                a = t + r.uniform(*ATTENTION_S)
                s["duck"] = (a, a + r.uniform(*DUCK_S))
    if not getattr(bot, "alive", True):
        s["until"] = -1.0
        s["spray"] = s["duck"] = None
    sp = s["spray"]
    if sp is None or now < sp[0]:
        return False
    tr = bot.trigger
    if now >= sp[1] or tr.mag <= 0:
        s["spray"] = None
        tr.burst_left = 0
        return False
    if tr.burst_left <= 0:
        tr.burst_left = tr.burst_n = tr.mag
        tr.chain_gaps = tr.hold = False
        tr.pause_until = min(tr.pause_until, now)
    return True


def _turn_side(bot, r):
    """+1 or -1: the side the turn toward the shooter goes, so the swing carries on past him."""
    try:
        sh = bot.remotes.get(bot.last_hit[0]) if getattr(bot, "last_hit", None) else None
        if sh is not None and bot.pos is not None:
            me, him = bot.vec(*bot.pos), bot.vec(sh.x, sh.y, sh.z)
            d = math.atan2(him.y - me.y, him.x - me.x) - bot.yaw
            d = (d + math.pi) % (2.0 * math.pi) - math.pi
            if abs(d) > 1e-3:
                return 1.0 if d > 0 else -1.0
    except (AttributeError, TypeError, KeyError):
        pass
    return r.choice((-1.0, 1.0))


def jumpy(bot, now):
    s = bot.__dict__.get("_nerve")
    return bool(s) and on() and now < s["until"]


def swing(bot, now):
    """Radians added to where the bot turns: the swing past the shooter, settling."""
    if not jumpy(bot, now):
        return 0.0
    s = bot._nerve
    return s["swing"] * math.exp(-max(0.0, now - s["t0"]) / SWING_TAU_S)


def round_off(bot, now):
    """(yaw, pitch) radians added to a round fired while jumpy (wild in a spray)."""
    if not jumpy(bot, now):
        return 0.0, 0.0
    s = bot._nerve
    r = _rng(bot, bot.rng, "nerve-round")
    sig = math.radians(SHAKE_DEG)
    sp = s["spray"]
    if sp is not None and sp[0] <= now < sp[1]:
        sig = math.hypot(sig, sp[2])
    return r.gauss(0.0, sig), r.gauss(0.0, sig)


def stance(bot, now, want, fighting):
    """The stance the runner sends: a duck while jumpy, the lone survivor's crouched spells."""
    if not on() or want != "stand":
        return want
    s = _state(bot)
    d = s["duck"]
    if d is not None and d[0] <= now < d[1]:
        return "crouch"
    if fighting or not lone(bot, now):
        s["lone"] = None
        return want
    sp = s["lone"]
    if sp is None or now >= sp[1]:
        r = _rng(bot, bot.rng, "nerve-lone")
        low = sp is None or not sp[0]
        sp = s["lone"] = (low, now + r.uniform(*(LONE_CROUCH_S if low else LONE_STAND_S)))
    return "crouch" if sp[0] else want


def lone(bot, now):
    """The last bot alive on its team, not carrying the bomb and not in a late round; never in the
    first LONE_SETTLE_S of a round or a life, before its mates have reported."""
    if not getattr(bot, "alive", True) or now - getattr(bot, "reset_t", -99.0) < LONE_SETTLE_S \
            or now - getattr(bot, "life_t0", -99.0) < LONE_SETTLE_S:
        return False
    live = getattr(bot, "live", None)
    if live is not None and not live():
        return False
    b = getattr(bot, "brain", None)
    try:
        return alone(b)
    except (AttributeError, TypeError):
        return False


# --------------------------------------------------------------------------- brain side
def alone(ctx):
    """The brain: the last of its team alive and free to play it careful."""
    if not on() or ctx is None or getattr(ctx, "snap", None) is None or not ctx.last_alive():
        return False
    return not ctx.me.carrying and not ctx.late_round()


def breaks(ctx):
    """In a fight: True once for a fresh Hit that sends this bot to cover close by."""
    if not on():
        return False
    t = ctx.perception.last_hit_time
    seen = ctx.__dict__.get("_nerve_hit")
    if t == seen or ctx.now - t > 0.5:
        return False
    ctx._nerve_hit = t
    if ctx.me.carrying:
        return False
    r = _rng(ctx, ctx.rng, "nerve-break")
    return r.random() < BREAK * (1.0 + getattr(ctx.persona, "caution", 0.5))
