"""Respawn grudges (switch respawn_grudge, FTB468).

Player request, 2026-11-19: "Respawn grudges: in respawn games, a bot you just killed comes back
angry and heads your way." Only in rooms with timed respawn (RESPAWN STYLE Classic, the runner's
respawn_rule); Off and Captive rooms never see it.

When an enemy kills the bot, by persona (rushers and tryhards most often) it holds a grudge: the
spot is where it last SAW its killer if that was in the last 3 s, else where it died (it knows
which way the shots came from, not where he is now). After its respawn, for up to GRUDGE_S, the
spot is the brain's strongest lead (refreshed every REFRESH_S as a suspect, as a heard shot is),
so the bot heads back that way. The grudge ends at the spot, when time runs out, when the killer
dies, or at the next death or round. Draws come from a generator of our own.
"""
import math
import random

GRUDGE_S = 45.0
REFRESH_S = 5.0
SEEN_S = 3.0
DONE_M = 8.0
CHANCE = {"rusher": 0.8, "tryhard": 0.75}
CHANCE_ELSE = 0.45


def on():
    try:
        from brain import switches
        return switches.on("respawn_grudge")
    except ImportError:
        return False


def _rng(bot):
    r = getattr(bot, "grudge_rng", None)
    if r is None:
        r = bot.grudge_rng = random.Random("%s:grudge" % (getattr(bot.ident, "name", ""),))
    return r


def _timed(bot):
    try:
        return bool(bot.respawn_rule())
    except Exception:
        return False


def on_death(bot, killer, now):
    bot.grudge = None
    if not on() or not _timed(bot) or not isinstance(killer, int) or bot.pos is None:
        return False
    r = bot.remotes.get(killer)
    if r is None or not bot.enemy(r):
        return False
    key = getattr(bot.ident.persona, "key", "")
    if _rng(bot).random() > CHANCE.get(key, CHANCE_ELSE):
        return False
    seen = getattr(r, "seen_pos", None) if now - getattr(r, "seen_t", -99.0) <= SEEN_S else None
    bot.grudge = {"killer": killer, "spot": tuple(seen or bot.pos), "until": None, "next": 0.0}
    return True


def tick(bot, now):
    g = getattr(bot, "grudge", None)
    if g is None or not bot.alive or bot.pos is None:
        return False
    if g["until"] is None:
        g["until"] = now + GRUDGE_S                  # back in: the clock starts
        try:
            bot.link.note("respawn_grudge: back after soldier %d" % g["killer"])
        except Exception:
            pass
    r = bot.remotes.get(g["killer"])
    me, spot = bot.vec(*bot.pos), bot.vec(*g["spot"])
    if now >= g["until"] or r is None or r.life != 1 or me.dist(spot) <= DONE_M:
        bot.grudge = None
        return False
    if now >= g["next"]:
        g["next"] = now + REFRESH_S
        try:
            bot.brain.perception._add_suspect(spot, bot.now(), 2.5)
        except Exception:
            return False
        return True
    return False


def new_round(bot):
    bot.grudge = None
