"""Regulars' habits (FTB487, switch regular_habits).

A regular (brain/regulars.py, FTB310) is somebody you know from last night: he plays the way he
always plays, he runs his favorite gun, and on each map he walks his own way in. This module
keeps those three habits on the regular's saved record (lobby-regulars.json, key 'habit'):

    {'style': 'pusher', 'gun': 'AK_47', 'guns': {'seal': 'M4A1', 'terr': 'AK_47'}, 'lane_seed': 123}

  * style: a small signature lean on top of his persona (a few play knobs, never skill);
  * guns: his favorite primary for each side. When his gun is one side's only (an AK on the SEAL
    side), that side gets a fallback favorite of the same class from its own armory;
  * lane_seed: his favorite lane on each map, worked out from the seed and the map (one of the
    map's main lanes); the deal gives it to him about 65 % of the time, while it has room.

A record without a habit (a crowd file from before this switch) gets one made from the regular's
name, so the same regular has the same habits on every PC and older files load unchanged.

Skill is not part of it: the seat deals the skill, as before. Random numbers: the habit comes from
the name; the loadout draw only gets other weights (same draws); the lane roll has its own seed.

Hooks:
    identity.make_bot:  persona = regular_habits.style(persona, reg)
                        pick_loadout(..., regular_habits.kit_persona(persona, reg, team, ...))
    regulars.load_world: regular_habits.fill(world) (saved when it made any)
    lanes.claim_for:    regular_habits.note_player(player id, bot name)
    lanes.deal/claim:   regular_habits.lane_wish(player id, facts, seed, map key)
"""
import dataclasses
import random
import zlib

from . import switches

SWITCH = 'regular_habits'
FAV_GUN_SHARE = 0.7          # how often his favorite gun comes up when the armory has it
FAV_WEIGHT = 1e4             # his gun's weight on a favorite-gun night (the rest share 0.03 each)
FAV_LANE_CHANCE = 0.65       # how often the deal gives him his favorite lane (when it has room)
SIDES = ('seal', 'terr')

# signature styles: small leans on persona knobs (clamped to 0..1); skill_bias never
STYLES = {
    'pusher':  {'aggression': 0.08, 'patience': -0.06, 'chase': 0.08},
    'steady':  {'patience': 0.08, 'caution': 0.08, 'aggression': -0.05},
    'strafer': {'strafe': 0.12},
    'croucher': {'crouch_fight': 0.15, 'sneak': 0.05},
    'nader':   {'nade_love': 0.15},
    'plain':   {},
}
STYLE_WEIGHTS = {'pusher': 18, 'steady': 18, 'strafer': 16, 'croucher': 14, 'nader': 14, 'plain': 20}

_names = {}                  # player id -> bot name (lanes know players by id)


def on():
    return switches.on(SWITCH)


def _side(team):
    v = str(getattr(team, 'value', team)).lower()
    return 'terr' if v in ('terr', 'merc', 'mercs') else 'seal'


def _primaries(catalog, team):
    from .interface import Team
    t = Team.MERC if _side(team) == 'terr' else Team.SEAL
    return [x for x in catalog.armory(t, None, 'DEMOLITION')
            if catalog.meta(x).get('slot') == 'primary' and catalog.meta(x).get('kind') == 'weapon']


def make(name, persona_key, catalog=None):
    """The habit a regular with this name has when his record carries none."""
    from .catalog import Catalog
    from .loadout import _weight
    from .personas import PERSONAS
    catalog = catalog or Catalog.load()
    rng = random.Random('habit-%s' % (name or '').lower())
    keys = list(STYLE_WEIGHTS)
    style = rng.choices(keys, weights=[STYLE_WEIGHTS[k] for k in keys])[0]
    persona = PERSONAS.get(persona_key) or PERSONAS['objective']
    seal, terr = _primaries(catalog, 'seal'), _primaries(catalog, 'terr')
    pool = seal + [x for x in terr if x not in seal]
    gun = rng.choices(pool, weights=[_weight(persona.primary, catalog, p) + 0.03 for p in pool])[0]
    guns = {}
    for side, arm in (('seal', seal), ('terr', terr)):
        if gun in arm:
            guns[side] = gun
            continue
        cls = catalog.meta(gun).get('cls')
        same = [p for p in arm if catalog.meta(p).get('cls') == cls] or arm   # the other side's nearest gun
        guns[side] = rng.choice(same)
    return {'style': style, 'gun': gun, 'guns': guns, 'lane_seed': rng.getrandbits(32)}


