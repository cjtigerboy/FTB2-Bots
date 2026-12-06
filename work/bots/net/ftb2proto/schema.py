"""FTB2 DME object schema, read from the game's own registration code.

Source: the NetObjectField / NetRegisterStructure calls in SOCOMPSP.PRX
(work/re/notes/net-objects.md). Field index = registration order = wire
fieldIndex. Class ids were confirmed from the object names inside captured
ObjectUpdate messages: 0 Seal, 1 Persona, 2 Blather, 4 Game, 5 Bomb, 9 Valve.
Class 3 (grenade) is by registration order only; PlatformState and FlagState
have no confirmed class id yet (6, 7 or 8).

Type codes: 0 s8, 1 u8, 2 s16, 3 u16, 4 u32, 5 s32, 6 f32, 13 f32 vec3.
Each table row: (index, offset, size, type, count, schedule function).
"""

import struct

CLASSES = {
    0: ('SealState', 'SealObject', 0x80, [
        (0, 0x00, 4, 6, 1, 0x088fd3a8),
        (1, 0x04, 4, 6, 1, 0x088fd3e8),
        (2, 0x08, 4, 6, 1, 0x088fd3a8),
        (3, 0x14, 4, 5, 1, 0x088fd568),
        (4, 0x18, 4, 5, 1, 0x088fd5e8),
        (5, 0x0C, 4, 5, 1, 0x088fd568),
        (6, 0x10, 4, 5, 1, 0x088fd568),
        (7, 0x30, 2, 3, 1, 0x088fd568),
        (8, 0x1E, 2, 3, 1, 0x088fd568),
        (9, 0x2C, 2, 3, 1, 0x088fd568),
        (10, 0x2E, 2, 3, 1, 0x088fd5e8),
        (11, 0x1C, 2, 2, 1, 0x088fd528),
        (12, 0x20, 2, 2, 1, 0x088fd5e8),
        (13, 0x22, 2, 2, 1, 0x088fd5e8),
        (14, 0x24, 2, 2, 1, 0x088fd5e8),
        (15, 0x26, 2, 2, 1, 0x088fd5e8),
        (16, 0x28, 2, 2, 1, 0x088fd5e8),
        (17, 0x2A, 2, 2, 1, 0x088fd5e8),
        (18, 0x32, 1, 0, 1, 0x088fd428),
        (19, 0x33, 1, 0, 1, 0x088fd468),
        (20, 0x46, 1, 0, 1, 0x088fd4a8),
        (21, 0x5A, 1, 0, 1, 0x088fd528),
        (22, 0x64, 1, 1, 1, 0x088fd568),
        (23, 0x59, 1, 1, 1, 0x088fd568),
        (24, 0x47, 1, 1, 1, 0x088fd568),
        (25, 0x5B, 1, 1, 1, 0x088fd568),
        (26, 0x5C, 1, 1, 1, 0x088fd568),
        (27, 0x5D, 1, 1, 1, 0x088fd568),
        (28, 0x5E, 1, 1, 1, 0x088fd568),
        (29, 0x5F, 1, 1, 1, 0x088fd568),
        (30, 0x60, 1, 1, 1, 0x088fd5e8),
        (31, 0x61, 1, 1, 1, 0x088fd5e8),
        (32, 0x62, 1, 1, 1, 0x088fd568),
        (33, 0x63, 1, 1, 1, 0x088fd5a8),
        (34, 0x48, 1, 1, 12, 0x088fd5e8),
        (35, 0x34, 1, 1, 18, 0x088fd568),
        (36, 0x54, 1, 1, 5, 0x088fd568),
    ]),
    1: ('PersonaState', 'PersonaObject', 0x5C, [
        (0, 0x00, 4, 5, 1, 0x088fd5e8),
        (1, 0x04, 4, 4, 1, 0x088fd5e8),
        (2, 0x08, 4, 4, 1, 0x088fd5a8),
        (3, 0x0C, 2, 3, 1, 0x088fd5a8),
        (4, 0x0E, 1, 1, 32, 0x088fd5e8),
        (5, 0x2E, 1, 1, 16, 0x088fd5a8),
        (6, 0x3E, 1, 0, 1, 0x088fd5e8),
        (7, 0x3F, 1, 1, 1, 0x088fd5e8),
        (8, 0x40, 1, 1, 1, 0x088fd5e8),
        (9, 0x41, 1, 1, 1, 0x088fd5a8),
        (10, 0x42, 1, 0, 1, 0x088fd5a8),
    ]),
    2: ('BlatherState', 'QBlatherObject', 0x8A, [
        (0, 0x00, 1, 1, 138, 0x088fd5a8),
    ]),
    3: ('GrenadeState', 'KProjectileObject', 0x24, [
        (0, 0x00, 12, 13, 1, 0x088fd628),
        (1, 0x0C, 12, 13, 1, 0x088fd668),
        (2, 0x1A, 1, 1, 1, 0x088fd5e8),
        (3, 0x18, 2, 3, 1, 0x088fd568),
    ]),
    4: ('GameState', 'GameObject', 0x2C, [
        (0, 0x00, 4, 5, 1, 0x088fd568),
        (1, 0x04, 4, 5, 1, 0x088fd568),
        (2, 0x08, 4, 5, 1, 0x088fd568),
        (3, 0x0C, 4, 5, 1, 0x088fd568),
        (4, 0x10, 2, 3, 1, 0x088fd5e8),
        (5, 0x12, 1, 1, 16, 0x088fd5e8),
        (6, 0x22, 1, 1, 1, 0x088fd5e8),
        (7, 0x23, 1, 1, 1, 0x088fd5e8),
        (8, 0x24, 1, 1, 1, 0x088fd5e8),
        (9, 0x25, 1, 1, 1, 0x088fd5e8),
        (10, 0x26, 1, 1, 1, 0x088fd5e8),
        (11, 0x27, 1, 1, 1, 0x088fd5e8),
        (12, 0x28, 1, 1, 1, 0x088fd5e8),
        (13, 0x29, 1, 1, 1, 0x088fd5e8),
        (14, 0x2A, 1, 1, 1, 0x088fd5e8),
        (15, 0x2B, 1, 1, 1, 0x088fd5e8),
    ]),
    5: ('BombState', 'BombObject', 0x14, [
        (0, 0x00, 12, 13, 1, 0x088fd628),
        (1, 0x10, 1, 1, 1, 0x088fd5e8),
        (2, 0x0C, 2, 3, 1, 0x088fd5e8),
        (3, 0x0E, 2, 3, 1, 0x088fd5e8),
    ]),
    9: ('ValveState', 'AValveObject', 0x40, [
    ]),
}

