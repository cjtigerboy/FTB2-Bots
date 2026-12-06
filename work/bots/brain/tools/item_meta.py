"""Hand-kept facts about armory items, keyed by the game's internal names.

The internal names and which team may carry what come from the game files
(see extract_game_data.py). What the files do not give in readable form is
kept here: the on-screen name, a weapon class, the loadout slot and a rough
fighting range. The extractor checks every on-screen name against the game's
own text database and records whether it was found.

kind:   weapon | attachment | equipment | empty
slot:   primary | secondary | equip | attach_primary | attach_secondary
cls:    assault_rifle | rifle | sniper | machine_gun | smg | shotgun | crossbow |
        launcher | scope | suppressor | underbarrel | laser | barrel |
        grenade | mine | gear
range:  (ideal metres, max useful metres) for weapons
Slots for weapons are a best reading of the armory order and are marked
slot_checked False until confirmed against a real loadout packet.
"""

W, A, E = 'weapon', 'attachment', 'equipment'


def _w(display, loc, cls, slot, ideal, far, auto=True, tags=()):
    return dict(kind=W, display=display, loc=loc, cls=cls, slot=slot,
                ideal_range=ideal, max_range=far, automatic=auto, tags=list(tags),
                slot_checked=False)


def _a(display, loc, cls, slot='attach_primary', tags=()):
    return dict(kind=A, display=display, loc=loc, cls=cls, slot=slot, tags=list(tags))


def _e(display, loc, cls, tags=()):
    return dict(kind=E, display=display, loc=loc, cls=cls, slot='equip', tags=list(tags))


