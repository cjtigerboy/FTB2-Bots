"""Game <-> brain conversions (docs/net-interface.md 2d, docs/brain-interface.md).

Game: x, z horizontal, y up, 10 units per metre; heading s16, 65536 = 360 deg,
facing direction (dx, dz) = (-sin h, -cos h) (facing +z at +-32768, turning right
lowers it). Brain: metres, x = game x, y = game z, z = game y; yaw radians,
0 = +x, counter-clockwise in the brain's x/y plane.
"""

import math

UNITS = 10.0


def to_brain(x, y, z, vec3):
    return vec3(x / UNITS, z / UNITS, y / UNITS)


def to_game(p):
    """Brain Vec3 -> game (x, y, z)."""
    return (p.x * UNITS, p.z * UNITS, p.y * UNITS)


def heading_to_yaw(h):
    a = h * math.pi / 32768.0
    return math.atan2(-math.cos(a), -math.sin(a))


def yaw_to_heading(yaw):
    a = math.atan2(-math.cos(yaw), -math.sin(yaw))
    h = int(round(a * 32768.0 / math.pi))
    return (h + 32768) % 65536 - 32768


TEAM_MASKS = {0x40000001: "seal", 0x80000100: "terr"}


def team_of(mask, team_enum):
    key = TEAM_MASKS.get(mask & 0xFFFFFFFF)
    return team_enum(key) if key else team_enum.NONE


def mask_of(team):
    value = getattr(team, "value", team)
    return {"seal": 0x40000001, "terr": 0x80000100}.get(value, 0x80000100)


# posture field (32) and action field (8) pairs seen per stance (likely, from the hands-on capture)
STANCE_FIELDS = {"stand": (8, 58), "crouch": (1, 121), "prone": (17, 171)}           # Mercenary set
SEAL_STANCE_FIELDS = {"stand": (8, 54), "crouch": (1, 121), "prone": (17, 168)}      # SEAL set (host capture)


def stance_fields(stance, team_mask):
    table = SEAL_STANCE_FIELDS if (team_mask & 0xFFFFFFFF) == 0x40000001 else STANCE_FIELDS
    return table[stance]
POSTURE_TO_STANCE = {8: "stand", 1: "crouch", 17: "prone"}
