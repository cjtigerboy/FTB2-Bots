"""The odd player on a weak link (switch laggy_link, FTB332).

Player report, 2026-11-18: real lobbies always had someone a little laggy. FTB2 shows no
connection meter, so the lag shows only in how that player moves: now and then his soldier
stops being updated for a moment and then jumps on to where he really is.

About one player in eight (LAGGY_SHARE) has a weak link. Whether a name does is fixed by the
name, so a regular who lags lags every night. Such a bot's position, heading and stick updates
stall every STALL_EVERY_S on average for STALL_S (now and then LONG_S). Only those unreliable
updates wait: Hits, deaths, the shot counter and every reliable message go out as always, so
everything he shoots and everything that hits him counts. No stall in the first SPAWN_GRACE_S
of a life or while dead.

Kept inside the smoothness card's human bands (smooth_lines: "running bodies gone quiet 0.35 s+
per alive minute", human 4.8): a laggy bot adds about 2 a minute while running, one or two
bots in a room of 14.

Which player (FTB351, switch laggy_weak; Clayton, 2026-11-18: "the laggy player can be the one of
the dumb ones"): with the switch on, the player on a weak link is the one in the room's bad seat
(seat level under BAD_TOP, the skill mix's bad tier), not anyone picked by name.
"""
import random

LAGGY_SHARE = 0.12
STALL_EVERY_S = 12.0       # mean seconds between stalls
STALL_GAP_S = (4.0, 30.0)
STALL_S = (0.25, 0.45)
LONG_S = (0.5, 0.7)
LONG_SHARE = 0.15
SPAWN_GRACE_S = 2.0
BAD_TOP = 0.17             # FTB351: seat levels under this are the skill mix's bad tier (0.05-0.16)


def _switch(name):
    try:
        from brain import switches
        return switches.on(name)
    except ImportError:
        return False


def on():
    try:
        from brain import switches
        return switches.on("laggy_link")
    except ImportError:
        return False


def laggy(name):
    """Whether the player with this name is on a weak link (the same answer every time)."""
    return random.Random("%s:link" % (name or "").lower()).random() < LAGGY_SHARE


class Link:
    """One bot's link: when its movement updates stall."""

    def __init__(self, name, seat=None):
        if seat is not None and _switch("laggy_weak"):
            self.weak = seat < BAD_TOP           # FTB351: the bad-seat player
        else:
            self.weak = laggy(name)
        self.rng = random.Random("%s:stalls" % (name or "").lower())
        self.next_at = None
        self.until = -1.0
        self.stalls = 0
        self.persona = None
        if self.weak and _switch("lag_personas"):     # FTB490: how this link lags
            from runner import lag_personas
            self.persona = lag_personas.Persona(name)

    def _gap(self):
        if self.persona is not None:
            return self.persona.gap()
        return max(STALL_GAP_S[0], min(STALL_GAP_S[1], self.rng.expovariate(1.0 / STALL_EVERY_S)))

    def stalled(self, now, alive=True, life_t0=None):
        """True while this bot's movement updates wait."""
        if not self.weak:
            return False
        if self.next_at is None:
            self.next_at = now + self._gap()
        if now < self.until:
            return True
        if now < self.next_at:
            return False
        self.next_at = now + self._gap()
        if not alive or (life_t0 is not None and now - life_t0 < SPAWN_GRACE_S):
            return False
        if self.persona is not None:
            self.until = now + self.persona.length()
        else:
            lo, hi = LONG_S if self.rng.random() < LONG_SHARE else STALL_S
            self.until = now + self.rng.uniform(lo, hi)
        self.stalls += 1
        return True


def stalled(bot, now):
    """send_state hook: True while `bot`'s position and heading updates wait (laggy_link)."""
    if not on():
        return False
    link = getattr(bot, "weak_link", None)
    if link is None:
        ident = getattr(bot, "ident", None)
        link = bot.weak_link = Link(getattr(ident, "name", ""), getattr(getattr(ident, "skill", None), "seat", None))
        if link.weak:
            bot.link.note("laggy_link: this player is on a weak link (FTB332)")
    starts = [t for t in (getattr(bot, "life_t0", None), getattr(bot, "match_t0", None)) if t is not None]
    return link.stalled(now, getattr(bot, "alive", True), max(starts) if starts else None)
