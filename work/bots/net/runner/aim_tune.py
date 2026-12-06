"""A modest accuracy tune (switch aim_tune, FTB329).

Player report, 2026-11-17 7:25 PM: prone in a good spot he can often wipe a whole team; bots look
legit but miss a lot past close range. His PC sessions (6 runs, 32 alive minutes, measured the
same way for him and the bots, rig/combat_bands.py): his Hits per round 15 % at 12-25 m and 9 %
at 25-40 m; the room's average bots 13 % and 5 %, its best bots 13 % and 11 %; bots shooting
while he lay prone hit him 0 times in 42 rounds at 5-25 m. Up close the bots already out-hit
him (5-12 m 35 % against his 24 %), so nothing changes there.

Two things, both on the round itself (the brain's aim and the skill table are unchanged):
  - a bot that has held one man for a moment and stands still sets its aim, the way a player
    stops to shoot across the map: its thumb jitter shrinks by up to a quarter at 30 m and more,
    less nearer, none inside 12 m; a little more crouched or prone (a rest for the gun). Moving,
    dazed, a new target or a shotgun: no change. Each bot keeps its own jitter, so the room's
    spread of good and bad shots stays as it is;
  - shooting back at a prone man, the runner aimed at his eye height less 0.3 m, a few cm off
    the floor; it now aims at the middle of the body, as the brain already did.
"""

SET_S = (1.0, 0.5)      # s on one man before the aim is set: worst skill, best skill
NEAR_M, FAR_M = 12.0, 30.0
SET_K = 0.75            # jitter factor once set, from FAR_M on (1.0 at NEAR_M, linear between)
LOW_K = 0.9             # and this much more crouched or prone
HOLD_M = 15.0           # FTB338 sniper_hold: past this a bot with a single-shot sniper rifle stops to shoot
SCOPE_K = 0.93          # FTB335 sniper_steady: a settled single-shot scope's jitter (steady_scope) times this


def on():
    try:
        from brain import switches
        return switches.on("aim_tune")
    except ImportError:
        return False


def aim_height(stance, eye, body_h):
    """Height over the feet to aim at on a man in this stance."""
    if on():
        return max(eye - 0.3, body_h * 0.5)
    return eye - 0.3


def set_factor(level, held_s, dist_m, moving, low, dazed, shotgun):
    """Factor on the thumb jitter for this round (1.0: unchanged)."""
    if not on() or moving or dazed or shotgun or dist_m is None or dist_m <= NEAR_M:
        return 1.0
    lv = max(0.0, min(1.0, level))
    if held_s < SET_S[0] - (SET_S[0] - SET_S[1]) * lv:
        return 1.0
    share = min(1.0, (dist_m - NEAR_M) / (FAR_M - NEAR_M))
    k = 1.0 - (1.0 - SET_K) * share
    if low:
        k *= 1.0 - (1.0 - LOW_K) * share
    return k


def sniper_holds(gun, auto, dist_m):
    """FTB338: a bot fighting with a single-shot sniper rifle past HOLD_M stands still to shoot, the
    way a player stops to scope in. Up close it moves as before (a scope is clumsy there)."""
    return gun == "sniper" and not auto and dist_m is not None and dist_m > HOLD_M


PEEK_HOLD = (2.6, 3.8)  # FTB338 sniper_peek: s a sniper holds still to shoot ...
PEEK_SHIFT = (0.4, 0.7) # ... then s it shifts sideways before the next hold (its scope settles again)
PEEK_GAP = 1.0          # s without a call: a new fight starts with a hold


def sniper_peek(bot, now):
    """FTB338 (switch sniper_peek): sticks for a sniper that holds at range. It does not stand the
    whole fight: it holds PEEK_HOLD, shifts a step sideways PEEK_SHIFT, and holds again, the
    way a player scopes, takes a shot or two and moves off the spot. Each shift unsettles the
    scope (SCOPE_SETTLE), so the gain stays modest. B3 trial cards: standing the whole fight put
    snipers past 12 m at 0.45 Hits a round against 0.25 on B2, and Thin Ice at 21 s a minute of
    standing spells of 4 s and more (B2 8)."""
    rng = getattr(bot, "peek_rng", None)
    if rng is None:
        import random
        seed = bot.rng.random() if getattr(bot, "rng", None) is not None else 0.0
        rng = bot.peek_rng = random.Random(seed)
    st = getattr(bot, "peek", None)
    if st is None or now - st[3] > PEEK_GAP:
        st = ("hold", now + rng.uniform(*PEEK_HOLD), 0, now)
    elif now >= st[1]:
        if st[0] == "hold":
            side = rng.choice((-1, 1)) * int(127 * rng.uniform(0.6, 0.75))
            st = ("shift", now + rng.uniform(*PEEK_SHIFT), side, now)
        else:
            st = ("hold", now + rng.uniform(*PEEK_HOLD), 0, now)
    bot.peek = st[:3] + (now,)
    return (0, 0) if st[0] == "hold" else (0, st[2])
