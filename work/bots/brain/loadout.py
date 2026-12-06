"""Picking what a bot carries.

Everything is drawn from the team's armory for the map and mode (the game's
own list), shaped by the bot's persona, with some plain randomness on top so
two rushers do not turn up with the same kit.
"""
from dataclasses import dataclass, field
from typing import Iterable, List, Optional

from .catalog import Catalog
from .interface import Team

EMPTY_EQUIP = 'EMPTY_EQUIP'
MEDKIT_SHARE = 0.6        # FTB527: kits without one that get a medkit (with the persona's own picks: about 70 %)
EMPTY_ATTACH_PRIM = 'EMPTY_ATTACH_PRIM'
EMPTY_ATTACH_SECO = 'EMPTY_ATTACH_SECO'

# Grenade launchers of every kind: the under-barrel ones (M203, GL-36, ZX25 airburst, the silent
# Tishina) and the stand-alone tubes. Clayton (2026-11-16): about 1 bot in 10 should carry one.
LAUNCHERS = frozenset({'XM25_frag_attachment', 'ag36_frag_attachment', 'm203_frag_attachment',
                       'm203_he_attachment', 'tishina', 'AT_4', 'RPG_7'})
LAUNCHER_SHARE = {'noobtuber': 0.7}       # chance per persona; every other persona:
LAUNCHER_SHARE_OTHERS = 0.04              # about 10 % of all bots (noobtubers are ~10 % of bots)


@dataclass
class LoadoutRules:
    """Shape of a loadout. The slot counts are the armory screen's (EQUIP 1-3)."""
    primary_attachments: int = 2
    equip_slots: int = 3
    allow_duplicate_equip: bool = False
    # Lobby weapon restrictions: weapon/equipment classes nobody may take, e.g. {'sniper', 'grenade'}.
    banned_classes: frozenset = frozenset()


@dataclass
class Loadout:
    primary: str
    primary_attachments: List[str] = field(default_factory=list)
    secondary: Optional[str] = None
    secondary_attachment: str = EMPTY_ATTACH_SECO
    equipment: List[str] = field(default_factory=list)

    def items(self) -> List[str]:
        out = [self.primary] + list(self.primary_attachments)
        if self.secondary:
            out += [self.secondary, self.secondary_attachment]
        return out + list(self.equipment)

    def as_dict(self) -> dict:
        return {'primary': self.primary, 'primary_attachments': list(self.primary_attachments),
                'secondary': self.secondary, 'secondary_attachment': self.secondary_attachment,
                'equipment': list(self.equipment)}

    def describe(self, catalog: Catalog) -> str:
        d = catalog.display
        att = [d(a) for a in self.primary_attachments if not a.startswith('EMPTY')]
        eq = [d(e) for e in self.equipment if not e.startswith('EMPTY')]
        text = d(self.primary) + (' (' + ', '.join(att) + ')' if att else '')
        if self.secondary:
            text += ' / ' + d(self.secondary)
            if not self.secondary_attachment.startswith('EMPTY'):
                text += ' (' + d(self.secondary_attachment) + ')'
        return text + (' + ' + ', '.join(eq) if eq else '')


def _weight(weights: dict, catalog: Catalog, item: str, base: float = 0.0) -> float:
    """Persona weight for an item: by name, by 'class:name', by class, or by any of its tags."""
    meta = catalog.meta(item)
    cls = meta.get('cls', '')
    best = base
    for key in (item, '%s:%s' % (cls, item), cls):
        if key in weights:
            return float(weights[key])
    for tag in meta.get('tags', ()):
        if tag in weights:
            best = max(best, float(weights[tag]))
    return best


def _choose(rng, options: List[str], weights: List[float]) -> Optional[str]:
    pairs = [(o, w) for o, w in zip(options, weights) if w > 0]
    if not pairs:
        return None
    return rng.choices([o for o, _ in pairs], weights=[w for _, w in pairs])[0]


