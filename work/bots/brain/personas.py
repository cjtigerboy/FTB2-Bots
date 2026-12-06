"""Personas: the kind of player a bot is.

A persona shapes what the bot carries and how it plays; Skill (difficulty.py)
shapes how well. Any persona can be any skill, though each leans a little.
"""
from dataclasses import dataclass, field
from typing import Dict, Tuple


@dataclass(frozen=True)
class Persona:
    key: str
    blurb: str
    # --- how it plays -------------------------------------------------------
    aggression: float = 0.5        # 0 waits for the fight, 1 runs at it
    objective_focus: float = 0.5   # 0 only hunts kills, 1 always plays the objective
    patience: float = 0.3          # 0 never sits still, 1 will hold a spot all round
    chase: float = 0.5             # how willing to run after a lost target
    strafe: float = 0.5            # side-to-side movement in a gunfight
    crouch_fight: float = 0.3      # chance to drop to a crouch when shooting
    prone_fight: float = 0.05      # chance to go prone when shooting at range
    sneak: float = 0.1             # share of roaming done crouched / slowly
    caution: float = 0.4           # backs off when hurt, checks corners
    spray: float = 0.3             # shoots at half-seen or lost targets
    tube_love: float = 0.0         # reaches for the grenade launcher first
    nade_love: float = 0.3         # throws grenades
    ideal_range: Tuple[float, float] = (10.0, 35.0)   # metres it tries to fight at
    camp_seconds: Tuple[float, float] = (6.0, 15.0)
    skill_bias: float = 0.0        # added to the lobby skill roll
    # --- what it carries (weights, 0 = never) -------------------------------
    primary: Dict[str, float] = field(default_factory=dict)      # by weapon class
    secondary: Dict[str, float] = field(default_factory=dict)
    attach: Dict[str, float] = field(default_factory=dict)       # by attachment class or tag
    equip: Dict[str, float] = field(default_factory=dict)        # by item name, class or tag
    chartype_hint: str = ''        # substring of a preferred character type


_AR = {'assault_rifle': 5, 'rifle': 0.5, 'smg': 1.5, 'machine_gun': 1, 'shotgun': 0.6, 'sniper': 0.6}

