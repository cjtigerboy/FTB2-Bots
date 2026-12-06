"""Who goes on which side.

Real players in an open ad hoc room pick the side with fewer people on it, so
each arriving bot joins the smaller team (humans counted), ties broken at
random. Exact per-side counts and a per-side cap are honoured.
"""

from .settings import MAX_PLAYERS

SEAL, MERC = "seal", "terr"


def other(team):
    return MERC if team == SEAL else SEAL


class Roster:
    def __init__(self, settings, rng):
        self.s = settings
        self.rng = rng
        self.humans = {SEAL: 0, MERC: 0}
        self.humans[settings.human_team] = settings.humans
        self.bots = {SEAL: 0, MERC: 0}          # bots placed (joining or in)
        cap = settings.team_size if settings.team_size else max(1, settings.fill_to // 2)
        self.cap = {SEAL: cap, MERC: cap}
        self.exact = None
        if settings.seals is not None or settings.mercs is not None:
            self.exact = {SEAL: settings.seals or 0, MERC: settings.mercs or 0}
        self.wanted = settings.bot_count()

    def total(self):
        return sum(self.humans.values()) + sum(self.bots.values())

    def count(self, team):
        return self.humans[team] + self.bots[team]

    def set_humans(self, seals, mercs):
        """Called when the bots see the real room (Persona objects of the people in it)."""
        self.humans = {SEAL: seals, MERC: mercs}

    def room_left(self):
        return MAX_PLAYERS - self.total()

    def placed(self):
        return sum(self.bots.values())

    def next_team(self):
        """Side for the next bot, or None when nobody else should join."""
        if self.placed() >= self.wanted or self.room_left() <= 0:
            return None
        if self.exact is not None:
            open_sides = [t for t in (SEAL, MERC) if self.bots[t] < self.exact[t]]
        else:
            if self.s.bots is None and self.total() >= self.s.fill_to:
                return None
            open_sides = [t for t in (SEAL, MERC) if self.count(t) < self.cap[t]]
            if self.s.bots is not None and not open_sides:
                open_sides = [SEAL, MERC]          # an exact total wins over the cap
        if not open_sides:
            return None
        if len(open_sides) == 1:
            return open_sides[0]
        a, b = self.count(SEAL), self.count(MERC)
        if self.exact is not None:
            a, b = a - self.exact[SEAL], b - self.exact[MERC]   # furthest behind its target
        if a < b:
            return SEAL
        if b < a:
            return MERC
        return self.rng.choice((SEAL, MERC))

    def take(self, team):
        self.bots[team] += 1

    def release(self, team):
        """A bot left or failed to get in; its place opens again."""
        self.bots[team] = max(0, self.bots[team] - 1)