ITEMS = {
    # assault rifles
    'M4A1':      _w('M4A1', 'ASSAULT RIFLE: M4A1', 'assault_rifle', 'primary', 30, 60),
    'M16A2':     _w('M16A2', 'ASSAULT RIFLE: M16A2', 'assault_rifle', 'primary', 35, 70),
    'SCAR_H':    _w('SFCR-HW', 'ASSAULT RIFLE: SFCR-HW', 'assault_rifle', 'primary', 35, 70),
    'SCAR_L':    _w('SFCR-LW', 'ASSAULT RIFLE: SFCR-LW', 'assault_rifle', 'primary', 30, 60),
    'XM8':       _w('M8', 'ASSAULT RIFLE: M8', 'assault_rifle', 'primary', 30, 60),
    'AK_47':     _w('AK-47', 'ASSAULT RIFLE: AK-47', 'assault_rifle', 'primary', 30, 60),
    'SHORTY':    _w('ATS-86G', 'ASSAULT RIFLE: ATS-86G', 'assault_rifle', 'primary', 20, 45),
    'STG_77':    _w('STG 77', 'ASSAULT RIFLE: STG 77', 'assault_rifle', 'primary', 30, 62),
    'VEKTOR':    _w('SR-22', 'ASSAULT RIFLE: SR-22', 'assault_rifle', 'primary', 30, 60),
    'M1_GARAND': _w('M1', 'RIFLE: M1', 'rifle', 'primary', 40, 75, auto=False),
    # sniper rifles
    'L96A1':     _w('L96AW', 'SNIPER RIFLE: L96AW', 'sniper', 'primary', 70, 150, auto=False),
    'M87ELR':    _w('M87ELR', 'SNIPER RIFLE: M87ELR', 'sniper', 'primary', 80, 160, auto=False),
    'M40A1':     _w('M40A1', 'SNIPER RIFLE: M40A1', 'sniper', 'primary', 70, 150, auto=False),
    'SR_25':     _w('SR-25', 'SNIPER RIFLE: SR-25', 'sniper', 'primary', 55, 120, auto=False),
    'VINTOREZ':  _w('VSV-39', 'SNIPER RIFLE: VSV-39', 'sniper', 'primary', 45, 100, tags=['quiet']),
    'SASR':      _w('SAS-R', 'SNIPER RIFLE: SAS-R', 'sniper', 'primary', 55, 120, auto=False),
    # machine guns
    'BROWNING':  _w('M1918', 'MACHINE GUN: M1918', 'machine_gun', 'primary', 35, 70),
    'M60E3':     _w('M60E3', 'MACHINEGUN: M60E3', 'machine_gun', 'primary', 35, 70),
    'RPK74':     _w('RTK-74', 'MACHINEGUN: RTK-74', 'machine_gun', 'primary', 35, 75),
    # submachine guns
    '9MM_SUB':   _w('9mm SUB', 'SMG: 9mm SUB', 'smg', 'secondary', 12, 30),
    'HK5':       _w('HK5', 'SMG: HK5', 'smg', 'primary', 18, 40),
    'MP7':       _w('HK7', 'SMG: HK7', 'smg', 'secondary', 15, 35),
    'THOMPSON':  _w('M1928', 'SMG: M1928', 'smg', 'primary', 15, 35),
    'UMP':       _w('GMP', 'SMG: GMP', 'smg', 'primary', 18, 40),
    'F90':       _w('F90', 'SMG: F90', 'smg', 'primary', 18, 40),
    'SKORPION':  _w('SK.61', 'SMG: SK.61', 'smg', 'secondary', 10, 25),
    # shotguns
    'SUPER90':   _w('M4-90', 'SHOTGUN: M4-90', 'shotgun', 'primary', 8, 20, auto=False),
    'SPAS15':    _w('SPZ-15', 'SHOTGUN: SPZ-15', 'shotgun', 'primary', 8, 20, auto=False),
    'MAG7':      _w('SG-7', 'SHOTGUN: SG-7', 'shotgun', 'secondary', 6, 15, auto=False),
    # crossbows
    'CROSSBOW':   _w('Crossbow', 'Crossbow', 'crossbow', 'secondary', 25, 50, auto=False, tags=['quiet']),
    'R_CROSSBOW': _w('Repeating Crossbow', 'Repeating Crossbow', 'crossbow', 'secondary', 20, 40, tags=['quiet']),
    # launchers (carried in an equipment slot)
    'AT_4':      dict(kind=W, display='AT-4', loc='LAUNCHER: AT-4', cls='launcher', slot='equip',
                      ideal_range=35, max_range=90, automatic=False, tags=['explosive'], slot_checked=False),
    'RPG_7':     dict(kind=W, display='RPG-7', loc='LAUNCHER: RPG-7', cls='launcher', slot='equip',
                      ideal_range=35, max_range=90, automatic=False, tags=['explosive'], slot_checked=False),

    # primary attachments
    'low_mag_scope':   _a('Low Power Scope', 'ATTACHMENT: LOW POWER SCOPE', 'scope'),
    'high_mag_scope':  _a('High Power Scope', 'ATTACHMENT: HIGH POWER SCOPE', 'scope'),
    'variable_scope':  _a('Variable Power Scope', 'ATTACHMENT: VARIABLE POWER SCOPE', 'scope'),
    'red_dot_scope':   _a('Red Dot Scope', 'ATTACHMENT: RED DOT SCOPE', 'scope'),
    'thermalscope':    _a('Thermal Scope', 'ATTACHMENT: THERMAL SCOPE', 'scope'),
    'rifle_laser':     _a('Laser Sight', 'ATTACHMENT: LASER SIGHT', 'laser'),
    'longsilencer':    _a('Heavy Suppressor', 'ATTACHMENT: HEAVY SUPPRESSOR', 'suppressor', tags=['quiet']),
    'shortsilencer':   _a('Light Suppressor', 'ATTACHMENT: LIGHT SUPPRESSOR', 'suppressor', tags=['quiet']),
    'dbars':           _a('Dissipator Bars', 'ATTACHMENT: DISSIPATOR BARS', 'barrel'),
    'm203_frag_attachment':  _a('M203 Frag', 'ATTACHMENT: M203 FRAG', 'underbarrel', tags=['explosive', 'tube']),
    'm203_he_attachment':    _a('M203 HE', 'ATTACHMENT: M203 HE', 'underbarrel', tags=['explosive', 'tube']),
    'm203_smoke_attachment': _a('M203 M680', 'ATTACHMENT: M203 M680', 'underbarrel', tags=['smoke']),
    'XM25_frag_attachment':  _a('ZX25 Airburst', 'ATTACHMENT: ZX25 AIRBURST', 'underbarrel', tags=['explosive', 'tube']),
    'ag36_frag_attachment':  _a('GL-36 Frag', 'ATTACHMENT: GL-36 FRAG', 'underbarrel', tags=['explosive', 'tube']),
    'tishina':               _a('GS-1 Frag', 'ATTACHMENT: GS-1 FRAG', 'underbarrel', tags=['explosive', 'tube', 'quiet']),
    'xm26':                  _a('M8-62 Shotgun', 'ATTACHMENT: M8-62 SHOTGUN', 'underbarrel'),
    # secondary attachment
    'secondarysilencer': _a('Suppressor', 'ATTACHMENT: LIGHT SUPPRESSOR', 'suppressor',
                            slot='attach_secondary', tags=['quiet']),

    # equipment
    'M67':        _e('M67', 'GRENADE: M67', 'grenade', tags=['explosive']),
    'HE':         _e('HE', 'GRENADE: HE', 'grenade', tags=['explosive']),
    'MARK141':    _e('Mark 141', 'GRENADE: Mark 141', 'grenade', tags=['flash']),
    'AN_M8':      _e('AN-M8', 'GRENADE: AN-M8', 'grenade', tags=['smoke']),
    'CLAYMORE':   _e('Claymore', 'PLACED EXPLOSIVE: Claymore', 'mine', tags=['explosive']),
    'PMN':        _e('PMN', 'PLACED EXPLOSIVE: PMN', 'mine', tags=['explosive']),
    'double_ammo': _e('Extra Ammo', 'EQUIPMENT: Extra Ammo', 'gear'),
    'BODY_ARMOR': _e('Body Armor', 'EQUIPMENT: Body Armor', 'gear'),
    'MEDKIT':     _e('Medkit', 'EQUIPMENT: Medkit', 'gear'),

    # "nothing in this slot" markers the game lists itself
    'EMPTY_EQUIP':       dict(kind='empty', display='(empty)', loc=None, cls='empty', slot='equip', tags=[]),
    'EMPTY_ATTACH_PRIM': dict(kind='empty', display='(none)', loc=None, cls='empty', slot='attach_primary', tags=[]),
    'EMPTY_ATTACH_SECO': dict(kind='empty', display='(none)', loc=None, cls='empty', slot='attach_secondary', tags=[]),
}

