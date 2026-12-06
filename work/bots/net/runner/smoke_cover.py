"""Smoke for crossings and revives (switch smoke_cover, FTB466).

Player request, 2026-11-19: "Smoke use: smoke a crossing or a revive, then push through it."
Bots smoked only when hurt under fire. Players also smoked a man's line before running across
it, and before running out to pick up a downed team mate.

With an AN-M8 left (the loadout's smoke, the runner's smoker and its cooldown):
  - revive: a team mate down REVIVE_M off, in a room that has revives, and an enemy last SEEN
    15-50 m from him with a clear line to him: a smoke between them, a third of the way from the
    mate (once per downed mate);
  - crossing: the bot on the move across (CROSS_DEG off the line to him) the clear line of an
    enemy it saw in the last 6 s, 20-50 m off: a smoke 40 % of the way toward him (by chance).
Never at an enemy's present position, only where he was last seen. Nothing else changes.
"""
import math
import random

from runner import grenades as GR

REVIVE_M = (4.0, 22.0)
REVIVE_FOE_M = (15.0, 50.0)
CROSS_M = (20.0, 50.0)
CROSS_DEG = (55.0, 125.0)
SEEN_S = 6.0
REVIVE_CHANCE = 0.65
CROSS_CHANCE = 0.25


def on():
    try:
        from brain import switches
        return switches.on("smoke_cover")
    except ImportError:
        return False


def _rng(bot):
    r = getattr(bot, "smoke_rng", None)
    if r is None:
        r = bot.smoke_rng = random.Random("%s:smoke-cover" % (getattr(bot.ident, "name", ""),))
    return r


def _clear(bot, a, b):
    try:
        V = type(a)
        return bot.world.line_of_sight(V(a.x, a.y, a.z + 1.4), V(b.x, b.y, b.z + 1.0))
    except Exception:
        return False


def _toward(a, b, k):
    return (a[0] + (b[0] - a[0]) * k, a[1], a[2] + (b[2] - a[2]) * k)


def maybe(bot, now):
    """True when a smoke throw started."""
    s = getattr(bot, "smoker", None)
    if s is None or s.busy or s.count <= 0 or now < s.next_ok or bot.pos is None:
        return False
    rng = _rng(bot)
    me = bot.vec(*bot.pos)
    foes = [r for r in bot.remotes.values() if r.life == 1 and bot.enemy(r) and getattr(r, "seen_pos", None)
            and now - getattr(r, "seen_t", -99.0) <= SEEN_S]
    if not foes:
        return False
    revives = False
    try:
        revives = bool(bot.revive_rule())
    except Exception:
        pass
    if revives:
        smoked = getattr(bot, "smoked_for", None)
        if smoked is None:
            smoked = bot.smoked_for = set()
        for obj, pos, down in bot.downed_mates():
            m = bot.vec(*pos)
            if (obj, down) in smoked or not REVIVE_M[0] <= me.dist(m) <= REVIVE_M[1]:
                continue
            for r in foes:
                f = bot.vec(*r.seen_pos)
                if REVIVE_FOE_M[0] <= m.dist(f) <= REVIVE_FOE_M[1] and _clear(bot, f, m):
                    smoked.add((obj, down))
                    if rng.random() < REVIVE_CHANCE and s.start(now, _toward(pos, r.seen_pos, 0.33), item=GR.SMOKE):
                        bot.link.note("smoke_cover: smoke for the revive of soldier %d, soldier %d's line" % (obj, r.obj))
                        return True
                    break
    mv = getattr(getattr(bot, "last_intent", None), "move", None)
    if mv is None or math.hypot(mv.x, mv.y) < 0.5:
        return False
    head = math.atan2(mv.y, mv.x)
    for r in foes:
        f = bot.vec(*r.seen_pos)
        d = me.dist(f)
        if not CROSS_M[0] <= d <= CROSS_M[1]:
            continue
        off = abs((math.atan2(f.y - me.y, f.x - me.x) - head + math.pi) % (2 * math.pi) - math.pi)
        if not math.radians(CROSS_DEG[0]) <= off <= math.radians(CROSS_DEG[1]) or not _clear(bot, me, f):
            continue
        if getattr(r, "cross_smoke_for", None) == r.seen_t:
            continue
        r.cross_smoke_for = r.seen_t
        if rng.random() < CROSS_CHANCE and s.start(now, _toward(bot.pos, r.seen_pos, 0.4), item=GR.SMOKE):
            bot.link.note("smoke_cover: smoke across soldier %d's line %.1f m away" % (r.obj, d))
            return True
    return False
