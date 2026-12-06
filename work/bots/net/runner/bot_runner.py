"""FTB2-Bots — Created by Clayton Collins (@cjtigerboy), MIT License.

A bot that plays: join a human-hosted FTB2 game, then let the brain hunt and shoot.

  python -m runner.bot_runner [--index 1] [--map poppy-field] [--difficulty 0.45] [--seconds 0]
  (from work/bots/net)

Join and lobby: the same handshake as bot_join.py. In the match the bot's brain
(work/bots/brain) ticks at 10 Hz on a Snapshot built from the decoded traffic
(the human's SealState, our own body, Hits received, round resets). Its Intent
drives our SealState on the wire (position walked along the nav mesh, heading,
stick axes, posture) at the captured rates, and shots that land become Hit
messages (line of sight from nav, fire rate per weapon class, spread per stance
and movement, the brain's own aim error). Hits on our soldier lower its limb
health fields; at zero it sends the captured death fields and respawns at the
next round reset.

Ctrl+C or a file named stop in the log folder ends it. Log: work/re/capture/hunt-<time>/.
"""

import argparse
import json
import math
import random
import struct
import sys
import time
import traceback
import weakref
from pathlib import Path

NET = Path(__file__).resolve().parents[1]
BOTS = NET.parent
for p in (str(NET), str(BOTS)):
    if p not in sys.path:
        sys.path.insert(0, p)

import bot_join                                              # noqa: E402
from bot_join import Bot, FakePsp, GAME_PORT, format_mac      # noqa: E402
from ftb2proto import client as C                            # noqa: E402
from ftb2proto.messages import build_field_update, build_dme  # noqa: E402
from runner import coords                                    # noqa: E402
from runner.sight import RelaxedSight
from runner.firing import Trigger
from runner.routes import RouteVariety
from runner import kit
from runner import weapons                        # noqa: E402
from runner import soldier_wire as SW             # noqa: E402
from runner import levels as LEVELS                # noqa: E402
from runner import learned_cost as LEARNCOST       # noqa: E402
from brain import dials as DIALS                    # noqa: E402
DIALS.apply()                                      # FTB496: tuned dials (switch tuned_dials; nothing when off)
from runner import idle_watch as IDLE                # noqa: E402
from runner import aim_tune as AIMT                  # noqa: E402
from runner import camper_answer as CAMP            # noqa: E402
from runner import strafe_duel as SDUEL              # noqa: E402
from brain import ammo_aware as AMMO_AWARE           # noqa: E402  FTB457
from runner import climb as CLIMB                  # noqa: E402
from runner import floors as FLOORS                # noqa: E402
from runner import runs as RUNS                    # noqa: E402
from runner import walls as WALLS                  # noqa: E402
from runner import rooms as ROOMS                  # noqa: E402
from runner import dance as DANCE                  # noqa: E402
from runner import victory_laps as LAPS            # noqa: E402
from runner import push_out as PUSH                # noqa: E402
from runner import stalls as STALLS                # noqa: E402
from runner import tents as TENTS                  # noqa: E402
from runner import slides as SLIDES                # noqa: E402
from runner import seams as SEAMS                  # noqa: E402
from runner import links as LINKS                  # noqa: E402
from brain import switches as BSW                  # noqa: E402
from brain import mistakes as MIS                 # noqa: E402  (FTB334)
from brain import footsteps as FOOT                # noqa: E402  (FTB426)
from brain import rivals as RIV                   # noqa: E402  (FTB488)
from brain import slips as SLIPS                  # noqa: E402  (FTB427)
from brain import nerve as NERVE                  # noqa: E402  (FTB436)
from brain import gun_handling as GUNHAND         # noqa: E402  (FTB432)
from runner import laggy_link as LAG              # noqa: E402  (FTB332)
from runner import slope_body as SLOPE             # noqa: E402  (FTB530)
from runner import kit_change as KITS             # noqa: E402  (FTB333)
from runner import pro_seat as PRO                # noqa: E402  (FTB350)
from runner import medkit as MEDKIT               # noqa: E402  (FTB401)
from runner import lock_on as LOCK                # noqa: E402  (FTB523)
from runner import close_moves as CMOVE           # noqa: E402  (FTB524)
from runner import fight_moves as FMOVE           # noqa: E402  (FTB534)
from runner import fight_sight as FSIGHT          # noqa: E402  (FTB535)
from runner import enemy_speed as ESPEED          # noqa: E402  (FTB538)
from runner import next_spawn as NEXT              # noqa: E402  (FTB368)
from runner import tag_format as TAGF              # noqa: E402  (FTB385)
from brain import name_colors                      # noqa: E402  (FTB352 / FTB385)
from brain import objectives as BRAIN_OBJ          # noqa: E402
from brain import bomb_timing as BT                # noqa: E402  (FTB434)
from runner import health as H                    # noqa: E402
from runner import looks                          # noqa: E402
from runner import grenades as GR                 # noqa: E402
from runner import push_nades as PNADE             # noqa: E402
from runner import smoke_cover as SMOKEC            # noqa: E402
from runner import grudge as GRUDGE                 # noqa: E402
from runner import objectives as OBJ              # noqa: E402
from runner import revive as RV                   # noqa: E402
from runner import safe_revive as SR              # noqa: E402
from runner import friendly as FF                 # noqa: E402
# Demolition goals (FTB075) steer bots to the bomb, plant spots and posts. Off until they feed the
# brain's own destination choice: overriding movement stalled the match (run-20261116-062549:
# 0.6 kills a minute, the brain re-picking a destination every 2.4 s).
DEMOLITION_GOALS = False
# FTB084: the brain plans Demolition itself (bomb, plant spots, a planted bomb and both bases as
# brain objectives; its own path follower moves the bot); the runner only does the wire parts
# (pickup, plant and defuse requests, the 5 s holds, the carrier's drop on death).
DEMOLITION_BRAIN = True
# FTB087: on the host's return to the lobby after a match each bot deletes its soldier. Assumed
# (no capture of a real client at match end yet); False = do nothing extra and let the host's
# own reset drive it (the fallback if the host shows any fault).
LOBBY_DELETE_SOLDIER = False   # full lobby handling (delete soldier, stop, re-spawn ourselves); off: the
                               # host-only path worked (run-20261116-075421: game 2, 15/15 back, 0 drops)
from runner.voice import VoiceBox, shared_team    # noqa: E402
from runner import maps as MAPS                   # noqa: E402
from runner import sealed_rooms as SEALED          # noqa: E402
from runner import slide_keep as SLIDEKEEP   # noqa: E402  (FTB303)
from runner import fill_cells as FILL               # noqa: E402
from runner import tactical as TAC                # noqa: E402

from brain.interface import STICK_DEADZONE  # noqa: E402
from brain.interface import (Snapshot, SelfState, PlayerView, MatchState, GameMode, RoundPhase,  # noqa: E402
                             Team, Stance, Slot, WeaponState, Event, EventKind, Vec3, wrap_angle,
                             Objective, ObjectiveKind)
from brain.identity import make_bot                          # noqa: E402
from brain.worldmap import load_map                          # noqa: E402
from brain.catalog import Catalog                            # noqa: E402

TICK = 0.1
SPEED = {"stand": 4.6, "crouch": 2.3, "prone": 0.9}          # m/s, as in the brain simulator
GUNS = {  # rpm, spread deg, damage share per hit (host applies its own damage; this is our guess)
    "assault_rifle": (700, 1.6), "rifle": (240, 0.9), "sniper": (45, 0.2), "machine_gun": (600, 2.4),
    "smg": (850, 2.5), "shotgun": (80, 5.0), "crossbow": (60, 0.6)}
# Pad model, measured from Clayton's client (play-20261116-022802): full stick = 64 units/s
# (6.4 m/s) forward or strafe; heading turns about 5.2 deg/s per unit of the turn axis (field 19,
# +-37 = full = about 190 deg/s). Crouch and prone speeds are estimates until measured.
PAD_SPEED = {"stand": 64.0, "crouch": 32.0, "prone": 12.0}
TURN_DEG_PER_UNIT = 5.2
TURN_AHEAD_S = 0.1      # FTB262: field 19 says the turn of the next heading slot (the other screen turns by it until then)
HEAD_BEAT_S = 0.1       # FTB264: heading and turn stick every 0.1 s, as the real client sends them
BEAT_SLACK_S = 0.01     # a pass this close before a slot takes it (33 ms passes land on 0.0999)
HOST_KILL_DELAY = (0.0, 0.03)   # FTB263: a real victim answers within a frame
STANCE_HOLD = 2.5
STRAFE_CHANCE = {"rusher": 0.7, "tryhard": 0.6, "flanker": 0.55, "noobtuber": 0.5, "newbie": 0.5,
                 "objective": 0.45, "support": 0.4, "sneaker": 0.35, "camper": 0.15, "sniper": 0.1}
# metres within which the bot opens fire on a visible enemy, by weapon class
ENGAGE_RANGE = {"shotgun": 25.0, "smg": 45.0, "pistol": 35.0, "assault_rifle": 70.0, "rifle": 90.0,
                "machine_gun": 80.0, "sniper": 150.0, "crossbow": 60.0}      # seconds a stance is kept before the next change
MAX_TURN = math.radians(150.0)     # Clayton's own turn rate: p90 141 deg/s, p99 214 deg/s
# human_turn: a thumb turn fitted to Clayton's own turn stick (9 sessions, 72 alive min, 1,800 turns; cloud
# smooth/fit_steps.py): the rate is picked from the turn's size (left / HT_TAU, at most HT_CAP), starts at HT_JUMP of
# it at once, builds toward it at HT_ACCEL and is let go on the pass that gets there. Outside fights only.
HT_TAU = 0.2
HT_CAP = math.radians(192.0)
HT_ACCEL = math.radians(400.0)
HT_JUMP = 0.4
SPREAD_BY_STANCE = {"stand": 1.0, "crouch": 0.7, "prone": 0.45}
EYE = {"stand": 1.6, "crouch": 1.05, "prone": 0.35}
BODY_H = {"stand": 1.8, "crouch": 1.25, "prone": 0.55}
BODY_R = 0.42
# Hit bytes of a real 9MM_SUB Hit (Clayton): weapon 0x25, damage 2, ammo 0x14; used only when a
# weapon is missing from weapons.json. Part byte = 0x10 | body part (0 head, 3 torso, 1/2/4/5 limbs).
HIT_FALLBACK = (0x25, 2, 0x14)
PITCH_UNITS_PER_DEG = 3.3   # SealState field 21 (vertical aim), measured from real hits
# After death (real client, play-20261116-022802): body positions for about 2.6 s, then net
# life 3 (it was 1 s here).
SETTLE_S = 1.2              # s a shot body eases to rest (most of the real slide is in the first second)
SETTLE_PER_SPEED = 0.15     # units slid per unit/s of speed at death (running 58 u/s: about 8.7); the host adds
                            # its own smoothing on top (run-20261116-084548: 14.8 and 16.7 seen with 0.2 x 2.5 s)
SETTLE_MAX = 9.0
RESET_SAME = 7.5            # FTB266: a cell centre this close (units; cells are 10) is the cell the bot is stuck in
GAP_M = 20.0                # FTB391 count_gap: close-fight range for the firing-gap counts (m)
BOMB_DAMAGE = 500.0          # FTB369: MPBOMB (item 154) blast damage and radius (weapons.json, multiplayer)
BOMB_RADIUS = 150.0         # units (15 m)
BOMB_KILL_ITEM = 156        # the kill feed's "was killed in an explosion" (docs/sp-data.md)
SETTLE_BLAST = 35.0         # units a blast throws a body (captured: 41)
SETTLE_BLAST_S = 0.8
DEAD_TO_SPECTATE = 2.6      # s from the death to net life 3 (captured 2.6-2.9)
# (head share, limb share) of real players' Hits by shooter stance and movement (Clayton and the
# real client, 737 Hits; prone had no samples and uses the crouched row)
HIT_PART_SHARE = {"still": (0.18, 0.15), "moving": (0.0, 0.0), "crouch": (0.10, 0.30), "prone": (0.10, 0.30)}
HEAD_SCALE = 0.5            # bots land half the humans' head share (a head hit kills; tuning)
HIT_APP_ID = 1
WATCH_M = 1.0              # watchdog: under this much progress (m) ...
ROOM_STALL_S = 5.0         # FTB346: a walk out of a spawn room that moves the body under ROOM_STALL_M in this long ...
ROOM_STALL_M = 1.0         # ... is given up at that spot
ROOM_GIVE_M = 3.0          # ... until the body is this far (m) from it
# steady_steer (FTB132; run 1's sent sticks changed 330 times per moving bot-minute: 98 side-only
# toggles from sticks worked out against a scanning look direction applied to a lagging body
# heading, 73 run-neutral-run blips from refused steps, 15 reversals from backoffs)
STEER_Q = math.pi / 4.0              # 8 stick directions, as a pad gives them
STEER_HYST = math.radians(12.0)      # hysteresis around each boundary
STEER_HOLD_S = 0.3                   # least time on one direction (or on neutral) outside fights
OCTANTS = ((127, 0), (127, 127), (0, 127), (-127, 127), (-127, 0), (-127, -127), (0, -127), (127, -127))
SWEEP_MAX_DEG = 15.0                 # slow look sweeps while routing, either side of the way
SWEEP_PERIOD_S = (2.0, 4.0)
GLANCE_EVERY_S = (4.0, 9.0)          # discrete wider looks while routing...
GLANCE_DEG = (60.0, 90.0)            # ...this far off the way...
GLANCE_S = (0.4, 1.0)                # ...for this long, moving on the same way meanwhile
SPELL_S = (0.4, 0.8)                 # a slide or side step owns the sticks this long
NEUTRAL_HOLD_S = 0.4                 # nothing moved: neutral this long before trying again
SPACE_TURN = math.radians(30.0)      # a teammate within 3 m: the way turns this much away from him
ROUTING = ("hunt", "objective", "investigate")
HIT_MARGIN = 0.3             # units: a claimed Hit's line is also clear this far to either side of it (hit_margin, FTB170; 1.5 would refuse 7 to 46 % of the Hits of four cloud runs, 0.3 refuses 1 to 4 %)
# FTB215 steady_scope: a still bot on a single-shot sniper rifle, its man in the scope
HOLD_BACK, HOLD_EDGE = 0.7, 0.85   # FTB345: a hold's return goes on to this share of its radius; past the edge share an outward brain move is held
SCOPE_SETTLE = (1.3, 0.6)   # s on the target before the rifle is steady: worst skill, best skill
SCOPE_RESETTLE = 0.9        # s after its own shot (the scope jumps)
SCOPE_SIGMA = (0.9, 0.4)    # degrees of aim jitter when steady: worst skill, best skill (rifles: 2.5 to 4)
SCOPE_RUNNER = 2.0          # times as much on a running man
SCOPE_NEAR, SCOPE_NEAR_MAX = 300.0, 3.0     # units: nearer than this the jitter grows with 1 / distance, up to this factor
STALE_POS_S = 0.3            # no Hit claimed on a running target whose last position is older
REPEAT_S = 15.0              # FTB166: a stage 1 again within this long ...
REPEAT_M = 3.0               # ... and this close to the last stage goes on up
RESETS_HERE = 2               # FTB172: brain resets at one place before the bot is moved onto a cell
YIELD_S = 1.0                # unfreeze: a yield to the group waits this long...
YIELD_REST_S = 3.0           # ...then no yield for this long
WATCH_STAGES = (1.5, 4.5, 9.0, 25.0)   # ... for this long (s) climbs a stage
DITHER_S = 12.0            # FTB283: wanting to move this long ...
DITHER_M = 2.5            # ... and never farther than this from where the spell began (m) is going nowhere
DITHER_GOAL_M = 5.0       # ... unless the goal is this near (a guard shuffling at its post)
WEDGE_M = 0.5              # FTB285: moved less than this (m) from stage 1 to stage 3: wedged, move out at stage 3
MOVE_FORGET_S = 60.0       # FTB287: a cell a reset moved the bot to is not chosen again for this long
MAIN_R = 8                 # ... and the cell on the nav's main part is looked for this far (cells, 1 m)
MAIN_DY = 13.0             # ... on the bot's own level: at most a climb's height up or down (units)
PLAN_WATCH_S = 3.0         # FTB282: a plan failed this recently while the brain has a goal: the fail-safe counts it as wanting to move
UNSTICK_S = 1.5            # stuck check window (s) ...
UNSTICK_M = 1.0            # ... under this much progress (m) while pushing a stick
PHASE_NAMES = {4: "round over", 6: "match over", 7: "match over, leaving", 1: "lobby"}   # logged for the cards
ROUND_EVIDENCE_S = 5.0   # a new round clock and the phase stepping into 3 come together within this
LAUNCH_COOLDOWN = (25.0, 40.0)   # s between launcher rounds (Clayton: launchers far too frequent)
LAUNCH_PER_LIFE = 3
LAUNCH_MIN_M = 15.0              # never closer (blast radius 11 m)
SIGHT_EVERY_S = 0.1       # the wall rules' line check per target, at most this often
SIGHT_GRACE_S = 0.12      # fire still allowed this long after the line closes (one tick)
# FTB480 steady_sight (player report 2026-11-19, gaps "around corners or lanes"): a bot that was
# firing at him when the line closed keeps the trigger down a beat longer, the way a player
# holds through a post or a stall edge, instead of breaking the pull at once (live: 28 % of
# close pulls ended by a line that closed, after 4 rounds). Every round still has its own
# last look (hit_margin): a round into cover is never a Hit.
STEADY_SIGHT_S = 0.4
# FTB481 target_stick: the runner's own target pick (return_fire) took the nearest enemy every
# tick, so with two in view it flicked between them and each flick restarted the reaction delay
# (0.35-0.9 s) and the settling aim: the trigger waited, again and again (live, no_wish ends).
TARGET_STICK_K = 1.4      # the current target is kept while within this x the nearest's distance
TARGET_STICK_M = 3.0      # ... plus this many metres
STEADY_SIGHT_FIRING_S = 0.25   # he counts as firing at him if a round went out this close to the last sight
DIAG_SPELL = (0.5, 1.2)    # s a bot holds a diagonal stick before letting the weaker axis go
DIAG_GAP = (0.25, 0.6)     # s on the stronger axis alone between diagonal spells
REVIVE_WALK = 250.0     # units: a bot walks to a downed mate from this far (25 m)
RESPAWN_STYLE_TIMED = 1 # room setting CLASSIC (slot word 1 bits 7-8); 2 is CAPTIVE (runner/revive.py)
RESPAWN_TIMER_S = 10.5  # the room screen's Respawn Timer row (10 sec, its default) as a real client keeps it: 10.4 and 10.7 s from
                        # the death record to the live record; where the room keeps another value is not known
RESPAWN_PLACE_S = 3.0   # the dead soldier is put on its spawn this long after the death (real client: 1.8 and 3.2 s)
WAITING_FLAGS = 0x4F000000   # field 6 of a dead soldier waiting on its spawn (the dead flag is bit 30)
SUICIDE_PENALTY_S = 30.0  # the room screen's Suicide Penalty row, its default
LATE_HIT_S = 1.5        # Hits arriving this soon after a round reset were fired in the round before


class Remote:
    """What we know about another soldier from its SealState."""

    def __init__(self, obj):
        self.obj = obj
        self.x = self.y = self.z = 0.0
        self.heading = 0
        self.team_mask = 0
        self.posture = 8
        self.stance = "stand"     # from the body state record (field 36), not field 32 (fire mode)
        self.item = 255
        self.killer = 0xFFFF
        self.kill_weapon = 255
        self.credited = False
        self.shots = None
        self.shot_t = -99.0
        self.life = 1
        self.seen = False
        self.last_hit_t = 0.0
        self.hit_us_t = -99.0

    def apply(self, fields):
        import time as _t
        old = (self.x, self.z, getattr(self, "pos_t", None))
        for idx, v in fields:
            if idx == 0: self.x = v
            elif idx == 1: self.y = v
            elif idx == 2: self.z = v
            elif idx == 5: self.team_mask = v & 0xFFFFFFFF
            elif idx == 11: self.heading = v
            elif idx == 32: self.posture = v
            elif idx == 30: self.life = v
            elif idx == 33:
                if self.shots is not None and v != self.shots:
                    self.shot_t = _t.time()
                self.shots = v
            elif idx == 8: self.item = v
            elif idx == 18: self.fwd = v
            elif idx == 20: self.side = v
            elif idx == 10: self.killer = v
            elif idx == 31: self.kill_weapon = v
            elif idx == 36 and v is not None and len(v) and v[0] in SW.STATE_STANCE:
                self.stance = SW.STATE_STANCE[v[0]]
        now = _t.time()
        if old[2] is not None and (self.x, self.z) != old[:2] and now > old[2]:
            self.speed = math.hypot(self.x - old[0], self.z - old[1]) / 10.0 / max(0.05, now - old[2])
            dt = max(0.05, now - old[2])
            self.vx, self.vz = (self.x - old[0]) / dt, (self.z - old[1]) / dt     # FTB538: game units a second
        if (self.x, self.z) != old[:2]:
            self.pos_t = now
        self.seen = True


def default_loadout(team):
    """The kit the captured SealObject bytes show: every captured client fired 0x3A (AK_47) /
    0x25 (9MM_SUB) as a Mercenary and 0x36 (M4A1) as a SEAL, and Clayton saw an AK-47 with MGL."""
    from brain.loadout import Loadout
    if getattr(team, "value", team) == "seal":
        return Loadout("M4A1", [], "9MM_SUB")
    return Loadout("AK_47", [], "9MM_SUB")


def direction_speed(fwd, side):
    """Ground speed (units/s) for the stick direction, measured from Clayton's soldier: forward
    58, sideways 38, forward-diagonal 62, backwards about 40 (few samples)."""
    if fwd > 0 and side:
        return 62.0
    if fwd > 0:
        return 58.0
    if fwd < 0:
        return 40.0
    return 38.0


STANCE_SCALE = {"stand": 1.0, "crouch": 0.5, "prone": 0.2}


def turn_field(rate):
    """FTB262: field 19 for a turn of `rate` rad/s (brain yaw, counter-clockwise positive). The
    real client's stream: +1 turns the heading (field 11) up by about 5.2 deg/s. Brain yaw up is
    heading down (coords.yaw_to_heading), so the sign flips here."""
    return max(-37, min(37, -int(round(math.degrees(rate) / TURN_DEG_PER_UNIT))))


def human_turn_step(self, want, dt):
    """human_turn: this pass's heading step toward `want` (rad, signed) the way Clayton's thumb turns.
    Measured on his stream: small turns are slow (2 units for under 10 deg), 10-30 deg peak at 18
    units, bigger ones top out; the stick jumps to about 60 % of its peak at once, builds a little
    and is let go near the end without easing."""
    if abs(want) < 1e-4:
        self.ht_rate = self.ht_R = 0.0
        return want
    rate = getattr(self, "ht_rate", 0.0)
    big = min(HT_CAP, abs(want) / HT_TAU)
    if rate == 0.0 or (rate > 0.0) != (want > 0.0):
        R = big                                  # a new turn (or the other way): pick its rate
        rate = math.copysign(R * HT_JUMP, want)
    else:
        R = min(HT_CAP, max(getattr(self, "ht_R", 0.0), big))
        st = HT_ACCEL * dt
        rate += max(-st, min(st, math.copysign(R, want) - rate))
    step = rate * dt
    if abs(step) >= abs(want):
        step, rate, R = want, 0.0, 0.0           # there: the thumb lets go
    self.ht_rate, self.ht_R = rate, R
    return step


def death_fields(seal, killer, kind):
    """Reliable FieldUpdate a real client sends when its soldier dies (captured client death)."""
    return build_field_update(0, seal, [(8, 255), (10, killer), (24, 0), (25, 0), (26, 0), (27, 0), (28, 0),
                                        (29, 0), (30, 2), (31, kind), (32, 0)])


def killed_fields(seal, killer, kind, drop):
    """Death by another player, as the captured host deaths: dead flag (field 12) set and the
    weapon-drop event [11, x, n] in the same message."""
    return build_field_update(0, seal, [(8, 255), (10, killer), (12, 1), (25, 0), (26, 0), (27, 0), (28, 0),
                                        (29, 0), (30, 2), (31, kind), (32, 0), (36, drop)])




def death_index(part, stance, rng):
    """Death code = part x 24 + animation index x 8 + variant; the index is the stance's
    (soldier_wire.anim_index: crouch 0, stand 1, prone 2). Variants per index (anim-tables.json
    rows in index order): head 4/3/3, torso 7/4/2; limbs use the torso row. Real deaths:
    standing 80, 82, 9, 8; crouched 78."""
    rows = {0: (4, 3, 3), 3: (7, 4, 2)}[0 if part == 0 else 3]
    i = SW.anim_index(stance)
    return (0 if part == 0 else 3) * 24 + i * 8 + rng.randrange(rows[i])


def hit_reaction(part, stance, rng):
    """Hit reaction code = part x 24 + stance x 8 + variant (anim-tables.json hit_reaction)."""
    return H.reaction_index(part, stance, rng)


KILL_EXPLOSION = 0x9C     # kill feed weapon id for explosions (FUN_089e5350)
KILL_FALL = 0xFD


def respawn_fields(seal, spawn, team_mask=0x80000100, item=58, mode=8, record=bytes((2, 0, 0, 255, 255)),
                   stats=((13, 0), (14, 0)), flags=None, place=True, heading=32766):
    """Reliable FieldUpdate a real client sends at a round reset (y is sent as 1.0 first).
    Defaults = the captured AK-47 client; a bot passes its own item id (field 8), fire mode (32),
    body state record [1, 0, counter] (36), scoreboard values and the field 6 word without the
    dead flag. Net life going 2/3 -> 1 makes the receiver rebuild the soldier."""
    # place=False: the Respawn Timer of a Classic room (FTB226). The dead soldier was put on its
    # spawn seconds before, so the record carries no position (and no y = 1.0, which readers take
    # for a round reset).
    fields = [(0, spawn[0]), (1, 1.0), (2, spawn[2])] if place else []
    if flags is not None:
        fields.append((6, flags))
    fields += [(8, item), (10, 65535), (11, heading)]
    fields += [f for f in stats if f[0] < 21]
    fields += [(21, 0), (24, 255), (25, 255), (26, 255), (27, 255), (28, 255), (29, 255), (30, 1), (31, 255),
               (32, mode), (36, record)]
    return build_field_update(0, seal, sorted(fields, key=lambda f: f[0]))


