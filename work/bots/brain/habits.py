"""Habits learned from the player's own play (FTB328, switch learned_habits).

Player report, 2026-11-18: bots should learn from the player's movement and gunplay. The player
holds a spot about three times as much of his alive time as the bots, opens his fights closer and
takes more of them prone (rig/player_habits.py, brain/data/learned/habits.json).

Three knobs, each on a Persona field so the brain reads it live:
  hold_share         -> patience (at most 1.0) and camp_seconds
  open_range_m       -> ideal_range (both ends)
  prone_fight_share  -> prone_fight (at most 1.0; a persona that never goes prone stays so)

Each moves by the ratio of the player's number to the bots' (both from the file), bounded for
every bot to STEP a pass (passes in the file: (1 - STEP)**passes .. (1 + STEP)**passes), so the
skill mix and the personas' differences stay. The enemy's pro (net/runner/pro_seat.py) takes the
ratio at full strength, within PRO_LIMIT. Switched off, or with no file, a persona is returned as
it is. Personas are shared objects: a changed one is always a copy (dataclasses.replace).

    habits.adjust(persona, pro=False)   brain/identity.make_bot, every bot
    habits.pro_persona(persona)         pro_seat.promote (demote restores the original)
"""
import dataclasses
import json
import os

from . import switches

STEP = 0.10
PRO_LIMIT = (0.5, 3.0)
DATA = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "learned", "habits.json")
KNOBS = ("hold_share", "open_range_m", "prone_fight_share")

_cache = {}
_orig = {}             # id(adjusted copy) -> (copy, original): the pro starts from the original


def load(path=None):
    path = path or DATA
    if path not in _cache:
        try:
            with open(path, encoding="utf-8") as fh:
                _cache[path] = json.load(fh)
        except (OSError, ValueError):
            _cache[path] = {}
    return _cache[path]


def forget():
    _cache.clear()


def factors(data, pro=False):
    """{knob: multiplier} from the file's player and bots numbers."""
    out = {}
    player, bots = data.get("player") or {}, data.get("bots") or {}
    passes = max(0, int(data.get("passes", 1)))
    lo, hi = ((1.0 - STEP) ** passes, (1.0 + STEP) ** passes) if not pro else PRO_LIMIT
    for k in KNOBS:
        p, b = player.get(k), bots.get(k)
        if not p or not b or p <= 0 or b <= 0:
            continue
        out[k] = min(hi, max(lo, float(p) / float(b)))
    return out


def _apply(persona, f):
    if not f:
        return persona
    ch = {}
    if "hold_share" in f:
        ch["patience"] = min(1.0, persona.patience * f["hold_share"])
        ch["camp_seconds"] = tuple(round(v * f["hold_share"], 2) for v in persona.camp_seconds)
    if "open_range_m" in f:
        ch["ideal_range"] = tuple(round(v * f["open_range_m"], 2) for v in persona.ideal_range)
    if "prone_fight_share" in f:
        ch["prone_fight"] = min(1.0, persona.prone_fight * f["prone_fight_share"])
    return dataclasses.replace(persona, **ch)


def adjust(persona, pro=False, path=None):
    """The persona with the learned habits (a copy), or the persona itself when off or no data."""
    if persona is None or not switches.on("learned_habits"):
        return persona
    persona = original(persona)
    new = _apply(persona, factors(load(path), pro))
    if new is not persona:
        if len(_orig) > 4096:
            _orig.clear()
        _orig[id(new)] = (new, persona)
    return new


def original(persona):
    """The persona as it was before adjust (itself when it was never adjusted)."""
    got = _orig.get(id(persona))
    return got[1] if got and got[0] is persona else persona


def pro_persona(persona, path=None):
    """For the enemy's pro: the habits at full strength (within PRO_LIMIT), from the original
    persona even when given the bounded copy adjust made."""
    return adjust(persona, pro=True, path=path)
