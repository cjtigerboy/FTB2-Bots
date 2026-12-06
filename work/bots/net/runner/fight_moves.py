"""FTB534 fight_moves_keep: a close fight keeps the brain's own way out of it.

Review finding (2026-11-21, item 1): inside 50 m the fight spells (close_moves, FTB524) and the
strafe duel (FTB336) replaced the brain's sticks whenever the gun was up. A bot backing off hurt,
diving to cover after a hit (FTB402), breaking off to heal (FTB401), reloading behind cover
(FTB400), taking a new angle, running at a man (FTB334) or carrying the bomb in kept strafing on
the spot instead: it faces the enemy, so its way out is a back or side stick, and the spells
cut the back stick to nothing.

With the switch on, those moves keep the brain's sticks; the spells still play in every other
fight. Hook: bot_runner.decide, before combat_sticks.
"""
from brain import switches as BSW

KEEP_NOTES = ("backing off", "new angle", "ran out", "reload behind cover")


def on():
    return BSW.on("fight_moves_keep")


def keeps(it, fwd, side):
    """True when the brain's own sticks this pass are a move the fight spells must not replace."""
    if not on() or not (fwd or side):
        return False
    if getattr(it, "note", "") in KEEP_NOTES:
        return True
    return getattr(it, "state", "") == "objective"        # carrier, defuser, reviver on the way
