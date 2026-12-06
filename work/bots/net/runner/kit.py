"""One loadout per bot that drives everything: SealState field 34 (what the other screens show),
the Hit weapon bytes, the fire model and the kill feed.

Field 34 (12 bytes at +0x48) is the loadout: two LE u32 words (packed by loadout_codec, from the
single-player mining: FUN_08b1afe0), then a u16 character definition index the receiver
overwrites, then 0. The brain's loadout picker reads slot assignments from the mission files and
puts a few weapons in the wrong slot for the game's own table; those are corrected here so every
primary and secondary is valid for its slot and legal for the bot's team.
"""

import os

from runner import loadout_codec, weapons

_HERE = os.path.dirname(os.path.abspath(__file__))
_table = None


def table():
    global _table
    if _table is None:
        for p in (os.path.join(_HERE, '..', '..', '..', 'sp', 'data', 'weapons.json'),
                  os.path.join(_HERE, '..', 'data', 'weapons.json')):
            if os.path.isfile(p):
                _table = loadout_codec.Table(p)
                break
    return _table


def legal_loadout(identity, catalog, rng, map_name=None):
    """identity.loadout with every slot valid for the game's table and the team's armory."""
    t = table()
    lo = identity.loadout
    team = identity.team
    armory = set(catalog.armory(team, map_name)) if catalog else set()
    prims = [n for n in t.idx["primary"] if n and (not armory or n in armory)]
    secs = [n for n in t.idx["secondary"] if n and (not armory or n in armory)]
    if lo.primary not in t.idx["primary"]:
        if lo.primary in t.idx["secondary"] and (lo.secondary is None or lo.secondary not in t.idx["secondary"]):
            lo.secondary = lo.primary
        rifles = [n for n in prims if (weapons.get(n) or {}).get("class") == "assault_rifle"] or prims
        lo.primary = rng.choice(sorted(rifles))
        lo.primary_attachments = ["EMPTY_ATTACH_PRIM", "EMPTY_ATTACH_PRIM"]
    if lo.secondary not in t.idx["secondary"]:
        lo.secondary = rng.choice(sorted(secs)) if secs else "9MM_SUB"
    return lo


# FTB256: SealState field 34 bytes 8-9 = the soldier's MP character type (u16, index in the CHAR
# chunk), by look[0] (field 35). A remote soldier's respawn re-creates its type from these bytes
# (host FUN_08a45670 -> FUN_089cf20c); creation alone reads look[0]. Captured: seal_heavy 2, terr_light 5.
TYPE_INDEX = (2, 1, 3, 4, 5, 6, 8, 7)   # look[0] 0 seal_heavy .. 7 terr_casual


def with_type(raw, look):
    """Field 34 with bytes 8-9 set to the character type of the look (field 35)."""
    t = look[0] | (look[1] << 8) if look and len(look) >= 2 else None
    if t is None or not 0 <= t < len(TYPE_INDEX) or len(raw) < 10:
        return raw
    i = TYPE_INDEX[t]
    return bytes(raw[:8]) + bytes((i & 0xFF, i >> 8)) + bytes(raw[10:])


def field34(lo, team_mask):
    """The 12 bytes the soldier carries in SealState field 34."""
    raw = table().encode(lo.primary, lo.secondary, lo.primary_attachments,
                         [lo.secondary_attachment], lo.equipment)
    char = 2 if (team_mask & 0xFFFFFFFF) == 0x40000001 else 5      # as captured; the receiver overwrites it
    return raw + bytes((char, 0, 0, 0))