SCATTER_MODES = ("FFA", "TAR")    # nav keys of the modes that use every spawn group


def base_spawn(spots, drawn):
    """FTB175: a team round starts at the base. The nav lists up to three spawn groups a side:
    group 0 is the round-start base, groups 1 and 2 lie 11 to 139 m away on 9 of the 12 maps.
    The draw was over all of them, so about half of a team began a round away from its base.
    The draw itself is kept (the bot's stream is untouched); a spawn of another group is
    exchanged for the base spawn of the same slot and set, else the same slot, else the nearest."""
    base = [s for s in spots if s.get("group", 0) == 0]
    if not base:
        return drawn
    for keys in (("slot", "alt"), ("slot",)):
        same = [s for s in base if all(s.get(k) == drawn.get(k) for k in keys)]
        if same:
            return same[0]
    return min(base, key=lambda s: (s["x"] - drawn["x"]) ** 2 + (s["z"] - drawn["z"]) ** 2)


SPAWN_HEADING = 32766   # field 11 of the first captured reset: a spawn record facing 4
SPAWN_GAP = 12.0        # game units between two soldiers on their spawns (the records lie 10 apart)
HOST_SLOT = 1           # the room's host is the first of its side: its round start and respawn records
# FTB247: base records with no way onto the map (the nav's main two-way part), by nav id: (x, y, z).
# Tripwire, Mercenaries: a closed upper room at 85 over the oil-rig room, a 2-cell island; a bot
# there stood all round (SP-nav's sweep of every spawn record, 2026-11-17).
SPAWN_BARS = {"water-rig": ((-176.6, 84.9, 1257.9), (-176.6, 84.9, 1267.9))}


def spawn_barred(map_id, s):
    return any(abs(s["x"] - x) < 1.0 and abs(s["y"] - y) < 3.0 and abs(s["z"] - z) < 1.0
               for x, y, z in SPAWN_BARS.get(map_id, ()))


def facing_heading(facing):
    """FTB229: field 11 of a real client's reset record for a spawn record's facing (0-7, 45
    degrees a step). The player's own soldier, three maps: facing 2 -> -16383, 4 -> 32766,
    6 -> 16383, that is quarter turns of 16383 counted against the facing."""
    n = -(facing % 8) / 2.0
    while n <= -2.0:
        n += 4.0
    return int(round(n * 16383))


SINK_S = 1.2           # FTB255: a body in water reaches the bed in this time
WATER_BED_MAX = 12.0   # FTB370: a bed up to this many units under the nav height is where a wading body stands


GROUND_UP = 3.5              # FTB261: the drawn floor up to this many units over our nav height is where we stand
GROUND_DEEP = 6.0            # FTB267: and up to this many when nothing is under us down to DEEP_CLEAR
DEEP_CLEAR = 1.5
_ground_cache = {}