def pick_loadout(rng, persona, team: Team, catalog: Optional[Catalog] = None, map_name: Optional[str] = None,
                 mode=None, rules: Optional[LoadoutRules] = None) -> Loadout:
    catalog = catalog or Catalog.load()
    rules = rules or LoadoutRules()
    armory = catalog.armory(team, map_name, mode)
    banned = rules.banned_classes

    def usable(slot, kind=None):
        out = []
        for name in armory:
            m = catalog.meta(name)
            if m.get('slot') != slot or m.get('cls') in banned:
                continue
            if kind and m.get('kind') != kind:
                continue
            out.append(name)
        return out

    # Primary: persona taste, with a small floor so anything can show up now and then.
    primaries = usable('primary', 'weapon')
    primary = _choose(rng, primaries, [_weight(persona.primary, catalog, p) + 0.03 for p in primaries])
    if primary is None:
        # Everything primary is banned in this room: fall back to whatever secondary is allowed.
        seconds = usable('secondary', 'weapon')
        primary = _choose(rng, seconds, [1.0] * len(seconds)) or (armory[0] if armory else 'M4A1')

    # A launcher on about 1 bot in 10 (mostly the noobtubers), at most one; everyone else gets none.
    launcher = rng.random() < LAUNCHER_SHARE.get(getattr(persona, 'key', ''), LAUNCHER_SHARE_OTHERS)

    # Primary attachments: at most one of each kind (one optic, one muzzle device, one underbarrel).
    attachments: List[str] = []
    options = [a for a in catalog.attachments_for(primary, armory) if launcher or a not in LAUNCHERS]
    none_w = float(persona.attach.get('none', 1.0))
    used_cls = set()
    for _ in range(rules.primary_attachments):
        cand = [a for a in options if catalog.meta(a).get('cls') not in used_cls]
        pick = _choose(rng, cand + [EMPTY_ATTACH_PRIM],
                       [_weight(persona.attach, catalog, a, 0.4) for a in cand] + [none_w])
        if pick is None or pick == EMPTY_ATTACH_PRIM:
            attachments.append(EMPTY_ATTACH_PRIM)
        else:
            attachments.append(pick)
            used_cls.add(catalog.meta(pick).get('cls'))
    attachments.sort(key=lambda a: a.startswith('EMPTY'))

    # Secondary and its suppressor.
    seconds = [s for s in usable('secondary', 'weapon') if s != primary]
    secondary = _choose(rng, seconds, [_weight(persona.secondary, catalog, s) + 0.3 for s in seconds])
    sec_att = EMPTY_ATTACH_SECO
    if secondary and 'secondarysilencer' in armory and catalog.meta(secondary).get('cls') == 'smg':
        quiet = _weight(persona.attach, catalog, 'secondarysilencer', 0.3)
        if rng.random() < quiet / (quiet + 3.0):
            sec_att = 'secondarysilencer'

    # Equipment.
    has_launcher = any(a in LAUNCHERS for a in attachments)
    equip_pool = [e for e in usable('equip') if (launcher and not has_launcher) or e not in LAUNCHERS]
    equipment: List[str] = []
    for _ in range(rules.equip_slots):
        cand = [e for e in equip_pool if rules.allow_duplicate_equip or e not in equipment or e == EMPTY_EQUIP]
        # one launcher at most
        if any(catalog.meta(e).get('cls') == 'launcher' for e in equipment):
            cand = [e for e in cand if catalog.meta(e).get('cls') != 'launcher']
        pick = _choose(rng, cand, [_weight(persona.equip, catalog, e, 0.35) if e != EMPTY_EQUIP
                                   else float(persona.equip.get(EMPTY_EQUIP, 0.4)) for e in cand])
        equipment.append(pick or EMPTY_EQUIP)
    # The launcher bot that drew none above gets one: an under-barrel if the gun takes one,
    # else a tube in a free (or the last) equipment slot.
    if launcher and not any(x in LAUNCHERS for x in attachments + equipment):
        under = [a for a in catalog.attachments_for(primary, armory) if a in LAUNCHERS]
        tubes = [e for e in usable('equip') if e in LAUNCHERS]
        if under and EMPTY_ATTACH_PRIM in attachments and not any(
                catalog.meta(a).get('cls') == 'underbarrel' for a in attachments):
            attachments[attachments.index(EMPTY_ATTACH_PRIM)] = rng.choice(under)
        elif tubes and equipment:
            slot = equipment.index(EMPTY_EQUIP) if EMPTY_EQUIP in equipment else len(equipment) - 1
            equipment[slot] = rng.choice(tubes)
    from . import switches
    if switches.on('medkit_common') and 'MEDKIT' in equip_pool and 'MEDKIT' not in equipment and equipment:
        # FTB527: most players carried a medkit; one goes in a free slot, else over the last plain item
        from .skill_mix import own_rng
        if own_rng(rng, 527).random() < MEDKIT_SHARE:
            free = [i for i, e in enumerate(equipment) if e == EMPTY_EQUIP]
            plain = [i for i, e in enumerate(equipment) if e not in LAUNCHERS and catalog.meta(e).get('cls') != 'launcher']
            slot = free[0] if free else (plain[-1] if plain else None)
            if slot is not None:
                equipment[slot] = 'MEDKIT'
    attachments.sort(key=lambda a: a.startswith('EMPTY'))
    equipment.sort(key=lambda e: e == EMPTY_EQUIP)

    return Loadout(primary, attachments, secondary, sec_att, equipment)


def validate(loadout: Loadout, team: Team, catalog: Catalog, map_name=None, mode=None,
             rules: Optional[LoadoutRules] = None) -> List[str]:
    """Problems with a loadout, as readable strings. Empty list means it is valid."""
    rules = rules or LoadoutRules()
    armory = set(catalog.armory(team, map_name, mode))
    problems = []
    for item in loadout.items():
        if item not in armory:
            problems.append('%s is not in the %s armory' % (item, team.value))
        elif catalog.meta(item).get('cls') in rules.banned_classes:
            problems.append('%s is banned in this room' % item)
    if catalog.meta(loadout.primary).get('kind') != 'weapon':
        problems.append('primary %s is not a weapon' % loadout.primary)
    ok_att = set(catalog.attachments_for(loadout.primary, list(armory))) | {EMPTY_ATTACH_PRIM}
    seen = set()
    for a in loadout.primary_attachments:
        if a not in ok_att:
            problems.append('%s does not fit %s' % (a, loadout.primary))
        cls = catalog.meta(a).get('cls')
        if cls != 'empty' and cls in seen:
            problems.append('two %s attachments' % cls)
        seen.add(cls)
    if len(loadout.primary_attachments) > rules.primary_attachments:
        problems.append('too many primary attachments')
    if loadout.secondary:
        if catalog.meta(loadout.secondary).get('slot') != 'secondary':
            problems.append('%s is not a secondary' % loadout.secondary)
        if catalog.meta(loadout.secondary_attachment).get('slot') != 'attach_secondary':
            problems.append('%s is not a secondary attachment' % loadout.secondary_attachment)
    if len(loadout.equipment) > rules.equip_slots:
        problems.append('too much equipment')
    for e in loadout.equipment:
        if catalog.meta(e).get('slot') != 'equip':
            problems.append('%s is not equipment' % e)
    real = [e for e in loadout.equipment if e != EMPTY_EQUIP]
    if not rules.allow_duplicate_equip and len(real) != len(set(real)):
        problems.append('duplicate equipment')
    return problems
