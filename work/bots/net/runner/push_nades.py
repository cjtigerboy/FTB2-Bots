"""A frag before the push (switch push_nades, FTB407).

Player request, 2026-11-19: "Grenade habits: cook a nade, then throw it into rooms or at campers
before pushing in." Bots threw at enemies they had seen in the last 4 s; nobody cleared a room
or a corner a man had gone into before walking in on him.

A bot that is moving toward the spot it last saw an enemy, LOST_S ago, 10-30 m off, with no
clear line from its eye to that spot (he went into a room, behind a wall or round a corner),
cooks a frag so it bursts about on arrival and throws it at that spot (low arc, it bounces in). Never with a teammate within
MATE_M of the spot, once per sighting of that man, by persona (nade_love), and only through the
runner's thrower (its cooldown and the loadout's grenade count hold). The spot is the last SEEN
point, never where the man is now. Campers keep their own throw (camper_answer).

FTB467 (switch nade_rush; player request 2026-11-19 "a grenade, then a quick rush into the
room"): when such a frag goes off the bot goes straight in after it: the burst spot becomes the
brain's strongest lead (a suspect, as a heard shot is), so it walks in on the spot at once
instead of holding back.
"""
import math
import random

from runner import grenades as GR

LOST_S = (1.5, 15.0)
RANGE_M = (10.0, 30.0)
MATE_M = 8.0
HEADING_DEG = 55.0        # the bot's move points at the spot within this
CHANCE = 0.75             # x the persona's nade_love (tryhards and rushers x 1.4)


def on():
    try:
        from brain import switches
        return switches.on("push_nades")
    except ImportError:
        return False


def cook_for(start, target, rng):
    """Seconds to hold the pin so the frag bursts soon after it lands (fuse 2.5 s from the pin).
    The throw is the low arc: at the standing throw speed the high arc is in the air 4-5 s,
    longer than the fuse, so a lobbed frag bursts overhead."""
    v = GR.launch_velocity(start, target, GR.SPEED["stand"], lob=False)
    if v is None:
        return 0.0
    h = math.hypot(v[0], v[2])
    flight = math.hypot(target[0] - start[0], target[2] - start[2]) / max(1.0, h)
    return max(0.0, min(1.6, GR.FUSE - flight - rng.uniform(0.3, 0.7)))


def maybe(bot, now):
    """True when a throw started."""
    t = getattr(bot, "thrower", None)
    if t is None or t.busy or t.count <= 0 or bot.pos is None:
        return False
    it = getattr(bot, "last_intent", None)
    mv = getattr(it, "move", None)
    if mv is None or math.hypot(mv.x, mv.y) < 0.3:
        return False                             # not pushing anywhere
    me = bot.vec(*bot.pos)
    mates = [m for m in bot.remotes.values() if m.life == 1 and not bot.enemy(m) and m.team_mask]
    rng = getattr(bot, "push_rng", None)
    if rng is None:
        rng = bot.push_rng = random.Random("%s:push-nades" % (getattr(bot, "ident_seed", None) or getattr(bot.ident, "name", ""),))
    love = getattr(bot.ident.persona, "nade_love", 0.3)
    key = getattr(bot.ident.persona, "key", "")
    for r in bot.remotes.values():
        if r.life != 1 or not bot.enemy(r):
            continue
        seen_t = getattr(r, "seen_t", -99.0)
        spot = getattr(r, "seen_pos", None)
        if spot is None or not LOST_S[0] <= now - seen_t <= LOST_S[1] or getattr(r, "push_nade_for", None) == seen_t:
            continue
        p = bot.vec(*spot)
        d = me.dist(p)
        if not RANGE_M[0] <= d <= RANGE_M[1]:
            continue
        head = math.atan2(mv.y, mv.x)
        to = math.atan2(p.y - me.y, p.x - me.x)
        if abs((to - head + math.pi) % (2 * math.pi) - math.pi) > math.radians(HEADING_DEG):
            continue
        r.push_nade_for = seen_t                 # one try per sighting, thrown or not
        if any(p.dist(bot.vec(m.x, m.y, m.z)) < MATE_M for m in mates):
            continue
        try:
            V = type(me)
            if bot.world.line_of_sight(V(me.x, me.y, me.z + 1.6), V(p.x, p.y, p.z + 1.0)):
                continue                         # in the open: the gun, not a nade
        except Exception:
            continue
        if rng.random() > love * CHANCE * (1.4 if key in ("tryhard", "rusher") else 1.0):
            continue
        cook = cook_for(bot.pos, spot, rng)
        if t.start(now, spot, lob=False, cook=cook):
            bot.nade_rush = (spot, now + getattr(t, "windup", 0.7) + GR.FUSE - cook)   # about when it bursts
            try:
                bot.stat("push_nades")
                bot.link.note("push_nades: cooked %.1f s, frag where soldier %d went out of sight %.1f m away" % (
                    cook, r.obj, d))
            except Exception:
                pass
            return True
        return False
    return False


def rush_on():
    try:
        from brain import switches
        return switches.on("nade_rush")
    except ImportError:
        return False


def rush_tick(bot, now):
    """FTB467: the frag of a push went off: go in after it. Called every pass."""
    r = getattr(bot, "nade_rush", None)
    if r is None or now < r[1]:
        return False
    bot.nade_rush = None
    if not bot.alive or bot.pos is None:
        return False
    try:
        bot.brain.perception._add_suspect(bot.vec(*r[0]), bot.now(), 3.0)
        bot.link.note("nade_rush: in after the frag")
    except Exception:
        return False
    return True
