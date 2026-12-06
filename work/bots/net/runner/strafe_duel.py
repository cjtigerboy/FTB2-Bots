"""Close strafe duels (switch strafe_duel, FTB336).

Player report, 2026-11-17 9:31 PM: in FTB2 players at about 5-10 m locked on and tried to gun
each other down strafing back and forth left and right; not every fight, but often in fights at
that range. His PC sessions, fights within 12 m while firing: he strafes 60 % of the time and
turns about 1.1 times a second; bots 43 % and 0.5 (strafe spells of 0.8-2 s, then a hold).

Now: when a bot takes on a man 5-12 m off, it decides once for that man (DUEL_CHANCE by persona,
about 6-7 in 10) whether this is a strafe duel. In one, it strafes at full stick with no holds,
turning every 0.5-1.2 s, while it tracks and fires; past 13 m or on another man it goes back to
the usual spells. A strafing man is harder to track: a round fired at one within TRACK_M has its
thumb jitter times TRACK_K (bots shooting the player strafing too).
"""

DUEL_M = (5.0, 12.0)
OUT_M = 13.0
DUEL_CHANCE = {"rusher": 0.85, "tryhard": 0.8, "flanker": 0.7, "noobtuber": 0.7, "newbie": 0.6,
               "objective": 0.65, "support": 0.6, "sneaker": 0.55, "camper": 0.35, "sniper": 0.25}
TURN_S = (0.5, 1.2)
TRACK_M = 15.0
TRACK_K = 1.2


def on():
    try:
        from brain import switches
        return switches.on("strafe_duel")
    except ImportError:
        return False


def sticks(bot, now, dist_m):
    """(fwd, side) for a strafe duel this pass, or None for the usual fight spells."""
    if not on():
        return None
    tgt = getattr(bot, "spotted", None)
    sd = getattr(bot, "sduel", None)
    if tgt is None or dist_m is None:
        bot.sduel = None
        return None
    if sd is None or sd["target"] != tgt:
        if not DUEL_M[0] <= dist_m <= DUEL_M[1]:
            return None
        key = getattr(getattr(bot.ident, "persona", None), "key", "")
        sd = bot.sduel = {"target": tgt, "on": bot.rng.random() < DUEL_CHANCE.get(key, 0.6),
                          "dir": bot.rng.choice((-1, 1)), "turn": now + bot.rng.uniform(*TURN_S)}
        if sd["on"]:
            try:
                bot.stat("strafe_duels")
            except Exception:
                pass
    if not sd["on"] or dist_m > OUT_M:
        return None
    if now >= sd["turn"]:
        sd["dir"] = -sd["dir"]
        sd["turn"] = now + bot.rng.uniform(*TURN_S)
    return 0, sd["dir"] * 127


def track_factor(r, dist_m):
    """Thumb jitter factor on a round at r: a man strafing close in is harder to track."""
    if not on() or r is None or dist_m is None or dist_m > TRACK_M:
        return 1.0
    return TRACK_K if getattr(r, "side", 0) else 1.0