def _valid(h):
    return isinstance(h, dict) and h.get('style') in STYLES and isinstance(h.get('guns'), dict) \
        and isinstance(h.get('lane_seed'), int)


def habit(reg, catalog=None):
    """The regular's habit: the saved one, or one made from his name (kept on the record)."""
    h = getattr(reg, 'habit', None)
    if not _valid(h):
        h = make(reg.name, reg.persona, catalog)
        try:
            reg.habit = h
        except AttributeError:
            pass
    return h


def fill(world, catalog=None):
    """Give every regular without a habit his own. True when any was made (save the file)."""
    if not on():
        return False
    made = False
    for g in world.regulars:
        if not _valid(getattr(g, 'habit', None)):
            habit(g, catalog)
            made = True
    return made


# ------------------------------------------------------------------------- style and kit
def style(persona, reg):
    """The persona with the regular's signature lean (a copy; skill untouched)."""
    if reg is None or not on():
        return persona
    lean = STYLES.get(habit(reg).get('style'), {})
    if not lean:
        return persona
    changes = {k: max(0.0, min(1.0, getattr(persona, k) + d)) for k, d in lean.items()}
    return dataclasses.replace(persona, **changes)


def favorite_gun(reg, team, catalog=None):
    h = habit(reg, catalog)
    return h['guns'].get(_side(team)) or h.get('gun')


def kit_persona(persona, reg, team, catalog, map_name=None, mode=None, rules=None, rng=None):
    """The persona the loadout is picked with: about FAV_GUN_SHARE of the time his favorite gun for
    this side (when this room's armory has it and allows it), else his persona's taste as before.
    Only weights change (the armory, bans and attachment rules are the loadout's own), so a gun
    this side cannot carry never shows up. The roll is his own: seeded from the name and the
    seat's generator state, which it does not draw from."""
    if reg is None or not on():
        return persona
    gun = favorite_gun(reg, team, catalog)
    from .interface import Team
    t = Team.MERC if _side(team) == 'terr' else Team.SEAL
    banned = getattr(rules, 'banned_classes', frozenset()) if rules is not None else frozenset()
    prims = [p for p in catalog.armory(t, map_name, mode)
             if catalog.meta(p).get('slot') == 'primary' and catalog.meta(p).get('kind') == 'weapon'
             and catalog.meta(p).get('cls') not in banned]
    if gun not in prims:
        return persona
    state = repr(rng.getstate()) if hasattr(rng, 'getstate') else ''
    roll = random.Random(zlib.crc32(('%s-favgun-%s-%s' % (reg.name.lower(), _side(team), state)).encode())).random()
    if roll >= FAV_GUN_SHARE:
        return persona
    return dataclasses.replace(persona, primary=dict(persona.primary, **{gun: FAV_WEIGHT}))


# ---------------------------------------------------------------------------------- lanes
def note_player(player_id, name):
    if name:
        _names[player_id] = name


def favorite_lane(reg, f, map_key):
    """His favorite main lane on this map (an index into the team's lanes), or None."""
    n = len(f.get('length') or ())
    if n == 0:
        return None
    fl = f.get('flank') or [False] * n
    main = [i for i in range(n) if not fl[i]] or list(range(n))
    frac = random.Random('%d-lane-%s' % (habit(reg)['lane_seed'], map_key)).random()
    return main[min(len(main) - 1, int(frac * len(main)))]


def lane_wish(player_id, f, seed, map_key):
    """The lane a regular asks for this round (his favorite, about FAV_LANE_CHANCE of the time),
    or None. Rolled on a seed of its own, so the deal's stream is drawn as with the switch off."""
    if not on():
        return None
    from . import regulars
    reg = regulars.find(_names.get(player_id, ''))
    if reg is None:
        return None
    roll = random.Random(zlib.crc32(('%s-%s-favlane' % (seed, player_id)).encode())).random()
    if roll >= FAV_LANE_CHANCE:
        return None
    return favorite_lane(reg, f, map_key)
