"""Lobby life between games (switch lobby_life, FTB486).

Player request, 2026-11-19: the lobby should feel like people sitting in it.
  * Between games some players try another gun even after a good game. At each return to the
    lobby a bot takes another kit with chance KIT_CHANCE (persona factors as for FTB333's
    swaps: tryhards stick with their rifle, newbies try more), about 1 bot in 7 a game. The kit
    is drawn the way every kit is (brain\\loadout.py, the bot's persona and team armory), with
    another primary; the runner checks it against the game's table and puts it on at the next
    game's first spawn (net\\runner\\kit_change.py).
  * About 1 bot in 9 is slow to press START (fiddling with his kit, away for a moment): he
    readies SLOW_EXTRA seconds later than he would, never past SLOW_CAP seconds in the lobby.
    The host's start never waits for him: a match that starts before he readied takes him in
    as before (manager\\bot.py).
  * Friends ready together: some bots have a buddy (the bot that joined just before them);
    when the buddy presses START they press it a moment after, if they had not yet.
Every draw comes from a generator of its own, seeded from the bot's name.
"""
import random

from .loadout import pick_loadout

KIT_CHANCE = 0.15
PERSONA = {"tryhard": 0.6, "sniper": 0.7, "newbie": 1.3, "noobtuber": 0.8}
TRIES = 8
SLOW_SHARE = 0.11          # about 1 bot in 9
SLOW_EXTRA = (35.0, 90.0)  # seconds added to his ready time
SLOW_CAP = 120.0           # never longer in the lobby than this before START
BUDDY_SHARE = 0.3          # chance a bot readies with the one who joined just before him
BUDDY_LAG = (0.6, 2.5)     # seconds after the buddy's START


def on():
    from . import switches
    return switches.on("lobby_life")


def _rng(name, what):
    return random.Random("%s:lobby-life:%s" % ((name or "").lower(), what))


class Lobby:
    """One bot's kit choice between games."""

    def __init__(self, name):
        self.rng = _rng(name, "kit")
        self.pending = False
        self.games = 0

    def between_games(self, persona_key=""):
        """Back in the lobby after a game: True when the bot will try another kit next game."""
        self.games += 1
        self.pending = self.rng.random() < KIT_CHANCE * PERSONA.get(persona_key or "", 1.0)
        return self.pending

    def pick(self, identity, catalog):
        """Another kit for `identity` (a Loadout), with another primary when one turns up."""
        old = identity.loadout.primary
        lo = None
        for _ in range(TRIES):
            lo = pick_loadout(self.rng, identity.persona, identity.team, catalog)
            if lo.primary != old:
                break
        return lo


def ready_delay(name, base):
    """The bot's ready-up time (seconds after entering the lobby): base, or later for the slow one."""
    r = _rng(name, "ready")
    if r.random() >= SLOW_SHARE:
        return base
    return max(base, min(SLOW_CAP, base + r.uniform(*SLOW_EXTRA)))


def is_slow(name):
    return _rng(name, "ready").random() < SLOW_SHARE


def buddy(name, previous):
    """The name of the bot this one readies with (the one who joined before him), or None."""
    if not previous or is_slow(name):
        return None
    return previous if _rng(name, "buddy").random() < BUDDY_SHARE else None


def follow(bot, buddy_bot, now):
    """Manager pass: when buddy_bot has pressed START, bring bot's START to a moment after.
    Only ever earlier, never under the 5 s floor; bot.ready_delay is counted from bot.t_state."""
    if bot is None or buddy_bot is None or getattr(buddy_bot, "ready_at", None) is None:
        return False
    if getattr(bot, "stage", None) != "lobby" or getattr(bot, "state", None) != "lobby" \
            or getattr(bot, "lobby_followed", False):
        return False
    bot.lobby_followed = True
    lag = _rng(getattr(bot, "name", ""), "lag").uniform(*BUDDY_LAG)
    when = max(5.0, (buddy_bot.ready_at + lag) - bot.t_state)
    if when < bot.ready_delay:
        bot.ready_delay = when
        return True
    return False


def follow_all(slots, now):
    """Manager pass over its seats (each with .name, .state, .bot and .lobby_buddy)."""
    bots = {s.name: s.bot for s in slots if s.state == "active" and s.bot is not None}
    for s in slots:
        mate = getattr(s, "lobby_buddy", None)
        if mate and s.name in bots and mate in bots:
            follow(bots[s.name], bots[mate], now)
