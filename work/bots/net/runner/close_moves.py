"""FTB524 close_moves: no standing still in the open in a fight.

Player report, 2026-11-21: "bots should also never just stand in place and shoot or stall in open
areas, I see this most with sniper especially"; within 0-50 m they should "actively move and
battle". Root cause: the fight spells (bot_runner.combat_sticks) gave most personas a 'hold'
spell of 0.6-1.8 s half the time or more (campers 85 %, snipers 90 %), and a scoped sniper past
15 m stood the whole fight (sniper_hold) or 2.6-3.8 s at a time (sniper_peek).

With the switch on:
  * inside CLOSE_M every bot strafes most of the time (STRAFE_MIN, rushers more), 0.7-1.8 s
    spells at 75-100 % stick, switching sides often, with a step in or out now and then; a hold
    is a short beat (HOLD_S) to fire, never a stand.
  * a single-shot sniper past CLOSE_M peeks: SNIPE_HOLD still to take the shot, then
    SNIPE_SHIFT sideways off the spot, and again; never a long stand.
Hooks: bot_runner.combat_sticks. Random numbers: the bot's own generator for this feature.
"""
import random

from brain import switches as BSW

CLOSE_M = 50.0
STRAFE_MIN = 0.8
STRAFE_S = (0.7, 1.8)
HOLD_S = (0.25, 0.6)
FLIP = 0.55
STEP = 0.25            # share of spells with a step in (or, hurt, out)
SNIPE_HOLD = (1.2, 2.0)
SNIPE_SHIFT = (0.5, 0.9)


def on():
    return BSW.on("close_moves")


def _rng(bot):
    r = getattr(bot, "_cm_rng", None)
    if r is None:
        r = bot._cm_rng = random.Random("%s:close_moves" % getattr(bot, "name", id(bot)))
    return r


def sticks(bot, now, dist_m, fwd, strafe_chance, sniper):
    """(fwd, side) for this pass, or None to leave it to the usual spells."""
    if not on() or dist_m is None:
        return None
    r = _rng(bot)
    st = getattr(bot, "_cm", None)
    if sniper and dist_m > CLOSE_M:
        if st is None or st[0] not in ("snipe", "shift") or now >= st[1]:
            if st is not None and st[0] == "snipe":
                st = ("shift", now + r.uniform(*SNIPE_SHIFT), r.choice((-1, 1)) * int(127 * r.uniform(0.7, 0.9)), 0)
            else:
                st = ("snipe", now + r.uniform(*SNIPE_HOLD), 0, 0)
            bot._cm = st
        return (0, st[2]) if st[0] == "shift" else (0, 0)
    if dist_m > CLOSE_M:
        return None
    if st is None or st[0] not in ("strafe", "hold") or now >= st[1]:
        if r.random() < max(STRAFE_MIN, strafe_chance):
            side = getattr(bot, "_cm_dir", 0) or r.choice((-1, 1))
            if r.random() < FLIP:
                side = -side
            bot._cm_dir = side
            step = 0
            if r.random() < STEP:
                hurt = getattr(bot, "health", 1.0) < 0.4 if isinstance(getattr(bot, "health", None), float) else False
                step = -60 if hurt else 70
            st = ("strafe", now + r.uniform(*STRAFE_S), side * int(127 * r.uniform(0.75, 1.0)), step)
        else:
            st = ("hold", now + r.uniform(*HOLD_S), 0, 0)
        bot._cm = st
    if st[0] == "hold":
        return (fwd if fwd > 0 else 0), 0
    f = st[3] if st[3] else (0 if fwd < 0 else fwd // 2)
    return f, st[2]