PERSONAS = {
    'rusher': Persona(
        'rusher', 'Sprints at the enemy spawn, fights up close, dies a lot, tops the kill count some rounds.',
        aggression=0.95, objective_focus=0.35, patience=0.02, chase=0.9, strafe=0.85,
        crouch_fight=0.1, prone_fight=0.0, sneak=0.0, caution=0.1, spray=0.6, nade_love=0.4,
        ideal_range=(4.0, 18.0), camp_seconds=(1.0, 3.0),
        primary={'smg': 5, 'shotgun': 3, 'assault_rifle': 3, 'machine_gun': 0.3},
        secondary={'smg': 3, 'shotgun': 2},
        attach={'laser': 3, 'scope:red_dot_scope': 3, 'barrel': 1, 'none': 2},
        equip={'M67': 4, 'HE': 3, 'MARK141': 3, 'BODY_ARMOR': 3, 'double_ammo': 2, 'MEDKIT': 1},
        chartype_hint='light'),
    'sniper': Persona(
        'sniper', 'Finds a long sightline, lies down and waits. Hates being rushed.',
        aggression=0.15, objective_focus=0.15, patience=0.9, chase=0.1, strafe=0.1,
        crouch_fight=0.5, prone_fight=0.45, sneak=0.35, caution=0.7, spray=0.05, nade_love=0.1,
        ideal_range=(40.0, 110.0), camp_seconds=(25.0, 70.0), skill_bias=0.05,
        primary={'sniper': 10, 'rifle': 1},
        secondary={'smg': 3, 'crossbow': 1, 'shotgun': 1},
        attach={'scope:high_mag_scope': 6, 'scope:variable_scope': 3, 'scope:thermalscope': 2, 'suppressor': 2},
        equip={'CLAYMORE': 4, 'PMN': 4, 'AN_M8': 2, 'double_ammo': 3, 'MEDKIT': 1, 'BODY_ARMOR': 1},
        chartype_hint='ghillie'),
    'sneaker': Persona(
        'sneaker', 'Suppressed weapon, crouch-walks the edge of the map and shoots people in the back.',
        aggression=0.45, objective_focus=0.3, patience=0.45, chase=0.35, strafe=0.3,
        crouch_fight=0.75, prone_fight=0.1, sneak=0.85, caution=0.65, spray=0.05, nade_love=0.15,
        ideal_range=(8.0, 30.0), camp_seconds=(6.0, 20.0), skill_bias=0.04,
        primary={'assault_rifle': 4, 'smg': 4, 'sniper': 0.6},
        secondary={'crossbow': 4, 'smg': 2},
        attach={'suppressor': 10, 'quiet': 5, 'scope:low_mag_scope': 2, 'scope:red_dot_scope': 2},
        equip={'CLAYMORE': 3, 'PMN': 3, 'MARK141': 2, 'AN_M8': 2, 'MEDKIT': 2},
        chartype_hint='ghillie'),
    'noobtuber': Persona(
        'noobtuber', 'Grenade launcher on everything. Fires it at anything that moves, then at where it was.',
        aggression=0.6, objective_focus=0.3, patience=0.15, chase=0.5, strafe=0.4,
        crouch_fight=0.2, prone_fight=0.0, sneak=0.0, caution=0.3, spray=0.7,
        tube_love=0.95, nade_love=0.8,
        ideal_range=(15.0, 45.0), camp_seconds=(3.0, 8.0), skill_bias=-0.08,
        primary={'assault_rifle': 10},
        secondary={'smg': 3, 'shotgun': 1},
        attach={'tube': 30, 'scope:low_mag_scope': 1},
        equip={'M67': 5, 'HE': 5, 'AT_4': 4, 'RPG_7': 4, 'double_ammo': 4},
        chartype_hint='heavy'),
    'camper': Persona(
        'camper', 'Picks a doorway and owns it. Claymore behind him, machine gun in front.',
        aggression=0.2, objective_focus=0.45, patience=0.85, chase=0.1, strafe=0.15,
        crouch_fight=0.7, prone_fight=0.25, sneak=0.3, caution=0.6, spray=0.35, nade_love=0.3,
        ideal_range=(10.0, 40.0), camp_seconds=(20.0, 60.0),
        primary={'machine_gun': 5, 'assault_rifle': 3, 'shotgun': 2},
        secondary={'shotgun': 3, 'smg': 2},
        attach={'scope:low_mag_scope': 3, 'scope:red_dot_scope': 2, 'none': 2},
        equip={'CLAYMORE': 6, 'PMN': 6, 'BODY_ARMOR': 3, 'double_ammo': 3, 'M67': 1},
        chartype_hint='heavy'),
    'objective': Persona(
        'objective', 'Actually plays the mode: grabs the bomb, plants, defuses, holds the point.',
        aggression=0.55, objective_focus=0.95, patience=0.35, chase=0.25, strafe=0.5,
        crouch_fight=0.35, sneak=0.1, caution=0.45, spray=0.2, nade_love=0.45,
        ideal_range=(8.0, 35.0),
        primary=_AR,
        secondary={'smg': 3, 'shotgun': 1},
        attach={'scope:red_dot_scope': 3, 'scope:low_mag_scope': 3, 'laser': 1, 'none': 2},
        equip={'AN_M8': 4, 'M67': 3, 'MARK141': 3, 'BODY_ARMOR': 3, 'MEDKIT': 2},
        chartype_hint='normal'),
    'support': Persona(
        'support', 'Stays near teammates with a machine gun and a medkit. Rarely first through the door.',
        aggression=0.4, objective_focus=0.6, patience=0.4, chase=0.2, strafe=0.35,
        crouch_fight=0.5, prone_fight=0.15, sneak=0.1, caution=0.55, spray=0.5, nade_love=0.35,
        ideal_range=(12.0, 45.0),
        primary={'machine_gun': 6, 'assault_rifle': 3},
        secondary={'smg': 3},
        attach={'scope:low_mag_scope': 2, 'scope:red_dot_scope': 2, 'none': 2},
        equip={'MEDKIT': 8, 'double_ammo': 4, 'AN_M8': 3, 'BODY_ARMOR': 2, 'M67': 2},
        chartype_hint='heavy'),
    'flanker': Persona(
        'flanker', 'Never takes the middle. Goes the long way round and turns up behind you.',
        aggression=0.7, objective_focus=0.3, patience=0.15, chase=0.7, strafe=0.65,
        crouch_fight=0.3, sneak=0.3, caution=0.4, spray=0.25, nade_love=0.3,
        ideal_range=(6.0, 28.0), skill_bias=0.05,
        primary={'assault_rifle': 4, 'smg': 4, 'shotgun': 1.5},
        secondary={'smg': 3, 'crossbow': 1},
        attach={'suppressor': 4, 'scope:red_dot_scope': 3, 'laser': 2},
        equip={'MARK141': 4, 'M67': 3, 'BODY_ARMOR': 2, 'MEDKIT': 1},
        chartype_hint='light'),
    'newbie': Persona(
        'newbie', 'New to the game. Default-ish kit, runs in the open, stops to shoot, forgets to reload.',
        aggression=0.5, objective_focus=0.25, patience=0.2, chase=0.5, strafe=0.1,
        crouch_fight=0.1, sneak=0.0, caution=0.15, spray=0.75, nade_love=0.5,
        ideal_range=(10.0, 40.0), skill_bias=-0.25,
        primary={'assault_rifle': 6, 'machine_gun': 1.5, 'shotgun': 1.5, 'sniper': 1.5, 'smg': 1},
        secondary={'smg': 3, 'shotgun': 1, 'crossbow': 1},
        attach={'none': 6, 'scope': 2, 'tube': 2},
        equip={'M67': 4, 'HE': 2, 'AT_4': 2, 'RPG_7': 2, 'BODY_ARMOR': 2, 'EMPTY_EQUIP': 3},
        chartype_hint='normal'),
    'tryhard': Persona(
        'tryhard', 'Clan regular. Best rifle, strafes every fight, pre-aims corners, always reloads behind cover.',
        aggression=0.7, objective_focus=0.6, patience=0.2, chase=0.6, strafe=0.9,
        crouch_fight=0.45, sneak=0.1, caution=0.6, spray=0.15, nade_love=0.5,
        ideal_range=(10.0, 40.0), skill_bias=0.22,
        primary={'assault_rifle': 8, 'smg': 1, 'sniper': 1},
        secondary={'smg': 4},
        attach={'scope:red_dot_scope': 4, 'scope:low_mag_scope': 3, 'suppressor': 2, 'tube': 1.5},
        equip={'M67': 4, 'MARK141': 4, 'BODY_ARMOR': 4, 'MEDKIT': 2, 'AN_M8': 2},
        chartype_hint='normal'),
}

# How often each shows up in a public lobby.
LOBBY_MIX = {
    'rusher': 20, 'sniper': 11, 'sneaker': 9, 'noobtuber': 10, 'camper': 9,
    'objective': 12, 'support': 6, 'flanker': 8, 'newbie': 9, 'tryhard': 6,
}


def pick_persona(rng, exclude=()):
    keys = [k for k in LOBBY_MIX if k not in exclude] or list(LOBBY_MIX)
    return PERSONAS[rng.choices(keys, weights=[LOBBY_MIX[k] for k in keys])[0]]
