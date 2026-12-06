"""Smart revives (FTB429; switch safe_revive).

A player does not sprint to a downed team mate who lies in the open line of the man who just
dropped him. He shoots it out with that man first, or throws smoke over the body if he carries
one, or stays in cover a beat and goes when the shooter has turned away or lost interest.

What the bot knows of a threat is what it has itself: the enemies it saw in the last THREAT_S
(the runner's sight memory, seen_t / seen_pos, and the man who just shot it), the downed mate's
killer only if this bot saw him. An enemy it never saw is not a threat it can plan around.

gate(bot, obj, body, now) is the runner's hook in revive_objectives: True lets the REVIVE job go
to the brain, False keeps it back this pass. While the shooter is in sight the runner already
offers no revive job (the brain fights him); this adds the smoke and the wait. The press on
arrival is not changed: a bot already standing over the body still presses at once.
"""
import random
import zlib

THREAT_S = 6.0              # s an enemy seen this long ago still counts as watching the body
WAIT = (1.5, 3.5)           # s one beat in cover
BEATS = 4                   # beats at most for one body, then the bot leaves it (as with an unreachable body)
SMOKE_RANGE_M = (6.0, 30.0)  # throw distance from the bot to the smoke spot
SMOKE_NEAR_M = 4.0          # the cloud goes this far from the body toward the shooter
SMOKE_WAIT_S = 9.0          # s the bot waits for its cloud to bloom (smoke fuse 5 s) before going anyway
BODY_EYE_M = 0.6            # height on the body the shooter would see (a man crouched over it)
LABEL = zlib.crc32(b'safe_revive')


class Guard:
    """One per bot: its own random stream and its per-body state."""

    def __init__(self, name):
        self.rng = random.Random(LABEL ^ zlib.crc32(str(name).encode()))
        self.state = {}          # body obj -> {'until': t, 'beats': n, 'smoke': t or None}

    def new_round(self):
        self.state.clear()


def _guard(bot):
    g = getattr(bot, "_safe_revive", None)
    if g is None:
        g = bot._safe_revive = Guard(getattr(getattr(bot, "ident", None), "name", id(bot)))
    return g


def threats(bot, obj, body, now):
    """Brain eye points of enemies this bot knows of that have a clear line to the body."""
    from brain.interface import Vec3
    out = []
    b = bot.vec(*body)
    tip = Vec3(b.x, b.y, b.z + BODY_EYE_M)
    victim = bot.remotes.get(obj)
    killer = getattr(victim, "killer", None)
    for r in bot.remotes.values():
        if r.life != 1 or not bot.enemy(r):
            continue
        seen = max(getattr(r, "seen_t", -99.0), getattr(r, "hit_us_t", -99.0))
        if now - seen > THREAT_S * (1.5 if r.obj == killer else 1.0):
            continue
        at = getattr(r, "seen_pos", None) or (r.x, r.y, r.z)
        e = bot.vec(*at)
        eye = Vec3(e.x, e.y, e.z + 1.5)
        try:
            open_line = bot.world.line_of_sight(eye, tip) and not bot.smoke_between(eye, tip, now)
        except Exception:
            open_line = False
        if open_line:
            out.append((r.obj, e))
    return out


def gate(bot, obj, body, now):
    ok = _gate(bot, obj, body, now)
    rv = getattr(bot, "reviver", None)
    if not ok and rv is not None and rv.walking is not None and rv.walking[0] == obj:
        rv.walking = None                            # time in cover is not time spent walking to it (WALK_S)
    return ok


def _gate(bot, obj, body, now):
    g = _guard(bot)
    st = g.state.get(obj)
    if st is not None and now < st["until"]:
        return False                                 # in cover, the beat not over
    seen = threats(bot, obj, body, now)
    if not seen:
        if st is not None and st.get("note"):
            bot.link.note("revive: soldier %d clear of fire now, going" % obj)
        g.state.pop(obj, None)
        return True
    if st is None:
        st = g.state[obj] = {"until": now, "beats": 0, "smoke": None, "note": True}
    if st["smoke"] is not None and now - st["smoke"] >= SMOKE_WAIT_S:
        return True                                  # thrown and waited: go under it
    if st["smoke"] is None and _smoke(bot, body, seen, now):
        st["smoke"] = now
        st["until"] = now + 1.0
        return False
    st["beats"] += 1
    if st["beats"] > BEATS:
        return False                                 # still covered after all that: left lying
    st["until"] = now + g.rng.uniform(*WAIT)
    if st["beats"] == 1:
        bot.link.note("revive: soldier %d lies in the line of soldier %d, waiting in cover" % (obj, seen[0][0]))
    return False


def _smoke(bot, body, seen, now):
    """A smoke between the nearest shooter and the body, if the bot has one and may throw now."""
    from runner import grenades as GR
    sm = getattr(bot, "smoker", None)
    if sm is None or sm.count <= 0 or now < sm.next_ok:
        return False
    if any(getattr(t, "busy", False) for t in (bot.thrower, bot.launcher, sm, bot.flasher)):
        return False
    if not bot.live() or bot.pos is None:
        return False
    me = bot.vec(*bot.pos)
    b = bot.vec(*body)
    _, e = min(seen, key=lambda s: s[1].dist(b))
    d = e.dist2d(b)
    if d < 1.0:
        return False
    k = min(1.0, SMOKE_NEAR_M / d)
    cloud = type(b)(b.x + (e.x - b.x) * k, b.y + (e.y - b.y) * k, b.z)
    if not SMOKE_RANGE_M[0] <= me.dist2d(cloud) <= SMOKE_RANGE_M[1]:
        return False
    from runner import coords
    spot = coords.to_game(cloud)
    if sm.start(now, spot, item=GR.SMOKE):      # (the thrower sets its own cooldown on the throw)
        bot.link.note("revive: smoke over the body before going in (%.0f m from the shooter)" % d)
        return True
    return False
