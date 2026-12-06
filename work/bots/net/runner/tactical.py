"""Computed map hints from work/sp/data/tactical.json (single-player data thread): per map and
mode, team spawn centres, objectives, choke points on the route between spawns and sniper spots
(position, how many cells it sees, longest sight line, side). Untested in play; used here for
the overwatch role (snipers and campers post at their own side's sniper spots).
"""
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
_CANDIDATES = [os.path.join(HERE, "..", "..", "..", "sp", "data", "tactical.json"),
               os.path.join(HERE, "..", "data", "tactical.json")]
_doc = None
OVERWATCH = {"sniper", "camper"}


def doc():
    global _doc
    if _doc is None:
        _doc = {}
        for p in _CANDIDATES:
            if os.path.isfile(p):
                with open(p, encoding="utf-8") as f:
                    _doc = json.load(f)
                break
    return _doc


def entry(nav_id, mode_key):
    maps = doc().get("maps", {})
    m = maps.get(nav_id) or {}
    return m.get(mode_key) or m.get("DEFAULT") or {}


def sniper_spots(nav_id, mode_key, side, best=4):
    """Game positions (x, y, z) of the side's best sniper spots (most cells seen first)."""
    spots = [s for s in entry(nav_id, mode_key).get("sniper_spots", []) if s.get("side") == side]
    spots.sort(key=lambda s: (-s.get("sees", 0), -s.get("longest", 0)))
    return [tuple(s["pos"]) for s in spots[:best]]


def chokes(nav_id, mode_key):
    return [tuple(c["pos"]) for c in entry(nav_id, mode_key).get("chokes", [])]
