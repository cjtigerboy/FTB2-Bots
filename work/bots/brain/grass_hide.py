"""A prone body in tall grass is seen only from close by (switch grass_hide, FTB506).

The campaign's AI grid gives every cell a ground kind, and the game's own sight code takes some of
them as hiding: grass (kind 12) hides a body up to 0.5 m, so a soldier lying in it (docs\\sp-data.md,
SP nav findings: the kind names and hide heights in the PRX). Siege, Rift, Thin Ice and Silent
Canyon have such grass (995 to 2,616 walkable cells each); no multiplayer map has the taller
brush (kind 4, 1.1 m) or forest (kind 5, 2.0 m). Bots saw a prone player lying in it out to 55 %
of their view distance, like a prone player on bare ground, which a person looking at the screen
cannot do.

hidden(): the player is prone, not firing, and on a grass cell. Perception then sees them only
within NEAR_M, unless it is already tracking them.
"""
from .interface import Stance

GRASS = 12            # the grid's grass kind
NEAR_M = 12.0         # a prone body in grass is seen within this many metres

_cache = {}           # (nav id, x, z) -> bool


def _on():
    try:
        from . import switches
        return switches.on("grass_hide")
    except ImportError:
        return True


def in_grass(map_query, pos):
    """True when pos (brain coordinates) is on a grass cell of the map's nav."""
    try:
        inner = getattr(map_query, "_m", map_query)
        nav = getattr(inner, "nav", None)
        if nav is None:
            return False
        g = inner.to_game(pos)
        key = (id(nav), int(g[0] // 5), int(g[2] // 5))
        v = _cache.get(key)
        if v is None:
            n = nav.nearest_node(g[0], g[1], g[2])
            v = n is not None and nav.kind(n) == GRASS
            if len(_cache) > 200000:
                _cache.clear()
            _cache[key] = v
        return v
    except Exception:
        return False


def hidden(map_query, p):
    """True when player p lies prone in grass and is not firing."""
    if not _on() or p.stance != Stance.PRONE or getattr(p, "firing", False):
        return False
    return in_grass(map_query, p.pos)
