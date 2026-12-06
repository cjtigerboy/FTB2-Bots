"""When bots show up and when they press START.

People trickle into an open room: uneven gaps, now and then two friends
right behind each other, now and then a long lull. Ready-up times vary the
same way (some press START at once, some fiddle with their loadout first).
"""

import math


def gap(rng, settings):
    """Seconds until the next arrival."""
    if settings.stagger <= 0:
        return 0.05
    if rng.random() < settings.friend_chance:
        return rng.uniform(0.8, 3.0)                    # a friend right behind
    mean = settings.stagger
    sigma = 0.6
    value = rng.lognormvariate(math.log(mean) - sigma * sigma / 2, sigma)
    return max(1.5, min(mean * 4, value))


def first_arrival(rng, settings):
    if settings.stagger <= 0:
        return 0.0
    return max(0.5, rng.uniform(0.5, 1.5) * settings.first_delay)


# personas that ready up fast or slow (brain persona keys)
QUICK = {"rusher", "tryhard", "noobtuber"}
SLOW = {"newbie", "sniper", "camper"}


def ready_delay(rng, settings, persona_key=""):
    """Seconds after entering the lobby before this bot presses START (at least 5)."""
    lo, hi = max(5.0, settings.ready_min), max(5.0, settings.ready_max)
    u = rng.random()
    if persona_key in QUICK:
        u = u * u
    elif persona_key in SLOW:
        u = math.sqrt(u)
    return lo + (hi - lo) * u
