"""Reviving (FTB200, FTB201; switch revives).

Clayton, 2026-11-16: reviving is part of the game. You walk over a downed friendly and press
Square on the REVIVE prompt; any team mate, no medkit, no time limit; the revived player comes
back on low health and has to heal.

What the game's code does (/mnt/project-files/briefs/revive-wire-facts.md):
* the rule: the room's RESPAWN STYLE is its third choice (2; the room screen calls it CAPTIVE)
  and the round is live;
* the reviver sends the app message "Support Effect" (id 29) to the client that owns the downed
  soldier: u32 item 214, u32 target soldier, u32 user soldier, f32 -1.0;
* the owner sends "Player Revive" (id 31) to everyone, u16 user, u16 target, and stands its
  soldier up; the revive does not set health.

What real play looks like (footage brief footage-xThWbVw1JlQ.md, four revives): instant on the
button, from about one body length, also while running past or in a fight; 34 s down and still
revived; back on about half health with full ammunition.

This module is the wire part and the two small decisions; the runner calls it.
"""
import math
import struct

SUPPORT_APP_ID = 29         # "Support Effect"
REVIVE_APP_ID = 31          # "Player Revive"
REQUEST_APP_ID = 32         # "Request Revive"
ITEM_REVIVE = 214           # the medkit's item id, the message's kind for heal and revive
REVIVE_VALUE = -1.0         # a revive; 0 or more is a medkit heal to that share of full health
RESPAWN_STYLE_REVIVE = 2    # room setting, slot word 1 bits 7-8

REVIVE_RANGE = 15.0         # units: the prompt shows from about one body length
REVIVE_ELEV = 15.0
NOTICE = 40.0               # units: the body is noticed from here (a player sees it ahead and is ready to press)
DOWN_FIRST = 1.0            # s a soldier is down before anyone presses (the fall)
REACT = (0.25, 0.7)         # s from reaching the body to the press
RETRY = 2.0                 # s before the same body is asked again
TRIES = 3                   # asks per body per round
REVIVED_HEALTH = 0.5        # share of full health a revived bot stands up with (footage: about 48 %)
REVIVED_TK_HEALTH = 0.3     # the same after a team kill (the room's rule rows: Revive Health 50 %, Team Kill Health 30 %)
REQUEST_FIRST = (1.5, 4.0)  # s down before a bot asks for a revive ("name requested Revive!" on its team's screens)
REQUEST_AGAIN = (18.0, 30.0)    # s to the second and last ask of one death
REQUEST_MATES = 600.0       # units: a bot asks only with a living team mate this near
AGAIN = 20.0                # s after a mate stood up before this bot revives it again (it fell where it rose: that place is under fire)
PER_MATE = 2                # revives of one mate a round by this bot
WALK_S = 8.0                # s a bot walks toward one body before it leaves it for the round


def support_payload(target, user, item=ITEM_REVIVE, value=REVIVE_VALUE):
    return struct.pack("<IIIf", item, target, user, value)


def parse_support(body):
    """(item, target, user, value) or None."""
    if body is None or len(body) < 16:
        return None
    return struct.unpack_from("<IIIf", body, 0)


def revive_payload(user, target):
    return struct.pack("<HH", user & 0xFFFF, target & 0xFFFF)


def parse_revive(body):
    """(user, target) or None."""
    if body is None or len(body) < 4:
        return None
    return struct.unpack_from("<HH", body, 0)


def request_payload(soldier):
    return struct.pack("<H", soldier & 0xFFFF)


def parse_request(body):
    """The soldier that asks, or None."""
    if body is None or len(body) < 2:
        return None
    return struct.unpack_from("<H", body, 0)[0]


def is_revive(parsed, my_soldier):
    """A parsed Support Effect that asks for our soldier's revive."""
    return parsed is not None and parsed[0] == ITEM_REVIVE and parsed[1] == my_soldier and parsed[3] < 0.0


def in_reach(me, body):
    """me, body = (x, y, z) in game units."""
    return math.hypot(me[0] - body[0], me[2] - body[2]) <= REVIVE_RANGE and abs(me[1] - body[1]) <= REVIVE_ELEV


class Reviver:
    """Whom this bot revives and when it presses. One per bot; its own random stream.

    step(now, me, downed) -> the soldier to ask now, or None. downed = [(obj, (x, y, z), down_t)]
    of team mates that are down. A body down for DOWN_FIRST is noticed from NOTICE away; the press
    comes once the bot is in reach and REACT has passed since it noticed (so a bot that runs to a
    body presses on arrival, as players do, and one that runs past still can); the same body is
    asked again after RETRY, TRIES times a round at most."""

    def __init__(self, rng):
        self.rng = rng
        self.new_round()

    def new_round(self):
        self.at = None              # (obj, press time)
        self.asked = {}             # obj -> (tries, last ask)
        self.stood = {}             # obj -> (times it stood up after a revive, the last time)
        self.walking = None         # (obj, since): the body this bot walks to

    def step(self, now, me, downed):
        ok = [(math.hypot(me[0] - p[0], me[2] - p[2]), obj, p) for obj, p, t0 in downed
              if abs(me[1] - p[1]) <= REVIVE_ELEV and now - t0 >= DOWN_FIRST and not self.left(obj, now)
              and self.asked.get(obj, (0, -99.0))[0] < TRIES and now - self.asked.get(obj, (0, -99.0))[1] >= RETRY]
        seen = [c for c in ok if c[0] <= NOTICE]
        if not seen:
            self.at = None
            return None
        d, obj, p = min(seen, key=lambda c: (c[0], c[1]))
        if self.at is None or self.at[0] != obj:
            self.at = (obj, now + self.rng.uniform(*REACT))    # the body is noticed on the way to it
        if now < self.at[1] or not in_reach(me, p):
            return None
        tries = self.asked.get(obj, (0, 0.0))[0]
        self.asked[obj] = (tries + 1, now)
        self.at = None
        return obj

    def stood_up(self, obj, now):
        """A Player Revive for this soldier was seen (anyone's)."""
        self.stood[obj] = (self.stood.get(obj, (0, 0.0))[0] + 1, now)

    def left(self, obj, now):
        """True while this bot leaves the body alone: it stood up less than AGAIN ago and is down
        again, or it was revived PER_MATE times this round already."""
        n, t = self.stood.get(obj, (0, -99.0))
        return n >= PER_MATE or now - t < AGAIN

    def walk(self, obj, now):
        """The brain may walk to this body: False once it has tried for WALK_S (a body it cannot
        reach is then left for the round, as after TRIES asks)."""
        if self.walking is None or self.walking[0] != obj:
            self.walking = (obj, now)
        if now - self.walking[1] > WALK_S:
            self.asked[obj] = (TRIES, now)
            self.walking = None
            return False
        return True

    def done(self, obj):
        """The soldier stood up (Player Revive seen, or alive again)."""
        self.asked.pop(obj, None)
        if self.at is not None and self.at[0] == obj:
            self.at = None
