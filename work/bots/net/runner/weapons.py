"""Real weapon numbers for the bots, read from the single-player thread's decoded table
(work/sp/data/weapons.json; read only, that thread owns it).

Hit message (app 1) bytes per weapon: item id, damage byte = int(damage * 2) after range falloff,
ammo byte (hit_byte6). Verified against captured Hits: 0x25 = 9MM_SUB (2, 20), 0x3A = AK_47
(6, 200), 0x36 = M4A1 (5, 100). Falloff: full damage up to effective_range, then linear in squared
distance down to 0 at max_range (world units, 10 per metre).
"""

import json
import os

_HERE = os.path.dirname(os.path.abspath(__file__))
_CANDIDATES = [
    os.path.join(_HERE, '..', '..', '..', 'sp', 'data', 'weapons.json'),      # project tree
    os.path.join(_HERE, '..', 'data', 'weapons.json'),                      # packaged copy
]
_table = None


def table():
    global _table
    if _table is None:
        _table = {}
        for p in _CANDIDATES:
            if os.path.isfile(p):
                with open(p, encoding='utf-8') as f:
                    for w in json.load(f)['weapons']:
                        _table[w['name']] = w
                break
    return _table


def get(name):
    return table().get(name)


def hit_bytes(name, dist_units):
    """(weapon id, damage byte, ammo byte) for a hit at this distance, or None if unknown."""
    w = get(name)
    if w is None:
        return None
    dmg = float(w.get('hit_damage_byte_mp', 0))
    eff, mx = float(w.get('effective_range', 0) or 0), float(w.get('max_range', 0) or 0)
    if mx > eff > 0 and dist_units > eff:
        k = 1.0 - (dist_units ** 2 - eff ** 2) / (mx ** 2 - eff ** 2)
        dmg *= max(0.0, k)
    return w['id'], max(0, min(255, int(dmg))), int(w.get('hit_byte6', 0)) & 0xFF


def fire_profile(name):
    """(rpm, magazine, automatic, burst size or 1) from the table, or None."""
    w = get(name)
    if w is None:
        return None
    modes = w.get('fire_modes') or []
    # the game's default mode order (FUN_08b1cb20): 3-burst, 2-burst, auto, single
    burst = 3 if 'burst3' in modes else (2 if 'burst2' in modes else 1)
    auto = 'auto' in modes and burst == 1
    return float(w.get('rpm') or 600), int(w.get('rounds_per_mag') or 30), auto, burst


# FTB280 (switch human_pulls): the player's own PC sessions (cloud smooth fire-modes-human.txt,
# 9 sessions): a gun with both a burst mode and auto spends about half its time on auto (SCAR-H
# 54 %, SCAR-L 55 %, Vektor 31 %); bots kept the game's default burst mode all the time.
AUTO_SHARE = 0.5


def takes_auto(name, rng):
    """True when a soldier carrying `name` switches it from its default burst mode to auto."""
    w = get(name)
    modes = (w.get('fire_modes') or []) if w else []
    if 'auto' not in modes or not ('burst2' in modes or 'burst3' in modes):
        return False
    return rng.random() < AUTO_SHARE


_attach = None


def attachment_id(name):
    """Item id of an attachment by its internal name (weapons.json attachments), or None."""
    global _attach
    if _attach is None:
        _attach = {}
        for p in _CANDIDATES:
            if os.path.isfile(p):
                with open(p, encoding='utf-8') as f:
                    for a in json.load(f).get('attachments', []):
                        if a.get('name'):
                            _attach[a['name']] = a['id']
                break
    return _attach.get(name)


PELLETS = 8          # shotguns: one Hit per pellet that lands (pellet count not decoded yet)


def is_shotgun(name):
    w = get(name)
    return bool(w) and w.get('class') == 'shotgun'
