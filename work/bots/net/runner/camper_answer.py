"""Bots answer a man lying still who drops their teammates (switch camper_answer, FTB330).

Player report, 2026-11-17 7:25 PM and 9:00 PM: prone in a good spot he can often wipe the whole
team, one bot after another walking into his line; "lets add that, its worth the realism". In a
real lobby the second or third man to die to a camper stops coming the same way.

Each bot on its own (nothing is shared, so it works with every bot in its own process):
  - a camper: an enemy who drops this bot or a teammate while lying prone, or after barely
    moving (STILL_M) for STILL_S; the killer comes off the wire (field 10 of the victim);
  - for MARK_S (or until he dies, or the round resets) the bot:
      - routes round his lane: a planned way that passes in his clear line within LANE_M goes
        by a waypoint on the far side instead when that way is less in his line (routes.py);
      - throws one frag at his spot when it is 8-35 m off and no teammate is near it;
      - crouches before it takes him on past 12 m (a tighter cone, a smaller target).
Nothing here touches aim or the trigger.
"""
import math

MARK_S = 30.0          # how long a camper stays marked
STILL_S = 3.0          # a killer who moved under STILL_M in this long is lying in wait
STILL_M = 1.5
LANE_M = 45.0          # his lane: points within this far of him with a clear line
LOW_M = 12.0           # past this a bot crouches to take him on
NADE_M = (8.0, 35.0)
UNITS = 10.0


def on():
    try:
        from brain import switches
        return switches.on("camper_answer")
    except ImportError:
        return False


def track(r, now):
    """Keep a short trail of a remote soldier's ground position (game units)."""
    h = getattr(r, "cw_trail", None)
    if h is None:
        h = r.cw_trail = []
    if not h or now - h[-1][0] >= 0.4:
        h.append((now, r.x, r.z))
        while h and now - h[0][0] > STILL_S + 2.0:
            h.pop(0)


def still(r, now):
    if getattr(r, "stance", "stand") == "prone":
        return True
    h = getattr(r, "cw_trail", None) or []
    old = [p for p in h if p[0] <= now - STILL_S]
    if not old:
        return False
    return all(math.hypot(x - r.x, z - r.z) <= STILL_M * UNITS for t, x, z in h if t >= old[-1][0])


def seen_kill(bot, killer, now):
    """A teammate (or this bot) was dropped by soldier `killer`: mark him if he lay in wait."""
    if not on() or not isinstance(killer, int):
        return False
    r = bot.remotes.get(killer)
    if r is None or r.life != 1 or not bot.enemy(r) or not still(r, now):
        return False
    c = getattr(bot, "camper", None)
    fresh = c is None or c["obj"] != killer or now >= c["until"]
    bot.camper = {"obj": killer, "pos": (r.x, r.y, r.z), "until": now + MARK_S,
                  "nade": c["nade"] if not fresh else False, "reset": getattr(bot, "reset_t", None)}
    routes = getattr(bot, "routes", None)
    if routes is not None:
        routes.camper = (bot.vec(r.x, r.y, r.z), now + MARK_S, bot.clock)
    if fresh:
        try:
            bot.stat("camper_marked")
            bot.link.note("camper_answer: soldier %d lies in wait at (%.0f, %.0f, %.0f) (%s): round his lane for %.0f s" % (
                killer, r.x, r.y, r.z, r.stance, MARK_S))
        except Exception:
            pass
        if bot.alive and getattr(bot, "spotted", None) is None:
            try:
                bot.brain.forget_destination()   # plan again, round him
            except Exception:
                pass
    return True


def active(bot, now):
    c = getattr(bot, "camper", None)
    if c is None or not on():
        return None
    r = bot.remotes.get(c["obj"])
    if now >= c["until"] or r is None or r.life != 1 or c["reset"] != getattr(bot, "reset_t", None):
        bot.camper = None
        routes = getattr(bot, "routes", None)
        if routes is not None:
            routes.camper = None
        return None
    if math.hypot(r.x - c["pos"][0], r.z - c["pos"][2]) <= 3.0 * UNITS:
        c["pos"] = (r.x, r.y, r.z)              # still at his spot: follow the small moves
    return c


def maybe_nade(bot, now):
    """One frag at the marked spot. True when a throw started."""
    c = active(bot, now)
    t = getattr(bot, "thrower", None)
    if c is None or c["nade"] or t is None or t.busy or t.count <= 0 or bot.pos is None:
        return False
    me = bot.vec(*bot.pos)
    p = bot.vec(*c["pos"])
    d = me.dist(p)
    if not NADE_M[0] <= d <= NADE_M[1]:
        return False
    for m in bot.remotes.values():
        if m.life == 1 and not bot.enemy(m) and m.team_mask and p.dist(bot.vec(m.x, m.y, m.z)) < 8.0:
            return False
    c["nade"] = True
    if t.start(now, c["pos"], lob=True, cook=bot.rng.uniform(0.0, 0.8)):
        try:
            bot.stat("camper_nades")
            bot.link.note("camper_answer: frag at soldier %d's spot %.1f m away" % (c["obj"], d))
        except Exception:
            pass
        return True
    return False


def low(bot, now):
    """Crouch to take on the marked man past LOW_M."""
    c = active(bot, now)
    if c is None or getattr(bot, "spotted", None) != c["obj"] or bot.pos is None:
        return False
    r = bot.remotes[c["obj"]]
    return bot.vec(*bot.pos).dist(bot.vec(r.x, r.y, r.z)) > LOW_M


# -- routes (called by routes.RouteVariety) --------------------------------------

def exposure(world, camper_eye, path, step_m=4.0):
    """Points of a path in the camper's clear line within LANE_M (sampled every step_m)."""
    n = 0
    for a, b in zip(path, path[1:]):
        seg = math.hypot(b.x - a.x, b.y - a.y)
        k = max(1, int(seg / step_m))
        for i in range(k):
            t = i / float(k)
            x, y = a.x + (b.x - a.x) * t, a.y + (b.y - a.y) * t
            if math.hypot(x - camper_eye.x, y - camper_eye.y) > LANE_M:
                continue
            z = a.z + (b.z - a.z) * t
            try:
                if world.line_of_sight(camper_eye, type(a)(x, y, z + 1.2)):
                    n += 1
            except Exception:
                pass
    return n


def away_waypoint(world, start, goal, camper, offset):
    """A walkable point off the start-goal line on the side away from the camper."""
    d = math.hypot(goal.x - start.x, goal.y - start.y)
    if d < 1.0:
        return None
    dx, dy = (goal.x - start.x) / d, (goal.y - start.y) / d
    px, py = -dy, dx
    side = -1.0 if (camper.x - start.x) * px + (camper.y - start.y) * py > 0 else 1.0
    mid = type(start)(start.x + dx * d * 0.5 + px * side * max(15.0, d * offset),
                      start.y + dy * d * 0.5 + py * side * max(15.0, d * offset), start.z)
    try:
        return world.nearest_walkable(mid)
    except Exception:
        return None
