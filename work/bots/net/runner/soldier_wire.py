"""SealState values the way FTB2's own sender fills them (cross-check of the SOCOM II decomp
names against FTB2's code: sender FUN_088f6194, receiver FUN_088f6b1c, 2026-11-16).

- Field 8 = current item id (the weapon in the hands; 255 = nothing, at death).
- Field 32 = fire mode of that item: 1 single, 2 burst2, 4 burst3, 8 auto, +16 on launchers.
- Field 36 = body state record [state, arg, flags, extra lo, extra hi]; byte 2 bits 0-1 are the
  change counter mod 4, bit 2 = reload animation playing, bit 3 = reload variant.
  States: 1/2/3 stand/crouch/prone, 11 dead (arg = death code), 13 airborne/falling,
  15 knocked down by an impact (arg = side | angle << 2), 25 hit reaction, 39 use/plant/defuse.
- Field 6 bit 30 = dead flag.
- Fields 12-17 = scoreboard: 12 deaths, 13 kills, 14 score (round); 15, 16, 17 the same for the game.
"""
import math

from . import weapons

# Stance on the wire, from the real players' traffic (not the cross-check's 1/2/3 order): state 2
# is every spawn and round-reset record ([2, 0, 0]), 94 % of the humans' time and the only state
# with full run speed (p90 64 u/s); 3 is slow (p50 7, max 18 u/s: prone); 1 is mostly stationary
# (80 s, 5 moving samples: crouch). Evidence table in work/re/notes/mp-crosscheck-notes.md.
STANCE_STATE = {"stand": 2, "crouch": 1, "prone": 3}
STATE_STANCE = {2: "stand", 1: "crouch", 3: "prone", 37: "crouch", 38: "prone"}
SPAWN_RECORD = bytes((2, 0, 0, 255, 255))     # what every real client sent at spawn and reset
# Animation index of a stance (FUN_08a24490: wire state 1 -> 0, 2 -> 1, 3 -> 2), used unchanged by
# the death code (FUN_08a68128) and the hit reaction (FUN_08a7495c): part x 24 + index x 8 + variant.
# Standing is index 1 (torso deaths 80-83, head 8-10), crouched 0 (72-78, 0-3), prone 2 (88-89, 16-18).
STATE_INDEX = {1: 0, 2: 1, 3: 2}


def anim_index(stance):
    return STATE_INDEX[STANCE_STATE.get(stance, 2)]
DEAD = 11
FALLING = 13
LANDING = 14                         # a hard landing after a fall (arg 2); FTB224
CLIMBING = 22                        # a climb or vault (arg: the ledge's height over a low climb); FTB224
KNOCKDOWN = 15
HIT_REACTION = 25
USE = 39
REPEATING = {11, 18, 25, 47}         # states the receiver replays on a counter change alone
DEAD_FLAG = 1 << 30                  # field 6
NOTHING = 255                        # field 8 with empty hands
MODE_CODE = {"single": 1, "burst2": 2, "burst3": 4, "auto": 8}
DEFAULT_ORDER = ("burst3", "burst2", "auto", "single")
BLAST_DEATH_CODES = (148, 149)       # [11] after a [15] in every captured blast death
KNOCKDOWN_GAP = 0.5                  # s between [15] and [11] (capture: 0.5 s; [11] at once can be dropped)


def item_id(name, default=NOTHING):
    w = weapons.get(name)
    return int(w["id"]) if w else default


def fire_mode(name):
    """Field 32 for a weapon: its default mode in the game's order (FUN_08b1cb20): 3-round
    burst, 2-round burst, auto, single; +16 for a launcher."""
    w = weapons.get(name)
    if not w:
        return MODE_CODE["auto"]
    modes = w.get("fire_modes") or [w.get("default_mode") or "single"]
    for m in DEFAULT_ORDER:
        if m in modes:
            code = MODE_CODE[m]
            break
    else:
        code = 1
    if w.get("class") == "grenade_launcher":
        code += 16
    return code


class Record:
    """Field 36 sender: one counter per soldier, bumped on every new request."""

    def __init__(self):
        self.counter = 0
        self.reloading = False
        self.variant = 0

    def make(self, state, arg=0, bump=True):
        """bump=False for a reload flag change alone: the real client toggled bit 2 with the
        counter unchanged (play-20261116-022802: 01 00 03 -> 01 00 07 -> 01 00 03)."""
        if bump:
            self.counter = (self.counter + 1) & 3
        flags = self.counter | (4 if self.reloading else 0) | (8 if self.reloading and self.variant else 0)
        return bytes((state & 0xFF, arg & 0xFF, flags, 255, 255))

    def spawn(self):
        """The record of a fresh soldier, byte for byte as the real clients sent it."""
        self.counter = 0
        self.reset()
        return SPAWN_RECORD

    def reset(self):
        self.reloading = False
        self.variant = 0


def knockdown_arg(me, yaw, source):
    """State 15 arg (FUN_08a2a51c): side | (angle << 2). side 2 when the push comes from the
    soldier's front half, else 1; angle 0..63 = the push's lateral angle in the soldier's frame,
    -90..+90 degrees. me / source are brain points (x, y on the ground), yaw the facing.
    The sign of the lateral axis is not confirmed live (captured 74 = side 2, angle 18)."""
    fx, fy = math.cos(yaw), math.sin(yaw)
    vx, vy = source.x - me.x, source.y - me.y           # towards the source
    if math.hypot(vx, vy) < 1e-6:
        return 2 | (32 << 2)
    side = 2 if vx * fx + vy * fy > 0 else 1
    px, py = -vx, -vy                                  # the push
    fwd = px * fx + py * fy
    lat = px * fy - py * fx                            # right of the facing
    a = math.degrees(math.atan2(lat, abs(fwd)))        # -90..90
    angle = max(0, min(63, int(round((a + 90.0) / 180.0 * 63))))
    return side | (angle << 2)


class Score:
    """The bot's own scoreboard values. The owner's numbers overwrite what other machines
    counted, so the bot counts its kills (+2 score each, not for teammates), deaths and
    objective points itself."""

    def __init__(self):
        self.round = [0, 0, 0]       # deaths, kills, score
        self.game = [0, 0, 0]

    def death(self):
        self.round[0] += 1
        self.game[0] += 1

    def kill(self, points=2):
        self.round[1] += 1
        self.game[1] += 1
        self.add(points)

    def add(self, points):
        self.round[2] += points
        self.game[2] += points

    def new_round(self):
        self.round = [0, 0, 0]

    def fields(self):
        return [(12, self.round[0]), (13, self.round[1]), (14, self.round[2]),
                (15, self.game[0]), (16, self.game[1]), (17, self.game[2])]