# Structures whose class id is not confirmed yet.
UNPLACED = {
    'PlatformState': (0x14, [
        (0, 0x00, 4, 6, 1, 0x088fd4e8),
        (1, 0x04, 4, 6, 1, 0x088fd4e8),
        (2, 0x08, 4, 4, 1, 0x088fd5a8),
        (3, 0x0C, 2, 3, 1, 0x088fd5a8),
        (4, 0x0E, 2, 3, 1, 0x088fd5a8),
        (5, 0x10, 2, 3, 1, 0x088fd5a8),
    ]),
}

_FMT = {0: 'b', 1: 'B', 2: 'h', 3: 'H', 4: 'I', 5: 'i', 6: 'f'}

# Field meanings. Status: "confirmed" (matches the 2-player capture against the
# scripted inputs), "likely" (fits the capture, not tested on its own),
# "guess" (by analogy with SOCOM II only).
FIELD_NAMES = {
    0: {  # SealState (names from the FTB042 cross-check of FTB2's sender/receiver)
        0: ('x', 'confirmed'), 1: ('y', 'confirmed'), 2: ('z', 'confirmed'),
        3: ('char_type_crc', 'confirmed'), 4: ('session_mask', 'likely'),
        5: ('team_mask', 'confirmed'), 6: ('net_state', 'likely'), 7: ('custom_type', 'likely'),
        8: ('current_item', 'confirmed'), 9: ('unit_id', 'confirmed'), 10: ('killer_obj', 'confirmed'),
        11: ('heading', 'confirmed'),
        12: ('round_deaths', 'likely'), 13: ('round_kills', 'likely'), 14: ('round_score', 'likely'),
        15: ('game_deaths', 'likely'), 16: ('game_kills', 'likely'), 17: ('game_score', 'likely'),
        18: ('stick_forward', 'confirmed'), 19: ('stick_turn', 'confirmed'),
        20: ('stick_strafe', 'confirmed'), 21: ('aim_vertical', 'confirmed'), 22: ('const_255', 'likely'),
        23: ('weapon_state', 'guess'), 24: ('health_head', 'confirmed'),
        25: ('health_torso', 'confirmed'), 26: ('health_p5', 'confirmed'), 27: ('health_p4', 'confirmed'),
        28: ('health_p2', 'confirmed'), 29: ('health_p1', 'confirmed'),
        30: ('net_life', 'confirmed'), 31: ('kill_weapon', 'confirmed'), 32: ('fire_mode', 'confirmed'),
        33: ('shot_counter', 'guess'),
        34: ('loadout', 'confirmed'), 35: ('look', 'confirmed'), 36: ('body_state', 'confirmed'),
    },
    1: {  # PersonaState
        0: ('team_mask', 'confirmed'), 3: ('blather_obj', 'confirmed'),
        4: ('name', 'confirmed'), 5: ('clan', 'likely'), 7: ('ready_state', 'likely'),
        8: ('game_phase', 'likely'), 10: ('rank', 'guess'),
    },
    2: {0: ('taunt_text', 'confirmed')},
    3: {  # GrenadeState
        0: ('pos', 'confirmed'), 1: ('vel', 'confirmed'), 2: ('state', 'likely'),
        3: ('thrower_obj', 'confirmed'),
    },
    4: {  # GameState
        0: ('round_seconds', 'likely'), 1: ('round_start_ms', 'likely'),
        6: ('phase', 'likely'), 10: ('round_count', 'likely'),
    },
    5: {0: ('pos', 'confirmed'), 1: ('state', 'guess'), 2: ('holder', 'guess'), 3: ('defuser', 'guess')},
}

