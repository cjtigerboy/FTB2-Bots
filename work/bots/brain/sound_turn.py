"""Bots turn toward what they hear (switch sound_turn, FTB406).

Player request, 2026-11-19: "Reacting to sound: they turn toward gunfire and footsteps they hear,
not only toward enemies they see." Gunfire already gave the brain a spot to look into later
(perception suspects); a real player also snaps his view round to it at once.

Outside fights (no target, no trigger, no plant or revive) a bot that hears:
  - enemy gunfire within its hearing radius, or
  - an enemy running (standing, over RUN_MS) within FOOT_M, sharper players hear further,
turns after a human reaction delay toward a blurred spot of the sound (never the man himself),
looks there for LOOK_S, then lets go. The spot is taken once per sound and never follows the
man: this is a glance, not tracking, and nothing here touches aim or the trigger. Sounds the
bot already faces (inside FACING_DEG) start no turn. A heard footstep also leaves a light
suspect for the brain to look into, as heard gunfire always has.
Draws come from a generator of our own.
"""
import math
import random

from .interface import Stance, Team, Vec3, EventKind, wrap_angle
from .perception import is_enemy

RUN_MS = 3.2            # m/s over the last FOOT_WINDOW_S: running, not walking
FOOT_M = (9.0, 15.0)    # footsteps heard this far (bad .. sharp player)
FOOT_WINDOW_S = 0.6
FOOT_GAP_S = 2.5        # one footstep sound a man this often
LOOK_S = (1.2, 2.6)     # how long the bot looks at a sound
REACT_X = (0.9, 1.7)    # x the skill's reaction time
FACING_DEG = 30.0
GAP_S = 2.0             # no new turn this soon after the last one began


def on():
    try:
        from . import switches
        return switches.on("sound_turn")
    except ImportError:
        return False


class Ears:
    def __init__(self, seed):
        self.rng = random.Random("%s:sound-turn" % (seed,))
        self.trail = {}          # player id -> [(t, x, y)]
        self.foot_t = {}         # player id -> last footstep heard
        self.turn = None         # (spot, start, until)
        self.last_start = -99.0

    def _blur(self, p, r):
        a = self.rng.uniform(0.0, 2.0 * math.pi)
        d = self.rng.uniform(0.0, r)
        return Vec3(p.x + math.cos(a) * d, p.y + math.sin(a) * d, p.z)

    def _hear(self, brain, spot, now, kind):
        me = brain.me
        if self.turn is not None and now < self.turn[2] and kind != "shot":
            return
        if now - self.last_start < GAP_S:
            return
        face = getattr(getattr(brain, "aim", None), "yaw", me.yaw)
        if abs(wrap_angle(me.eye().yaw_to(spot) - face)) < math.radians(FACING_DEG):
            return
        react = brain.skill.reaction_time * self.rng.uniform(*REACT_X)
        start = now + react
        self.turn = (spot, start, start + self.rng.uniform(*LOOK_S), kind)
        self.last_start = start

    def listen(self, brain):
        snap, me, now, sk = brain.snap, brain.me, brain.now, brain.skill
        mode = snap.match.mode
        teams = {p.player_id: p.team for p in snap.players}
        for ev in snap.events:
            if ev.kind != EventKind.SHOT_HEARD or ev.pos is None:
                continue
            if ev.source_id not in teams or not is_enemy(me.team, teams[ev.source_id], mode):
                continue                                  # a known enemy's fire only
            d = me.pos.dist(ev.pos)
            if d <= sk.hearing_radius:
                self._hear(brain, self._blur(ev.pos, 1.5 + d * 0.15), now, "shot")
        foot_m = FOOT_M[0] + (FOOT_M[1] - FOOT_M[0]) * sk.level
        seen = getattr(brain.perception, "contacts", {})
        for p in snap.players:
            if not p.alive or not is_enemy(me.team, p.team, mode):
                self.trail.pop(p.player_id, None)
                continue
            h = self.trail.setdefault(p.player_id, [])
            h.append((now, p.pos.x, p.pos.y))
            while h and now - h[0][0] > FOOT_WINDOW_S:
                h.pop(0)
            if len(h) < 2 or h[-1][0] - h[0][0] < FOOT_WINDOW_S * 0.6:
                continue
            c = seen.get(p.player_id)
            if c is not None and c.visible and c.noticed:
                continue                                  # in sight: the fight code has him
            if p.stance != Stance.STAND or me.pos.dist(p.pos) > foot_m:
                continue
            v = math.hypot(h[-1][1] - h[0][1], h[-1][2] - h[0][2]) / (h[-1][0] - h[0][0])
            if v < RUN_MS or now - self.foot_t.get(p.player_id, -99.0) < FOOT_GAP_S:
                continue
            self.foot_t[p.player_id] = now
            if self.rng.random() > 0.45 + 0.5 * sk.level:
                continue                                  # not every step is picked out
            spot = self._blur(p.pos, 2.5)
            try:
                brain.perception._add_suspect(spot, now, 0.4)
            except Exception:
                pass
            self._hear(brain, spot, now, "steps")


def look(brain, want):
    """The spot to look at this tick for a heard sound, or None. Called by Brain._to_intent."""
    if not on():
        return None
    me = brain.me
    ears = getattr(brain, "ears", None)
    if ears is None:
        ears = brain.ears = Ears("%s:%s" % (getattr(getattr(brain, "persona", None), "key", ""), me.player_id))   # never draws on the brain's own generator
    if not me.alive:
        ears.turn = None
        return None
    ears.listen(brain)
    t = ears.turn
    if t is None:
        return None
    now = brain.now
    if now >= t[2]:
        ears.turn = None
        return None
    per = brain.perception
    busy = (want.target_id is not None or want.fire or want.interact
            or getattr(brain.state, "name", "") in ("engage", "respawn")
            or now - getattr(per, "last_hit_time", -99.0) < 2.0                # hit: his hit marker leads
            or any(getattr(c, "visible", False) for c in getattr(per, "contacts", {}).values()))
    if busy:
        ears.turn = None
        return None
    if now < t[1]:
        return None
    return t[0]
