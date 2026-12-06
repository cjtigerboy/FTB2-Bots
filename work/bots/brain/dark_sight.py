"""Night and snow sight (FTB433, switch dark_sight).

On the dark or snowy maps a man is harder to pick out: bots spot enemies at a shorter range there,
and a man standing still, crouched or prone far off takes them longer to notice. A man firing
gives himself away (the muzzle flash), so his range is left as it is. This only ever takes sight
away; it never adds to it.

The repo has no light or fog values per map (the ZDB's lighting and fog settings were never read
out), so the table is set by hand, small and on the safe side. A map that is not in it is left
as it was.

Hooks (brain/perception.py): reach_scale() in Perception._can_see, extra_notice() where a new
contact's notice time is set.
"""
from . import mistakes, switches
from .interface import Stance

# map id -> share of the normal spotting range kept. Only maps known to be snowy or dark.
DARK = {
    'poland-winter': 0.85,    # Thin Ice: falling snow and a grey sky
    'soviet-base': 0.80,      # Frosty's Revenge: snow under a dark sky
}
FAR_M = 25.0                  # past this a still or low man is harder to make out
STILL_MPS = 0.6               # moving slower than this counts as still
QUIET_SCALE = 0.85            # extra share of range kept for a still, low man past FAR_M
NOTICE_S = (0.15, 0.55)       # extra seconds to notice him, times the map's darkness (x 1 / (1 - kept))


def _map_id(m):
    for _ in range(6):
        mid = getattr(m, 'map_id', None) or getattr(getattr(m, 'nav', None), 'map_id', None)
        if mid:
            return mid
        try:
            inner = vars(m).get('world')
        except TypeError:
            return None
        if inner is None:
            return None
        m = inner
    return None


def kept(map_query):
    """Share of the normal spotting range on this map (1.0: no change).
    FTB483 (switch light_lookups): the answer is kept on the map object, so the map id is not
    looked up again on every sight check (it was 3 % of the brain's time in a 16-bot sim)."""
    light = switches.on("light_lookups")
    if light:
        v = getattr(map_query, "_dark_kept", None)
        if v is not None:
            return v
    try:
        v = DARK.get(_map_id(map_query), 1.0)
    except Exception:
        return 1.0
    if light:
        try:
            map_query._dark_kept = v
        except (AttributeError, TypeError):
            pass
    return v


def _quiet(p):
    """Still, or crouched or prone, and not firing."""
    if getattr(p, 'firing', False):
        return False
    v = getattr(p, 'vel', None)
    still = v is None or (v.x * v.x + v.y * v.y) ** 0.5 < STILL_MPS
    return still or p.stance in (Stance.CROUCH, Stance.PRONE)


def reach_scale(map_query, dist, p, tracking):
    """Factor on the spotting range for enemy p at dist m (1.0 off the dark maps)."""
    k = kept(map_query)
    if k >= 1.0 or getattr(p, 'firing', False):
        return 1.0
    if not tracking and dist > FAR_M and _quiet(p):
        k *= QUIET_SCALE
    return k


def extra_notice(perc, dist, p):
    """Extra seconds before a newly seen enemy registers: a still or low man far off, dark maps."""
    k = kept(perc.map)
    if k >= 1.0 or dist <= FAR_M or not _quiet(p):
        return 0.0
    rng = mistakes.own_rng(perc, perc.rng, 'dark_sight')
    return rng.uniform(*NOTICE_S) * (1.0 - k) / 0.2