# Team masks (PersonaState field 0 and SealState field 5).
TEAM_SEALS = 0x40000001
TEAM_MERCS = 0x80000100

# Heading: s16, 65536 = 360 degrees. Facing +z at +-32768; turning right lowers it.
UNITS_PER_METRE = 10


def struct_name(cls):
    entry = CLASSES.get(cls)
    return entry[0] if entry else 'class%d' % cls


def fields(cls):
    entry = CLASSES.get(cls)
    return entry[3] if entry else []


def field_info(cls, idx):
    for row in fields(cls):
        if row[0] == idx:
            return row
    return None


def field_bytes(cls, idx):
    row = field_info(cls, idx)
    return None if row is None else row[2] * row[4]


def field_name(cls, idx):
    names = FIELD_NAMES.get(cls, {})
    if idx in names:
        return names[idx][0]
    row = field_info(cls, idx)
    if row is None:
        return 'f%d' % idx
    return 'f%d@%02X' % (idx, row[1])


def decode_value(cls, idx, raw):
    """Turn a field's raw wire bytes into a Python value."""
    row = field_info(cls, idx)
    if row is None:
        return raw
    _, _, size, typ, count, _ = row
    if typ == 13 and size == 12:
        return struct.unpack('<3f', raw)
    fmt = _FMT.get(typ)
    if fmt is None or struct.calcsize(fmt) != size:
        return raw
    if count == 1:
        return struct.unpack('<' + fmt, raw)[0]
    if size == 1 and count >= 8:
        text = raw.split(b'\0', 1)[0]
        if text and all(32 <= c < 127 for c in text):
            return text.decode('ascii')
    return list(struct.unpack('<%d%s' % (count, fmt), raw))


def _wrap(typ, size, value):
    """Accept both signed and unsigned spellings of an integer field."""
    if typ == 6:
        return value
    bits = 8 * size
    value = int(value) & ((1 << bits) - 1)
    if _FMT[typ].islower() and value >= 1 << (bits - 1):
        value -= 1 << bits
    return value


def encode_value(cls, idx, value):
    row = field_info(cls, idx)
    _, _, size, typ, count, _ = row
    if isinstance(value, (bytes, bytearray)):
        raw = bytes(value)
    elif typ == 13:
        raw = struct.pack('<3f', *value)
    elif isinstance(value, str):
        raw = value.encode('ascii')[:size * count]
    elif count == 1:
        raw = struct.pack('<' + _FMT[typ], _wrap(typ, size, value))
    else:
        raw = struct.pack('<%d%s' % (count, _FMT[typ]), *value)
    return raw.ljust(size * count, b'\0')
