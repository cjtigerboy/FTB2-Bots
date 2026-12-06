"""A bot that keeps dying sometimes picks another kit (switch loadout_swaps, FTB333).

Player report, 2026-11-18: in FTB2 a player can change his loadout with R any time he is dead
during a match, and it takes effect on his next spawn. Players who kept dying did just that.

At each death, a bot that has died at least MIN_DEATHS times since it took its current kit, and
killed less than half as often, may pick another kit: about 1 in 20 at the second such death,
climbing by 7 points a death up to 35 %. A good run (kills at least half the deaths) cuts the
chance to a third. Tryhards stick with their rifle more, newbies switch more. At most
MAX_SWAPS a game. The new kit is drawn the way every kit is (brain\\loadout.py, the bot's
persona), from a generator of its own, with another primary than the one it had.
The runner puts it on at the next full spawn (a round start), so the soldier the others see,
the Hits and the fire model change together.
"""
import random

from .loadout import pick_loadout

MIN_DEATHS = 2
BASE = 0.05
PER_DEATH = 0.07
TOP = 0.35
GOOD_RUN = 0.3            # factor when kills >= deaths / 2
MAX_SWAPS = 3
PERSONA = {"tryhard": 0.6, "sniper": 0.7, "newbie": 1.3, "noobtuber": 0.8}
TRIES = 8


def on():
    from . import switches
    return switches.on("loadout_swaps")


def chance(deaths, kills, persona_key=""):
    """The chance that this death leads to another kit; deaths and kills since the kit was taken."""
    if deaths < MIN_DEATHS:
        return 0.0
    p = min(TOP, BASE + PER_DEATH * (deaths - MIN_DEATHS))
    if kills * 2 >= deaths:
        p *= GOOD_RUN
    return p * PERSONA.get(persona_key or "", 1.0)


class KitSwaps:
    """One bot's kit changes in a game."""

    def __init__(self, name):
        self.rng = random.Random("%s:kit-swaps" % (name or "").lower())
        self.base = (0, 0)        # (deaths, kills) on the game's scoreboard when the kit was taken
        self.swaps = 0
        self.pending = False

    def new_game(self):
        self.base = (0, 0)
        self.swaps = 0
        self.pending = False

    def on_death(self, deaths, kills, persona_key=""):
        """After a death (game totals so far): True when the bot picks another kit now."""
        if not on() or self.pending or self.swaps >= MAX_SWAPS:
            return False
        d, k = deaths - self.base[0], kills - self.base[1]
        if d < 0 or k < 0:                   # the scoreboard started again
            self.base, d, k = (0, 0), deaths, kills
        if self.rng.random() >= chance(d, k, persona_key):
            return False
        self.pending = True
        return True

    def taken(self, deaths, kills):
        """The new kit went on."""
        self.pending = False
        self.swaps += 1
        self.base = (deaths, kills)

    def pick(self, identity, catalog):
        """Another kit for `identity` (a Loadout), with another primary when one turns up."""
        old = identity.loadout.primary
        lo = None
        for _ in range(TRIES):
            lo = pick_loadout(self.rng, identity.persona, identity.team, catalog)
            if lo.primary != old:
                break
        return lo