def ground_y(mesh, x, y, z):
    """FTB261 (switch ground_snap): the collision floor under (x, z) when it lies above the nav
    height y by at most GROUND_UP (the nav grid runs 0-35 cm under the drawn floor on slopes:
    sweep card line, 2026-11-17), else None. The host draws a soldier at its sent height and the
    player's lock-on aims at the drawn body (PRX trace), so a body under the floor pulls the lock
    down. One cast down per 2-unit cell and height band, kept per mesh.
    FTB267 (switch ground_deep): the lowest surface over y, not the highest (Thin Ice: a deck 1.34
    over the slope at (960, 1460) took the body up onto the deck), none when a surface is at or
    just under y (the bot stands on it), and up to GROUND_DEEP over y when nothing is under the
    bot down to DEEP_CLEAR (Thin Ice's Merc ramp: the nav 3-5 units under the one floor, sweep
    run-20261117-133523)."""
    if mesh is None or not hasattr(mesh, "_cast"):
        return None
    deep = BSW.on("ground_deep")
    key = (id(mesh), int(x // 2), int(z // 2), int(y // 0.5) if deep else int(y // 2), deep)
    if key in _ground_cache:
        return _ground_cache[key]
    skip = getattr(mesh, "_dry_skip", None)
    if skip is None:
        skip = mesh._dry_skip = [((m >> 8) & 0xFF) == 0x3C for m in mesh.mat]
    out = None
    if not deep:
        top = y + GROUND_UP
        r = mesh._cast((x, top, z), (x, y - 0.5, z), False, skip)
        if r is not None:
            t, k = r
            if k >= 0 and 0.0 <= t <= 1.0:
                fy = top - (GROUND_UP + 0.5) * t
                if y < fy <= top - 0.05:
                    out = fy
    else:
        top, low = y + GROUND_DEEP, y - DEEP_CLEAR
        found, at = [], top
        for _ in range(6):                     # the surfaces from top down to low
            r = mesh._cast((x, at, z), (x, low, z), False, skip)
            if r is None or r[1] < 0 or not 0.0 <= r[0] <= 1.0:
                break
            fy = at - (at - low) * r[0]
            found.append(fy)
            at = fy - 0.05
            if at <= low:
                break
        over = [f for f in found if f > y + 0.05]
        under = [f for f in found if f <= y + 0.05]
        if over and not any(f >= y - 0.5 for f in under):
            fy = min(over)
            if fy - y <= GROUND_UP - 0.05 or (fy - y <= GROUND_DEEP - 0.05 and not under):
                out = fy
    if len(_ground_cache) > 200000:
        _ground_cache.clear()
    _ground_cache[key] = out
    return out


def bed_y(mesh, x, z, below=80.0):
    """FTB255: height of the first surface under the water at (x, z) that is not the water
    itself (the bed), or None where there is no water or nothing under it."""
    if mesh is None or not hasattr(mesh, "water_y"):
        return None
    wy = mesh.water_y(x, z)
    if wy is None:
        return None
    skip = getattr(mesh, "_dry_skip", None)
    if skip is None:
        skip = mesh._dry_skip = [((m >> 8) & 0xFF) == 0x3C for m in mesh.mat]
    try:
        r = mesh._cast((x, wy + 1.0, z), (x, wy - below, z), False, skip)
    except Exception:
        return None
    if r is None:
        return None
    t, k = r
    if k < 0 or not 0.0 <= t <= 1.0:
        return None
    return (wy + 1.0) - (below + 1.0) * t


def free_spawn(spots, drawn, taken, rng, gap=SPAWN_GAP, bars=None, widest=False):
    """FTB247: a base spawn nobody stands on. The game gives a client the record of its own
    slot (the player's soldier: slot 1 of the first set at every round start, slot 1 of the
    second set at both respawns), so a lobby of real clients never stacks and everybody starts
    each round on the same spot. The bots drew at random and could draw the same record. Here:
    any record of the base, both sets, that is not the host's slot and lies a body's width
    from every soldier in taken; the draw comes from a stream of its own. bars = the nav id of
    the map: its records with no way onto the map are left out."""
    base = [s for s in spots if s.get("group", 0) == 0] or list(spots)
    if bars:
        base = [s for s in base if not spawn_barred(bars, s)] or base

    def clear(s):
        return all((s["x"] - p[0]) ** 2 + (s["z"] - p[2]) ** 2 >= gap * gap for p in taken)

    free = [s for s in base if clear(s)]
    best = [s for s in free if s.get("slot") != HOST_SLOT]
    for pool in (best, free):
        if pool:
            return rng.choice(pool)
    if widest and taken:
        # FTB253: a small base (Cutoff's 32 records lie 10 units apart in x) can have no record a
        # body's width from everyone; the old draw then could put two soldiers side by side or
        # on one spot. The record with the most room to its nearest soldier is taken instead.
        def room(s):
            return min((s["x"] - p[0]) ** 2 + (s["z"] - p[2]) ** 2 for p in taken)
        pool = [s for s in base if s.get("slot") != HOST_SLOT] or base
        most = max(room(s) for s in pool)
        return rng.choice([s for s in pool if room(s) >= most - 1e-6])
    return drawn


_match_mates = {}       # host -> weak references to the bots of this process in its match (FTB219)


def brain_start(bot, host):
    """match_clock (FTB219): the start of the brain clock for a bot that spawns into a match.

    The brains of one team share tables with times in them (who has the grab and since when,
    who stood down and until when; the lanes and the roles keep such tables too). Each bot's
    brain clock used to start at its own spawn, so a bot that joined a running match two
    minutes late read every shared time two minutes wrong: it took the grab timer of a teammate
    as run out and the job changed hands every second. The first bot of a match starts the
    clock; every later one reads a mate's clock and starts its own to agree with it. Mates are
    the bots of this process in the same host's match that run on the same clock function (all
    of them in a manager; a test that gives each bot a clock of its own keeps them apart)."""
    t = bot.clock()
    mates = _match_mates.setdefault(host, [])
    live = []
    for r in mates:
        b = r()
        if b is not None and b is not bot and b.match_t0 is not None:
            live.append(r)
    start = t
    same = [r for r in live if r().clock is bot.clock]
    if same and BSW.on("match_clock"):
        start = t - same[0]().now()
    live.append(weakref.ref(bot))
    mates[:] = live
    return start


def match_mates(bot):
    """FTB350: the bots of this process in this bot's match (itself included)."""
    out = [r() for r in _match_mates.get(getattr(getattr(bot, "link", None), "peer", None), ())]
    out = [b for b in out if b is not None]
    return out if bot in out else out + [bot]



def watch_goal(bot):
    """FTB281: the brain's travel goal now (brain units, x and y), or None."""
    st = getattr(getattr(bot, "brain", None), "state", None)
    g = getattr(st, "dest", None) or getattr(st, "guard_spot", None)
    return None if g is None else (g.x, g.y)

def goal_moved_on(bot):
    """FTB281 (switch goal_moves): the goal itself went on ahead by WATCH_M while the bot
    moved WATCH_M: progress, though the way left did not shrink. Sweep, Rockslide
    run-20261117-171735: a carrier running 4-5 m/s toward a deliver goal that moved ahead of
    it every second got "goal unreachable, pick anew" (the navigation thread's trace)."""
    if not BSW.on("goal_moves"):
        return False
    g0, g1 = getattr(bot, "goal_mark", None), watch_goal(bot)
    return g0 is not None and g1 is not None and math.hypot(g1[0] - g0[0], g1[1] - g0[1]) >= WATCH_M


def plan_blocked(bot, now):
    """FTB282 (switch plan_watch): the brain has a travel goal and a plan to it failed within
    PLAN_WATCH_S. With no plan the brain asks for no move, so the fail-safe never counted: sweep,
    Tripwire run-20261117-201059, SEAL bot 05 stood 180 s at (1670, 8, 933) by its spawn, every
    plan skipped (start and goal in different pieces of the nav), and no watchdog stage fired."""
    if not BSW.on("plan_watch") or watch_goal(bot) is None:
        return False
    brain_nav = getattr(getattr(getattr(getattr(bot, "world", None), "world", None), "_m", None), "nav", None)
    navs = {id(x): x for x in (getattr(bot, "nav", None), brain_nav) if x is not None}
    n = sum(getattr(nv, "_plan_fail", 0) for nv in navs.values())
    seen = getattr(bot, "plan_fail_seen", None)
    if seen is None or n != seen:
        bot.plan_fail_seen = n
        if seen is not None or n:
            bot.plan_fail_t = now
    return now - getattr(bot, "plan_fail_t", -99.0) <= PLAN_WATCH_S


def dithering(bot, now):
    """FTB283 (switch dither_watch): the bot has wanted to move for DITHER_S and stayed within
    DITHER_M of where that began, its goal farther than DITHER_GOAL_M. The episode check alone
    misses a bot going to and fro by 2 m: each swing toward the goal shortens the way left by
    WATCH_M and counts as progress. Sweep, Cutoff run-20261117-182139: the grabber, bot 09,
    shuffled 47 s at (574, 1210) with its goal 32 m off flipping between two points, and the
    watchdog fired once."""
    if not BSW.on("dither_watch") or bot.pos is None:
        return False
    x, z = bot.pos[0], bot.pos[2]
    spell = getattr(bot, "dither_spell", None)
    if spell is None or now - spell[3] > 1.0 or math.hypot(x - spell[1], z - spell[2]) > DITHER_M * coords.UNITS:
        bot.dither_spell = (now, x, z, now)          # a new spell: here, now
        return False
    bot.dither_spell = spell[:3] + (now,)
    return now - spell[0] >= DITHER_S and _goal_far(bot)


def _goal_far(bot):
    g = watch_goal(bot)
    if g is None or bot.pos is None:
        return False
    me = bot.vec(*bot.pos) if hasattr(bot, "vec") else None
    mx, my = (me.x, me.y) if me is not None else (bot.pos[0] / coords.UNITS, bot.pos[2] / coords.UNITS)
    return math.hypot(g[0] - mx, g[1] - my) > DITHER_GOAL_M


def dither_held(bot, now):
    """FTB283: a pass with no move asked inside a to-and-fro spell of DITHER_S or more (seen
    within the last second) keeps the fail-safe's count: the grabber on Cutoff asked for no move
    for a pass at each turn of its flipping goal, and each such pass started the count again."""
    spell = getattr(bot, "dither_spell", None)
    return BSW.on("dither_watch") and spell is not None and now - spell[3] <= 1.0 and now - spell[0] >= DITHER_S \
        and _goal_far(bot)


def main_exit(bot, to, now):
    """FTB287 (switch move_main): where a reset's move should go instead of node `to`, or None to
    keep it. Cloud test rig, 6e26445 Tripwire: bot 03 stood 155 s in the two-cell pocket at
    (1673, 8, 938 to 948), and the move out (FTB266, FTB285) fired 14 times, each time to the
    other cell of the same pocket. Now the move goes to the nearest cell on the nav's main part
    (within MAIN_R) when `to` is off it, or was a move's target in the last MOVE_FORGET_S."""
    nav = getattr(bot, "nav", None)
    if nav is None or bot.pos is None:
        return None
    tried = {k: t for k, t in getattr(bot, "moves_tried", {}).items() if now - t <= MOVE_FORGET_S}
    bot.moves_tried = tried
    try:
        from runner import plan_start as PS
        comp, root = PS._main(nav)
        if root is None or (comp.get(to) == root and to not in tried):
            return None
        y = bot.pos[1]
        # on the bot's own level only: 15c220d Tripwire, a move to the main part 6 m up (the
        # deck over the Merc room exit) was a visible jump up a floor
        m = PS.nearest_on(nav, bot.pos[0], bot.pos[1], bot.pos[2],
                          lambda k: comp.get(k) == root and k not in tried and abs(nav.pos(k)[1] - y) <= MAIN_DY,
                          MAIN_R)
    except Exception:
        return None
    if m is None:
        return None
    bot.link.note("move_main: from (%.0f, %.0f, %.0f) to the main nav at (%.0f, %.0f, %.0f)" % (
        tuple(bot.pos) + tuple(nav.pos(m))))
    bot.stat("move_main")
    return m, nav.pos(m)


class HuntBot(Bot):
    def __init__(self, psp, host_mac, identity, world, nav, log_path, rng, catalog):
        super().__init__(psp, host_mac, identity.name, log_path, "match", rng)
        # draws for steering looks, spells and side steps come from a stream of their own, so
        # adding or removing one never shifts the bot's other random choices (FTB155)
        self.srng = random.Random("%s:steer" % identity.name)
        # FTB247: which base spawn. A stream of its own, started from the bot's stream as it stands
        # here without drawing from it: new with every start of the manager, the same for one seed
        self.spawn_rng = random.Random("spawn:%r" % (rng.getstate()[1][:6],))
        self.spawn_heading = None                # FTB229: field 11 for the spawn picked last
        self.team_mask = coords.mask_of(identity.team)
        if BSW.on("clan_tags"):                      # FTB243: [TAG] beside the name in the lobby
            from brain import clan_tags
            self.clan = clan_tags.wire(clan_tags.tag_for(identity.name, identity.team))
        self.name_style, self.name_sent = None, None
        if BSW.on("bot_name_colors"):                # FTB352: a few bots wear colored or animated names / tags
            from brain import name_colors
            self.name_style = name_colors.bot_style(random.Random("%s:colors" % identity.name), identity.name,
                                                    self.clan.decode("utf-8", "replace"))
            if self.name_style is not None:
                self.wire_name, self.clan = self.name_sent = self.name_style.frame(0.0)
        self.name_plain = (self.wire_name, self.clan)   # a bot without a style: its one frame
        self.tag_open, self.tag_check = False, 0.0       # FTB385: the player's game wants our own "["
        self.ident = identity
        # One loadout drives everything: the soldier shows it (SealState field 34, encoded with the
        # single-player mining's codec), Hits name its primary, the fire model uses it.
        identity.loadout = kit.legal_loadout(identity, catalog, rng)
        self.loadout_bytes = kit.field34(identity.loadout, self.team_mask)      # field 34
        self.look_bytes = looks.make_look(self.team_mask, rng, getattr(identity, "appearance", None),
                                         dress_seed=identity.name)  # 35
        self.type_loadout()
        self.clock = time.time      # replaced by tests to run on a simulated clock
        self.world = RelaxedSight(world, nav, getattr(nav, "map_id", None))
        self.nav = nav
        self.mask_paths()
        self.catalog = catalog
        self.routes = RouteVariety(self.world, rng, identity.persona.key)
        self.brain = identity.make_brain(self.routes, catalog)
        self.remotes = {}
        self.demo = OBJ.Demolition.for_bot(None, self.team_mask, nav, identity.persona, rng)
        self.steer = OBJ.Steer(nav)
        # map and mode from what the host announces (Game Signal hash, lobby rotation,
        # GameState field 13); a different mission than the one loaded reloads nav and sight
        self.map_nav_id = getattr(nav, "map_id", None) or "poppy-field"
        self.match = MAPS.MatchTracker(on_change=self.mission_changed, log=self.link.note)
        self.set_overwatch()
        self.voice = VoiceBox(identity.persona, identity.team, random.Random(rng.getrandbits(32)),
                              team_voice=shared_team(identity.team),
                              char_type=getattr(getattr(identity, "appearance", None), "character_type", None))
        self.dance = DANCE.CorpseDance(identity.name)   # FTB254: the victory dance (corpse_dance)
        self.laps = LAPS.VictoryLaps(identity.name)     # FTB491: victory laps (victory_laps)
        self.grenades = {}
        self.events = []
        self.alive = True
        # revives (FTB200, FTB201): whom this bot revives; draws from a stream of its own
        self.reviver = RV.Reviver(random.Random("%s:revive" % identity.name))
        self.heal_due = None
        self.medkit = MEDKIT.Medkit(identity.name, getattr(identity, "loadout", None))   # FTB401
        self.body = H.Body()       # health points per part (head 7, torso 140, limbs 21)
        self.health = 1.0
        self.pos = None            # game units (x, y, z)
        self.yaw = 0.0
        self.pitch = 0.0
        self.stance = "stand"
        self.next_brain = 0.0
        self.next_shot = 0.0
        self.trigger_down = False
        self.match_t0 = None
        self.sent = {"stance": "stand"}     # the spawn record already says standing
        self.last = {}
        self.clouds = []                 # smoke clouds: (brain point, until)
        self.dazed_until = -1.0          # flashed, gassed or stunned by a blast
        self.held = None                 # a grenade in the hands instead of the gun
        self.rec = SW.Record()           # field 36 sender (mod-4 counter, reload bits)
        self.score = SW.Score()          # fields 12-17, counted by the owner
        self.death_t = None
        self.arm(identity, catalog, rng, random.Random("%s:pulls" % identity.name))    # FTB280: pulls from a stream of their own
        self.switch_until = -1.0
        self.wants_fire = False
        self.fire_t = -99.0
        self.hit_n = 0
        self.stick = (0, 0)
        self.target_yaw = 0.0
        self.intent = None


    def arm(self, identity, catalog, rng, pull_rng):
        """Everything that follows from the loadout: grenades, smoke, flashbangs, launcher, the
        gun in the hands and both triggers. Called once at the start and again when the bot
        picks another kit while dead (FTB333 loadout_swaps). pull_rng: its own stream (FTB280)."""
        eq = list(identity.loadout.equipment or ())
        self.thrower = GR.Thrower(self, count=2 * sum(1 for e in eq if e in ("M67", "HE")))
        self.smoker = GR.Thrower(self, count=2 * eq.count("AN_M8"), cooldown=(15.0, 25.0))
        self.flasher = GR.Thrower(self, count=2 * eq.count("MARK141"), cooldown=(10.0, 20.0))
        self.tube = next((weapons.attachment_id(a) for a in (identity.loadout.primary_attachments or ())
                          if weapons.attachment_id(a) in GR.TUBE_IDS), None)
        self.launcher = GR.Thrower(self, count=4 if self.tube else 0, speed=GR.TUBE_SPEED, impact=True,
                                   windup=(0.35, 0.6), mode=17, cooldown=LAUNCH_COOLDOWN, recover=0.8)
        self.item = SW.item_id(identity.loadout.primary, default=58)     # field 8: gun in the hands
        self.mode = SW.fire_mode(identity.loadout.primary)               # field 32
        meta = catalog.meta(identity.loadout.primary)
        self.gun = meta.get("cls", "assault_rifle")
        self.automatic = meta.get("automatic", True)
        wrow = weapons.get(identity.loadout.primary)
        if wrow is not None:
            self.gun = wrow.get("class", self.gun)
        self.trigger = Trigger(self.gun, identity.persona.key, rng)
        self.trigger.pull_rng = pull_rng
        prof = weapons.fire_profile(identity.loadout.primary)
        if prof is not None and BSW.on("human_pulls") and weapons.takes_auto(identity.loadout.primary, pull_rng):
            self.trigger.was_burst = prof[3]                         # FTB280: its default burst, for the pace
            prof = (prof[0], prof[1], True, 1)                       # switched to auto, as players did
            self.mode = SW.MODE_CODE["auto"]
        if prof is not None:
            self.trigger.apply_profile(*prof)
        if wrow is not None:
            self.trigger.effective_m = float(wrow.get("effective_range") or 450.0) / coords.UNITS
            self.trigger.max_m = float(wrow.get("max_range") or 800.0) / coords.UNITS
        self.mag, self.mag_size = self.trigger.mag, self.trigger.mag_size
        # the secondary: its own trigger and magazine; the active weapon drives fields 8 / 32,
        # the Hit's weapon byte and the fire model
        self.weapon_name = identity.loadout.primary
        self.slot = "primary"
        self.guns = {"primary": (identity.loadout.primary, self.item, self.mode, self.trigger, self.gun)}
        sec = identity.loadout.secondary
        if sec and weapons.get(sec):
            srow = weapons.get(sec)
            t2 = Trigger(srow.get("class", "pistol"), identity.persona.key, rng)
            t2.pull_rng = pull_rng
            p2 = weapons.fire_profile(sec)
            mode2 = SW.fire_mode(sec)
            if p2 is not None and BSW.on("human_pulls") and weapons.takes_auto(sec, pull_rng):
                t2.was_burst = p2[3]
                p2, mode2 = (p2[0], p2[1], True, 1), SW.MODE_CODE["auto"]
            if p2 is not None:
                t2.apply_profile(*p2)
            t2.effective_m = float(srow.get("effective_range") or 300.0) / coords.UNITS
            t2.max_m = float(srow.get("max_range") or 400.0) / coords.UNITS
            self.guns["secondary"] = (sec, SW.item_id(sec), mode2, t2, srow.get("class", "pistol"))
        if BSW.on("ammo_count"):                 # FTB390: the magazines the game counts, not endless
            for name, _i, _m, trig, _c in self.guns.values():
                row = weapons.get(name) or {}
                if row.get("mags"):
                    trig.carry(row["mags"])

    # -- incoming -------------------------------------------------------------
    def on_message(self, chan, m):
        super().on_message(chan, m)
        self.match.feed_message(m)
        d = m.decoded
        if m.name in ("FieldUpdate", "ObjectUpdate") and d is not None and d.cls == 0 and not self.owns(d.obj):
            r = self.remotes.setdefault(d.obj, Remote(d.obj))
            was_life = r.life
            was_shot = r.shot_t
            if m.name == "ObjectUpdate":
                r.shots = None                   # a full update (a respawn) carries the counter: no shot
            r.apply(d.fields)
            if BSW.on("camper_answer"):
                CAMP.track(r, self.clock())      # FTB330: who lies in wait
            f = dict(d.fields)
            if d.obj < 100 and 0 in f and 2 in f and (m.name == "ObjectUpdate" or f.get(1) == 1.0
                                                      or f.get(6) == WAITING_FLAGS):
                self.note_host_spot((f[0], f.get(1, 0.0), f[2]))
            if getattr(m, "src", None) is not None:
                r.owner = m.src                  # its owner sends its updates itself (revive: whom to ask)
            if was_life == 1 and r.life != 1:
                r.down_t = self.clock()
            elif was_life != 1 and r.life == 1:
                self.reviver.done(r.obj)
            self.credit_kill(r)
            self.hear(r, was_life, was_shot)
            if was_life == 1 and r.life != 1 and r.team_mask and not self.enemy(r) and BSW.on("camper_answer"):
                CAMP.seen_kill(self, r.killer, self.clock())    # FTB330: a teammate dropped by a camper
            if m.name == "FieldUpdate" and chan == "reliable" and f.get(1) == 1.0 and 0 in f and 2 in f:
                # another soldier respawned. At a round start that is the host's reset of everyone;
                # mid-round (phase staying 3) it is one player's own respawn and says nothing about
                # ours: with any timed respawn one bot's return reset all bots at once (Clayton's
                # session, 14 all-bot resets in 7 minutes). Same round-start evidence as the clock.
                self.clock_t = self.clock()
                if self.clock() - getattr(self, "phase_in_t", -99.0) < ROUND_EVIDENCE_S:
                    self.new_round("spawn reset of soldier %d" % d.obj)
                else:
                    self.link.note("soldier %d respawned mid-round: not a new round" % d.obj)
        elif m.name in ("FieldUpdate", "ObjectUpdate") and d is not None and d.cls == 3 and not self.owns(d.obj):
            g = self.grenades.setdefault(d.obj, {"pos": None, "thrower": None, "state": 1, "done": False})
            f = dict(d.fields)
            if 0 in f:
                g["pos"] = f[0]
            if 3 in f:
                g["thrower"] = f[3]
                thrower = self.remotes.get(f[3])
                item = getattr(thrower, "item", 255)
                g.setdefault("weapon", item if item in GR.EXPLOSIVE_IDS else GR.FRAG)
            if 2 in f:
                g["state"] = f[2]
                if f[2] >= 2:
                    self.explode(d.obj)
        elif m.name == "DeleteNetObject" and len(m.body) >= 2:
            obj = struct.unpack_from("<H", m.body, 0)[0]
            if obj in self.grenades:
                self.explode(obj)
                self.grenades.pop(obj, None)
        elif m.name == "Support Effect":
            self.on_support(m.body)
        elif m.name == "Player Revive":
            self.on_player_revive(m.body)
        elif m.name == "Request Revive":
            who = RV.parse_request(m.body)
            self.link.note("revive requested by soldier %s" % ("?" if who is None else who))
        elif m.name == "Bomb":
            self.demo.on_bomb_message(m.body, self.clock())
        elif m.name in ("FieldUpdate", "ObjectUpdate") and d is not None and d.cls == 5:
            was = self.demo.state
            self.demo.on_bomb_state(d.fields, self.clock(), full=m.name == "ObjectUpdate")
            if self.demo.state == OBJ.EXPLODED and was != OBJ.EXPLODED:
                self.bomb_blast()                    # FTB369: the base blows up
            if m.name == "ObjectUpdate" and self.match_t0 is not None:
                self.new_round("new bomb object")
        elif m.name in ("PU May I", "PU OK", "Wep PU", "Wep Ammo PU"):
            self.say("pickup traffic: %s %s" % (m.name, m.body.hex()))
        elif m.name == "ObjectUpdate" and d is not None and d.cls == 5 and self.match_t0 is not None:
            self.new_round("new bomb object")
        elif m.name in ("FieldUpdate", "ObjectUpdate") and d is not None and d.cls == 4:
            # GameState: field 6 = phase (3 in play, 4 round over); a new round re-sends field 0
            # (round seconds) and field 1 (round start clock) together with phase 3 (live capture)
            f = dict(d.fields)
            if 6 in f:
                if f[6] == 4 and getattr(self, "phase", 3) != 4:
                    self.voice.round_end(self.clock())
                    if getattr(self, "dance", None) is not None:
                        if self.dance.round_end(self, self.clock(), getattr(self.link, "peer", None)):
                            self.link.note("dance: picked the body at (%.0f, %.0f, %.0f), %d stance changes" % (
                                self.dance.body + (self.dance.left,)))
                    if BSW.on("victory_laps") and getattr(self, "laps", None) is not None:
                        self.laps.round_end(self, self.clock(), getattr(self.link, "peer", None))   # FTB491
                if f[6] == 6 and getattr(self, "phase", 3) != 6:
                    self.voice.match_end(self.clock())       # FTB241: the taunt after a match win (taunt_moments)
                # match end live (run-20261116-075421): 3 -> 6 (match over) -> 7 -> 1 (lobby)
                if f[6] == 1 and getattr(self, "phase", 1) != 1 and self.spawned:
                    self.back_to_lobby()
                if f[6] == 3 and getattr(self, "phase", None) in (2, 4):
                    self.phase_in_t = self.clock()   # the round (re)starts: 4 -> 3 or 2 -> 3
                    if self.clock() - getattr(self, "clock_t", -99.0) < ROUND_EVIDENCE_S:
                        self.phase = f[6]
                        self.new_round("phase 3 after a new round clock")
                if f[6] != getattr(self, "phase", None) and f[6] in PHASE_NAMES:
                    self.link.note("game phase %s -> %s (%s)" % (getattr(self, "phase", None), f[6], PHASE_NAMES[f[6]]))
                self.phase = f[6]
                self.demo.set_live(f[6] == 3, self.clock())   # live_requests (FTB177)
            if 0 in f and 0 < f[0] < 3600:
                self.round_len = float(f[0])          # GameState field 0: round time in seconds
                self.round_t0 = self.clock()
            if m.name == "FieldUpdate" and 1 in f and f[1] != getattr(self, "round_id", None):
                first = getattr(self, "round_id", None) is None
                self.round_id = f[1]
                if not first:
                    self.clock_t = self.clock()
                    # a new clock stamp is a round start only with the phase stepping into 3 (4 -> 3
                    # between rounds, 2 -> 3 after loading). The host also restamps mid-round, phase
                    # staying 3: at a plant (field 0 = 30, the fuse) and after it; every bot took
                    # those for a new round and respawned at its spawn (fixed in FTB101)
                    if self.clock() - getattr(self, "phase_in_t", -99.0) < ROUND_EVIDENCE_S:
                        self.new_round("game state round clock")
                    else:
                        self.link.note("round clock restamped mid-round (field 0 = %s, phase %s): not a new round" % (
                            f.get(0), getattr(self, "phase", None)))
        elif m.name == "Hit" and d is not None and self.obj_base is not None and d.victim == self.obj_base + 2:
            self.take_hit(d)

    def hear(self, r, was_life, was_shot):
        """Turn what another soldier's fields say into the events the brain reacts to: a shot
        (field 33 stepped) is gunfire heard at his position, a teammate going down (net life
        1 -> 2/3) is a teammate death there. Without these the brain never converged on fights."""
        if self.pos is None or not self.alive or r.x == r.z == 0.0:
            return
        where = self.vec(r.x, r.y, r.z)
        if r.shot_t != was_shot and r.shot_t > 0:
            if self.clock() - getattr(r, "heard_t", -99.0) >= 0.5:      # one event per burst
                r.heard_t = self.clock()
                self.events.append(Event(EventKind.SHOT_HEARD, self.now(), where, r.obj))
        if was_life == 1 and r.life in (2, 3) and not self.enemy(r) and r.team_mask:
            self.events.append(Event(EventKind.TEAMMATE_DOWN, self.now(), where, r.obj))

    def credit_kill(self, r):
        """Scoreboard: a victim whose fields name our soldier as killer (10) with a weapon (31)
        is our kill, once per death; +2 score unless a teammate (FUN_08a6e9c4)."""
        if r.killer == 0xFFFF or r.kill_weapon == 255 or r.life == 1:
            r.credited = False
            return
        if r.credited or self.obj_base is None or r.killer != self.obj_base + 2:
            return
        r.credited = True
        if self.enemy(r):
            self.score.kill()
            if self.alive or not BSW.on("alive_taunts"):
                # FTB265 (player report, 2026-11-17: "if youre dead shouldnt be able to taunt"): a
                # kill credited while dead (a grenade landing after the death) starts no kill
                # taunt, so none can go out after a revive or a respawn either
                boost = RIV.taunt_boost(self.brain, r.obj) if BSW.on("rivalries") else 1.0   # FTB488
                self.voice.kill(self.clock(), mates_near=self.mates_near(), boost=boost)
            self.events.append(Event(EventKind.KILL, self.now(), self.vec(r.x, r.y, r.z), r.obj))
            self.link.send_reliable([build_field_update(0, self.obj_base + 2, self.score.fields())])
            self.link.note("kill credited: soldier %d, score %s" % (r.obj, self.score.game))

    def enemy(self, r):
        """Only soldiers whose team we know and that are on the other side (several bots in one
        room: a soldier first seen through an unreliable update has no team yet). In free for
        all everyone else is an enemy."""
        if getattr(self, "match", None) is not None and self.match.current().mode == "FREEFORALL":
            return bool(r.team_mask) and r.obj != (self.obj_base or 0) + 2
        t = coords.team_of(r.team_mask, Team)
        return t != Team.NONE and t != self.ident.team

    def owns(self, obj):
        """Our objects are the block AcceptClient gave us (100 for the first client)."""
        return obj in getattr(self, "my_objects", ())

    def leave(self, wait=1.0):
        """Best-effort clean leave. No real client leave was captured yet: delete our objects
        (DeleteNetObject, captured format) and send DME ClientLeaves (0x12, 1 byte: client index,
        Sony DME layout, not seen from FTB2), then give the acks a moment."""
        if self.obj_base is None:
            return
        for obj in (self.obj_base + 2, self.obj_base + 1, self.obj_base):
            self.link.send_reliable([build_dme(0, 0x0A, struct.pack("<H", obj))])
        self.link.send_reliable([build_dme(0, 0x12, bytes((self.client,)))])
        end = time.time() + wait
        while self.link.pending and time.time() < end:
            self.link.poll()
            self.link.resend_due(0.3)
            time.sleep(0.02)

    def explode(self, obj):
        """Splash damage from a grenade or 40 mm round: full kill inside 2.5 m, falling to
        nothing at 7 m, only with a clear line from the blast (collision mesh)."""
        g = self.grenades.get(obj)
        if not g or g["done"] or g["pos"] is None or not self.alive or self.pos is None:
            return
        g["done"] = True
        if not self.live(late=True):
            return                                   # a blast between rounds or from the last round
        weapon = g.get("weapon", GR.FRAG)
        bx, by, bz = g["pos"]
        me = self.vec(*self.pos)
        blast = self.vec(bx, by, bz)
        d = me.dist(blast)
        if weapon == GR.SMOKE:
            self.clouds.append((blast, self.clock() + GR.SMOKE_SECONDS))
            return
        if FF.spared(self, g["thrower"], own=weapon in (GR.FLASH, GR.GAS)):    # FTB227: friendly fire off
            self.link.note("blast %d of team mate %d spared (friendly fire off)" % (obj, g["thrower"]))
            return
        if weapon in (GR.FLASH, GR.GAS):
            reach = 10.0 if weapon == GR.FLASH else 6.0
            if d < reach and self.world.line_of_sight(Vec3(blast.x, blast.y, blast.z + 0.3),
                                                      Vec3(me.x, me.y, me.z + 1.5)):
                self.daze(self.rng.uniform(2.5, 4.5) * (1.0 - 0.5 * d / reach), "flash" if weapon == GR.FLASH else "gas")
            return
        if weapon in GR.PLACED_BLAST:
            dmg, radius = GR.PLACED_BLAST[weapon]
            r_m = radius / coords.UNITS
            if d >= r_m or not self.world.line_of_sight(Vec3(blast.x, blast.y, blast.z + 0.3),
                                                         Vec3(me.x, me.y, me.z + 1.0)):
                return
            # damage x 14 points at the centre, falling off linearly to the edge, on every part
            points = dmg * 14.0 * (1.0 - d / r_m)
            self.say("explosive %d (item %d) went off %.1f m away: %.0f points" % (obj, weapon, d, points))
            self.apply_damage(0.0, g["thrower"] if g["thrower"] is not None else 255, blast_part=True,
                              source=blast, weapon=weapon, points=points)
            return
        if d > 7.0:
            return
        if not self.world.line_of_sight(Vec3(blast.x, blast.y, blast.z + 0.3), Vec3(me.x, me.y, me.z + 1.0)):
            return
        dmg = 1.2 if d <= 2.5 else 1.2 * (7.0 - d) / 4.5
        self.say("grenade %d went off %.1f m away: damage %.2f" % (obj, d, dmg))
        if dmg < 1.0:
            self.daze(self.rng.uniform(0.6, 1.2), "blast")
        self.apply_damage(dmg, g["thrower"] if g["thrower"] is not None else 255, blast_part=True, source=blast,
                          weapon=weapon)

    def bomb_blast(self):
        """FTB369 (switch bomb_blast; player report, 2026-11-18: "bomb explosions or base explosions
        should kill anyone near it including bots, they dont die currently when it blows up"). The
        Demolition bomb (item 154, MPBOMB) is a satchel charge at five times the blast: 500 damage,
        150 units (15 m) in weapons.json. Its blast spares nobody: friendly fire off (FTB227) is
        for team mates' grenades and charges, not the objective. Within BOMB_RADIUS with a clear
        line from the bomb, the falloff of the placed charges (x 14 points, linear) kills out to
        about 98 % of the radius."""
        if not BSW.on("bomb_blast") or not self.alive or self.pos is None or self.demo.pos is None:
            return
        if getattr(self, "phase", 3) not in (3, 4):
            return                                   # the lobby or loading: nothing to blow up
        bx, by, bz = self.demo.pos
        blast = self.vec(bx, by, bz)
        me = self.vec(*self.pos)
        d = me.dist(blast)
        r_m = BOMB_RADIUS / coords.UNITS
        if d >= r_m or not self.world.line_of_sight(Vec3(blast.x, blast.y, blast.z + 0.5),
                                                     Vec3(me.x, me.y, me.z + 1.0)):
            return
        points = BOMB_DAMAGE * 14.0 * (1.0 - d / r_m)
        self.link.note("bomb_blast: the bomb went off %.1f m away: %.0f points" % (d, points))
        self.apply_damage(0.0, 255, blast_part=True, source=blast, weapon=BOMB_KILL_ITEM, points=points)

    def apply_damage(self, dmg, killer, blast_part=False, source=None, weapon=None, points=None):
        """Explosion damage (the victim computes it itself; no Hit is sent for splash)."""
        if not self.alive:
            return
        self.demo.on_hit(self.clock())
        self.body.blast(dmg) if points is None else self.body.blast_points(points)
        self.health = self.body.fraction
        if not self.body.alive:
            # kill feed: the explosive's own item id and the thrower (captures: 121, 168, 171)
            self.die(killer, weapon=weapon if weapon is not None else GR.FRAG, part=3, explosive=True, source=source)
            return
        self.send_health([(36, self.action(25, hit_reaction(H.TORSO, self.stance, self.rng)))]
                         if self.record_free() else [])

    def send_health(self, extra=()):
        seal = self.obj_base + 2
        fields = self.body.fields() + list(extra)
        self.link.send_reliable([build_field_update(0, seal, fields)])

    def action(self, state, arg, explosive=False):
        """Field 36 body state record [state, arg, counter mod 4 | reload bits, ff, ff]."""
        self.rec_t = self.clock()
        return self.rec.make(state, arg)

    def body_record(self, state, arg=0, bump=True):
        """FTB224: one body state record on its own (a climb, a fall, a landing)."""
        self.rec_t = self.clock()
        rec = self.rec.make(state, arg, bump=bump)
        self.link.send_reliable([build_field_update(0, self.obj_base + 2, [(36, rec)])])

    def record_free(self, now=None):
        """A real client sends at most one body state record per 100 ms."""
        return (self.clock() if now is None else now) - getattr(self, "rec_t", -99.0) >= 0.1

    def live(self, late=False):
        """The round is in play (GameState phase 3; before the first phase arrives, assume so).
        Nothing hostile happens in the lobby (1), loading (2), round over (4) or match over
        (6, 7): live, bots kept killing each other while the room loaded the next game. With
        late=True also not in the first LATE_HIT_S after a round reset, where a Hit or blast
        still in flight from the round before would land on the fresh soldier."""
        if getattr(self, "phase", 3) != 3:
            return False
        return not late or self.clock() - getattr(self, "reset_t", -99.0) >= LATE_HIT_S

    def take_hit(self, hit):
        """Only the victim's owner applies a Hit (FUN_088f8bd0), so this is the authority for our
        health (runner/health.py): the part nibble picks the part, the Hit takes damage byte x 7
        points off it (head 7, torso 140, limbs 21), a limb's excess carries to the torso, no
        armor in multiplayer; head or torso at zero kills."""
        if not self.alive:
            return
        if not self.live(late=True):
            self.link.note("hit from %d ignored (phase %s, %.1f s after the reset)" % (
                hit.shooter, getattr(self, "phase", None), self.clock() - getattr(self, "reset_t", -99.0)))
            return
        if FF.spared(self, hit.shooter):               # FTB227: friendly fire off
            self.link.note("hit from team mate %d spared (friendly fire off)" % hit.shooter)
            return
        part = hit.part & 0x0F
        shooter = self.remotes.get(hit.shooter)
        if shooter is not None:
            shooter.hit_us_t = self.clock()       # a player who just shot us is seen (muzzle flash)
            shooter.hit_pos = (shooter.x, shooter.y, shooter.z)   # where he was: we turn there, not after him
        pos = self.vec(shooter.x, shooter.y, shooter.z) if shooter else None
        self.events.append(Event(EventKind.DAMAGE_TAKEN, self.now(), pos, hit.shooter))
        self.demo.on_hit(self.clock())
        self.last_hit = (hit.shooter, hit.weapon, part)
        self.last_hit_t = self.clock()
        self.medkit.cancel()                      # FTB401: a hit stops a medkit use
        self.body.hit(part, hit.damage)
        self.health = self.body.fraction
        if not self.body.alive:
            self.die(hit.shooter, weapon=hit.weapon, part=self.body.lethal_part(), source=pos)
            return
        extra = []
        if self.clock() - getattr(self, "last_flinch", 0.0) >= 1.0 and self.record_free():    # about once a second
            self.last_flinch = self.clock()
            extra.append((36, self.action(25, hit_reaction(part, self.stance, self.rng))))
        self.send_health(extra)
        self.say("hit by %d (part %d), health %.2f" % (hit.shooter, part, self.health))
        self.voice.damaged(self.clock(), self.health, mates_near=self.mates_near(),
                           friendly=bool(shooter is not None and shooter.team_mask and not self.enemy(shooter)))

    def die(self, killer, weapon=None, part=3, explosive=False, source=None):
        """Every cause of death lands here. The soldier stops at once; the death message goes out
        0.15-0.3 s later (a real client takes a frame or more; a bot answering within 10 ms let
        the host see the death before the killer's Hit)."""
        if not self.alive:
            return
        seal = self.obj_base + 2
        self.alive = False
        self.voice.died(self.clock(), weapon_class="explosive" if explosive else "")
        if DEMOLITION_GOALS or DEMOLITION_BRAIN:
            for o in self.demo.on_death(self.pos, self.clock()):  # a carrier drops the bomb
                self.link.send_host([o.data])
        self.health = 0.0
        self.death_t = self.clock()
        self.down_t0 = self.death_t                  # death_t is cleared when the death has gone out
        self.respawn_spot = None                     # FTB226: where a Classic room's timer brings us back
        self.plan_settle(explosive, source)
        self.plan_sink()
        if not BSW.on("dying_motion"):
            self.link.send_unreliable(build_field_update(0, seal, [(18, 0), (19, 0), (20, 0)]))
        # FTB269 (switch dying_motion): the sticks are released with the death message, not here.
        # Smoothness card line (test rig, aa36239): a real victim's death follows the Hit in
        # 0.066 s while still moving; ours stood still for the 0.15-0.3 s FTB038 order delay
        # (player report: bot-on-bot victims stand frozen before they fall).
        self.death_msg_due = self.clock() + self.death_delay(killer)
        self.death_killer = killer
        kr = self.remotes.get(killer)
        self.death_friendly = bool(kr is not None and killer != seal and kr.team_mask and not self.enemy(kr))
        self.request_due = self.death_t + self.reviver.rng.uniform(*RV.REQUEST_FIRST)     # FTB202
        self.requests = 0
        self.death_weapon = KILL_EXPLOSION if weapon is None and explosive else (weapon if weapon is not None else 0xFF)
        self.death_part = 0 if part == 0 else 3
        self.death_stance = self.stance
        self.death_explosive = explosive
        # a grenade or launcher in the hands dies with us: no "back to the gun" after the death
        # message (state_watch caught field 8 = the rifle again 0.2 s after a death)
        for t in (self.thrower, self.smoker, self.flasher, self.launcher):
            t.abort()
        self.held = None
        self.death_source = source
        self.score.death()
        self.move = Vec3()
        self.events.append(Event(EventKind.KILLED, self.now(), None, killer))
        self.say("killed by %d" % killer)
        if BSW.on("respawn_grudge"):
            GRUDGE.on_death(self, killer, self.clock())     # FTB468: back after him in Classic rooms
        if BSW.on("camper_answer"):
            CAMP.seen_kill(self, killer, self.clock())    # FTB330: dropped by a camper ourselves
        KITS.after_death(self)                           # FTB333: maybe another kit, as with R while dead

    def death_delay(self, killer):
        """Seconds from the killing Hit to the death message. Between bots 0.15-0.3 s (FTB038: a
        death within 10 ms of the killer's Hit, from another sender, reached the host first).
        FTB263 (switch host_kill_now): the room host's own player (objects under 100) fired that
        Hit on his own screen, so nothing can arrive out of order; the death goes out within a
        frame, as a real victim's does, and the soldier no longer stands frozen before it falls."""
        if BSW.on("host_kill_now") and isinstance(killer, int) and 0 <= killer < C.BLOCK_SIZE:
            return self.rng.uniform(*HOST_KILL_DELAY)
        return self.rng.uniform(0.15, 0.3)

    def send_death(self):
        """The death as the game reads it (single-player mining, FUN_089e5350 / FUN_08a71ee0):
        lethal part at 0 (head for a head kill, else torso), the kill weapon (field 31) written
        before the killer (field 10), then the action record [11, death animation index]; for
        explosive deaths [15, ...] (thrown by the blast) first, as the captured grenade death."""
        seal = self.obj_base + 2
        self.body.zero()
        self.rec.reset()
        # one FieldUpdate in the receiver's order: health, net life, weapon then killer (the
        # kill feed line prints when both are valid; once), empty hands, fire mode 0, dead flag,
        # sticks released (reliable: receivers move a soldier from its sticks between position
        # sends, so a lost unreliable stick release made bodies slide), then the scoreboard
        fields = [(24, 0)] + [(25 + i, 0) for i in range(5)] + [
            (30, 2), (31, self.death_weapon & 0xFF), (10, self.death_killer & 0xFFFF),
            (8, SW.NOTHING), (32, 0), (6, SW.DEAD_FLAG), (18, 0), (19, 0), (20, 0)] + self.score.fields()
        self.link.send_reliable([build_field_update(0, seal, fields)])
        index = death_index(self.death_part, self.death_stance, self.rng)
        if not self.record_free():
            # a flinch went out under 100 ms ago: the death record waits its turn
            self.death_anim_due = (self.rec_t + 0.1, index, self.death_explosive)
            self.death_msg_due = None
            return
        self.send_death_record(index, self.death_explosive)
        self.death_msg_due = None

    def send_death_record(self, index, explosive):
        seal = self.obj_base + 2
        if explosive:
            # thrown by the blast first; [11] only after a gap (a pending 15 accepts nothing)
            me = self.vec(*self.pos) if self.pos is not None else None
            src = self.death_source if self.death_source is not None and me is not None else me
            arg = SW.knockdown_arg(me, self.yaw, src) if me is not None else 74
            self.link.send_reliable([build_field_update(0, seal, [(36, self.action(SW.KNOCKDOWN, arg))])])
            self.death_anim_due = (self.clock() + SW.KNOCKDOWN_GAP, self.rng.choice(SW.BLAST_DEATH_CODES), False)
        else:
            self.link.send_reliable([build_field_update(0, seal, [(36, self.action(SW.DEAD, index))])])
            self.death_anim_due = None
            self.link.note("death sent: killer %d weapon %d part %d stance %s anim %d%s" % (
                self.death_killer, self.death_weapon, self.death_part, self.death_stance, index,
                " (blast)" if self.death_explosive else ""))

    def new_round(self, why):
        """Every round-start signal lands here; several arrive for one round, so only the first
        within 10 s respawns the bot."""
        now = self.clock()
        if now - getattr(self, "reset_t", -99.0) < 10.0:
            return
        self.reset_t = now
        self.round_t0 = now
        if getattr(self, "dance", None) is not None:
            self.dance.reset()
        if getattr(self, "laps", None) is not None:
            self.laps.reset()                        # FTB491
        self.demo.new_round(now)
        self.reviver.new_round()
        GRUDGE.new_round(self)                   # FTB468
        self.heal_due = None
        self.link.note("new round (%s)" % why)
        self.round_reset()

    def introduce(self, mac):
        """A new peer link: Persona and Blather, plus our soldier as it is now (and dead if dead)."""
        super().introduce(mac)
        if self.spawned and self.pos is not None:
            seal = self.obj_base + 2
            # net life as the others have it: 2 while dying, 3 once DEAD_TO_SPECTATE has passed (the
            # death_t is cleared when 3 goes out); a newcomer kept 2 (rig run-20261117-105302)
            life = 3 if (not self.alive and self.death_t is None and BSW.on("dead_intro")) else 2
            dead = [(6, SW.DEAD_FLAG), (8, SW.NOTHING), (24, 0), (25, 0), (30, life), (32, 0)]
            # FTB249 (switch dead_intro): a dead bot's soldier goes to a newcomer dead in the object
            # itself. It went live (life 1 at the death spot) with the dead fields a moment after,
            # so a joiner saw it standing: rig card run-20261117-082044, 7 joiner views
            whole = dict(dead) if (not self.alive and BSW.on("dead_intro")) else None
            msgs = [C.seal_object(self.client, seal, self.pos, self.team_mask, loadout=self.loadout_bytes, look=self.look_bytes, stats=self.score.fields(), shots=getattr(self, "shots", 0) or 0,
                                  heading=coords.yaw_to_heading(self.yaw), action=self.item,
                                  posture=self.mode, weapon_state=self.rec.make(SW.STANCE_STATE[self.stance]), fields=whole)]
            if not self.alive:
                msgs.append(build_field_update(0, seal, dead))
            self.link.send_to(mac, msgs)

    def new_life(self, spawn):
        """Everything that belongs to one life, rebuilt from scratch."""
        now = self.clock()
        if getattr(self, "death_msg_due", None) is not None:
            self.send_death()                    # a death still pending goes out first
        self.pos = spawn
        self.map_wait = False                    # FTB367: on the new map now
        self.life_t0 = now                       # FTB332: no link stall in a life's first seconds
        self.alive, self.health, self.death_t = True, 1.0, None
        self.medkit.refill(getattr(self.ident, "loadout", None))   # FTB401: a full kit each life
        self.kit_out = False
        self.launch_life = 0                     # launcher rounds this life (LAUNCH_PER_LIFE)
        self.body.reset()
        self.last_hit = None
        self.stance, self.stance_t = "stand", -99.0
        self.yaw = coords.heading_to_yaw(self.spawn_field11())
        self.target_yaw = self.yaw
        self.pitch = 0.0
        self.stick = (0, 0)
        self.move = Vec3()
        self.sent = {"stance": "stand"}
        self.last = {}
        self.last_int = now
        if getattr(self, "slot", "primary") != "primary":
            self.use_gun("primary", now, send=False)
        for g in getattr(self, "guns", {}).values():
            g[3].reset()
        self.mag = self.trigger.mag
        self.wants_fire = False
        self.fire_t = -99.0
        self.spotted = None
        self.raised = False
        self.pending_shot = False
        self.next_brain = now
        self.death_anim_due = None
        self.rec.reset()
        for r in self.remotes.values():
            r.seen_t = -99.0
            r.hit_us_t = -99.0
        self.routes.new_life()

    def round_reset(self):
        if self.match_t0 is None or self.obj_base is None:
            return
        spawn = self.pick_spawn()
        self.score.new_round()
        KITS.at_spawn(self)                     # FTB333: a kit picked while dead goes on now
        self.ghillie_cap()                      # FTB371
        self.send_spawn(spawn)
        self.say("round reset: respawned at (%.1f, %.1f, %.1f)" % spawn)
        self.voice.round_start(self.clock())

    def send_spawn(self, spawn, place=True):
        """A new life at spawn, on the wire as a real client's respawn: the round reset (the
        reset fields with the position, then the full soldier), or with place=False the Respawn
        Timer of a Classic room (FTB226: the reset fields alone, the soldier is on its spawn)."""
        self.new_life(spawn)
        seal = self.obj_base + 2
        self.link.send_reliable([respawn_fields(seal, spawn, self.team_mask, item=self.item, mode=self.mode,
                                                record=self.rec.spawn(),
                                                stats=self.score.fields(), flags=0, place=place,
                                                heading=self.spawn_field11())])
        if not place:
            self.sent[0], self.sent[1], self.sent[2] = spawn
            self.events.append(Event(EventKind.SPAWNED, self.now(), self.vec(*spawn)))
            return
        # and the whole soldier as one full update (DME ObjectUpdate on our existing object):
        # live, the host kept a respawned bot where it had put it and ignored our positions
        self.link.send_reliable([C.seal_object(self.client, seal, spawn, self.team_mask, loadout=self.loadout_bytes, look=self.look_bytes, stats=self.score.fields(), shots=getattr(self, "shots", 0) or 0,
                                               posture=self.mode, weapon_state=SW.SPAWN_RECORD, heading=self.spawn_field11())])
        self.last["pos"] = self.clock() + 0.2      # real client: actual y follows about 0.25 s later
        self.events.append(Event(EventKind.SPAWNED, self.now(), self.vec(*spawn)))

    # -- spawn / match ------------------------------------------------------------
    def pick_spawn(self):
        try:
            key = MAPS.NAV_KEYS.get(self.match.current().mode, "DEM")
            spots = self.nav.spawns(key, side=0 if self.team_mask == 0x40000001 else 1)
            s = self.rng.choice(spots)
            if BSW.on("base_spawns") and key not in SCATTER_MODES and s.get("group", 0) != 0:
                s = base_spawn(spots, s)
            own = getattr(self, "spawn_rng", None)
            if own is not None and BSW.on("spawn_spread") and BSW.on("base_spawns") and key not in SCATTER_MODES:
                s = free_spawn(spots, s, self.spawn_taken(), own, bars=getattr(self.nav, "map_id", None),
                               widest=BSW.on("spawn_widest"))
                for q in getattr(self, "next_spots", None) or ():
                    d = math.hypot(s["x"] - q[0], s["z"] - q[2])
                    if d < SPAWN_GAP:
                        self.link.note("next_spawn: no base record clear of the player's next spot (%.0f, %.0f): %.1f units" % (q[0], q[2], d))
                if getattr(self, "next_spots", None):
                    self.link.note("next_spawn: kept off the player's next spot(s) %s" % ", ".join(
                        "(%.0f, %.0f)" % (q[0], q[2]) for q in self.next_spots))
            self.spawn_heading = facing_heading(s["facing"]) if BSW.on("spawn_facing") and "facing" in s else None
            return (s["x"], s["y"], s["z"])
        except Exception:
            self.spawn_heading = None
            return C.MERC_SPAWN

    def spawn_field11(self):
        """Field 11 of the reset for the spawn picked last: the record's own facing (FTB229),
        else the one value of the first capture."""
        h = getattr(self, "spawn_heading", None)
        return SPAWN_HEADING if h is None else h

    def note_host_spot(self, p):
        """FTB251: the host's soldier is put by its own game on a spawn of its base: the same one
        every round start and the same one at every Classic respawn. Where it was put (its first
        full update, a reset) is kept per map, so no bot takes that spot before the host's reset
        of the round reaches it (it came 0.1 s after a bot's own on the rig). A Classic respawn
        puts the waiting soldier on its spawn with field 6 = WAITING_FLAGS."""
        spots = self.__dict__.setdefault("host_spots", {}).setdefault(getattr(getattr(self, "nav", None), "map_id", None), [])
        if all((p[0] - q[0]) ** 2 + (p[2] - q[2]) ** 2 > 1.0 for q in spots):
            spots.append(p)
            del spots[:-4]

    def spawn_taken(self):
        """Where soldiers stand or are about to: every soldier this bot sees, and the bots of
        this process in the same match as they are this instant (their own updates reach this
        bot a moment later)."""
        taken = [(r.x, r.y, r.z) for r in getattr(self, "remotes", {}).values() if r.seen]
        if BSW.on("host_spots"):
            taken += list(getattr(self, "spawn_hint", None) or ())
            seen = getattr(self, "host_spots", {}).get(getattr(getattr(self, "nav", None), "map_id", None), [])
            nxt = NEXT.spots(BOTS, getattr(getattr(self, "nav", None), "map_id", None))   # FTB368: where his game puts him next
            # with his spawn moving (FTB364) his old spots say nothing about the next one and only
            # crowd the base (rig run-20261118-195302: no record left clear, the closest-to-free
            # pick put a bot 10.4 units from him): his next spots and the latest one seen
            taken += (nxt + seen[-1:]) if nxt else seen
            self.next_spots = nxt
        for ref in _match_mates.get(getattr(getattr(self, "link", None), "peer", None), ()):
            b = ref()
            if b is None or b is self or b.match_t0 is None or b.clock is not self.clock \
                    or getattr(b.nav, "map_id", None) != getattr(self.nav, "map_id", None):
                continue
            taken.append(b.pos)
            if getattr(b, "respawn_spot", None) is not None:
                taken.append(b.respawn_spot)
        return taken

    def ghillie_cap(self):
        """FTB371 (switch look_mix): no more than looks.GHILLIE_CAP ghillie suits on one team of a
        match; a bot that would be the next one spawns in an outfit instead (player, 2026-11-18:
        two or three per team took away from seeing everyone's gear)."""
        if not BSW.on("look_mix") or not looks.is_ghillie(self.look_bytes):
            return
        n = sum(1 for b in match_mates(self) if b is not self and getattr(b, "spawned", False)
                and b.team_mask == self.team_mask and looks.is_ghillie(getattr(b, "look_bytes", b"")))
        if n < looks.GHILLIE_CAP:
            return
        self.look_bytes = looks.without_ghillie(self.team_mask, random.Random("%s:no-ghillie" % self.ident.name),
                                                getattr(self.ident, "appearance", None))
        self.type_loadout()
        self.link.note("look: ghillie cap (%d on the team), now type %d" % (n, struct.unpack("<9H", self.look_bytes)[0]))

    def type_loadout(self):
        """FTB256 (switch type_in_loadout): field 34 names the look's character type, so a
        respawn keeps the type's voice and gear (a female bot's hurt cries were male after her
        first death: player report, 2026-11-17). Call again after the look or team changes."""
        if BSW.on("type_in_loadout"):
            self.loadout_bytes = kit.with_type(self.loadout_bytes, self.look_bytes)

    def spawn(self):
        seal = self.obj_base + 2
        if not getattr(self, "batch_noted", False):
            self.batch_noted = True
            self.link.note(BSW.summary())         # ties this bot's log to a package batch
        self.pos = self.pick_spawn()
        self.map_wait = False                    # FTB367
        KITS.at_spawn(self)                     # FTB333: a kit picked while dead goes on now
        self.link.send_reliable([C.client_update(self.client, 0x2F, seal, start=self.obj_base)])
        self.demo.set_seal(seal)
        self.link.send_reliable([C.seal_object(self.client, seal, self.pos, self.team_mask, loadout=self.loadout_bytes, look=self.look_bytes, stats=self.score.fields(), shots=getattr(self, "shots", 0) or 0,
                                               action=self.item, posture=self.mode, weapon_state=self.rec.spawn(), heading=self.spawn_field11())])
        self.spawned = True
        self.match_t0 = self.clock()
        self.brain_t0 = brain_start(self, getattr(self.link, "peer", None))   # one brain clock per match (FTB219)
        self.reset_t = self.match_t0        # the round-start signals that come with our spawn are not a new round
        self.yaw = coords.heading_to_yaw(self.spawn_field11())
        self.target_yaw = self.yaw
        self.set_state("match")
        self.events.append(Event(EventKind.SPAWNED, self.now(), self.vec(*self.pos)))
        self.say("spawned soldier %d at (%.1f, %.1f, %.1f), %s with %s" % (
            seal, self.pos[0], self.pos[1], self.pos[2], self.ident.persona.key, self.ident.loadout.primary))
        self.voice.round_start(self.clock())

    def now(self):
        t = self.clock()
        if not self.match_t0:
            return 0.0
        t0 = getattr(self, "brain_t0", None)
        return t - (self.match_t0 if t0 is None else t0)

    def vec(self, x, y, z):
        return coords.to_brain(x, y, z, Vec3)

    def walk(self, now):
        """Called every main-loop pass while in the match. The brain decides at 10 Hz; the body
        (pad model) integrates every pass so positions on the wire follow the sticks exactly."""
        if not self.alive and getattr(self, "death_msg_due", None) is not None and now >= self.death_msg_due:
            self.send_death()
        due = getattr(self, "death_anim_due", None)
        if not self.alive and due is not None and now >= due[0] and self.record_free(now):
            self.death_anim_due = None
            self.send_death_record(due[1], due[2])
        if not self.alive and getattr(self, "settle", None) is not None:
            self.settle_step(now)
        if not self.alive and getattr(self, "sink", None) is not None:
            self.sink_step(now)
        if self.death_t and now - self.death_t > DEAD_TO_SPECTATE and not self.alive:
            self.link.send_reliable([build_field_update(0, self.obj_base + 2, [(30, 3)])])
            self.death_t = None
        if not self.alive:
            self.timed_respawn(now)              # FTB226: a Classic room's Respawn Timer
        self.count_time(now)
        t_walk = time.perf_counter()
        self.walk_inner(now)
        ms = (time.perf_counter() - t_walk) * 1000.0
        lst = self.__dict__.setdefault("tick_ms", [])
        lst.append(ms)
        if len(lst) > 2000:
            del lst[:1000]

    def walk_inner(self, now):
        # FTB367 (switch map_wait): a map loaded and no spawn on it yet. The body is still where the
        # last map left it, so every goal on the new map was unreachable and the fail-safe ran to
        # stage 4 every 3.5 s (rig 3, run-20261118-190255, Tripwire -> Market Day). No brain and
        # no moves until the spawn; the state still goes out as before.
        waiting = getattr(self, "map_wait", False) and BSW.on("map_wait")
        if not waiting and now >= self.next_brain:
            self.next_brain = max(self.next_brain + TICK, now - TICK)
            try:
                self.brain.fight_target = getattr(self, "spotted", None)   # FTB536 one_target
                self.intent = self.brain.tick(self.snapshot())
                if BSW.on("test_patrol"):           # FTB372: rig tests only
                    from runner import test_patrol
                    pi = test_patrol.intent(self, getattr(self.nav, "map_id", None)) if self.alive else None
                    if pi is not None:
                        self.intent = pi
                if self.alive:
                    self.voice.teammates(now, self.mates_near(), contact=getattr(self, "spotted", None) is not None)
                    if BSW.on("voice_calls"):       # FTB435: radio calls at the moments players used them
                        from runner import voice_calls
                        voice_calls.calls_for(self).tick(self, now)
                self.events = []
                if self.alive:
                    self.decide(self.intent, now)
                self.fault_streak = 0
            except Exception as e:                   # a brain fault never takes the bot out of the room
                self.brain_fault(e)
        self.thrower.tick(now)
        if BSW.on("nade_rush"):
            PNADE.rush_tick(self, now)            # FTB467: in after a push's frag
        if BSW.on("respawn_grudge"):
            GRUDGE.tick(self, now)               # FTB468: a respawned bot heads back after its killer
        self.smoker.tick(now)
        self.flasher.tick(now)
        self.launcher.tick(now)
        if self.alive and getattr(self, "intent", None) is not None:
            if waiting:
                self.stick, self.move, self.wants_fire, self.stuck_mark = (0, 0), Vec3(), False, None
            else:
                try:
                    self.act(now)
                except Exception as e:
                    self.brain_fault(e)
            self.send_state(now)
        if self.obj_base is not None and not self.alive and self.spawned and self.pos is not None:
            self.request_tick(now)                   # FTB202: a downed bot asks for a revive
        if self.obj_base is not None:
            # voice only while alive and the round is on (VoiceBox); typed chat while dead or
            # between rounds; the dead send no voice (death cancels everything)
            for out in self.voice.tick(now, self.obj_base + 2, alive=self.alive, live=getattr(self, "phase", 3) == 3):
                self.link.send_reliable([build_dme(2, out.app, out.payload)], bflags=4)
                self.link.note(out.desc)

    def tick(self):
        super().tick()
        now = time.time()
        if now >= self.tag_check:
            # FTB385 (switch tag_full_color): the player's game draws tags without its own "[" while
            # the plugin host holds that change (logs/plugin/tag-format.json); then the tag brings it
            self.tag_check = now + 2.0
            self.tag_open = BSW.on("tag_full_color") and TAGF.patched(BOTS, now)
        # FTB352 frames: in the match always; in the lobby too with FTB386 (switch lobby_name_anim:
        # walk() runs only in the match, so a name stood still on its first frame in the lobby)
        anim = self.name_style is not None and self.name_style.animated
        moving = anim and (self.state == "match" or BSW.on("lobby_name_anim"))
        self.name_tick(now if moving else 0.0)

    def name_frame(self, t):
        name, tag = self.name_style.frame(t) if self.name_style is not None else self.name_plain
        if self.tag_open and tag:
            tag = name_colors.open_tag(tag)
        return name, tag

    def name_tick(self, now):
        """FTB352: the name / tag on the wire follows its frame (an animation, or a "[" that comes
        or goes with FTB385): one reliable Persona update per change; before we have a Persona
        (no object block yet) the fields just change, and the Persona goes out with them."""
        frame = self.name_frame(now)
        if frame != self.name_sent:
            if self.obj_base is not None and self.state in ("lobby", "ready", "match"):
                changed = {k: v for k, v, old in zip(("name", "clan"), frame, self.name_sent or (None, None)) if v != old}
                self.link.send_reliable([C.persona_fields(self.obj_base, **changed)])
            self.wire_name, self.clan = self.name_sent = frame

    def act(self, now):
        """Movement, objective, grenades and the trigger for this pass (walk() guards it)."""
        if True:
            self.integrate(now)
            if DEMOLITION_GOALS or DEMOLITION_BRAIN:
                self.objective_sends(now)
            self.revive_tick(now)
            PRO.tick(self, now, match_mates(self))      # FTB350: one pro on the human's other side
            if not ((DEMOLITION_GOALS or DEMOLITION_BRAIN) and self.demo.last_goal.busy) and self.live():
                self.maybe_throw(now)
                self.maybe_utility(now)
                self.maybe_launch(now)
                self.maybe_switch(now)
            fired = False
            panic = SLIPS.tick(self, now, self.aim_distance())     # FTB427: a panic spray holds the trigger
            panic = NERVE.tick(self, now) or panic                  # FTB436: a short wild spray when hit
            GUNHAND.quick_scope(self, now)                          # FTB432: a sniper up close scopes in first
            if self.held is None and now >= self.switch_until and self.live() and self.sight_to_fire(now) and \
                    self.stance_shown() and \
                    self.trigger.want_shot(now, self.wants_fire or panic, self.aim_distance()):
                self.shoot(now, self.last_intent)
                fired = True
            if getattr(self, "spotted", None) is not None and self.alive:
                self.count_gap(now, fired)
            self.mag = self.trigger.mag

    def brain_fault(self, e):
        """A fault in the brain or the movement code: logged once per distinct place (with a
        count), the bot holds still this pass and keeps sending; the same fault three passes in
        a row rebuilds the brain as on a respawn. Live (run-20261116-090656) one fault repeated
        every tick took six bots out of the room."""
        tb = traceback.extract_tb(e.__traceback__)
        where = "%s:%d" % (tb[-1].filename.replace("\\", "/").split("/")[-1], tb[-1].lineno) if tb else "?"
        key = "%s at %s" % (type(e).__name__, where)
        faults = self.__dict__.setdefault("faults", {})
        faults[key] = faults.get(key, 0) + 1
        n = faults[key]
        if n == 1 or n % 100 == 0:
            self.link.note("brain fault %s: %s (%d so far)" % (key, str(e)[:120], n))
        self.stick = (0, 0)
        self.move = Vec3()
        self.wants_fire = False
        self.fault_streak = getattr(self, "fault_streak", 0) + 1
        if self.fault_streak >= 3:
            self.fault_streak = 0
            try:
                self.brain = self.ident.make_brain(self.routes, self.catalog)
                self.link.note("brain rebuilt after repeated faults (%s)" % key)
            except Exception:
                pass

    def forget_the_field(self, why):
        """Nothing seen on the old map survives into the new one (or into the next game): other
        soldiers count as unknown until they send their own state again, and our heard events,
        targets, grenades in flight and a settling body are dropped."""
        for r in self.remotes.values():
            r.life = 0                               # not alive, not dead: unknown until it reports
            r.seen_t = -99.0
            r.hit_us_t = -99.0
        self.events = []
        self.spotted = None
        self.settle = None
        self.grenades = {}
        self.intent = None
        self.link.note("forgot every soldier position (%s)" % why)

    # -- grenades -------------------------------------------------------------------
    def maybe_throw(self, now):
        """Throw a frag at an enemy seen in the last 4 s 8-35 m away when he is behind cover or
        two enemies stand within 5 m of each other; never near a teammate or ourselves; by
        persona (nade_love), with a cooldown, limited by the loadout."""
        t = self.thrower
        if t.busy or t.count <= 0 or now < t.next_ok or self.pos is None or now < getattr(self, "throw_check", 0.0):
            return
        self.throw_check = now + 0.25
        if BSW.on("camper_answer") and CAMP.maybe_nade(self, now):
            return                               # FTB330: a frag at a marked camper's spot
        if BSW.on("push_nades") and PNADE.maybe(self, now):
            return                               # FTB407: a cooked frag where a man went out of sight, before the push
        love = getattr(self.ident.persona, "nade_love", 0.3)
        me = self.vec(*self.pos)
        enemies = [r for r in self.remotes.values() if r.life == 1 and self.enemy(r)
                   and now - getattr(r, "seen_t", -99.0) < 4.0]
        mates = [r for r in self.remotes.values() if r.life == 1 and not self.enemy(r) and r.team_mask]
        for r in enemies:
            p = self.vec(r.x, r.y, r.z)
            d = me.dist(p)
            if not 8.0 <= d <= 35.0:
                continue
            hidden = now - getattr(r, "seen_t", -99.0) > 0.5
            cluster = sum(1 for o in enemies if o is not r and p.dist(self.vec(o.x, o.y, o.z)) < 5.0)
            if not (hidden or cluster):
                continue
            if any(p.dist(self.vec(m.x, m.y, m.z)) < 8.0 for m in mates):
                continue
            if self.rng.random() > love * (0.5 + 0.5 * cluster) * 0.6:
                continue
            # tryhards and rushers often cook a frag so it bursts on arrival, others now and then
            key = getattr(self.ident.persona, "key", "")
            cooks = self.rng.random() < (0.6 if key in ("tryhard", "rusher") else 0.15)
            cook = self.rng.uniform(0.6, 1.4) if cooks else 0.0
            aim, slip = MIS.bad_throw(self, self.rng, getattr(getattr(self.ident, "skill", None), "mistake_rate", 0.0),
                                      self.pos, (r.x, r.y, r.z), [(m.x, m.y, m.z) for m in mates])   # FTB334
            if t.start(now, aim, lob=hidden, cook=cook):
                self.link.note("grenade: throwing at soldier %d %.1f m away (%s)%s" % (
                    r.obj, d, "behind cover" if hidden else "cluster", ", a bad throw (%s)" % slip if slip else ""))
            return

    def mask_paths(self):
        """mesh_paths: the runner's nav and the brain's nav lose the cells the mesh fills."""
        FLOORS.apply_bot(self)                       # mesh_floors: ground under arches and decks
        RUNS.apply_bot(self)                         # mesh_runs (FTB231): no plan up a wall the grid calls a steep run
        SLIDES.apply_bot(self)                       # slide_ledges: marked ledges that are slides, down only
        SEAMS.apply_bot(self)                        # wide_seams: joins between grids at full width
        LINKS.apply_bot(self)                        # link_climbs (FTB230): hand-made links (a window)
        WALLS.apply_bot(self)                        # wall_cuts (FTB233): no plan through a wall
        STALLS.apply_bot(self)                       # closed_stalls (FTB236): no cells inside a closed tent
        TENTS.apply_bot(self)                        # closed_tents (FTB237): no cells inside any base's tent
        FILL.apply_bot(self)                         # fill_cells (FTB306): floor the body walks that the grid has wrong or not at all
        SEALED.apply_bot(self)                       # sealed_rooms (FTB301): no cells in rooms the body never walks into
        if not BSW.on("mesh_paths"):
            return
        mesh = getattr(self.world, "mesh", None)
        brain_nav = getattr(getattr(getattr(self.world, "world", None), "_m", None), "nav", None)
        for nv in {id(x): x for x in (self.nav, brain_nav) if x is not None}.values():
            try:
                LEVELS.register_nav(nv)
                LEVELS.mask_mesh_blocked(nv, mesh)
            except Exception as e:                   # never let the map data stop a bot
                self.link.note("mesh_paths: %s" % e)
        rep = LEVELS.MASK_REPORT.get(getattr(self.nav, "map_id", None))
        if rep:
            self.link.note("mesh_paths: %d cells masked, %d restored, %d spawn/objective pairs cut before the restore; "
                           "%d edges cut; two-way body: %d given back, %d in small pieces out, rule %s" % (
                rep["masked"], rep["restored"], rep["cut_pairs"], rep.get("edges_cut", 0),
                rep.get("two_way_given", 0), rep.get("pieces_removed", 0), rep.get("two_way_rule", "off")))

    def path_left(self):
        """Path length still to go to the brain's travel goal (m), or None without one."""
        nav = getattr(self.brain, "nav", None)
        if nav is None or getattr(nav, "goal", None) is None or self.pos is None:
            return None
        try:
            return nav.remaining(self.vec(*self.pos)) if nav.has_path() else None
        except Exception:
            return None

    def path_progress(self, now):
        """goal_progress (FTB158; run 1 bot-03 slid to and fro along a wall in front of a guard
        spot behind it, always moving, never "stuck"): the way left along the path has dropped by
        WATCH_M since the episode began. A re-plan that made the path longer restarts the count
        once per episode (a second one does not, so re-plans cannot hide a loop). No path: any
        movement counts, as before."""
        left0, restarted = getattr(self, "left_mark", (None, False))
        left = self.path_left()
        if left is None or left0 is None:
            return True
        if left > left0 + WATCH_M and not restarted:
            self.left_mark = (left, True)
            return False
        return left <= left0 - WATCH_M

    def wants_to_move(self, now=None):
        """The brain asks for a move the sticks would really push (over the dead zone), and no
        short yield to the group is on (FTB151: sub-dead-zone drifts in holds and yields held
        under 2 s fired fail-safe stage 1 four times a bot-minute on run 142331)."""
        it = getattr(self, "last_intent", None)
        mv = getattr(it, "move", None)
        if mv is None or math.hypot(mv.x, mv.y) <= STICK_DEADZONE:
            return False
        return now is None or now >= getattr(self, "yield_until", -1.0)

    def yields(self, now):
        """Three or more of a team inside one grenade radius while moving: the bot with the
        highest id among them waits 1-2 s so the group strings out (not in a fight)."""
        if now < getattr(self, "yield_until", -1.0):
            return True
        if now < getattr(self, "yield_check", 0.0):
            return False
        self.yield_check = now + 0.5
        me = self.vec(*self.pos)
        mine = self.obj_base + 2
        close = [r.obj for r in self.remotes.values() if r.life == 1 and not self.enemy(r) and r.team_mask
                 and me.dist(self.vec(r.x, r.y, r.z)) < 7.0]
        if len(close) >= 2 and mine > max(close):
            if BSW.on("unfreeze"):
                # one short wait, then YIELD_REST_S of walking on (spacing_side steps it around
                # the group); run 1: the wait re-fired every 0.5 s and froze the bot for good
                self.yield_until = now + YIELD_S
                self.yield_check = self.yield_until + YIELD_REST_S
            else:
                self.yield_until = now + self.rng.uniform(1.0, 2.0)
            self.stat("yields")
            return True
        return False

    def spacing_side(self, face_yaw):
        """Moving with a teammate within 3 m: drift sideways away from him (no conga lines)."""
        me = self.vec(*self.pos)
        for r in self.remotes.values():
            if r.life != 1 or self.enemy(r) or not r.team_mask:
                continue
            p = self.vec(r.x, r.y, r.z)
            if math.hypot(p.x - me.x, p.y - me.y) < 3.0:
                ax, ay = me.x - p.x, me.y - p.y
                r_left = ay * math.cos(face_yaw) - ax * math.sin(face_yaw)
                return 127 if r_left > 0 else -127
        return 0

    def dodge_sticks(self, now, face_yaw):
        """A live enemy grenade within 8 m: after a reaction delay (persona and skill), run out of
        its radius while still facing the fight (sticks in the bot's own frame). None otherwise."""
        if self.pos is None:
            return None
        me = self.vec(*self.pos)
        worst = None
        for obj, g in self.grenades.items():
            if g.get("done") or g.get("state", 1) >= 2 or g.get("pos") is None:
                continue
            thrower = self.remotes.get(g.get("thrower"))
            if thrower is not None and not self.enemy(thrower) and g.get("thrower") != self.obj_base + 2:
                continue
            p = self.vec(*g["pos"])
            d = math.hypot(p.x - me.x, p.y - me.y)
            if d < 8.0 and (worst is None or d < worst[0]):
                worst = (d, p, obj)
        if worst is None:
            self.dodge_seen = None
            return None
        d, p, obj = worst
        if getattr(self, "dodge_seen", None) is None or self.dodge_seen[0] != obj:
            level = getattr(getattr(self.ident, "skill", None), "level", 0.45)
            self.dodge_seen = (obj, now + self.rng.uniform(0.25, 0.8) * (1.3 - 0.6 * level))
            self.link.note("grenade %d landed %.1f m away" % (obj, d))
        if now < self.dodge_seen[1]:
            return None
        ax, ay = me.x - p.x, me.y - p.y
        n = math.hypot(ax, ay) or 1.0
        ax, ay = ax / n, ay / n
        fx, fy = math.cos(face_yaw), math.sin(face_yaw)
        f = ax * fx + ay * fy
        r = ay * fx - ax * fy                  # toward the left is positive (field 20)
        self.stat("grenade_dodges")
        return (127 if f > 0.35 else (-127 if f < -0.35 else 0), 127 if r > 0.35 else (-127 if r < -0.35 else 0))

    def mission_changed(self, old, new, source):
        """The host runs another mission than the one loaded: reload nav, sight, routes, brain
        and objectives for it (between rounds; the round reset follows)."""
        if new.nav_id == self.map_nav_id and (old is None or old.mode == new.mode):
            return
        try:
            world, nav = MAPS.load_world(new)
        except Exception as e:                       # keep playing on what we have
            self.link.note("map: could not load %s: %s" % (new.label, e))
            return
        self.map_nav_id = new.nav_id
        self.forget_the_field("map changed to %s" % new.label)
        self.world = RelaxedSight(world, nav, getattr(nav, "map_id", new.nav_id))
        self.nav = nav
        self.mask_paths()
        self.routes = RouteVariety(self.world, self.rng, self.ident.persona.key)
        self.brain = self.ident.make_brain(self.routes, self.catalog)
        self.demo = OBJ.Demolition.for_bot(self.obj_base + 2 if self.obj_base is not None else None,
                                           self.team_mask, nav, self.ident.persona, self.rng)
        self.steer = OBJ.Steer(nav)
        self.set_overwatch()
        self.map_wait = True                     # FTB367: no brain or fail-safe until a spawn on the new map
        self.link.note("map: loaded %s (%s)" % (new.label, source))

    def set_overwatch(self):
        """Snipers and campers post at their own side's sniper spots (tactical.json)."""
        if self.ident.persona.key not in TAC.OVERWATCH:
            return
        mode_key = MAPS.NAV_KEYS.get(self.match.current().mode, "DEM")
        side = 0 if self.team_mask == 0x40000001 else 1
        spots = TAC.sniper_spots(self.map_nav_id, mode_key, side)
        self.routes.overwatch = [self.vec(*p) for p in spots]
        if spots:
            self.link.note("overwatch: %d sniper spots on side %d" % (len(spots), side))

    def back_to_lobby(self):
        """The match is over and the room is back in the lobby (GameState major state 1): remove
        our soldier (DeleteNetObject, as on leaving), stop playing, start the game's scoreboard
        from zero and ready up again; the next game's start spawns us as on the first one
        (Bot.on_message: the host's soldier object while we have none). Connection, name, look,
        team and object block stay."""
        seal = self.obj_base + 2
        # a new match: the fleet forgets what it learned in this one (FTB167)
        LEVELS.reset_learned()
        LEARNCOST.reset_match()                  # FTB284: and the doubtful spots it met (the learned file stays)
        try:
            from brain import objectives as _bo
            _bo._grab.clear()
        except Exception:
            pass
        # the match totals (fields 15-17) carried into game 2 in the host-only baseline
        self.score = SW.Score()
        KITS.new_game(self)                      # FTB333
        self.forget_the_field("back in the lobby")
        self.map_wait = True                     # FTB367: no brain in the lobby either, until the next game's spawn
        if not LOBBY_DELETE_SOLDIER:
            # the host re-spawns our soldier at the next START ("spawn reset"), as it did live
            self.link.note("back in the lobby: scoreboard reset, soldier %d left to the host" % seal)
            return
        self.link.send_reliable([build_dme(0, 0x0A, struct.pack("<H", seal))])
        for t in (self.thrower, self.smoker, self.flasher, self.launcher):
            t.abort()
        self.spawned = False
        self.alive = True
        self.death_msg_due = self.death_anim_due = None
        self.settle = None
        self.death_t = None
        self.score = SW.Score()
        self.match_t0 = None
        self.reset_t = -99.0
        self.set_state("lobby")
        self.link.note("back in the lobby: soldier %d removed, waiting for the next game" % seal)

    # -- revive (FTB200, FTB201; runner/revive.py) ---------------------------------
    def room_slot(self):
        """The rotation slot of the mission being played, from the host's lobby record; None
        when the room is not known."""
        lobby = getattr(self.match, "lobby", None)
        if lobby is None or not lobby.slots:
            return None
        try:
            number = self.match.current().number
        except Exception:
            number = None
        slot = next((x for x in lobby.slots if number is not None and x.mission == (number & 0xFF)), None)
        if slot is None:
            slot = lobby.slots[lobby.current_slot] if 0 <= lobby.current_slot < len(lobby.slots) else lobby.slots[0]
        return slot

    def revive_rule(self):
        """Revives are on in this room: the switch, and the room's RESPAWN STYLE on its third
        choice (the host's lobby record; unknown counts as off)."""
        if not BSW.on("revives"):
            return False
        slot = self.room_slot()
        return slot is not None and slot.respawn == RV.RESPAWN_STYLE_REVIVE

    # -- timed respawn (FTB226) ------------------------------------------------------
    def respawn_rule(self):
        """The room's RESPAWN STYLE is on its second choice (CLASSIC): a dead player comes back
        at his base when the Respawn Timer runs out. The switch, and the host's lobby record;
        a room we know nothing of counts as off."""
        if not BSW.on("classic_respawn"):
            return False
        slot = self.room_slot()
        return slot is not None and slot.respawn == RESPAWN_STYLE_TIMED

    def respawn_wait(self):
        """Seconds dead before the respawn: the room's Respawn Timer, or its Suicide Penalty
        for a bot that killed itself (the room screen's defaults: 10 and 30 s)."""
        own = getattr(self, "death_killer", None) == self.obj_base + 2
        return SUICIDE_PENALTY_S if own else RESPAWN_TIMER_S

    def timed_respawn(self, now):
        """Called every pass while dead. In a Classic room, with the round in play, the bot
        does what a real client does (player session 2026-11-16 23:28, his own soldier, two
        deaths): about 3 s after the death the dead soldier is put on a spawn of its base (one
        reliable update: position, the waiting flags in field 6, heading), and when the timer
        has run (10.4 and 10.7 s after the death record) one reliable update makes it live
        again: no position in it and no full soldier."""
        t0 = getattr(self, "down_t0", None)
        if t0 is None or not self.spawned or self.obj_base is None or not self.live() or not self.respawn_rule():
            return False
        if getattr(self, "death_msg_due", None) is not None or self.death_t is not None:
            return False                             # the death and the spectate record go out first
        seal = self.obj_base + 2
        if getattr(self, "respawn_spot", None) is None:
            if now - t0 < RESPAWN_PLACE_S:
                return False
            spot = self.respawn_spot = self.pick_spawn()
            self.settle = None
            self.pos = spot
            self.link.send_reliable([build_field_update(0, seal, [
                (0, spot[0]), (1, spot[1]), (2, spot[2]), (6, WAITING_FLAGS),
                (11, self.spawn_heading if self.spawn_heading is not None else coords.yaw_to_heading(self.yaw))])])
            self.sent[0], self.sent[1], self.sent[2] = spot
            return False
        if now - t0 < self.respawn_wait():
            return False
        spot, self.respawn_spot, self.down_t0 = self.respawn_spot, None, None
        self.send_spawn(spot, place=False)
        self.stat("timed_respawns")
        self.say("respawn timer: back at (%.1f, %.1f, %.1f) after %.1f s" % (spot + (now - t0,)))
        return True

    def downed_mates(self):
        """[(soldier, (x, y, z), down since)] of team mates that are down."""
        now = self.clock()
        return [(r.obj, (r.x, r.y, r.z), getattr(r, "down_t", now)) for r in self.remotes.values()
                if r.life != 1 and r.team_mask and not self.enemy(r)]

    def revive_tick(self, now):
        """Heal after our own revive; press the revive on a downed mate we stand over."""
        if self.heal_due is not None and now >= self.heal_due and self.alive:
            calm = getattr(self, "spotted", None) is None and now - self.fire_t > 2.0 \
                and now - getattr(self, "last_hit_t", -99.0) > 2.0
            if not calm:
                self.heal_due = now + 1.0
            else:
                self.heal_due = None
                self.body.reset()
                self.medkit.spend()
                self.health = self.body.fraction
                self.send_health()
                self.say("healed with a medkit %.1f s after the revive" % (now - getattr(self, "revived_t", now)))
        if self.pos is None or not self.alive or not self.live() or not self.revive_rule():
            return
        if (DEMOLITION_GOALS or DEMOLITION_BRAIN) and self.demo.last_goal.busy:
            return                                   # hands on the bomb
        obj = self.reviver.step(now, self.pos, self.downed_mates())
        if obj is not None:
            self.send_revive(obj, now)

    def request_tick(self, now):
        """FTB202: a downed bot asks for a revive, as a downed player does: "Request Revive" with
        its soldier to everyone, once a few seconds after it fell and once more later, while the
        room has revives, the round is live and a living team mate is near enough to come."""
        due = getattr(self, "request_due", None)
        if due is None or now < due:
            return
        if getattr(self, "phase", 3) != 3 or not self.revive_rule():
            self.request_due = None
            return
        near = RV.REQUEST_MATES ** 2
        if not any(r.life == 1 and r.team_mask and not self.enemy(r)
                   and (r.x - self.pos[0]) ** 2 + (r.z - self.pos[2]) ** 2 <= near for r in self.remotes.values()):
            self.request_due = now + 2.0             # nobody to hear it yet
            return
        seal = self.obj_base + 2
        self.link.send_reliable([build_dme(2, RV.REQUEST_APP_ID, RV.request_payload(seal))], bflags=4)
        self.requests = getattr(self, "requests", 0) + 1
        self.request_due = now + self.reviver.rng.uniform(*RV.REQUEST_AGAIN) if self.requests < 2 else None
        self.stat("revive_requests")
        t0 = self.death_t if self.death_t is not None else getattr(self, "down_t0", None)
        self.say("revive requested: soldier %d, down %.1f s" % (seal, now - (t0 if t0 is not None else now)))

    def send_revive(self, obj, now):
        """The press: Support Effect (item 214, value -1) to the client that owns the soldier."""
        seal = self.obj_base + 2
        r = self.remotes.get(obj)
        if r is None:
            return
        data = build_dme(2, RV.SUPPORT_APP_ID, RV.support_payload(obj, seal))
        mac = getattr(r, "owner", None)
        host = self.link.host.mac
        if self.link.objects.owner_of(obj) == 0 or (mac is not None and bytes(mac) == bytes(host)):
            self.link.send_host([data])
            to = "the host"
        elif mac is not None and bytes(mac) in self.link.peers:
            self.link.send_to(mac, [data], bflags=4)
            to = "its client"
        else:
            self.link.note("revive: no link to the owner of soldier %d" % obj)
            return
        self.stat("revives_asked")
        self.say("revive asked: soldier %d (to %s), down %.1f s" % (obj, to, now - getattr(r, "down_t", now)))

    def on_support(self, body):
        """Support Effect addressed to us. A revive of our downed soldier stands it up."""
        got = RV.parse_support(body)
        seal = (self.obj_base or 0) + 2
        if got is None or got[1] != seal:
            return
        if not RV.is_revive(got, seal):
            self.link.note("support effect for us: item %d from soldier %d, value %.2f (not a revive)" % (
                got[0], got[2], got[3]))
            return
        why = None
        if not BSW.on("revives"):
            why = "revives are switched off"
        elif self.alive or not self.spawned:
            why = "not down"
        elif getattr(self, "phase", 3) != 3:
            why = "the round is not live"
        if why is not None:
            self.link.note("revive by soldier %d not taken: %s" % (got[2], why))
            return
        self.revived(got[2])

    def revived(self, user):
        """Stand up where we fell (the owner's part of a revive): Player Revive to everyone, then
        our soldier alive again on half health with full magazines."""
        now = self.clock()
        seal = self.obj_base + 2
        t0 = self.death_t if self.death_t is not None else getattr(self, "down_t0", None)
        down = now - (t0 if t0 is not None else now)
        pos, yaw = self.pos, self.yaw
        self.new_life(pos)                           # a death still pending goes out first
        self.yaw = self.target_yaw = yaw
        self.settle = None
        share = RV.REVIVED_TK_HEALTH if getattr(self, "death_friendly", False) else RV.REVIVED_HEALTH
        for part in self.body.hp:
            self.body.hp[part] = H.MAX[part] * share
        self.request_due = None
        self.health = self.body.fraction
        self.demo.alive = True
        self.revived_t = now
        self.link.send_reliable([build_dme(2, RV.REVIVE_APP_ID, RV.revive_payload(user, seal))], bflags=4)
        fields = [(0, pos[0]), (1, pos[1]), (2, pos[2]), (6, 0), (8, self.item), (10, 65535),
                  (11, coords.yaw_to_heading(yaw))] + self.body.fields() + [
                  (30, 1), (31, 255), (32, self.mode), (36, self.rec.spawn())]
        self.link.send_reliable([build_field_update(0, seal, sorted(fields, key=lambda f: f[0]))])
        self.last["pos"] = now
        self.events.append(Event(EventKind.SPAWNED, self.now(), self.vec(*pos)))
        # most players heal 6 to 11 s later, some not at all (footage); only with a medkit
        kit_ok = "MEDKIT" in [str(e).upper() for e in getattr(self.ident.loadout, "equipment", ["MEDKIT"])]
        self.heal_due = now + self.reviver.rng.uniform(6.0, 11.0) if kit_ok and self.reviver.rng.random() < 0.75 else None
        self.stat("revived")
        self.say("revived by soldier %d after %.1f s down, at (%.0f, %.0f, %.0f), health %.2f" % (
            user, down, pos[0], pos[1], pos[2], self.health))

    def on_player_revive(self, body):
        got = RV.parse_revive(body)
        if got is None:
            return
        user, target = got
        self.reviver.done(target)
        self.reviver.stood_up(target, self.clock())
        self.link.note("player revive: soldier %d revived soldier %d" % (user, target))

    def revive_objectives(self, me_team):
        """A REVIVE job for the brain: the downed mate this bot is the nearest living mate of,
        within REVIVE_WALK of it, while nothing is shooting at us and our hands are free."""
        if self.pos is None or not self.alive or not self.revive_rule() or not self.live():
            return []
        now = self.clock()
        if (DEMOLITION_BRAIN and self.demo.carrying) or now - getattr(self, "last_hit_t", -99.0) < 3.0 \
                or getattr(self, "spotted", None) is not None:
            return []
        out = []
        mates = [(r.x, r.z, r.obj) for r in self.remotes.values()
                 if r.life == 1 and r.seen and r.team_mask and not self.enemy(r)]
        mine = (self.obj_base or 0) + 2
        for obj, p, t0 in self.downed_mates():
            if self.reviver.asked.get(obj, (0, 0.0))[0] >= RV.TRIES or self.reviver.left(obj, now):
                continue
            d = math.hypot(self.pos[0] - p[0], self.pos[2] - p[2])
            if d > REVIVE_WALK or abs(self.pos[1] - p[1]) > 40.0:
                continue
            if any((math.hypot(x - p[0], z - p[2]), o) < (d, mine) for x, z, o in mates):
                continue                             # a nearer mate takes this one
            if BSW.on("safe_revive") and not SR.gate(self, obj, p, now):
                continue                             # FTB429: the body lies in a known shooter's line
            if not self.reviver.walk(obj, now):
                continue                             # tried to get to it for WALK_S: left where it lies
            out.append(Objective("revive_%d" % obj, ObjectiveKind.REVIVE, self.vec(*p), me_team, "idle", None,
                                 RV.REVIVE_RANGE / coords.UNITS * 0.8, me_team))
            break
        return out[:1]

    def mates_near(self, metres=15.0):
        if self.pos is None:
            return 0
        r2 = (metres * coords.UNITS) ** 2
        return sum(1 for r in self.remotes.values() if r.life == 1 and r.team_mask and not self.enemy(r)
                   and (r.x - self.pos[0]) ** 2 + (r.z - self.pos[2]) ** 2 <= r2)

    def objective_sends(self, now):
        """Bomb requests (host only), the use record after a plant or defuse, the score."""
        seal = self.obj_base + 2
        for o in self.demo.messages(now, record_free=self.record_free(now)):
            if o.kind == "bomb":
                self.link.send_host([o.data])
                self.link.note("bomb request %s" % getattr(o, "desc", ""))
            elif o.kind == "record":
                self.link.send_reliable([build_field_update(0, seal, [(36, self.action(o.state, o.arg))])])
            elif o.kind == "stance":
                self.sent["stance"] = None
            elif o.kind == "note":
                self.link.note(o.text)
            elif o.kind == "score":
                self.score.add(o.points)
                self.link.send_reliable([build_field_update(0, seal, self.score.fields())])

    def maybe_switch(self, now):
        """Primary dry with an enemy close: draw the secondary instead of reloading (a player's
        quick swap); back to the primary when the fight is over or the secondary runs dry."""
        if self.held is not None or now < self.switch_until or "secondary" not in self.guns:
            return
        close = getattr(self, "spotted", None) is not None and self.target_distance() < 15.0
        prim, seco = self.guns["primary"][3], self.guns["secondary"][3]
        if self.slot == "primary" and prim.empty():
            if not seco.empty():                # FTB390: the primary is spent: fight on with the secondary
                self.use_gun("secondary", now)
                self.link.note("ammo: primary spent, secondary out")
        elif self.slot == "primary" and close and self.trigger.mag <= 0:
            self.use_gun("secondary", now)
        elif BSW.on("ammo_aware") and AMMO_AWARE.swap_early(self):   # FTB457: the last rounds: the secondary now
            self.use_gun("secondary", now)
            self.link.note("ammo: primary nearly dry, secondary out")
        elif self.slot == "secondary" and prim.empty():
            if self.trigger.mag <= 0:
                self.trigger.start_reload(now)  # nothing to go back to: reload the secondary
        elif self.slot == "secondary" and (self.trigger.mag <= 0 or
                                           (getattr(self, "spotted", None) is None and
                                            now - getattr(self, "lost_t", now) > 3.0)):
            self.use_gun("primary", now)

    def use_gun(self, slot, now, send=True):
        name, item, mode, trig, cls = self.guns[slot]
        self.slot, self.weapon_name, self.item, self.mode, self.trigger, self.gun = slot, name, item, mode, trig, cls
        self.mag, self.mag_size = trig.mag, trig.mag_size
        if trig.mag <= 0:
            trig.start_reload(now)
        self.switch_until = now + self.rng.uniform(0.5, 0.8)      # the swap takes a moment
        if send and self.obj_base is not None:
            self.link.send_reliable([build_field_update(0, self.obj_base + 2, [(8, item), (32, mode)])])
            self.link.note("switched to %s %s" % (slot, name))
            self.stat("switch_" + slot)

    def maybe_launch(self, now):
        """Fire the underbarrel launcher at a visible enemy 12-70 m away: the noobtuber's first
        answer to everything, a rare pick for others (persona tube_love)."""
        t = self.launcher
        if t.busy or self.thrower.busy or t.count <= 0 or now < t.next_ok or self.pos is None \
                or now < getattr(self, "launch_check", 0.0) or getattr(self, "launch_life", 0) >= LAUNCH_PER_LIFE:
            return
        self.launch_check = now + 0.25
        love = getattr(self.ident.persona, "tube_love", 0.0) + 0.03
        me = self.vec(*self.pos)
        mates = [r for r in self.remotes.values() if r.life == 1 and not self.enemy(r) and r.team_mask]
        for r in self.remotes.values():
            if r.life != 1 or not self.enemy(r) or now - getattr(r, "seen_t", -99.0) > 0.5:
                continue
            p = self.vec(r.x, r.y, r.z)
            d = me.dist(p)
            if not LAUNCH_MIN_M <= d <= 70.0 or any(p.dist(self.vec(m.x, m.y, m.z)) < 10.0 for m in mates):
                continue
            # a group (another enemy within 6 m of him) is the reason to fire; a lone player only
            # now and then
            group = sum(1 for q in self.remotes.values() if q is not r and q.life == 1 and self.enemy(q)
                        and p.dist(self.vec(q.x, q.y, q.z)) < 6.0)
            chance = love * (0.25 if group else 0.06)
            if self.rng.random() < chance and t.start(now, (r.x, r.y, r.z), item=self.tube):
                self.launch_life = getattr(self, "launch_life", 0) + 1
                self.link.note("launcher: firing at soldier %d %.1f m away%s" % (r.obj, d, " (group)" if group else ""))
            return

    def daze(self, seconds, why):
        """Flashed, gassed or rocked by a near blast: aim goes wide and the bot backs off for a
        moment (durations not traced in the game yet)."""
        self.dazed_until = max(self.dazed_until, self.clock() + seconds)
        self.stat("dazed_" + why)
        self.link.note("dazed by %s for %.1f s" % (why, seconds))

    def smoke_between(self, a, b, now):
        """A live smoke cloud within its radius of the line a-b (brain points)."""
        self.clouds = [c for c in self.clouds if c[1] > now]
        for p, until in self.clouds:
            dx, dy = b.x - a.x, b.y - a.y
            L2 = dx * dx + dy * dy
            k = 0.0 if L2 == 0 else max(0.0, min(1.0, ((p.x - a.x) * dx + (p.y - a.y) * dy) / L2))
            if math.hypot(a.x + k * dx - p.x, a.y + k * dy - p.y) < GR.SMOKE_RADIUS_M:
                return True
        return False

    def maybe_utility(self, now):
        """Smoke and flash. Smoke: hurt and under fire with the shooter 15-40 m away, a cloud
        between us. Flash: an enemy who just ducked out of sight 8-20 m away, before pushing him.
        Same rules as frags: limited by the loadout, cooldowns, never near teammates."""
        if self.pos is None or now < getattr(self, "util_check", 0.0) or self.thrower.busy \
                or self.launcher.busy or self.smoker.busy or self.flasher.busy:
            return
        self.util_check = now + 0.25
        if BSW.on("smoke_cover") and SMOKEC.maybe(self, now):
            return                               # FTB466: smoke for a revive or a crossing
        me = self.vec(*self.pos)
        mates = [r for r in self.remotes.values() if r.life == 1 and not self.enemy(r) and r.team_mask]
        hurt = self.health < 0.6 and now - getattr(self, "last_hit_t", -99.0) < 2.0
        for r in self.remotes.values():
            if r.life != 1 or not self.enemy(r):
                continue
            p = self.vec(r.x, r.y, r.z)
            d = me.dist(p)
            seen_ago = now - getattr(r, "seen_t", -99.0)
            if hurt and self.smoker.count > 0 and now >= self.smoker.next_ok and 15.0 <= d <= 40.0 \
                    and self.rng.random() < 0.5:
                k = 0.35
                spot = (self.pos[0] + (r.x - self.pos[0]) * k, self.pos[1], self.pos[2] + (r.z - self.pos[2]) * k)
                if self.smoker.start(now, spot, item=GR.SMOKE):
                    self.link.note("smoke: covering from soldier %d %.1f m away" % (r.obj, d))
                return
            if self.flasher.count > 0 and now >= self.flasher.next_ok and 8.0 <= d <= 20.0 \
                    and 0.5 < seen_ago < 4.0 and not any(p.dist(self.vec(m.x, m.y, m.z)) < 10.0 for m in mates) \
                    and self.rng.random() < 0.15:
                if self.flasher.start(now, (r.x, r.y, r.z), lob=True, item=GR.FLASH):
                    self.link.note("flash: at soldier %d %.1f m away" % (r.obj, d))
                return

    def hold_item(self, item, mode):
        """Field 8 / 32 to a grenade (item, mode) or back to the gun (None)."""
        if not self.alive:
            return                     # the dead hold nothing (field 8 stays 255)
        self.held = item
        seal = self.obj_base + 2
        if item is None:
            fields = [(8, self.item), (32, self.mode)]
        else:
            fields = [(8, item), (32, mode)]
            self.wants_fire = False
        self.link.send_reliable([build_field_update(0, seal, fields)])

    def hand_position(self):
        x, y, z = self.pos
        return (x, y + 10.0 * EYE[self.stance], z)

    def free_object_id(self):
        """A free id in our own block for a projectile (after Persona, Blather and Seal)."""
        used = getattr(self, "my_objects", set())
        for obj in range(self.obj_base + 3, self.obj_base + C.BLOCK_SIZE):
            if obj not in used and obj not in self.link.objects.objects:
                used.add(obj)
                return obj
        return None

    def grenade_thrown(self, g):
        seal = self.obj_base + 2
        self.link.send_reliable([C.grenade_object(self.client, g.obj, g.pos, g.vel, seal, self.ms())])
        self.link.send_reliable([build_field_update(0, seal, [(23, 1)])])
        self.sent[23] = 1
        self.stat("grenades_thrown")

    def grenade_flight(self, g):
        self.link.send_unreliable(build_field_update(3, g.obj, [(0, tuple(g.pos)), (1, tuple(g.vel))]))

    def grenade_detonated(self, g):
        self.link.send_reliable([build_field_update(3, g.obj, [(1, (0.0, 0.0, 0.0)), (2, 2)])])
        # we are a victim like anyone else near it
        self.grenades[g.obj] = {"pos": tuple(g.pos), "thrower": self.obj_base + 2, "state": 2, "done": False,
                                "weapon": g.item}
        self.explode(g.obj)

    def grenade_delete(self, g):
        self.link.send_reliable([build_dme(0, 0x0A, struct.pack("<H", g.obj))])
        getattr(self, "my_objects", set()).discard(g.obj)

    def plan_settle(self, explosive, source):
        """Where the body comes to rest. The real client keeps sending its body's position for
        about 2.6 s after death (play-20261116-022802): a running soldier shot dead slid about
        12 units, easing out over 2.5 s; one killed by a grenade was thrown 41 units in 0.7 s.
        Without these updates the host carried our bodies on with their last motion."""
        self.settle = None
        if self.pos is None:
            return
        x, y, z = self.pos
        if explosive and source is not None:
            g = coords.to_game(source)
            dx, dz = x - g[0], z - g[2]
            dist, secs = SETTLE_BLAST, SETTLE_BLAST_S
        else:
            speed = getattr(self, "speed", 0.0)
            if speed < 5.0:
                return                               # standing still: the body drops where it is
            dx, dz = math.cos(self.yaw), math.sin(self.yaw)
            fwd, side = self.stick
            if fwd or side:
                fx, fy = math.cos(self.yaw), math.sin(self.yaw)
                dx, dz = fwd * fx - side * fy, fwd * fy + side * fx
            dist, secs = min(SETTLE_MAX, speed * SETTLE_PER_SPEED), SETTLE_S
        n = math.hypot(dx, dz)
        if n < 1e-6:
            return
        self.settle = dict(t0=self.clock(), x=x, y=y, z=z, dx=dx / n, dz=dz / n, dist=dist, secs=secs,
                           last=-99.0)

    def plan_sink(self):
        """FTB255 (switch sunk_bodies): a bot walks on the water's surface where the nav has the
        surface (Rockslide, Getaway), so its body lay floating on top of the water (player
        report, 2026-11-17: "make sure bodies dont float on water"). A body that dies in water
        sinks to the bed under it over SINK_S."""
        self.sink = None
        if not BSW.on("sunk_bodies") or self.pos is None:
            return
        mesh = getattr(self.world, "mesh", None)
        bed = bed_y(mesh, self.pos[0], self.pos[2]) if mesh is not None and self.in_water() else None
        if bed is None or bed >= self.pos[1] - 1.0:
            return
        self.sink = {"t0": self.clock(), "y0": self.pos[1], "y1": bed, "last": -1.0}

    def sink_step(self, now):
        s = getattr(self, "sink", None)
        if s is None or self.pos is None:
            return
        if getattr(self, "death_msg_due", None) is not None:
            s["t0"] = now                            # FTB261: sink only once the dead flag is out (a
            return                                   # live body under water would hold the lock-on)
        t = now - s["t0"]
        if t - s["last"] < 0.12 and t < SINK_S:
            return
        s["last"] = t
        k = min(1.0, t / SINK_S)
        y = s["y0"] + (s["y1"] - s["y0"]) * k * k            # slow, then down
        self.pos = (self.pos[0], y, self.pos[2])
        msg = build_field_update(0, self.obj_base + 2, [(1, y)])
        if k >= 1.0:
            self.link.send_reliable([msg])                # where the body rests: sure to arrive
        else:
            self.link.send_unreliable(msg)
        if k >= 1.0:
            self.sink = None

    def settle_step(self, now):
        """Position-only updates (unreliable, like the real client's) while the body eases to rest."""
        s = self.settle
        t = now - s["t0"]
        if t - s["last"] < 0.12 and t <= s["secs"]:
            return
        s["last"] = t
        k = min(1.0, t / s["secs"])
        d = s["dist"] * (1.0 - (1.0 - k) ** 2)                  # eases out to rest
        nx, nz = s["x"] + s["dx"] * d, s["z"] + s["dz"] * d
        ny = self.nav.height_at(nx, nz, s["y"]) if self.nav.is_walkable(nx, s["y"], nz) else None
        if ny is None or abs(ny - s["y"]) > 12:
            self.settle = None                        # a wall: the body stops there
            return
        self.pos = (nx, ny, nz)
        self.link.send_unreliable(build_field_update(0, self.obj_base + 2, [(0, nx), (2, nz)]))
        if k >= 1.0:
            self.settle = None

    def count_gap(self, now, fired):
        """Close-fight time (spotted enemy within GAP_M) by what kept the round back: stats
        gap_<why>_s, for finding firing gaps (player report 2026-11-19). Counting only."""
        dt = max(0.0, min(0.5, now - getattr(self, "gap_t", now)))
        self.gap_t = now
        if dt <= 0.0 or self.aim_distance() > GAP_M:
            return
        tr = self.trigger
        if fired or (tr.burst_left > 0 and now < tr.next_shot and tr.mag > 0):
            why = "firing"
        elif self.held is not None:
            why = "held"
        elif now < self.switch_until:
            why = "switch"
        elif not self.live():
            why = "not_live"
        elif not self.sight_to_fire(now):
            why = "no_sight"
        elif not self.stance_shown():
            why = "stance"
        elif tr.reload_until:
            why = "reload"
        elif tr.mag <= 0:
            why = "dry"
        elif not self.wants_fire:
            why = "no_wish"
        elif now < tr.not_before:
            why = "first_shot"
        elif now < tr.pause_until:
            why = "pause"
        else:
            why = "other"
        self.stat("gap_%s_s" % why, dt)

    def count_time(self, now):
        """Engagement statistics (seconds alive, with an enemy in sight and range, wanting to
        fire, reloading) for rig/engagement.py; written as a "stats" note every 30 s."""
        st = self.stats if hasattr(self, "stats") else self.__dict__.setdefault("stats", {})
        dt = max(0.0, min(0.5, now - getattr(self, "stats_t", now)))
        self.stats_t = now
        if self.alive and self.pos is not None:
            st["alive_s"] = st.get("alive_s", 0.0) + dt
            if getattr(self, "spotted", None) is not None:
                st["enemy_in_sight_s"] = st.get("enemy_in_sight_s", 0.0) + dt
                if not self.wants_fire:
                    st["sight_no_fire_s"] = st.get("sight_no_fire_s", 0.0) + dt
            if self.wants_fire:
                st["wants_fire_s"] = st.get("wants_fire_s", 0.0) + dt
            if self.trigger.reloading(now):
                st["reloading_s"] = st.get("reloading_s", 0.0) + dt
        if now - getattr(self, "stats_note_t", now - 31.0) >= 30.0 or not hasattr(self, "stats_note_t"):
            self.stats_note_t = now
            lst = sorted(getattr(self, "tick_ms", []))
            if lst:
                # the cost of one main-loop pass for this bot (brain, movement with mesh_steps, sends)
                st["tick_p95_ms"] = round(lst[int(len(lst) * 0.95)], 2)
                st["tick_max_ms"] = round(lst[-1], 2)
                self.tick_ms = []
            # FTB172: plans with no path (plan_fail) and those the component check answered at
            # once (plan_skip), from this bot's own navs, counted since the bot started
            brain_nav = getattr(getattr(getattr(self.world, "world", None), "_m", None), "nav", None)
            for key in ("plan_fail", "plan_skip"):
                n = sum(getattr(nv, "_" + key, 0) for nv in {id(x): x for x in (getattr(self, "nav", None), brain_nav)
                                                              if x is not None}.values())
                if n:
                    st[key] = n
            self.link.note("stats " + json.dumps({k: round(v, 1) if isinstance(v, float) else v
                                                   for k, v in sorted(st.items())}))

    def stat(self, key, n=1):
        st = self.stats if hasattr(self, "stats") else self.__dict__.setdefault("stats", {})
        st[key] = st.get(key, 0) + n

    def snapshot(self):
        me_team = self.ident.team
        prim = self.guns["primary"][3]
        if self.slot == "secondary" and prim.empty():
            # FTB390: the primary is spent and slung: the brain fights with what is in hand
            tr, name = self.trigger, self.weapon_name
        else:
            tr, name = prim, self.ident.loadout.primary
        w = WeaponState(Slot.PRIMARY, name, tr.mag, 240 if tr.spare is None else tr.spare, tr.mag_size)
        me = SelfState(self.obj_base + 2, me_team, self.alive, self.vec(*self.pos), Vec3(), self.yaw, self.pitch,
                       Stance(self.stance), self.health, Slot.PRIMARY, {Slot.PRIMARY: w},
                       self.trigger.reloading(self.clock()),
                       "bomb" if (DEMOLITION_BRAIN and self.demo.carrying) else None)
        me.medkits = self.medkit.left()                 # FTB401
        players = []
        for r in self.remotes.values():
            if not r.seen:
                continue
            team = coords.team_of(r.team_mask, Team)
            players.append(PlayerView(r.obj, team, r.life == 1, self.vec(r.x, r.y, r.z), ESPEED.velocity(self, r, Vec3),
                                      coords.heading_to_yaw(r.heading),
                                      Stance(r.stance),
                                      time.time() - r.shot_t < 0.6, "", True if self.revealed(r) else None))
        phase = RoundPhase.OVER if getattr(self, "phase", 3) == 4 else RoundPhase.LIVE
        t0 = getattr(self, "round_t0", None) or getattr(self, "reset_t", None) or self.clock()
        time_left = max(0.0, getattr(self, "round_len", 360.0) - (self.clock() - t0))
        try:
            mode = GameMode(self.match.current().mode)
        except (ValueError, AttributeError):
            mode = GameMode.SUPPRESSION
        objs = []
        if DEMOLITION_BRAIN and mode == GameMode.DEMOLITION:
            def team_of_side(side):
                if side is None:
                    return Team.NONE
                return Team.SEAL if side == 0 else Team.MERC
            objs = self.demo.brain_objectives(lambda x, y, z: self.vec(x, y, z), team_of_side)
        objs = objs + self.revive_objectives(me_team)
        match = MatchState(mode, phase, time_left, False, objs, {})
        return Snapshot(self.now(), me, players, match, list(self.events))

    def revealed(self, r):
        """Shot at us in the last 2.5 s (the game had a line), or seen in the last 1.5 s
        (sight memory, so a target does not flicker out of view between ticks)."""
        now = self.clock()
        if now - r.hit_us_t < 2.5:
            return True
        if self.pos is not None and r.seen:
            me = self.vec(*self.pos)
            t = self.vec(r.x, r.y, r.z)
            st = r.stance
            if self.world.line_of_sight(Vec3(me.x, me.y, me.z + EYE[self.stance]), Vec3(t.x, t.y, t.z + EYE[st])) \
                    and not self.smoke_between(me, t, now):
                r.seen_t = now
                r.seen_pos = (r.x, r.y, r.z)
        return now - getattr(r, "seen_t", -99.0) < 1.5

    def in_water(self):
        """FTB223: the bot's feet are in water (the map's water surface is over them or level)."""
        mesh = getattr(self.world, "mesh", None)
        if mesh is None or self.pos is None or not hasattr(mesh, "in_water"):
            return False
        return mesh.in_water(self.pos[0], self.pos[1], self.pos[2])

    def hold_edge(self, g, v, it):
        """FTB345: a hold goal steers the bot back once it is past the radius and gives the brain
        the sticks inside it; a brain heading somewhere outside then walks it out and back every few
        tenths of a second (Getaway, B2 card: sticks reversing for 8 s in one spot). Coming back now
        goes on to HOLD_BACK of the radius, and inside, past HOLD_EDGE, a brain move that leads out
        is held still."""
        if self.pos is None or g.point is None or not g.radius:
            return v
        d = math.hypot(self.pos[0] - g.point[0], self.pos[2] - g.point[2])
        back = getattr(self, "hold_back", None)
        if v is not None:
            self.hold_back = tuple(g.point)
            return v
        if back is not None and math.hypot(back[0] - g.point[0], back[2] - g.point[2]) < 20.0 and d > HOLD_BACK * g.radius:
            dx, dz = g.point[0] - self.pos[0], g.point[2] - self.pos[2]
            n = math.hypot(dx, dz) or 1.0
            return dx / n, dz / n                    # keep coming back well inside
        self.hold_back = None
        mv = it.move
        if d > HOLD_EDGE * g.radius and (mv.x * (self.pos[0] - g.point[0]) + mv.y * (self.pos[2] - g.point[2])) > 0.0:
            it.move = Vec3()                          # it would walk out: hold here
        return None

    def decide(self, it, now):
        """Turn the brain's Intent into pad input: stick axes, a target heading, stance, trigger."""
        if DEMOLITION_GOALS:
            g = self.demo.goal(now, self.pos, self.remotes)
        elif DEMOLITION_BRAIN and self.match.current().mode == "DEMOLITION":
            g = self.demo.act(now, self.pos, self.remotes, interact=bool(getattr(it, "interact", False)),
                              defusing=getattr(it, "note", "") == "disarm")
        else:
            g = OBJ.Goal()
        if g.kind in ("move", "hold", "avoid") and not (it.fire or it.lock_target is not None):
            v = self.steer.direction(self.pos, g.point, now, radius=g.radius)
            if BSW.on("hold_edge") and g.kind == "hold":
                v = self.hold_edge(g, v, it)             # FTB345: no in-out dance at a hold's edge
            if v is not None:
                it.move = Vec3(v[0], v[1], 0.0)
                it.yaw = math.atan2(v[1], v[0])          # brain x = game x, brain y = game z
        dance = self.dance.step(self, now) if getattr(self, "dance", None) is not None else None
        if dance is None and getattr(self, "laps", None) is not None and BSW.on("victory_laps"):
            dance = self.laps.step(self, now)        # FTB491: a victory lap plays like the dance
        if dance is not None:
            # FTB254: the round is won; to the enemy body and crouch up and down over it
            it.fire = it.aim = False
            it.lock_target = None
            if dance[0] == "move":
                if dance[1] is not None:
                    it.move = Vec3(dance[1][0], dance[1][1], 0.0)
                    it.yaw = math.atan2(dance[1][1], dance[1][0])
                it.stance = "stand"
            else:
                it.move = Vec3()
                it.yaw = dance[2]
                it.stance = dance[1]
        self.pitch = max(-1.2, min(1.2, it.pitch))
        want = getattr(it.stance, "value", it.stance)
        # crouch or prone only with a reason: in a fight (shooting is tighter low), or a sniper /
        # camper holding a spot. Between fights everyone else stays on their feet (fleet logs:
        # 23 % of alive time crouch-walking and 14 % crouched or prone still).
        fighting = bool(it.fire or it.aim or it.lock_target is not None) or now - self.fire_t < 2.0
        holder = self.ident.persona.key in ("camper", "sniper") and math.hypot(it.move.x, it.move.y) < 0.3
        if want == "stand" and fighting and BSW.on("camper_answer") and CAMP.low(self, now):
            want = "crouch"                      # FTB330: crouch to take on a marked camper past 12 m
        sneak = BSW.on("bomb_timing") and BT.sneaking(getattr(self, "brain", None))    # FTB434: a ninja defuse keeps its crouch
        sneaking = BSW.on("footsteps") and getattr(it, "quiet", "") == "crouch" and want == "crouch"   # FTB426
        if want != "stand" and not fighting and not holder and not sneak and not sneaking and not (dance is not None and dance[0] == "dance"):
            want = "stand"
        if dance is None and not g.busy:
            want = NERVE.stance(self, now, want, fighting)   # FTB436: a duck when hit, the last man crouched
        hold = STANCE_HOLD if dance is None or dance[0] != "dance" else 0.0
        if (want == "prone" or self.stance == "prone") and BSW.on("no_prone_in_water") and self.in_water():
            # FTB223: nobody lies down in water (the game does not let a player); a bot that
            # crawls into it gets up at once
            if want == "prone":
                want = "crouch"
            if self.stance == "prone":
                hold = 0.0
            if now - getattr(self, "wet_note_t", -99.0) >= 20.0:
                self.wet_note_t = now
                self.link.note("no prone in water at (%.0f, %.0f, %.0f): %s" % (self.pos + (want,)))
        if want != self.stance and now - getattr(self, "stance_t", -99.0) >= hold:
            self.stance = want
            self.stance_t = now
        self.target_yaw = it.yaw
        self.raised = bool(it.fire or it.aim or it.lock_target is not None)
        mv = it.move
        n = math.hypot(mv.x, mv.y)
        fwd = side = 0
        if n > STICK_DEADZONE:
            # relative to where the soldier will face; each axis is either released or fully pushed,
            # as the real client sends it most of the time (measured: 64 units/s at full stick)
            fx, fy = math.cos(it.yaw), math.sin(it.yaw)
            f = (mv.x * fx + mv.y * fy) / n
            r = (mv.y * fx - mv.x * fy) / n      # toward the left: positive field 20 moves left (measured)
            fwd = self.axis(self.stick[0], f)
            side = self.axis(self.stick[1], r)
            if BSW.on("diagonal_spells"):
                fwd, side = self.diagonal_steps(now, fwd, side, f, r)
            if now < getattr(self, "backoff_until", -1.0):
                fwd, side = -fwd, -side          # stuck: back off from the wall for a moment
        if (self.raised or now - self.fire_t < 1.5) and not FMOVE.keeps(it, fwd, side):
            fwd, side = self.combat_sticks(now, fwd, side)      # FTB534: not over a way out
        dodge = self.dodge_sticks(now, it.yaw)
        if dodge is not None:
            fwd, side = dodge
        elif side == 0 and (fwd or side):
            side = self.spacing_side(it.yaw)
        if dodge is None and (fwd or side) and not self.raised and self.yields(now):
            fwd = side = 0                      # let the teammate ahead go first
        self.stick = (fwd, side)
        if BSW.on("steady_steer"):
            self.steady_plan(it, now, mv, n, dodge)
        else:
            self.steer_mode = None
        if it.reload and not SLIPS.forgets_reload(self):    # FTB427: a forgotten top-up
            self.trigger.start_reload(now)
        if it.fire:
            self.fire_t = now
        # the brain taps fire; a player keeps the trigger working while locked on and in sight
        self.wants_fire = bool(it.fire or now - self.fire_t < 0.7 or
                               (it.lock_target is not None and now - self.fire_t < 1.5))
        self.last_intent = it
        if self.medkit.ask(now, bool(getattr(it, "heal", False)) and self.alive and not g.busy,
                           self.body.fraction < 1.0):     # FTB401: the medkit use lands
            self.body.reset()
            self.health = self.body.fraction
            self.send_health()
            self.say("healed with a medkit (%d left)" % self.medkit.uses)
        MEDKIT.in_hand(self)                             # FTB403: the kit in hand while it is used
        if self.medkit.busy:
            self.stick = (0, 0)                          # kit out: still, hands busy
            self.wants_fire = False
            if getattr(self, "steer_mode", None) is not None:
                self.steer_mode = ("stop", "busy")
        self.return_fire(it, now)
        if g.busy:
            # planting or defusing: stand still, hands busy
            self.stick = (0, 0)
            if getattr(self, "steer_mode", None) is not None:
                self.steer_mode = ("stop", "busy")       # no slide or side step while busy
            self.wants_fire = False
            self.raised = False
            face = getattr(g, "face", None)
            if face is not None and self.pos is not None:
                # plant_at_target (FTB179): a player plants facing the crates
                self.target_yaw = math.atan2(face[1] - self.pos[2], face[0] - self.pos[0])
                self.pitch = 0.0
        key = (it.state, it.note)
        if key != getattr(self, "last_state", None):
            self.last_state = key
            self.link.note("brain %s: %s" % key)
        if BSW.on("rivalries"):
            for line in RIV.lines(self.brain):            # FTB488: a rivalry starts or ends
                self.link.note(line)
        if getattr(self.brain, "roles", None) is not None:
            for line in self.brain.roles.lines():        # one line per role change (brain\roles.py)
                self.link.note(line)
        for line in BRAIN_OBJ.grab_lines((self.obj_base or 0) + 2):   # why the grab job changed hands (FTB222)
            self.link.note(line)

    def steady_plan(self, it, now, mv, n, dodge):
        """steady_steer: what the sticks should do until the next brain tick, worked out against
        the heading each packet carries (steady_sticks, every pass after the turn). Fights and
        dodges keep their own stick patterns; walking keeps a world direction; while routing the
        view follows the way with slow sweeps and the odd glance, as a pad player looks."""
        if dodge is not None or self.raised or now - self.fire_t < 1.5:
            self.steer_mode = ("rel", self.stick)
            return
        if self.stick == (0, 0) or n <= STICK_DEADZONE:
            self.steer_mode = ("stop", None)         # standing, yielding, planting
            return
        d = math.atan2(mv.y, mv.x)
        away = self.spacing_side(d)
        if away:
            d = wrap_angle(d + SPACE_TURN * (1.0 if away > 0 else -1.0))
        self.steer_mode = ("world", d)
        if it.state in ROUTING:
            self.target_yaw = wrap_angle(d + self.look_offset(now))

    def look_offset(self, now):
        """The view off the way while routing: a slow sweep of up to SWEEP_MAX_DEG, and now and
        then a glance of GLANCE_DEG for GLANCE_S (varied per bot)."""
        R_ = getattr(self, "srng", self.rng)          # steering draws: their own stream (FTB155)
        sw = getattr(self, "sweep", None)
        if sw is None:
            sw = self.sweep = (R_.uniform(*SWEEP_PERIOD_S), R_.uniform(0.0, 2.0 * math.pi),
                               math.radians(R_.uniform(8.0, SWEEP_MAX_DEG)))
            self.glance_next = now + R_.uniform(*GLANCE_EVERY_S)
            self.glance = None
        g = getattr(self, "glance", None)
        if g is not None and now < g[1]:
            return g[2]
        if now >= getattr(self, "glance_next", now + 1.0):
            g = self.glance = (now, now + R_.uniform(*GLANCE_S),
                               math.radians(R_.uniform(*GLANCE_DEG)) * R_.choice((-1.0, 1.0)))
            self.glance_next = g[1] + R_.uniform(*GLANCE_EVERY_S)
            return g[2]
        return sw[2] * math.sin(2.0 * math.pi * now / sw[0] + sw[1])

    def quantize(self, theta, now, hold=STEER_HOLD_S):
        """One of 8 pad directions for a way theta (radians, left positive) off the heading,
        with hysteresis around each boundary and a least hold per direction."""
        k = int(round(theta / STEER_Q)) % 8
        cur = getattr(self, "oct", None)
        if cur is not None and k != cur:
            if abs(wrap_angle(theta - cur * STEER_Q)) < STEER_Q / 2.0 + STEER_HYST or \
                    now - getattr(self, "oct_t", -99.0) < hold:
                k = cur
        if k != cur:
            self.oct, self.oct_t = k, now
        return OCTANTS[k]

    def steady_sticks(self, now):
        """steady_steer, every pass after the turn: the sticks for the heading this packet sends."""
        mode = getattr(self, "steer_mode", None)
        if mode is None:
            return self.stick
        kind, val = mode
        before = self.stick
        if kind == "rel":
            self.oct = None
            out = val
        else:
            sl = getattr(self, "slide", None)
            if sl is not None and now < sl[0] and kind == "world" and len(sl) > 2 and sl[2] == "slide"                     and self.way_free(val):
                self.slide = sl = None               # past the corner: back on the way (FTB156)
            if sl is not None and now < sl[0] and val != "busy":
                out = self.quantize(wrap_angle(sl[1] - self.yaw), now)
            elif now < getattr(self, "neutral_until", -1.0) or kind == "stop":
                self.oct = None
                out = (0, 0)
            elif before == (0, 0) and now - getattr(self, "stop_t", -99.0) < STEER_HOLD_S:
                out = (0, 0)                         # no run-neutral-run blips
            else:
                out = self.quantize(wrap_angle(val - self.yaw), now)
        if out == (0, 0) and before != (0, 0):
            self.stop_t = now
        return out

    def way_free(self, direction, probe=6.0):
        """A short step (probe units) along a world direction is free by the step rule."""
        if self.pos is None:
            return False
        x, y, z = self.pos
        mesh = getattr(self.world, "mesh", None)
        try:
            return LEVELS.step_height(self.nav, x, y, z, x + math.cos(direction) * probe,
                                      z + math.sin(direction) * probe, mesh) is not None
        except Exception:
            return False

    def start_spell(self, now, direction, kind="slide"):
        """A slide or side step that owns the sticks for SPELL_S, in a world direction. A wall
        slide ends early once the wanted way is free again (FTB156: it kept the sticks for up to
        0.8 s past the corner, and route speed fell from 5.0 to 3.3 m/s); a side step holds."""
        self.slide = (now + getattr(self, "srng", self.rng).uniform(*SPELL_S), direction, kind)
        self.oct = None
        return self.quantize(wrap_angle(direction - self.yaw), now)

    def side_step(self, now):
        """Fail-safe stage 1 under steady_steer: a step to the open side, tested with the step
        rule (mesh included) 1 m and 2 m out; backwards only when both sides are closed."""
        mesh = getattr(self.world, "mesh", None)
        x, y, z = self.pos
        best = None
        for sgn in getattr(self, "srng", self.rng).sample((1.0, -1.0), 2):
            a = wrap_angle(self.yaw + sgn * math.pi / 2.0)
            room = 0
            for d in (10.0, 20.0):
                if LEVELS.step_height(self.nav, x, y, z, x + math.cos(a) * d, z + math.sin(a) * d, mesh) is None:
                    break
                room += 1
            if room and (best is None or room > best[0]):
                best = (room, a)
        a = best[1] if best is not None else wrap_angle(self.yaw + math.pi)
        self.stick = self.start_spell(now, a, kind="side")

    def combat_sticks(self, now, fwd, side):
        """Strafing in spells while fighting, the way players move on a pad: strafe 0.8-2.0 s at
        60-75 % stick, then hold still or advance 0.6-1.8 s to shoot (still and crouched shots are
        tighter). Rushers strafe most, snipers and campers mostly stand and shoot."""
        if BSW.on("strafe_duel"):
            duel = SDUEL.sticks(self, now, self.aim_distance())
            if duel is not None:
                return duel                      # FTB336: a close strafe duel, left and right, no holds
        cm = CMOVE.sticks(self, now, self.aim_distance(), fwd, STRAFE_CHANCE.get(self.ident.persona.key, 0.45),
                          self.gun == "sniper" and not getattr(self.trigger, "auto", False))
        if cm is not None:
            return cm                            # FTB524: moving in every close fight; a sniper peeks
        if BSW.on("sniper_hold") and AIMT.sniper_holds(self.gun, getattr(self.trigger, "auto", False), self.aim_distance()):
            if BSW.on("sniper_peek"):
                return AIMT.sniper_peek(self, now)   # FTB338: holds, a step aside, holds again
            return 0, 0                          # FTB338: a scoped single-shot rifle at range stops to shoot
        if now >= getattr(self, "spell_until", 0.0):
            strafe = self.rng.random() < STRAFE_CHANCE.get(self.ident.persona.key, 0.45)
            self.spell = "strafe" if strafe else "hold"
            self.spell_until = now + (self.rng.uniform(0.8, 2.0) if strafe else self.rng.uniform(0.6, 1.8))
            if strafe and (self.rng.random() < 0.4 or not getattr(self, "strafe_dir", 0)):
                self.strafe_dir = self.rng.choice((-1, 1))
            self.strafe_mag = int(127 * self.rng.uniform(0.6, 0.75))
        if self.spell == "strafe":
            return 0 if fwd < 0 else fwd // 2, self.strafe_dir * self.strafe_mag
        return (fwd if fwd > 0 else 0), 0     # hold still, or keep advancing, while shooting

    @staticmethod
    def axis(current, value):
        """Hysteresis for one stick axis: push past 0.5, keep while above 0.2, else release."""
        if current and value * current > 0 and abs(value) > 0.2:
            return current
        if value > 0.5:
            return 127
        if value < -0.5:
            return -127
        return 0

    def unstick(self, now):
        """Stuck detection: wanting to move but under UNSTICK_M of progress in UNSTICK_S. The
        bot backs off from the wall for a moment (opposite the way it was pushing), then the brain
        steers again from there; the second time running it also drops its destination so the
        brain picks another. Never answered by crouching or waiting."""
        if not BSW.on("stuck_recovery") or self.raised or now - getattr(self, "fire_t", -99.0) < 2.0 \
                or getattr(self, "spotted", None) is not None:
            self.stuck_mark = None               # fighting: strafing back and forth is not being stuck
            return
        if BSW.on("watchdog"):
            return self.watchdog(now)
        mark = getattr(self, "stuck_mark", None)
        if mark is None or now - mark[0] > UNSTICK_S:
            if mark is not None and math.hypot(self.pos[0] - mark[1], self.pos[2] - mark[2]) < UNSTICK_M * coords.UNITS:
                self.stuck_n = getattr(self, "stuck_n", 0) + 1
                self.backoff_until = now + 0.5
                self.stat("unstick")
                if self.stuck_n >= 2:
                    self.stuck_n = 0
                    try:
                        self.brain.forget_destination()
                    except Exception:
                        pass
            else:
                self.stuck_n = 0
            self.stuck_mark = (now, self.pos[0], self.pos[2])

    def watchdog(self, now):
        """One staged fail-safe for a bot that wants to move and makes no progress (under
        WATCH_M from where the episode began), fights and timed actions excepted:
          1 after WATCH_STAGES[0] s: step back and plan again to the same goal;
          2 after WATCH_STAGES[1] s: another goal of the same kind;
          3 after WATCH_STAGES[2] s: drop the goal as unreachable for a while, pick anew;
          4 after WATCH_STAGES[3] s: brain state reset as on a respawn (never a teleport).
        Each stage is logged once per episode with where and what, and counted (stats
        watchdog_1..4), so the session score shows how often and where."""
        if getattr(self.demo, "last_goal", None) is not None and getattr(self.demo.last_goal, "busy", False):
            self.stuck_mark = None               # planting or defusing
            return
        if getattr(self, "room_noted", False):
            self.stuck_mark = None               # spawn_rooms (FTB234): walking out of a room the nav does not have
            return
        mark = getattr(self, "stuck_mark", None)
        moved = mark is not None and math.hypot(self.pos[0] - mark[1], self.pos[2] - mark[2]) >= WATCH_M * coords.UNITS
        dither = dithering(self, now)            # FTB283: tracked on every pass
        if moved and BSW.on("goal_progress") and hasattr(self, "path_progress") and not self.path_progress(now) \
                and not goal_moved_on(self):
            moved = False                        # moving, but no shorter way to go: not progress (FTB158)
        if moved and dither:
            moved = False                        # to and fro on one spot: no progress (FTB283)
        if mark is None or moved:
            self.stuck_mark = (now, self.pos[0], self.pos[2])
            self.watch_stage = 0
            self.left_mark = (self.path_left() if hasattr(self, "path_left") else None, False)
            self.goal_mark = watch_goal(self)
            self.wedge_at = None
            return
        stuck_for = now - mark[0]
        stage = getattr(self, "watch_stage", 0)
        if stage >= len(WATCH_STAGES) or stuck_for < WATCH_STAGES[stage]:
            return
        stage += 1
        rep = getattr(self, "watch_repeat", None)
        if stage == 1 and rep is not None and BSW.on("goal_progress") and now - rep[0] <= REPEAT_S and \
                math.hypot(self.pos[0] - rep[1], self.pos[2] - rep[2]) <= REPEAT_M * coords.UNITS:
            # FTB166: stepping back must not reset the climb (50 s of stage 1 at Silent Canyon's
            # SEAL spawn exit): a stage 1 again near the last stage soon after goes on past it
            stage = min(rep[3] + 1, len(WATCH_STAGES))
        self.watch_stage = stage
        self.watch_repeat = (now, self.pos[0], self.pos[2], stage)
        self.stat("watchdog_%d" % stage)
        st = getattr(self.brain, "state", None)
        goal = getattr(st, "dest", None) or getattr(st, "guard_spot", None)
        what = {1: "step back, plan again", 2: "another goal", 3: "goal unreachable, pick anew",
                4: "brain reset"}[stage]
        self.link.note("watchdog %d after %.1f s at (%.0f, %.0f, %.0f)%s: %s" % (
            stage, stuck_for, self.pos[0], self.pos[1], self.pos[2],
            "" if goal is None else " goal (%.0f, %.0f)" % (goal.x * 10, goal.y * 10), what))
        if stage >= 2:
            LEARNCOST.note(getattr(self, "nav", None), self.pos[0], self.pos[2], LEARNCOST.STAGE_W)   # FTB284
        if stage == 1:
            self.wedge_at = (self.pos[0], self.pos[2])
        try:
            if stage == 1:
                if hasattr(self.brain, "nav"):
                    self.brain.nav.clear()
                if BSW.on("steady_steer") and self.pos is not None and getattr(self, "nav", None) is not None:
                    self.side_step(now)              # re-plan, and a side step to the open side
                else:
                    self.backoff_until = now + 0.5
            elif stage == 2:
                if not BSW.on("steady_steer"):
                    self.backoff_until = now + 0.4
                self.brain.forget_destination()
            elif stage == 3:
                self.brain.forget_destination(unreachable=True)
                w = getattr(self, "wedge_at", None)
                if BSW.on("wedge_out") and w is not None and \
                        math.hypot(self.pos[0] - w[0], self.pos[2] - w[1]) < WEDGE_M * coords.UNITS:
                    # FTB285: not moved since stage 1: re-plans free nothing, so the move out
                    # comes now, not after stage 4's wait and two more resets
                    self.link.note("wedge_out: %.1f m moved since stage 1 at (%.0f, %.0f, %.0f)" % (
                        math.hypot(self.pos[0] - w[0], self.pos[2] - w[1]) / coords.UNITS,
                        self.pos[0], self.pos[1], self.pos[2]))
                    self.stat("wedge_out")
                    self.resets_at = (self.pos[0], self.pos[2], RESETS_HERE)
                    self.reset_here(now)
            else:
                self.brain = self.ident.make_brain(self.routes, self.catalog)
                self.stuck_mark = None
                self.reset_here(now)
        except Exception:
            pass

    def reset_here(self, now):
        """FTB172: stage 4 at most twice at one place (within REPEAT_M); the third time the bot is
        moved onto the nearest walkable cell centre (Silent Canyon: nine resets, every 2.5 s, on
        a spawn point off the grid)."""
        if not BSW.on("off_grid_exit") or self.pos is None:
            return
        last = getattr(self, "resets_at", None)
        if last is not None and math.hypot(self.pos[0] - last[0], self.pos[2] - last[1]) <= REPEAT_M * coords.UNITS:
            count = last[2] + 1
        else:
            count = 1
        self.resets_at = (self.pos[0], self.pos[2], count)
        if count <= RESETS_HERE:
            return
        try:
            n = self.nav.nearest_node(*self.pos)
        except Exception:
            n = None
        if n is None:
            return
        cx, cy, cz = self.nav.pos(n)
        to = n
        if BSW.on("reset_elsewhere") and math.hypot(cx - self.pos[0], cz - self.pos[2]) <= RESET_SAME:
            # FTB266: the stuck cell's own centre freed nothing (Rockslide (826, 892): four moves
            # to the same centre, 56 s and 119 s wedges); go to the most open next cell instead
            best = None
            try:
                for m, _cost in self.nav.neighbors(n, use_ladders=False, allow_drops=False):
                    mx, my, mz = self.nav.pos(m)
                    if abs(my - cy) > 12.0:
                        continue
                    key = (self.nav.clearance(m), -math.hypot(mx - self.pos[0], mz - self.pos[2]))
                    if best is None or key > best[0]:
                        best = (key, (mx, my, mz), m)
            except Exception:
                best = None
            if best is not None:
                cx, cy, cz = best[1]
                to = best[2]
        if BSW.on("move_main"):
            got = main_exit(self, to, now)
            if got is not None:
                to, (cx, cy, cz) = got
        self.link.note("brain reset %d times at (%.0f, %.0f, %.0f): moved to the cell at (%.1f, %.1f, %.1f)" % (
            count, self.pos[0], self.pos[1], self.pos[2], cx, cy, cz))
        self.stat("reset_moved")
        LEARNCOST.note(getattr(self, "nav", None), self.pos[0], self.pos[2], LEARNCOST.RESET_W)   # FTB284
        self.pos = (cx, cy, cz)
        self.resets_at = None
        self.__dict__.setdefault("moves_tried", {})[to] = now   # FTB287

    def diagonal_steps(self, now, fwd, side, f, r):
        """Clayton (2026-11-16): bots glide too smoothly on a diagonal. Players on a PSP nub
        hold a diagonal only in short spells and fall back to the stronger axis in between, so a
        long diagonal reads as forward-and-strafe steps. Here a diagonal lasts DIAG_SPELL s, then
        the weaker axis is let go for DIAG_GAP s (the stronger one keeps going)."""
        if not (fwd and side):
            self.diag_t = None
            return fwd, side
        t0 = getattr(self, "diag_t", None)
        if t0 is None:
            self.diag_t = now
            self.diag_len = self.rng.uniform(*DIAG_SPELL)
            self.diag_gap = self.rng.uniform(*DIAG_GAP)
            return fwd, side
        k = now - t0
        if k < self.diag_len:
            return fwd, side
        if k < self.diag_len + self.diag_gap:
            return (fwd, 0) if abs(f) >= abs(r) else (0, side)
        self.diag_t = None                   # a new spell next time
        return fwd, side

    def off_grid_exit(self):
        """FTB172: the nearest walkable cell centre (game units) when the bot stands on no nav
        cell at all, else None. Under a deck node_at gives the deck's cell, so decks are not
        off the grid."""
        if self.pos is None or getattr(self, "nav", None) is None:
            return None
        x, y, z = self.pos
        try:
            if self.nav.node_at(x, y, z) is not None:
                return None
            n = self.nav.nearest_node(x, y, z)
            return None if n is None else self.nav.pos(n)
        except Exception:
            return None

    def room_exit(self, now=None):
        """FTB234 (switch spawn_rooms): the next place toward the way out while the bot stands in
        a room the nav has no cells for (Tripwire's oil-rig room), else None. One note a visit.

        FTB346 (switch room_stall): the walk out mutes the fail-safe, so a walk that gets nowhere
        must end. Cloud test rig, Tripwire run-20261118-110756: bots 01 and 06 dropped off the
        deck by (160, 75, 1515) into the pit under it at (89 to 104, 10, 1566 to 1587), part of
        the oil-rig room's walked lattice; exit_point kept giving a place a step off that the
        body never reached, and they stood 97 s and 86 s with no fail-safe stage until the log
        ended. Now a walk out that moves the body under ROOM_STALL_M in ROOM_STALL_S is given up
        at that spot (until the body is ROOM_GIVE_M from it, or respawns): normal routing and
        the staged fail-safe take over, up to its brain reset."""
        if self.pos is None or getattr(self, "nav", None) is None:
            return None
        x, z = self.pos[0], self.pos[2]
        given = getattr(self, "room_given", None)
        if given is not None:
            if math.hypot(x - given[0], z - given[1]) < ROOM_GIVE_M * coords.UNITS and BSW.on("room_stall"):
                self.room_noted = False
                return None
            self.room_given = None
        try:
            to = ROOMS.exit_point(self.nav, self.pos[0], self.pos[1], self.pos[2])
        except Exception:
            to = None
        if to is not None and now is not None and BSW.on("room_stall"):
            mark = getattr(self, "room_mark", None)
            if mark is None or now - mark[0] > 2.0 * ROOM_STALL_S or \
                    math.hypot(x - mark[1], z - mark[2]) >= ROOM_STALL_M * coords.UNITS:
                self.room_mark = (now, x, z, now)
            else:
                self.room_mark = mark[:3] + (now,)
                if now - mark[0] >= ROOM_STALL_S:
                    self.room_given, self.room_mark = (x, z), None
                    self.stat("room_stall")
                    self.link.note("room walk stalled %.1f s at (%.1f, %.1f, %.1f): routing and the fail-safe take over" % (
                        now - mark[0], self.pos[0], self.pos[1], self.pos[2]))
                    self.room_noted = False
                    return None
        if to is None:
            self.room_noted = False
            self.room_mark = None
        elif not getattr(self, "room_noted", False):
            self.room_noted = True
            self.stat("room_exit")
            self.link.note("in a room the nav does not have at (%.1f, %.1f, %.1f): walking out" % self.pos)
        return to

    def off_grid_step(self, exit_to, nx, nz):
        """Height for a step off the grid toward exit_to: any step that gets closer is taken
        (the floor height of the cell once on it, else eased toward the centre's height)."""
        x, y, z = self.pos
        left = math.hypot(exit_to[0] - x, exit_to[2] - z)
        after = math.hypot(exit_to[0] - nx, exit_to[2] - nz)
        if after >= left:
            return None
        h = LEVELS.floor_at(self.nav, nx, y, nz)
        if h is not None:
            return h
        return y + (exit_to[1] - y) * min(1.0, (left - after) / max(left, 1e-6))

    def integrate(self, now):
        """Pad model: heading turns toward the brain's yaw at most at the game's turn rate, and the
        soldier moves along heading/strafe from the sticks at the measured speed for its stance."""
        dt = min(0.1, max(0.0, now - getattr(self, "last_int", now)))
        self.last_int = now
        if dt <= 0.0:
            return
        self.turn_ahead = 0.0
        if CLIMB.advance(self, now, dt):         # climb_moves: a climb, ladder or drop owns the position
            return
        want = wrap_angle(self.target_yaw + NERVE.swing(self, now) - self.yaw)   # FTB436: a jumpy turn swings past
        calm = BSW.on("human_turn") and not getattr(self, "raised", False) and \
            now - getattr(self, "fire_t", -99.0) >= 1.5
        if calm:
            step = human_turn_step(self, want, dt)   # a module function, so test stubs that borrow integrate keep working
        else:
            self.ht_rate = self.ht_R = 0.0          # fights keep the game's turn rate (difficulty unchanged)
            step = max(-MAX_TURN * dt, min(MAX_TURN * dt, want))
        self.yaw = wrap_angle(self.yaw + step)
        self.turn_rate = step / dt
        # FTB262: the turn still to come over the next heading slot (rad/s), what the other screen
        # should turn by until the next heading arrives
        left = wrap_angle(self.target_yaw - self.yaw)
        if calm:
            # human_turn: the thumb's own rate, never more than finishes the turn within the slot
            r = abs(getattr(self, "ht_rate", 0.0))
            self.turn_ahead = math.copysign(min(r, abs(left) / TURN_AHEAD_S), left) if r else 0.0
        else:
            self.turn_ahead = max(-MAX_TURN, min(MAX_TURN, left / TURN_AHEAD_S))
        steady = BSW.on("steady_steer") and getattr(self, "steer_mode", None) is not None
        if steady:
            self.stick = self.steady_sticks(now)
        room_to = self.room_exit(now) if hasattr(self, "room_exit") else None  # spawn_rooms (FTB234): in a room the nav does not have
        exit_to = room_to or (self.off_grid_exit() if BSW.on("off_grid_exit") and hasattr(self, "off_grid_exit") else None)
        if exit_to is not None:
            # FTB172: on no nav cell (a spawn point off the grid, a knock-back, a cell masked
            # later) every step lands in the same off-grid cell and the step rule refuses it, so
            # the bot stood on the spawn until killed. It walks straight to the nearest walkable
            # cell centre first, and that step is never refused; then normal routing.
            d = math.atan2(exit_to[2] - self.pos[2], exit_to[0] - self.pos[0])
            if steady:
                self.steer_mode = ("world", d)
                self.slide = None
                self.neutral_until = -1.0
                self.stick = self.quantize(wrap_angle(d - self.yaw), now)
            else:
                rel = wrap_angle(d - self.yaw)
                self.stick = (int(round(127 * math.cos(rel))), int(round(127 * math.sin(rel))))
            if room_to is not None:
                pass                                 # room_exit notes it
            elif not getattr(self, "off_grid_noted", False):
                self.off_grid_noted = True
                self.stat("off_grid")
                self.link.note("off the nav grid at (%.1f, %.1f, %.1f): walking to the cell at (%.1f, %.1f)" % (
                    self.pos[0], self.pos[1], self.pos[2], exit_to[0], exit_to[2]))
        else:
            self.off_grid_noted = False
        if exit_to is None and BSW.on("footsteps") and getattr(getattr(self, "last_intent", None), "quiet", "") == "walk" \
                and not self.raised and now - self.fire_t >= 1.5:
            self.stick = FOOT.stick(self.stick)      # FTB426: a walk near the enemy, part stick
        fwd, side = self.stick
        if fwd or side:
            fx, fy = math.cos(self.yaw), math.sin(self.yaw)
            dx = fwd * fx - side * fy
            dy = fwd * fy + side * fx
            k = math.hypot(dx, dy)
            # partial stick is slower (measured: half stick about 83 % of full speed)
            push = min(1.0, max(abs(fwd), abs(side)) / 127.0)
            target = direction_speed(fwd, side) * STANCE_SCALE[self.stance] * (0.65 + 0.35 * push)
            # short ramp instead of instant velocity (about 0.1 s to full speed; a longer ramp
            # makes the other screen, which extrapolates from the sticks, run ahead of us)
            self.speed = getattr(self, "speed", 0.0)
            self.speed += (target - self.speed) * min(1.0, dt / 0.05)
            sp = self.speed * dt / k
            nx, nz = self.pos[0] + dx * sp, self.pos[2] + dy * sp
            # the step rule, passing under decks whose height the grid gives to the walkway's cells
            mesh = getattr(self.world, "mesh", None)
            if room_to is not None:
                ny = ROOMS.exit_step(self.nav, self.pos[0], self.pos[1], self.pos[2], room_to, nx, nz, mesh)
            elif exit_to is not None:
                ny = self.off_grid_step(exit_to, nx, nz)
            else:
                ny = LEVELS.step_height(self.nav, self.pos[0], self.pos[1], self.pos[2], nx, nz, mesh)
                if ny is None and CLIMB.begin(self, now, nx, nz):   # a climb ledge or a drop on our path
                    return
            if ny is not None:
                self.pos = (nx, ny, nz)
            else:
                # blocked: slide along the wall instead of standing against it (Clayton: bots
                # hang on walls and corners, crouch or angle back and forth)
                slid = LEVELS.slide_step(self.nav, self.pos[0], self.pos[1], self.pos[2],
                                         nx - self.pos[0], nz - self.pos[2], mesh) if BSW.on("wall_slide") else None
                if slid is not None and steady:
                    slid = SLIDEKEEP.keep(self, now, slid, mesh)   # FTB303: a slide keeps its side
                if slid is not None:
                    if steady:
                        # the sticks sent show the slide, which then owns them for its spell
                        self.stick = self.start_spell(now, math.atan2(slid[2] - self.pos[2], slid[0] - self.pos[0]))
                    self.pos = slid
                else:
                    self.stick = (0, 0)
                    if steady:
                        self.neutral_until = now + NEUTRAL_HOLD_S   # neutral, not run-neutral-run
                        self.stop_t = now
                        self.slide = None
            self.unstick(now)
        else:
            self.speed = 0.0
            PUSH.standing(self, now)                 # push_out (FTB235): a standing body keeps a body's width from walls
            if BSW.on("unfreeze") and (self.wants_to_move(now) or plan_blocked(self, now)):
                # held still by a yield, easing or a stick rule while the brain wants to go: the
                # fail-safe keeps counting (run 1: zero sticks reset it and nothing ever fired)
                self.unstick(now)
            elif not dither_held(self, now):
                self.stuck_mark = None           # standing on purpose is not being stuck
        IDLE.check(self, now)                    # FTB289: never standing still with no purpose
        self.move = Vec3(*((fwd / 127.0, side / 127.0) if (fwd or side) else (0.0, 0.0)), 0.0)

    def return_fire(self, it, now):
        """Any persona fights back: when an enemy is in sight (or just shot us) within the weapon's
        range and the brain is not already shooting, face him and open fire after a human
        reaction delay. Keeps the fight going whatever the persona's plans are."""
        target, dist = None, 1e9
        me = self.vec(*self.pos)
        for r in self.remotes.values():
            if r.life != 1 or not self.enemy(r):
                continue
            if not self.revealed(r):
                continue
            if not FSIGHT.takes(self, r, now):
                continue                        # FTB535: not noticed yet (view cone, grass, dark, low)
            d = me.dist(self.vec(r.x, r.y, r.z))
            if d < dist:
                target, dist = r, d
        stick = BSW.on("target_stick")
        if stick and target is not None and getattr(self, "spotted", None) not in (None, target.obj):
            # FTB481: stay on the man being fought while he is still in view and not much farther
            # than the nearest (a player does not flick between two enemies every tick)
            cur = self.remotes.get(self.spotted)
            if cur is not None and cur.life == 1 and self.enemy(cur) and self.revealed(cur):
                dc = me.dist(self.vec(cur.x, cur.y, cur.z))
                if dc <= dist * TARGET_STICK_K + TARGET_STICK_M:
                    target, dist = cur, dc
        if target is None or dist > min(ENGAGE_RANGE.get(self.gun, 60.0), self.trigger.max_engage()):
            if getattr(self, "spotted", None) is not None:
                self.lost_t = now
            self.spotted = None
            return
        if getattr(self, "spotted", None) != target.obj:
            reacquire = now - getattr(self, "lost_t", -99.0) < 3.0 and getattr(self, "last_target", None) == target.obj
            if stick:
                # FTB481: back on a man fought in the last 3 s is a reacquire, whoever came between
                recent = self.__dict__.setdefault("fought_t", {})
                old_t = getattr(self, "spotted", None)
                if old_t is not None:
                    recent[old_t] = now
                reacquire = reacquire or now - recent.get(target.obj, -99.0) < 3.0
            self.spotted = target.obj
            self.spotted_t = now
            self.react = self.rng.uniform(0.25, 0.5) if reacquire else self.rng.uniform(0.35, 0.9)
            self.react *= FSIGHT.react_scale(self, target)     # FTB535: the brain's notice was the reaction
            if not reacquire:
                self.aim_err0 = math.radians(self.rng.uniform(3.0, 7.0)) * self.rng.choice((-1, 1))
                self.aim_tau = self.rng.uniform(0.4, 1.0) / 3.0
            self.last_target = target.obj
        st = target.stance
        if BSW.on("wall_rules") and not self.in_sight(target, now):
            # out of sight: look at where he was last seen (or where he shot us from), not at his
            # live position through the wall, and hold fire (Clayton: "they lock on me around corners")
            last = getattr(target, "seen_pos", None) if now - getattr(target, "seen_t", -99.0) < 1.5 else None
            last = last or getattr(target, "hit_pos", None) or (target.x, target.y, target.z)
            t = self.vec(*last)
            self.target_yaw = math.atan2(t.y - me.y, t.x - me.x)
            self.pitch = math.atan2((t.z + AIMT.aim_height(st, EYE[st], BODY_H[st])) - (me.z + EYE[self.stance]), max(0.1, dist))
            self.raised = True
            return
        t = self.vec(target.x, target.y, target.z)
        self.target_yaw = math.atan2(t.y - me.y, t.x - me.x) + self.rng.gauss(0.0, 0.03)
        self.pitch = math.atan2((t.z + AIMT.aim_height(st, EYE[st], BODY_H[st])) - (me.z + EYE[self.stance]), max(0.1, dist))
        if LOCK.target(self, now) is not None:  # FTB523: locked on, the heading follows him without the hand's noise
            self.target_yaw, self.pitch = LOCK.aim(self, target, EYE[self.stance], BODY_H[st],
                                                   AIMT.aim_height(st, EYE[st], BODY_H[st]))
        aimed = abs(wrap_angle(self.target_yaw - self.yaw)) < math.radians(12)
        if now - self.spotted_t >= self.react and aimed:
            self.wants_fire = True
            self.raised = True

    def hit_part(self, r, dist_m):
        """Body part byte (0x10 | part) from what real players' Hits credited (737 of Clayton's and
        the real client's Hits, table in work/re/notes/mp-crosscheck-notes.md): by the shooter's
        stance (animation index), whether it moves, and range. Standing still: head 18 %, torso
        67 %, limbs 15 % (parts 1/2/4/5 about 25/30/29/16); standing and moving: torso only;
        crouched: fewer heads, more limbs. Bots take the head share scaled by HEAD_SCALE and only
        with a settled aim (one head hit kills)."""
        moving = math.hypot(getattr(self, "move", Vec3()).x, getattr(self, "move", Vec3()).y) > 0.1
        head, limb = HIT_PART_SHARE[("moving" if moving else "still") if self.stance == "stand" else self.stance]
        if dist_m < 15.0:
            head, limb = head * 0.8, limb * 0.7
        else:
            head, limb = head * 1.1, limb * 1.3
        settled = abs(self.aim_error(self.clock())) < math.radians(2.0)
        head *= HEAD_SCALE if settled else 0.0
        x = self.rng.random()
        if x < head:
            return 0x10                          # head
        if x < head + limb:
            return 0x10 | self.rng.choices((1, 2, 4, 5), weights=(25, 30, 29, 16))[0]
        return 0x13                              # torso

    def shown_eye(self):
        """The eye point other screens see (brain coordinates): the last sent position with the
        last sent stance; None before anything was sent."""
        sent = getattr(self, "sent", {}) or {}
        sx, sy, sz = sent.get(0), sent.get(1), sent.get(2)
        if sx is None or sz is None:
            return None
        if sy is None:
            sy = self.pos[1]
        st = sent.get("stance") or self.stance
        v = self.vec(sx, sy, sz)
        return Vec3(v.x, v.y, v.z + EYE.get(st, EYE[self.stance]))

    def stance_shown(self):
        """The stance record for the stance the bot shoots in has gone out (FTB163)."""
        if not BSW.on("wall_rules"):
            return True
        sent = (getattr(self, "sent", {}) or {}).get("stance")
        return sent is None or sent == self.stance

    def claim_eyes(self, r):
        """(live eye, shown eye, target feet, head height, chest height) in game units: the
        points a claimed Hit stands on, as the note logs them and the audit re-checks them."""
        x, y, z = self.pos
        le = (x, y + EYE[self.stance] * coords.UNITS, z)
        sent = getattr(self, "sent", {}) or {}
        sx, sy, sz = sent.get(0, x), sent.get(1, y), sent.get(2, z)
        if sx is None or sz is None:
            sx, sy, sz = x, y, z
        se = (sx, (sy if sy is not None else y) + EYE.get(sent.get("stance") or self.stance, EYE[self.stance]) * coords.UNITS, sz)
        hh = EYE[r.stance] * coords.UNITS
        return le, se, (r.x, r.y, r.z), hh, hh * 0.7

    def claim_points(self, r):
        """The points a claimed Hit was checked between (game units), for the audit to re-check
        exactly: live eye, shown eye, target head and chest."""
        try:
            le, se, t, hh, ch = self.claim_eyes(r)
            return " | live %.3f %.3f %.3f shown %.3f %.3f %.3f target %.3f %.3f %.3f head %.1f chest %.1f" % (
                le + se + t + (hh, ch))
        except Exception:
            return ""

    def claim_refused(self, r):
        """hit_margin (FTB170): the last look before a Hit goes out, made in game units on the
        very points the note logs (the audit's re-check then cannot disagree with the runner).
        From the live eye and from the shown eye the line to his head or to his chest must be
        clear, and clear HIT_MARGIN to either side of it (the line moved sideways, both ends):
        the other screen draws the shooter and its target a little off from what we hold, so a
        line that only just passes an edge is a shot through that edge over there. Returns None
        when the Hit stands, "line" when the line itself is blocked, "margin" for a graze."""
        mesh = getattr(self.world, "mesh", None)
        if mesh is None:
            return None
        try:
            le, se, t, hh, ch = self.claim_eyes(r)
            see = getattr(mesh, "sight", mesh.visible)     # FTB217: the bullet's rule, as the first look
            worst = None
            for eye in (le, se):
                got = "line"
                for h in (hh, ch):
                    q = (t[0], t[1] + h, t[2])
                    if not see(eye, q):
                        continue
                    got = "margin"
                    dx, dz = q[0] - eye[0], q[2] - eye[2]
                    n = math.hypot(dx, dz)
                    if n < 1e-6:
                        got = None
                        break
                    px, pz = -dz / n * HIT_MARGIN, dx / n * HIT_MARGIN
                    if see((eye[0] + px, eye[1], eye[2] + pz), (q[0] + px, q[1], q[2] + pz)) and \
                            see((eye[0] - px, eye[1], eye[2] - pz), (q[0] - px, q[1], q[2] - pz)):
                        got = None
                        break
                if got == "line":
                    return "line"
                worst = worst or got
            return worst
        except Exception:
            return None

    def body_in_line(self, eye, r):
        """A clear collision-mesh line from our eye to his head or chest (either is enough)."""
        t = self.vec(r.x, r.y, r.z)
        for h in (EYE[r.stance], EYE[r.stance] * 0.7):
            try:
                if self.world.line_of_sight(eye, Vec3(t.x, t.y, t.z + h)):
                    return True
            except Exception:
                return False
        return False

    def in_sight(self, r, now):
        """He is in a clear line right now (checked at most every SIGHT_EVERY_S)."""
        if now - getattr(r, "sight_t", -99.0) >= SIGHT_EVERY_S:
            r.sight_t = now
            me = self.vec(*self.pos)
            r.sight_ok = self.body_in_line(Vec3(me.x, me.y, me.z + EYE[self.stance]), r) and \
                not self.smoke_between(me, self.vec(r.x, r.y, r.z), now)
            if r.sight_ok:
                r.sight_seen_t = now
        return now - getattr(r, "sight_seen_t", -99.0) <= SIGHT_GRACE_S

    def sight_to_fire(self, now):
        """The trigger needs the target in sight now (SIGHT_GRACE_S after it goes): the brain's
        own trigger with no runner target needs any enemy in a clear line."""
        if not BSW.on("wall_rules"):
            return True
        r = self.remotes.get(getattr(self, "spotted", None)) if getattr(self, "spotted", None) is not None else None
        if r is not None:
            if r.life != 1:
                return False
            if self.in_sight(r, now):
                return True
            if BSW.on("steady_sight"):
                seen = getattr(r, "sight_seen_t", -99.0)
                return now - seen <= STEADY_SIGHT_S and seen - getattr(self, "round_t", -99.0) < STEADY_SIGHT_FIRING_S
            return False
        return any(x.life == 1 and self.enemy(x) and self.in_sight(x, now) for x in list(self.remotes.values())[:16])

    def aim_distance(self):
        """Distance (m) to the soldier being shot at (the spotted target), else to the nearest
        living enemy: the range gate is for the target, not for whoever happens to be closest."""
        r = self.remotes.get(getattr(self, "spotted", None)) if getattr(self, "spotted", None) is not None else None
        if r is not None and r.life == 1 and self.pos is not None:
            return self.vec(*self.pos).dist(self.vec(r.x, r.y, r.z))
        return self.target_distance()

    def target_distance(self):
        me = self.vec(*self.pos)
        best = 999.0
        for r in self.remotes.values():
            if r.life == 1 and self.enemy(r):
                best = min(best, me.dist(self.vec(r.x, r.y, r.z)))
        return best

    def shoot(self, now, it):
        self.shots = (getattr(self, "shots", 0) + 1) & 0xFF
        self.round_t = now                  # FTB480: when the last round went out
        self.pending_shot = True
        for _ in range(weapons.PELLETS if weapons.is_shotgun(self.weapon_name) else 1):
            self.shoot_round(now)

    def aim_error(self, now):
        """Settling aim error (radians): large on a fresh target, decaying exponentially."""
        e0 = getattr(self, "aim_err0", 0.0)
        tau = getattr(self, "aim_tau", 0.25)
        return e0 * math.exp(-max(0.0, now - getattr(self, "spotted_t", now)) / max(0.05, tau))

    def scope_jitter(self, now, jitter, moving):
        """FTB215 (player report, 2026-11-16: snipers were scary at long range when the player
        was good, much more accurate than rifles, no spray, capable but not overpowered). A bot
        with a single-shot sniper rifle that stands still and has had its man in the scope for
        SCOPE_SETTLE holds the rifle on him: the thumb-on-a-nub jitter drops to SCOPE_SIGMA.
        Walking, dazed, a fresh target or the shot just fired put the jitter back; a running
        target is harder. Rounds a minute are unchanged, so the gain is per shot only."""
        if self.gun != "sniper" or getattr(self.trigger, "auto", False):
            return jitter
        last = getattr(self, "scope_shot_t", -99.0)
        self.scope_shot_t = now
        if moving or now < self.dazed_until:
            return jitter
        level = getattr(getattr(self.ident, "skill", None), "level", 0.45)
        settle = SCOPE_SETTLE[0] - (SCOPE_SETTLE[0] - SCOPE_SETTLE[1]) * level
        if now - getattr(self, "spotted_t", now) < settle or now - last < SCOPE_RESETTLE:
            return jitter
        sigma = math.radians(SCOPE_SIGMA[0] - (SCOPE_SIGMA[0] - SCOPE_SIGMA[1]) * level)
        if BSW.on("sniper_steady"):
            sigma *= AIMT.SCOPE_K                    # FTB335: a settled scope a little steadier (player report)
        if self.stance != "stand":
            sigma *= 0.8                             # crouched or prone: a rest for the rifle
        r = self.remotes.get(getattr(self, "spotted", None))
        if r is not None and (getattr(r, "fwd", 0) or getattr(r, "side", 0)):
            sigma *= SCOPE_RUNNER                    # he is running
        if r is not None and self.pos is not None:
            d = math.hypot(r.x - self.pos[0], r.z - self.pos[2])
            sigma *= max(1.0, min(SCOPE_NEAR_MAX, SCOPE_NEAR / max(1.0, d)))     # a scope is clumsy close in
        return min(jitter, sigma)

    def shoot_round(self, now):
        moving = 1.0 if math.hypot(getattr(self, "move", Vec3()).x, getattr(self, "move", Vec3()).y) > 0.1 else 0.0
        cone = self.trigger.cone(SPREAD_BY_STANCE[self.stance], moving)
        cone *= 1.0 + 0.5 * moving                       # own movement throws the aim off more
        # a thumb on a PSP nub: steady tracking jitter of a few degrees on top of the weapon's cone
        # (tuned to about 20-35 % of rounds landing at 20-40 m for an average bot)
        if not hasattr(self, "aim_sigma"):
            level = getattr(getattr(self.ident, "skill", None), "level", 0.45)
            self.aim_sigma = math.radians(self.rng.uniform(2.2, 3.0) * (1.45 - 0.7 * level))
        jitter = self.aim_sigma * (4.0 if now < self.dazed_until else 1.0)
        if BSW.on("aim_tune"):
            # FTB329: a still bot that has held its man a moment sets its aim at range
            held, dist = 0.0, None
            if getattr(self, "spotted", None) is not None:
                held, dist = now - getattr(self, "spotted_t", now), self.aim_distance()
            jitter *= AIMT.set_factor(getattr(getattr(self.ident, "skill", None), "level", 0.45), held,
                                      dist, moving, self.stance != "stand",
                                      now < self.dazed_until, weapons.is_shotgun(self.weapon_name))
        if BSW.on("strafe_duel"):
            # FTB336: a man strafing close in is harder to track
            sp = self.remotes.get(getattr(self, "spotted", None)) if getattr(self, "spotted", None) is not None else None
            if sp is not None:
                jitter *= SDUEL.track_factor(sp, self.aim_distance())
        if BSW.on("steady_scope"):
            jitter = self.scope_jitter(now, jitter, moving)
        lock = LOCK.target(self, now)
        if lock is not None:
            # FTB523: the lock-on holds the reticle on his chest; the round leaves inside the gun's cone
            r0 = lock[0]
            st0 = r0.stance
            yaw, pitch = LOCK.aim(self, r0, EYE[self.stance], BODY_H[st0], AIMT.aim_height(st0, EYE[st0], BODY_H[st0]))
            dy, dp = LOCK.spread(self, self.trigger.cone(SPREAD_BY_STANCE[self.stance], moving) * (4.0 if now < self.dazed_until else 1.0),
                                 LOCK.wobble(self, r0, lock[1]))      # FTB539: a crossing man pulls the lock off
            yaw, pitch = yaw + dy, pitch + dp
            self.stat("rounds_locked")
        else:
            yaw = self.yaw + self.aim_error(now) + self.rng.gauss(0.0, math.hypot(cone * 0.5, jitter))
            pitch = self.pitch + self.rng.gauss(0.0, math.hypot(cone * 0.5, jitter))
        slip = SLIPS.round_off(self, now)                # FTB427: a panic spray or a point-blank whiff goes wide
        yaw, pitch = yaw + slip[0], pitch + slip[1]
        shake = NERVE.round_off(self, now)               # FTB436: shaken by a Hit
        yaw, pitch = yaw + shake[0], pitch + shake[1]
        me = self.vec(*self.pos)
        eye_z = me.z + EYE[self.stance]
        best = None
        blocked = False
        for r in self.remotes.values():
            if r.life != 1 or not self.enemy(r):
                continue
            t = self.vec(r.x, r.y, r.z)
            rx, ry = t.x - me.x, t.y - me.y
            along = rx * math.cos(yaw) + ry * math.sin(yaw)
            if along <= 0.2 or abs(rx * math.sin(yaw) - ry * math.cos(yaw)) > BODY_R:
                continue
            st = r.stance
            z = eye_z + math.tan(pitch) * along - t.z
            if not -0.1 <= z <= BODY_H[st] + 0.1:
                continue
            if (BSW.on("wall_rules") and not self.body_in_line(Vec3(me.x, me.y, eye_z), r)) or \
                    (not BSW.on("wall_rules") and not self.revealed(r) and
                     not self.world.line_of_sight(Vec3(me.x, me.y, eye_z), Vec3(t.x, t.y, t.z + EYE[st]))):
                blocked = True                       # on line but behind the collision mesh
                continue
            if best is None or along < best[1]:
                best = (r, along, z > BODY_H[st] - 0.3)
        self.stat("rounds")
        if best is None:
            self.stat("rounds_missed")
            if blocked:
                self.stat("rounds_blocked")          # diagnosis for Bad Habit (0.081 vs 0.154 on Silent Canyon)
            return
        r, dist, head = best
        if BSW.on("wall_rules"):
            # FTB163: other screens show the shooter at its last SENT position and stance; a Hit
            # only if the line is clear from there too (doubt favours the human)
            shown = self.shown_eye()
            if shown is not None and not self.body_in_line(shown, r):
                self.stat("rounds_blocked_shown")
                self.stat("rounds_missed")
                return
        if BSW.on("wall_rules") and (getattr(r, "fwd", 0) or getattr(r, "side", 0)) and                 time.time() - getattr(r, "pos_t", time.time()) > STALE_POS_S:
            # he is running and his last position is old: no Hit claimed against where he was
            self.stat("rounds_stale")
            return
        if BSW.on("wall_rules") and BSW.on("hit_margin"):
            why = self.claim_refused(r)
            if why is not None:
                self.stat("rounds_blocked_" + why)
                self.stat("rounds_missed")
                if why == "line":
                    # the two checks above passed and this one, on the same points, did not:
                    # logged whole, it is the fault FTB170 is after
                    self.link.note("hit not claimed, the last check found the line blocked: soldier %d at %.1f m%s; "
                                   "position %.2f s old, sticks %s, stance %s" % (
                                       r.obj, dist, self.claim_points(r), time.time() - getattr(r, "pos_t", time.time()),
                                       (getattr(r, "fwd", 0), getattr(r, "side", 0)), r.stance))
                return
        code = weapons.hit_bytes(self.weapon_name, dist * coords.UNITS) or HIT_FALLBACK
        if code[1] == 0:
            self.stat("rounds_out_of_range")
            return                                  # out of range: the round does nothing
        if not self.live():
            self.stat("rounds_after_round")
            return
        part = self.hit_part(r, dist)
        payload = struct.pack("<HHBBBB", self.obj_base + 2, r.obj, code[0], code[1], code[2], part)
        head = part == 0x10
        self.link.send_reliable([build_dme(2, HIT_APP_ID, payload)], bflags=4)   # app messages ride block flags 4 (capture)
        self.stat("rounds_hit")
        self.stat("hit_m_%d" % min(4, int(dist // 10)))
        self.say("hit %d at %.1f m (%s)%s" % (r.obj, dist, "head" if head else "body", self.claim_points(r)))

    def head_due(self, now):
        """Whether heading may go out now. FTB264 (switch head_beat): slots on a steady 0.1 s beat,
        so 33 ms passes send every 0.1 s, not every 0.133 s; after a quiet spell the next change
        goes at once and the beat starts again there. Off: 0.1 s after the last heading sent."""
        if not BSW.on("head_beat"):
            return now - self.last.get("head", 0) >= HEAD_BEAT_S
        slot = self.last.get("head_slot")
        if slot is not None and now < slot - BEAT_SLACK_S:
            return False
        self.last["head_slot"] = slot + HEAD_BEAT_S if slot is not None and now - slot < HEAD_BEAT_S * 0.5 \
            else now + HEAD_BEAT_S
        return True

    def send_state(self, now):
        """Same cadence as the captured client: position every ~0.12 s while it changes by more
        than 2 units, heading + turn stick every 0.1 s while turning, sticks on change and every
        1.5 s, y alone every 5 s when idle; posture/action reliable on change."""
        seal = self.obj_base + 2
        msgs = []
        hold = LAG.stalled(self, now)             # FTB332: a weak link holds movement updates a moment
        x, y, z = self.pos
        if BSW.on("ground_snap") and self.alive:
            g = ground_y(getattr(self.world, "mesh", None), x, y, z)
            if g is not None:
                y = g                                # sent on the drawn floor, not under it
        if BSW.on("slope_body") and self.alive:   # FTB530: feet on the slope between updates too
            y = SLOPE.body_y(self.__dict__.setdefault("slope_state", {}),
                             getattr(self.world, "mesh", None), x, self.pos[1], z, now, y)
        if BSW.on("water_bed") and self.alive and self.in_water():
            # FTB370 (player report, 2026-11-18: bots running through the water on Rockslide
            # "bounce into the air out of the water like they're jumping"): the nav has the water's
            # SURFACE there, so the body went out up to 0.8 m over the bed, where the game puts a
            # wading player, and it drew him dropping and rising. Sent on the bed under him.
            b = bed_y(getattr(self.world, "mesh", None), x, z)
            if b is not None and 0.0 < y - b <= WATER_BED_MAX:
                y = b
        if now - self.last.get("pos", 0) >= 0.12 and not hold:
            fields = []
            if self.sent.get(0) is None or abs(self.sent[0] - x) > 2.0 or abs(self.sent[2] - z) > 2.0                     or (self.stick == (0, 0) and (self.sent[0], self.sent[2]) != (x, z)):
                fields += [(0, x), (2, z)]
            y_step = SLOPE.resend_at(bool(fields)) if BSW.on("slope_body") else 1.0
            if self.sent.get(1) is None or abs(self.sent[1] - y) > y_step or now - self.last.get("y", 0) >= 5.0:
                fields.append((1, y))
                self.last["y"] = now
            if fields:
                msgs.append(build_field_update(0, seal, sorted(fields)))
                for i, v in fields:
                    self.sent[i] = v
                self.last["pos"] = now
        heading = coords.yaw_to_heading(self.yaw)
        sign_fix = BSW.on("turn_stick_sign")
        if sign_fix:
            turn = turn_field(getattr(self, "turn_ahead", 0.0))
        else:
            turn = max(-37, min(37, int(round(math.degrees(getattr(self, "turn_rate", 0.0)) / TURN_DEG_PER_UNIT))))
        changed = self.sent.get(11) != heading or (sign_fix and self.sent.get(19, 0) != turn)
        if changed and not hold and self.head_due(now):
            aim = max(-127, min(127, int(round(math.degrees(self.pitch) * PITCH_UNITS_PER_DEG))))
            msgs.append(build_field_update(0, seal, [(11, heading), (19, turn), (21, aim)]))
            self.sent[11] = heading
            self.sent[19] = turn
            self.last["head"] = now
        if getattr(self, "pending_shot", False):
            msgs.append(build_field_update(0, seal, [(33, self.shots)]))
            self.pending_shot = False
        hand = 1 if getattr(self, "raised", False) else 2
        if self.sent.get(23) != hand:
            self.link.send_reliable([build_field_update(0, seal, [(23, hand)])])
            self.sent[23] = hand
        fwd, side = self.stick
        if not hold and (self.sent.get("sticks") != (fwd, side) or now - self.last.get("sticks", 0) >= 1.5):
            msgs.append(build_field_update(0, seal, [(18, fwd), (20, side)]))
            self.sent["sticks"] = (fwd, side)
            self.last["sticks"] = now
        # stance lives in the body state record (states 1/2/3); field 32 is the fire mode and
        # field 8 the gun in the hands, both set at spawn and unchanged by stance
        reloading = self.trigger.reloading(now)
        if (self.sent.get("stance") != self.stance or bool(self.sent.get("reload")) != reloading) and self.record_free(now) \
                and not CLIMB.holds_record(self):    # FTB224: a climb or a fall keeps its state until it ends
            if reloading and not self.sent.get("reload"):
                self.rec.variant = self.rng.randrange(2)
            stance_change = self.sent.get("stance") != self.stance
            self.rec.reloading = reloading          # byte 2 bit 2 while the reload animation plays
            self.rec_t = self.clock()
            rec = self.rec.make(SW.STANCE_STATE[self.stance], 0, bump=stance_change)
            self.link.send_reliable([build_field_update(0, seal, [(36, rec)])])
            self.sent["stance"] = self.stance
            self.sent["reload"] = reloading
        if msgs:
            self.link.send_unreliable(b"".join(msgs))


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--index", type=int, default=1)
    ap.add_argument("--map", default="poppy-field", help="nav map id (Silent Canyon = poppy-field)")
    ap.add_argument("--difficulty", type=float, default=0.45)
    ap.add_argument("--seconds", type=float, default=0)
    ap.add_argument("--seed", type=int)
    ap.add_argument("--host-name", default="host")
    a = ap.parse_args(argv)
    rng = random.Random(a.seed)
    catalog = Catalog.load()
    from brain.names import NameGenerator
    gen = NameGenerator(rng)
    gen.reserve(a.host_name)
    ident = make_bot(rng, Team.MERC, gen.name(), a.difficulty, None, catalog, None, "DEMOLITION")
    world = load_map(a.map, "SUPPRESSION")
    sys.path.insert(0, str(BOTS.parent / "nav"))
    from navmap import NavMap
    nav = NavMap.load(a.map)
    out = BOTS.parent / "re" / "capture" / ("hunt-" + time.strftime("%Y%m%d-%H%M%S"))
    out.mkdir(parents=True, exist_ok=True)
    psp = FakePsp(index=a.index, nickname=ident.name, rng=rng)
    psp.login()
    psp.join_group()
    psp.pdp = psp.pdp_open(GAME_PORT)
    print("%s at %s as %r (%s, skill %.2f, %s)" % (format_mac(psp.mac), psp.ip, ident.name, ident.persona.key,
                                                 ident.skill.level, ident.loadout.primary), flush=True)
    host = None
    end = time.time() + 20
    while host is None and time.time() < end:
        peers = psp.peers()
        host = peers[0] if peers else None
        time.sleep(0.2)
    if host is None:
        print("no host in the group", flush=True)
        psp.close()
        return 2
    bot = HuntBot(psp, host.mac, ident, world, nav, out / "bot.jsonl", rng, catalog)
    bot.link._send_raw(b"\xff" * 6, bot_join.build_unreliable(bot_join.DISCOVERY_CONN,
                                                              bot_join.DISCOVERY.replace(bot_join.CAPTURED_MAC, bytes(psp.mac))))
    t_end = time.time() + a.seconds if a.seconds else None
    stop = out / "stop"
    try:
        while (t_end is None or time.time() < t_end) and not stop.exists():
            for chan, m in bot.link.poll():
                bot.on_message(chan, m)
            bot.tick()
            time.sleep(0.01)
    except KeyboardInterrupt:
        pass
    finally:
        bot.say("stopping")
        bot.leave()
        bot.link.close()
        psp.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