# Which primary attachments a weapon class will accept. The game stores the
# real per-weapon list in a hashed binary table that is not decoded yet, so
# this is deliberately tight: optics and suppressors by class, and underbarrel
# launchers only on the rifles they are named for. Anything not listed here is
# never picked, and "(none)" is always allowed.
ATTACH_BY_CLASS = {
    'assault_rifle': ['low_mag_scope', 'red_dot_scope', 'variable_scope', 'rifle_laser',
                      'longsilencer', 'shortsilencer'],
    'rifle':         ['low_mag_scope', 'variable_scope'],
    'sniper':        ['high_mag_scope', 'variable_scope', 'thermalscope', 'longsilencer'],
    'machine_gun':   ['low_mag_scope', 'red_dot_scope'],
    'smg':           ['red_dot_scope', 'rifle_laser', 'shortsilencer'],
    'shotgun':       ['red_dot_scope', 'rifle_laser', 'dbars'],
    'crossbow':      [],
    'launcher':      [],
}
ATTACH_BY_WEAPON = {
    'M4A1':   ['m203_frag_attachment', 'm203_he_attachment', 'm203_smoke_attachment'],
    'M16A2':  ['m203_frag_attachment', 'm203_he_attachment', 'm203_smoke_attachment'],
    'SCAR_H': ['XM25_frag_attachment'],
    'SCAR_L': ['XM25_frag_attachment'],
    'XM8':    ['xm26'],
    'STG_77': ['ag36_frag_attachment'],
    'VEKTOR': ['ag36_frag_attachment'],
    'SHORTY': ['tishina'],
    'AK_47':  ['m203_frag_attachment', 'm203_he_attachment', 'm203_smoke_attachment'],
}
