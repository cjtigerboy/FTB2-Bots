"""The runner's side of loadout swaps (switch loadout_swaps, FTB333; the choice is brain\\kit_swap.py).

A dead bot that picks another kit (as a player does with R) puts it on at its next full spawn:
a round start (round_reset) or the first spawn of a game (spawn). Both send the whole soldier,
whose field 34 carries the kit, with field 8 the gun in the hands; the host rebuilds a respawning
soldier from field 34 (FTB256). A Classic room's timed respawn sends no whole soldier, so a kit
picked there goes on at the next round start. Everything that follows from the kit is set up
again by HuntBot.arm: the grenades, the launcher, both triggers.
"""
import random

from brain import kit_swap as KS
from brain import lobby_life as LL
from runner import kit


def swaps(bot):
    s = getattr(bot, "kit_swaps", None)
    if s is None:
        s = bot.kit_swaps = KS.KitSwaps(bot.ident.name)
    return s


def after_death(bot):
    """die() hook: maybe pick another kit for the next spawn."""
    if not KS.on():
        return False
    game = bot.score.game                       # deaths, kills, score
    key = getattr(bot.ident.persona, "key", "")
    if swaps(bot).on_death(game[0], game[1], key):
        bot.link.note("loadout_swaps: picking another kit for the next spawn (%d deaths, %d kills this game)" % (
            game[0], game[1]))
        return True
    return False


def new_game(bot):
    """back_to_lobby hook: a new game, a new count."""
    s = getattr(bot, "kit_swaps", None)
    if s is not None:
        s.new_game()
    if LL.on():                                 # FTB486: some try another kit between games
        life = getattr(bot, "lobby_life", None) or LL.Lobby(bot.ident.name)
        bot.lobby_life = life
        if life.between_games(getattr(bot.ident.persona, "key", "")):
            bot.link.note("lobby_life: trying another kit next game")


def at_spawn(bot):
    """Before a full spawn goes out: put the picked kit on. True when the kit changed."""
    life = getattr(bot, "lobby_life", None)
    if life is not None and life.pending and LL.on():      # FTB486: the kit picked in the lobby
        life.pending = False
        old = bot.ident.loadout.primary
        wear(bot, life.pick(bot.ident, bot.catalog), life.rng, "lobby:%d" % life.games)
        bot.say("lobby_life: new kit %s (was %s)" % (bot.ident.loadout.primary, old))
        return True
    s = getattr(bot, "kit_swaps", None)
    if s is None or not s.pending or not KS.on():
        return False
    ident = bot.ident
    old = ident.loadout.primary
    wear(bot, s.pick(ident, bot.catalog), s.rng, s.swaps + 1)
    s.taken(bot.score.game[0], bot.score.game[1])
    bot.say("loadout_swaps: new kit %s (was %s)" % (ident.loadout.primary, old))
    return True


def wear(bot, lo, rng, pulls):
    """Put kit `lo` on: checked against the game's table, field 34, and everything HuntBot.arm
    sets up from it (pulls: names the trigger's stream for this kit)."""
    ident = bot.ident
    ident.loadout = lo
    ident.loadout = kit.legal_loadout(ident, bot.catalog, rng)
    bot.loadout_bytes = kit.field34(ident.loadout, bot.team_mask)
    bot.type_loadout()
    bot.arm(ident, bot.catalog, bot.rng, random.Random("%s:pulls:%s" % (ident.name, pulls)))
