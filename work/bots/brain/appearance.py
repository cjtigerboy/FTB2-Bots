"""Picking how a bot looks.

Character types (four per team) and the head / torso / pants texture names are
the ones the multiplayer mission files load. Which texture belongs to which
team is read from the texture's own name (seal_*, paramilitary_*, ...).
"""
from dataclasses import dataclass
from typing import List, Optional

from .catalog import Catalog
from .interface import Team

GHILLIE_WEIGHT = 0.25   # FTB371: about 1 bot in 11 (snipers more): per team mostly 0 or 1, now and then 2
# (the runner's ghillie cap, looks.GHILLIE_CAP, stops a third); terr_casual_mp is the Mercs' ghillie


def _look_mix() -> bool:
    from . import switches
    return switches.on('look_mix')


_TEAM_KEY = {Team.SEAL: 'seal', Team.MERC: 'terr'}
_SEAL_WORDS = ('seal', 'ussoldier', 'ghillie', 'balaclava')
_FEMALE_WORDS = ('female', '_f', 'wife', 'face3')


@dataclass
class Appearance:
    character_type: str          # e.g. seal_ghillie_mp
    head: str                    # texture stems from the game's multiplayer set
    torso: str
    pants: str

    def as_dict(self) -> dict:
        return {'character_type': self.character_type, 'head': self.head,
                'torso': self.torso, 'pants': self.pants}


def _is_female(name: str) -> bool:
    low = name.lower()
    return any(w in low for w in ('female', 'wife', 'face3')) or low.endswith('_f')


def _for_team(names: List[str], team: Team) -> List[str]:
    seal = [n for n in names if any(w in n.lower() for w in _SEAL_WORDS)]
    if team == Team.SEAL:
        return seal
    # Balaclavas are worn by both sides.
    return [n for n in names if n not in seal or 'balaclava' in n.lower()]


def options(team: Team, catalog: Optional[Catalog] = None) -> dict:
    """Everything a bot on this team may pick from."""
    catalog = catalog or Catalog.load()
    key = _TEAM_KEY.get(team, 'seal')
    return {
        'character_type': list(catalog.chartypes[key]),
        'head': _for_team(catalog.textures['head'], team),
        'torso': _for_team(catalog.textures['torso'], team),
        'pants': _for_team(catalog.textures['pants'], team),
    }


def pick_appearance(rng, team: Team, persona=None, catalog: Optional[Catalog] = None) -> Appearance:
    catalog = catalog or Catalog.load()
    opts = options(team, catalog)

    types = opts['character_type']
    hint = getattr(persona, 'chartype_hint', '') if persona is not None else ''
    weights = [4.0 if hint and hint in t else 1.0 for t in types]
    if _look_mix():                     # FTB371: a ghillie suit has no pieces to show; few wear it
        weights = [w * GHILLIE_WEIGHT if ('ghillie' in t or 'casual' in t) else w for w, t in zip(weights, types)]
    ctype = rng.choices(types, weights=weights)[0]
    female = 'female' in ctype
    ghillie = 'ghillie' in ctype

    def pool(part):
        names = [n for n in opts[part] if _is_female(n) == female] or opts[part]
        if ghillie:
            g = [n for n in names if 'ghillie' in n.lower()]
            if g:
                return g
        else:
            names = [n for n in names if 'ghillie' not in n.lower()] or names
        return names

    head = rng.choice(pool('head'))
    torso = rng.choice(pool('torso'))
    pants_pool = pool('pants')
    # People mostly wear the matching set, sometimes mix.
    stem = torso.replace('_torso', '').replace('torso', '')
    match = [p for p in pants_pool if p.replace('_pants', '').replace('pants', '').replace('Pants', '') == stem]
    pants = rng.choice(match) if match and rng.random() < 0.75 else rng.choice(pants_pool)
    return Appearance(ctype, head, torso, pants)


def validate(look: Appearance, team: Team, catalog: Optional[Catalog] = None) -> List[str]:
    opts = options(team, catalog)
    problems = []
    for part in ('character_type', 'head', 'torso', 'pants'):
        if getattr(look, part) not in opts[part]:
            problems.append('%s %s is not offered to %s' % (part, getattr(look, part), team.value))
    return problems
