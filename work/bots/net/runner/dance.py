"""FTB254: the victory dance on an enemy body (switch corpse_dance).

Player request, 2026-11-17: "I also want bots after round wins to randomly have the chance to
victory dance on an enemy corpse just for lols". Players did it by crouching up and down over
the body of someone they had beaten, in the seconds between the win and the next round.

When a round ends with every enemy soldier this bot knows of dead, a bot still standing with an
enemy body within DANCE_RANGE may (DANCE_CHANCE) walk to it and crouch and stand DANCE_TOGGLES
times over it, DANCE_TOGGLE seconds apart. One dancer a round in a room (bots of one process).
It gives up when the body is not reached in GIVE_UP_S, at the next round, or when it dies.
Its random numbers come from a generator of its own (label dance).
"""
import math
import random

DANCE_CHANCE = 0.35          # of the bots that could dance (standing, a body close by, a win)
DANCE_RANGE = 150.0          # game units (15 m): the body is a short walk away
DANCE_REACH = 9.0            # within 0.9 m of the body the dance starts
DANCE_DELAY = (0.6, 1.6)     # s after the round ends (the win announcement first)
DANCE_TOGGLE = (0.22, 0.4)   # s between two stance changes
DANCE_TOGGLES = (6, 11)      # stance changes in one dance (it ends standing)
GIVE_UP_S = 4.5              # not there by then: the next round is near
# FTB267 (switch dance_fit): the host resets 5.1-5.9 s after the round ends (sweep run-20261117-133521:
# a dance picked at 13:39:27 started at 13:39:31 and the reset cut it). A closer body, a shorter
# wait, and as many stance changes as fit before BREAK_S.
FIT_RANGE = 100.0            # game units (10 m)
FIT_DELAY = (0.4, 0.9)
BREAK_S = 4.8                # s from the round end the dance is over by
FIT_TOGGLE = (0.22, 0.3)     # s between two stance changes
FIT_STEP = 0.3               # s a stance change takes at most (FIT_TOGGLE)
FIT_LEAST = 4                # fewer stance changes than this do not read as a dance: none
ROOM_GAP_S = 8.0             # one dancer a round in the room

_room = {}                   # host -> time of the last dance picked


def _on():
    try:
        from brain import switches
        return switches.on("corpse_dance")
    except Exception:
        return False


def _fit():
    try:
        from brain import switches
        return switches.on("dance_fit")
    except Exception:
        return False


def _note(bot, text):
    try:
        bot.link.note(text)
    except Exception:
        pass


def _hdist(a, b):
    return math.hypot(a[0] - b[0], a[2] - b[2])


class CorpseDance:
    def __init__(self, name):
        self.rng = random.Random("%s:dance" % name)
        self.reset()

    def reset(self):
        self.body = None
        self.start_t = self.until = self.next_t = self.ends = 0.0
        self.left = 0
        self.crouch = False

    def active(self):
        return self.body is not None

    def round_end(self, bot, now, host=None):
        """The round is over: maybe pick a body to dance on."""
        self.reset()
        if not _on() or not getattr(bot, "alive", False) or getattr(bot, "pos", None) is None:
            return False
        own = getattr(bot, "team_mask", 0) & 0xFFFFFFFF
        enemies = [r for r in getattr(bot, "remotes", {}).values()
                   if r.seen and r.team_mask and (r.team_mask & 0xFFFFFFFF) != own]
        if not enemies or any(r.life == 1 for r in enemies):
            return False                       # not a win this bot can see: someone still stands
        fit = _fit()
        reach = FIT_RANGE if fit else DANCE_RANGE
        near = [r for r in enemies if _hdist(bot.pos, (r.x, r.y, r.z)) <= reach]
        if not near:
            return False
        if now - _room.get(host, -99.0) < ROOM_GAP_S:
            return False
        if self.rng.random() >= DANCE_CHANCE:
            return False
        _room[host] = now
        r = min(near, key=lambda r: _hdist(bot.pos, (r.x, r.y, r.z)))
        self.body = (r.x, r.y, r.z)
        self.start_t = now + self.rng.uniform(*(FIT_DELAY if fit else DANCE_DELAY))
        self.until = self.start_t + GIVE_UP_S
        if fit:
            self.ends = now + BREAK_S
            self.until = min(self.until, self.ends - 2 * FIT_STEP)
        self.left = self.rng.randint(*DANCE_TOGGLES)
        if self.left % 2:
            self.left += 1                     # an even count ends standing
        return True

    def step(self, bot, now):
        """None while there is no dance; else ("move", (dx, dz) or None) on the way or
        ("dance", stance, yaw) over the body."""
        if self.body is None or now < self.start_t:
            return None
        if not getattr(bot, "alive", False):
            self.reset()
            return None
        d = _hdist(bot.pos, self.body)
        if d > DANCE_REACH and self.next_t == 0.0:
            if now > self.until:
                _note(bot, "dance: gave up %.1f m short" % (d / 10.0))
                self.reset()
                return None
            return ("move", bot.steer.direction(bot.pos, self.body, now, radius=DANCE_REACH * 0.6))
        if self.next_t == 0.0:
            if self.ends:
                room = int((self.ends - now) / FIT_STEP) & ~1   # even: it ends standing
                if room < FIT_LEAST:
                    _note(bot, "dance: no time left")
                    self.reset()
                    return None
                self.left = min(self.left, room)
            self.next_t = now
            _note(bot, "dance: started, %d stance changes" % self.left)
        if now >= self.next_t:
            if self.left <= 0:
                _note(bot, "dance: done")
                self.reset()
                return None
            self.crouch = not self.crouch
            self.left -= 1
            self.next_t = now + self.rng.uniform(*(FIT_TOGGLE if self.ends else DANCE_TOGGLE))
        yaw = math.atan2(self.body[2] - bot.pos[2], self.body[0] - bot.pos[0])
        return ("dance", "crouch" if self.crouch else "stand", yaw)
