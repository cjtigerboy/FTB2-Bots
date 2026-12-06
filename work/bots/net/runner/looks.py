"""A bot's look (SealState field 35): nine u16 = character type index, five model options
(headgear, eyewear, back, belt, pouches), three texture options (torso, pants, face).

Options come from work/sp/data/looks.json (single-player data thread, read from CUSTOMCH.ZDB).
Character types 0-3 are SEALs, 4-7 Mercenaries; field 3 must carry the CRC32 of the same type
(ftb2proto.client.character_crc reads it from these bytes). A slot the type does not have gets
option 0 (an index past the option count leaves the slot unchanged in the game).
The brain's appearance pick (character type, head/torso/pants textures) is honoured when its
names match the table; everything else is random from the bot's own seeded rng.
"""
import json
import os
import random
import struct

HERE = os.path.dirname(os.path.abspath(__file__))
_CANDIDATES = [os.path.join(HERE, "..", "..", "..", "sp", "data", "looks.json"),
               os.path.join(HERE, "..", "data", "looks.json")]
_table = None
TEAM_TYPES = {0x40000001: (0, 1, 2, 3), 0x80000100: (4, 5, 6, 7)}
# how often a player leaves a model slot at its first option (2013 lobbies: most players dressed up)
KEEP_DEFAULT = {"headgear": 0.15, "eyewear": 0.45, "back": 0.4, "belt": 0.4, "pouches": 0.4}


# FTB371 look_mix: pieces 2013 players showed off (officer hats, Hawaiian shirt, Ninja...) come up
# SHOWY_WEIGHT times as often as plain ones; tops and bottoms come from the type's own list, so
# none the mission texture list leaves out (Hawaiian, Dress Top) is lost
SHOWY = ("officer", "fedora", "aussie", "fur", "hardhat", "flat cap", "shades gold",
         "hawaiian", "ninja", "dress top", "undercover", "pirate", "cartel")
SHOWY_WEIGHT = 2.0
GHILLIE_TYPES = (3, 7)   # seal_ghillie_mp, terr_casual_mp (torso and pants 'Ghillie')
GHILLIE_CAP = 2         # FTB371: no more than two ghillie suits on a team (player's rule, 2026-11-18)
MATCH_SET = 0.7


def _name(o):
    return o if isinstance(o, str) else o.get("name", "")


def _pick(opts, rng):
    w = [SHOWY_WEIGHT if any(s in _name(o).lower() for s in SHOWY) else 1.0 for o in opts]
    return rng.choices(range(len(opts)), weights=w)[0]


def _mix_on():
    try:
        from brain import switches
        return switches.on("look_mix")
    except Exception:
        return False


def table():
    global _table
    if _table is None:
        for p in _CANDIDATES:
            if os.path.isfile(p):
                with open(p, encoding="utf-8") as f:
                    _table = json.load(f)
                break
        else:
            _table = {"types": []}
    return _table


def _type(index):
    for t in table().get("types", []):
        if t["index"] == index:
            return t
    return None


def _norm(s):
    return "".join(ch for ch in str(s).lower() if ch.isalnum())


def _match(options, wanted):
    """Index of the option whose name or texture matches a brain pick, else None."""
    if not wanted:
        return None
    w = _norm(wanted)
    for i, o in enumerate(options):
        names = [o] if isinstance(o, str) else [o.get("name", ""), o.get("texture", "")]
        if any(_norm(n) and (_norm(n) in w or w in _norm(n)) for n in names):
            return i
    return None


def make_look(team_mask, rng, appearance=None, dress_seed=None):
    """18 bytes for field 35. dress_seed (FTB371: the bot's name) keeps a regular's top and bottom
    from session to session."""
    types = TEAM_TYPES.get(team_mask & 0xFFFFFFFF, TEAM_TYPES[0x80000100])
    names = {(_type(i) or {}).get("name"): i for i in types}
    want = getattr(appearance, "character_type", None)
    ctype = names.get(want) if want in names else rng.choice(types)
    t = _type(ctype)
    words = [ctype] + [0] * 8
    if t is None:
        return struct.pack("<9H", *words)
    mix = _mix_on()
    dress = random.Random("look:%s:%d" % (dress_seed, ctype)) if mix and dress_seed is not None else rng
    for slot, m in t.get("models", {}).items():
        opts = m.get("options") or []
        if opts and rng.random() >= KEEP_DEFAULT.get(m.get("slot"), 0.3):
            words[1 + int(slot)] = _pick(opts, rng) if mix else rng.randrange(len(opts))
    picks = {"torso": getattr(appearance, "torso", None), "pants": getattr(appearance, "pants", None),
             "face": getattr(appearance, "head", None)}
    for slot, tx in t.get("textures", {}).items():
        opts = tx.get("options") or []
        if not opts:
            continue
        if mix and tx.get("slot") in ("torso", "pants"):
            words[6 + int(slot)] = _pick(opts, dress)
            continue
        i = _match(opts, picks.get(tx.get("slot")))
        words[6 + int(slot)] = i if i is not None else rng.randrange(len(opts))
    if mix:
        _match_set(t, words, dress)
    return struct.pack("<9H", *words)


def _match_set(t, words, rng):
    """Most players wore the matching bottom to their top (FTB371: 70 %), the rest mixed."""
    tx = t.get("textures", {})
    top = next((int(s) for s, v in tx.items() if v.get("slot") == "torso"), None)
    bot = next((int(s) for s, v in tx.items() if v.get("slot") == "pants"), None)
    if top is None or bot is None or rng.random() >= MATCH_SET:
        return
    name = _norm(_name(tx[str(top)]["options"][words[6 + top]]))
    for i, o in enumerate(tx[str(bot)]["options"]):
        n = _norm(_name(o)).replace("pants", "")
        if n and (n == name.replace("jacket", "") or n == name):
            words[6 + bot] = i
            return


def is_ghillie(look):
    return bool(look) and struct.unpack("<9H", look[:18])[0] in GHILLIE_TYPES


def without_ghillie(team_mask, rng, appearance=None):
    """A look of the same team that is not a ghillie suit (FTB371 cap)."""
    types = [i for i in TEAM_TYPES.get(team_mask & 0xFFFFFFFF, TEAM_TYPES[0x80000100]) if i not in GHILLIE_TYPES]
    want = (_type(rng.choice(types)) or {}).get("name")

    class _A:
        character_type = want
        torso = getattr(appearance, "torso", None)
        pants = getattr(appearance, "pants", None)
        head = None
    return make_look(team_mask, rng, _A)


def legal(look, team_mask):
    """True when every option index is inside its slot's option count for that type and the type
    belongs to the team."""
    words = struct.unpack("<9H", look)
    if words[0] not in TEAM_TYPES.get(team_mask & 0xFFFFFFFF, ()):
        return False
    t = _type(words[0])
    if t is None:
        return False
    for slot in range(5):
        m = t.get("models", {}).get(str(slot))
        if words[1 + slot] and (m is None or words[1 + slot] >= len(m.get("options") or [])):
            return False
    for slot in range(3):
        tx = t.get("textures", {}).get(str(slot))
        if words[6 + slot] and (tx is None or words[6 + slot] >= len(tx.get("options") or [])):
            return False
    return True
