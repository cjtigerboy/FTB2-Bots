"""FTB2-Bots — Created by Clayton Collins (@cjtigerboy), MIT License.

The game's own option lists, loaded from data/game_catalog.json.

That file is produced by scripts/extract_game_data.py from the user's own ISO,
so anything picked from it exists in the game.
"""
import json
import os
from typing import Dict, List, Optional

from .interface import Team

_DEFAULT = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'data', 'game_catalog.json')
_cache: Dict[str, 'Catalog'] = {}

_ARMORY_KEY = {Team.SEAL: 'seal_weapons', Team.MERC: 'terr_weapons'}


class Catalog:
    def __init__(self, raw):
        self.raw = raw
        self.items: Dict[str, dict] = raw['items']
        self.maps: Dict[str, dict] = raw['maps']
        self.modes: Dict[str, str] = raw['modes']            # file stem -> game_type
        self.chartypes: Dict[str, List[str]] = raw['chartypes']
        self.textures: Dict[str, List[str]] = raw['textures']
        self.attach_by_class: Dict[str, List[str]] = raw['attach_by_class']
        self.attach_by_weapon: Dict[str, List[str]] = raw['attach_by_weapon']
        self._stem_of = {v: k for k, v in self.modes.items()}

    @classmethod
    def load(cls, path: Optional[str] = None) -> 'Catalog':
        path = os.path.abspath(path or _DEFAULT)
        if path not in _cache:
            try:
                with open(path, encoding='utf-8') as fh:
                    _cache[path] = cls(json.load(fh))
            except FileNotFoundError as exc:
                raise FileNotFoundError(
                    f"Game catalog not found at {path}. "
                    "Extract it from your own UCUS-98645 ISO first: "
                    "python scripts/extract_game_data.py --iso <path-to-UCUS-98645.iso>"
                ) from exc
        return _cache[path]

    def map_names(self) -> List[str]:
        return list(self.maps)

    def mode_stem(self, mode) -> str:
        """Accepts a file stem ("DEM"), a game_type ("DEMOLITION") or a GameMode."""
        value = getattr(mode, 'value', mode)
        if value in self.modes:
            return value
        return self._stem_of[value]

    def armory(self, team: Team, map_name: Optional[str] = None, mode=None) -> List[str]:
        """Internal names this team may carry on this map and mode.

        With no map/mode given, returns only what the team may carry everywhere.
        """
        key = _ARMORY_KEY[team if team in _ARMORY_KEY else Team.SEAL]
        if map_name is not None and mode is not None:
            return list(self.maps[map_name][self.mode_stem(mode)][key])
        common = None
        order: List[str] = []
        for modes in self.maps.values():
            for info in modes.values():
                names = info[key]
                if common is None:
                    common, order = set(names), list(names)
                else:
                    common &= set(names)
        return [n for n in order if n in (common or set())]

    def meta(self, item: str) -> dict:
        return self.items.get(item, {})

    def display(self, item: Optional[str]) -> str:
        if not item:
            return '-'
        return self.items.get(item, {}).get('display', item)

    def attachments_for(self, weapon: str, armory: List[str]) -> List[str]:
        """Primary attachments this weapon takes, limited to what the armory offers."""
        cls = self.meta(weapon).get('cls', '')
        allowed = list(self.attach_by_class.get(cls, [])) + list(self.attach_by_weapon.get(weapon, []))
        return [a for a in allowed if a in armory]
