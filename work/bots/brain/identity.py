"""A whole bot player: name, persona, skill, look and kit, plus a ready brain.

    lobby = make_lobby(rng, seals=7, mercs=8, map_name='DAM_MP', mode='SUPPRESSION')
    for bot in lobby:
        brain = bot.make_brain(map_query)
"""
from dataclasses import dataclass
import random
from typing import List, Optional

from .appearance import Appearance, pick_appearance
from .brain import BotBrain
from .catalog import Catalog
from . import habits, regular_habits, regulars, skill_mix, switches
from .difficulty import Skill, lobby_levels
from .interface import Team
from .loadout import Loadout, LoadoutRules, pick_loadout
from .names import NameGenerator
from .personas import PERSONAS, Persona, pick_persona


@dataclass
class BotIdentity:
    name: str
    team: Team
    persona: Persona
    skill: Skill
    appearance: Appearance
    loadout: Loadout
    seed: int

    def make_brain(self, map_query, catalog: Optional[Catalog] = None) -> BotBrain:
        brain = BotBrain(self.persona, self.skill, map_query, random.Random(self.seed),
                         catalog or Catalog.load())
        brain.bot_name = self.name                # FTB487: lanes know a regular by his name
        return brain

    def card(self, catalog: Optional[Catalog] = None) -> str:
        catalog = catalog or Catalog.load()
        return '%-16s %-5s %-10s skill %.2f  %-16s %s' % (
            self.name, self.team.value, self.persona.key, self.skill.level,
            self.appearance.character_type, self.loadout.describe(catalog))


def make_bot(rng, team: Team, name: str, level: float, persona: Optional[Persona] = None,
             catalog: Optional[Catalog] = None, map_name: Optional[str] = None, mode=None,
             rules: Optional[LoadoutRules] = None) -> BotIdentity:
    catalog = catalog or Catalog.load()
    reg = regulars.find(name)                     # FTB310: a regular keeps his style, look and kit habits
    persona = persona or (reg.persona if reg else None) or pick_persona(rng)
    if isinstance(persona, str):
        persona = PERSONAS[persona]
    persona = habits.adjust(persona, pro=False)       # FTB328: the player's habits, bounded (a copy; switch learned_habits)
    if reg is not None and switches.on("regular_habits"):
        persona = regular_habits.style(persona, reg)    # FTB487: his signature lean (never skill)
    skill = Skill.from_level(max(0.02, min(0.99, level + persona.skill_bias)), rng)
    if switches.on("skill_mix"):                  # FTB240: aim, reaction and decisions each their own
        skill = skill_mix.skill(skill_mix.with_bias(level, persona.skill_bias), rng)
    if switches.on("veteran_all"):                # FTB522: one standard level for every bot (Veteran), no tiers
        skill = Skill.from_level('veteran', skill_mix.own_rng(rng, 522))
        if switches.on("skill_buff"):
            skill_mix.buff(skill)
        level = skill.level
    skill.seat = level                            # FTB351: the seat's tier level (before the persona's lean)
    kit_team = team if team in (Team.SEAL, Team.MERC) else rng.choice((Team.SEAL, Team.MERC))
    kit_persona = persona
    if reg is not None and switches.on("regular_habits"):     # FTB487: his favorite gun for this side
        kit_persona = regular_habits.kit_persona(persona, reg, kit_team, catalog, map_name, mode, rules, rng)
    return BotIdentity(
        name=name, team=team, persona=persona, skill=skill,
        appearance=pick_appearance(reg.look_rng(kit_team) if reg else rng, kit_team, persona, catalog),
        loadout=pick_loadout(reg.kit_rng(kit_team, map_name, rng) if reg else rng, kit_persona, kit_team, catalog,
                             map_name, mode, rules),
        seed=rng.getrandbits(32))


def make_lobby(rng, seals: int, mercs: int, map_name: Optional[str] = None, mode=None,
               difficulty: float = 0.45, catalog: Optional[Catalog] = None, taken_names=(),
               rules: Optional[LoadoutRules] = None, max_name_len: int = 16,
               free_for_all: bool = False) -> List[BotIdentity]:
    """A full room of bots. `difficulty` is the middle of the room; individuals spread around it."""
    catalog = catalog or Catalog.load()
    gen = NameGenerator(rng, max_len=max_name_len)
    for n in taken_names:
        gen.reserve(n)
    count = seals + mercs
    names = gen.lobby(count)
    levels = lobby_levels(rng, count, centre=difficulty)
    teams = [Team.SEAL] * seals + [Team.MERC] * mercs
    rng.shuffle(teams)
    if switches.on("skill_mix"):
        levels = skill_mix.split(levels, teams, rng)      # FTB240: each side one of every close pair
    bots = []
    for name, level, team in zip(names, levels, teams):
        bot = make_bot(rng, team, name, level, None, catalog, map_name, mode, rules)
        if free_for_all:
            bot.team = Team.NONE
        bots.append(bot)
    return bots
