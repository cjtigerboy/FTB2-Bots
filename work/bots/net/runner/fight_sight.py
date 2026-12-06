"""FTB535 fight_sight: a bot opens fire only on a man it has noticed.

Review finding (2026-11-21, item 2): the runner's own pick (bot_runner.return_fire) took the
nearest enemy with a clear eye-to-eye line, whichever way the bot faced and however far or low
he was, then turned and fired after 0.35-0.9 s. The rules of what a player notices (the view
cone, view distance, a crouched or prone man seen later, FTB506 tall grass, FTB433 dark maps)
lived only in the brain's perception, which steers and plans but never pulled the trigger.

With the switch on, a NEW target must be one the brain has noticed and sees now (perception
contact noticed and visible), or one that just shot this bot (the hit tells him which way). The
man the bot is already fighting stays its target as before (FTB481). Because the brain's notice
already holds its reaction time, the runner's own reaction for such a target is cut by REACT_K
(no second full delay stacked on the first).

Hook: bot_runner.return_fire. No random numbers.
"""
from brain import switches as BSW

SHOT_S = 2.5          # a man who shot us this recently may be turned on (as revealed())
REACT_K = 0.5         # runner reaction left for a target the brain already noticed


def on():
    return BSW.on("fight_sight")


def _contact(bot, r):
    per = getattr(getattr(bot, "brain", None), "perception", None)
    if per is None:
        return None, False
    return per.contacts.get(r.obj), True


def takes(bot, r, now):
    """May the runner pick r as its target this pass?"""
    if not on():
        return True
    if now - getattr(r, "hit_us_t", -99.0) < SHOT_S:
        return True
    if getattr(bot, "spotted", None) == r.obj:
        return True
    c, has_brain = _contact(bot, r)
    if not has_brain:
        return True                    # no brain (tools, tests): as before
    return c is not None and c.noticed and c.visible


def react_scale(bot, r):
    """Factor on the runner's reaction for a fresh target."""
    if not on():
        return 1.0
    c, _ = _contact(bot, r)
    return REACT_K if c is not None and c.noticed else 1.0
