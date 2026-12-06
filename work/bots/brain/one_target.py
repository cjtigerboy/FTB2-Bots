"""FTB536 one_target: the brain fights the man the gun is on.

Review finding (2026-11-21, item 4): the brain's EngageState picked its own target (perception
pick_target: nearest noticed, with a pull to stay) while the runner's return_fire picked the one
the gun points at (nearest revealed, FTB481 stickiness). With two enemies about, a bot strafed,
kept its range and chose cover against one man while shooting another, and the sticks came out
turned for the wrong heading.

With the switch on, the runner hands the brain the soldier its gun is on (brain.fight_target,
set before each tick); when the brain has noticed him and sees him, the fight is planned against
him. Otherwise the brain's own pick stands (the runner has nobody, or a man who just shot us
that the brain has not placed yet).

Hook: states/engage.py update. No random numbers.
"""
from . import switches


def on():
    return switches.on("one_target")


def pick(ctx, own):
    """The contact the fight is planned against this tick."""
    if not on():
        return own
    tid = getattr(ctx, "fight_target", None)
    if tid is None or (own is not None and own.player_id == tid):
        return own
    c = ctx.perception.contacts.get(tid)
    if c is not None and c.noticed and c.visible:
        return c
    return own
