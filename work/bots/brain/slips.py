"""More human slips, scaled by skill (switch human_slips, FTB427).

Player request, 2026-11-19: on top of FTB334's three mistakes (brain\\mistakes.py), the slips a
real lobby showed now and then. Each is rare, more likely the worse the player
(Skill.mistake_rate), drawn from a generator of its own, and only ever makes a bot worse:

  - a panic spray: an enemy pops up close (inside PANIC_M) when the bot had not fired or been
    hit for a while. After its usual reaction time it holds the trigger of its automatic gun down
    for a moment with the gun all over the place (PANIC_SIGMA_DEG on every round): more rounds
    out, almost all of them wide, and a magazine half spent;
  - a forgotten reload: a fight ends with the magazine low (FORGET_LOW or less) and the bot
    forgets to top it up: no reload by choice until the next fight starts. It goes in near
    empty and runs dry there (the empty gun still reloads as always);
  - a whiff at point-blank: an enemy pops up inside WHIFF_M and the first WHIFF_ROUNDS rounds go
    wide (WHIFF_DEG to one side), the way a startled player overshoots a man right in his face.

Nothing here makes a round go out sooner (the panic starts after the bot's own reaction time,
and no round goes without the line of sight the runner asks for), aims tighter or adds a Hit.
Hooks (net\\runner\\bot_runner.py): tick() in act(), round_off() in shoot_round(),
forgets_reload() where the brain's reload is taken.
"""
import math

from . import mistakes, switches

PANIC_M = 12.0              # a close contact
PANIC_QUIET_S = 3.0         # a surprise: no round of its own and no Hit taken this long before
PANIC_PER_MR = 1.5          # chance per close surprise contact, per unit of mistake_rate
PANIC_MAX = 0.20
PANIC_S = (0.5, 1.1)        # the trigger held this long
PANIC_SIGMA_DEG = (9.0, 15.0)   # extra error on every round, yaw and pitch (a man is about 2 deg wide at 10 m)
PANIC_RELEASE_S = (0.2, 0.4)    # the finger comes off before the next pull
FORGET_LOW = 0.35           # a magazine at or under this share at the end of a fight
FORGET_PER_MR = 1.5
FORGET_MAX = 0.20
WHIFF_M = 4.0
WHIFF_PER_MR = 2.0
WHIFF_MAX = 0.25
WHIFF_ROUNDS = (2, 4)       # rounds (shots) that go wide
WHIFF_DEG = (7.0, 14.0)     # to one side
WHIFF_PITCH_DEG = 3.0


def on():
    return switches.on("human_slips")


def _mr(bot):
    return getattr(getattr(getattr(bot, "ident", None), "skill", None), "mistake_rate", 0.0) or 0.0


def _rng(bot, label):
    return mistakes.own_rng(bot, bot.rng, label)


def _state(bot):
    return bot.__dict__.setdefault("_slips", {"spotted": None, "panic": None, "whiff": None, "forgot": False})


def tick(bot, now, dist_m):
    """Once a pass, before the trigger is asked: a new contact or the end of a fight is looked at
    once. True while the bot holds its trigger down in a panic."""
    if not on():
        return False
    s = _state(bot)
    sp = getattr(bot, "spotted", None)
    if sp != s["spotted"]:
        s["spotted"] = sp
        if sp is not None:
            _contact(bot, s, now, dist_m)
        else:
            _over(bot, s)
    p = s["panic"]
    if p is None:
        return False
    tr = bot.trigger
    if now >= p[1] or sp is None or not getattr(bot, "alive", True) or tr.mag <= 0:
        s["panic"] = None
        tr.burst_left = 0
        tr.pause_until = max(tr.pause_until, now + _rng(bot, "slip-panic").uniform(*PANIC_RELEASE_S))
        return False
    if now < p[0]:
        return False
    if tr.burst_left <= 0:
        tr.burst_left = tr.burst_n = tr.mag     # held down: no burst, no pause, the cone keeps growing
        tr.chain_gaps = tr.hold = False
        tr.pause_until = min(tr.pause_until, now)
    return True


def _contact(bot, s, now, dist_m):
    s["forgot"] = False                        # the forgotten reload is carried into this fight
    s["panic"] = s["whiff"] = None
    mr = _mr(bot)
    quiet = now - getattr(bot, "fire_t", -99.0) >= PANIC_QUIET_S and \
        now - getattr(bot, "last_hit_t", -99.0) >= PANIC_QUIET_S and \
        now - getattr(bot, "lost_t", -99.0) >= PANIC_QUIET_S
    if dist_m <= WHIFF_M:
        r = _rng(bot, "slip-whiff")
        if r.random() < mistakes.chance(mr, WHIFF_PER_MR, WHIFF_MAX):
            s["whiff"] = {"left": r.randint(*WHIFF_ROUNDS), "shot": None,
                          "side": r.choice((-1.0, 1.0)) * math.radians(r.uniform(*WHIFF_DEG))}
    if quiet and dist_m <= PANIC_M and getattr(bot.trigger, "auto", False):
        r = _rng(bot, "slip-panic")
        if r.random() < mistakes.chance(mr, PANIC_PER_MR, PANIC_MAX):
            start = now + max(0.0, getattr(bot, "react", 0.5))
            s["panic"] = (start, start + r.uniform(*PANIC_S), math.radians(r.uniform(*PANIC_SIGMA_DEG)))


def _over(bot, s):
    s["panic"] = s["whiff"] = None
    tr = getattr(bot, "trigger", None)
    if tr is None or tr.mag <= 0 or tr.mag_size <= 1 or tr.mag > tr.mag_size * FORGET_LOW:
        return
    r = _rng(bot, "slip-forget")
    s["forgot"] = r.random() < mistakes.chance(_mr(bot), FORGET_PER_MR, FORGET_MAX)


def panicking(bot, now):
    s = bot.__dict__.get("_slips")
    p = s and s["panic"]
    return bool(p) and p[0] <= now < p[1]


def round_off(bot, now):
    """(yaw, pitch) radians added to this round: wide in a panic, or one of the first rounds of a
    point-blank whiff. (0, 0) otherwise."""
    if not on():
        return 0.0, 0.0
    s = bot.__dict__.get("_slips")
    if not s:
        return 0.0, 0.0
    if panicking(bot, now):
        r, sig = _rng(bot, "slip-panic-round"), s["panic"][2]
        return r.gauss(0.0, sig), r.gauss(0.0, sig)
    w = s["whiff"]
    if w is not None:
        shot = getattr(bot, "shots", 0)
        if shot != w["shot"]:                  # a shotgun's pellets are one shot
            w["shot"] = shot
            w["left"] -= 1
        if w["left"] < 0:
            s["whiff"] = None
            return 0.0, 0.0
        r = _rng(bot, "slip-whiff-round")
        return w["side"] * r.uniform(0.8, 1.2), r.gauss(0.0, math.radians(WHIFF_PITCH_DEG))
    return 0.0, 0.0


def forgets_reload(bot):
    """True while a bot that forgot to top up turns down a reload it chose (not a dry gun's)."""
    if not on():
        return False
    s = bot.__dict__.get("_slips")
    tr = getattr(bot, "trigger", None)
    return bool(s and s["forgot"]) and tr is not None and tr.mag > 0
