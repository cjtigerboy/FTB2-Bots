"""FTB523 bot_lock_on: bots aim with the R lock-on the player has.

Player report, 2026-11-21: bots are "incredibly inaccurate", "if bots do not use the same lock on
system as the player they need to". Root cause: a player's shots in a close fight go out from a
reticle the game's lock-on holds on the enemy's body, so his only error is the gun's own cone.
A bot aimed by hand: its heading chased the target at the turn rate with 1.7 degrees of noise each
tick, every round added a 3-7 degree settle error and a 2.2-3 degree thumb wobble on top of the
cone (as a Gaussian, wider than the game's own spread). At 20 m a body is about 2.4 degrees wide.

With the switch on, a bot locks the way the game's pick does (protocol-research/lock-on/notes.md):
the man it is fighting, alive and in a clear line, inside LOCK_HALF of its heading and LOCK_M,
after its reaction and LOCK_ACQ_S. While locked, its aim sits on his chest (the lock's preferred
node, FTB511) and follows him; each round leaves inside the gun's cone the way the game spreads a
player's shot (a random direction, up to half the cone) plus LOCK_SIGMA of residual wobble. The
gun's cone, moving bloom, recoil, damage falloff, slips and being shaken by a Hit all stay: no
aimbot. Out of lock (past LOCK_M, behind, not in sight) the old aim model applies.

Hooks: bot_runner.return_fire (heading on the lock), bot_runner.shoot_round (the round's aim).
Random numbers: the bot's own generator for this feature.
"""
import math
import random

from brain import switches as BSW

LOCK_M = 60.0                   # metres
LOCK_HALF = math.radians(45.0)  # the pick's horizontal half-angle (FTB511 tune)
LOCK_ACQ_S = 0.2                # s after the reaction before the reticle sits on him
LOCK_SIGMA = math.radians(0.5)  # residual wobble (a thumb on the stick while locked)


def on():
    return BSW.on("bot_lock_on")


def _rng(bot):
    r = getattr(bot, "_lock_rng", None)
    if r is None:
        r = bot._lock_rng = random.Random("%s:lock_on" % getattr(bot, "name", id(bot)))
    return r


def target(bot, now):
    """(remote, distance m) the bot is locked on now, else None."""
    if not on():
        return None
    sid = getattr(bot, "spotted", None)
    r = bot.remotes.get(sid) if sid is not None else None
    if r is None or r.life != 1 or not bot.enemy(r) or bot.pos is None:
        return None
    if now - getattr(bot, "spotted_t", now) < getattr(bot, "react", 0.5) + LOCK_ACQ_S:
        return None
    me, t = bot.vec(*bot.pos), bot.vec(r.x, r.y, r.z)
    d = me.dist(t)
    if d > LOCK_M:
        return None
    bearing = math.atan2(t.y - me.y, t.x - me.x)
    if abs(_wrap(bearing - bot.yaw)) > LOCK_HALF:
        return None
    if not bot.in_sight(r, now):
        return None
    return r, d


def aim(bot, r, eye_h, body_h, aim_h):
    """(yaw, pitch) of the reticle on him: his chest (aim_h over his feet)."""
    me, t = bot.vec(*bot.pos), bot.vec(r.x, r.y, r.z)
    d = max(0.1, math.hypot(t.x - me.x, t.y - me.y))
    return math.atan2(t.y - me.y, t.x - me.x), math.atan2((t.z + aim_h) - (me.z + eye_h), d)


def spread(bot, cone, wobble=1.0):
    """(d yaw, d pitch) for one round: up to half the cone in a random direction, plus wobble
    (times `wobble`: FTB539, the lock lags a man strafing close in)."""
    r = _rng(bot)
    a = r.uniform(0.0, 2.0 * math.pi)
    k = cone * 0.5 * math.sqrt(r.random())
    sig = LOCK_SIGMA * wobble
    return k * math.cos(a) + r.gauss(0.0, sig), k * math.sin(a) + r.gauss(0.0, sig)


# FTB539 lock_strafe: review finding (2026-11-21, item 9). Under the lock the FTB336 rule "a
# strafing man is harder to track" no longer applied (the thumb jitter it scaled is not used
# while locked), so strafing in a close fight bought the player nothing. The lock's reticle
# follows a man, but a man moving across it at a few metres pulls it off his chest a moment:
# the residual wobble grows with his crossing speed in degrees a second, up to STRAFE_MAX times.
STRAFE_DEG_S = 25.0             # crossing speed (deg/s) that doubles the wobble
STRAFE_MAX = 4.0


def wobble(bot, r, dist_m):
    """Factor on LOCK_SIGMA for a round at r (1.0 when he is not crossing or the switch is off)."""
    if not BSW.on("lock_strafe") or r is None or dist_m is None or dist_m <= 0.0:
        return 1.0
    if not (getattr(r, "side", 0) or getattr(r, "fwd", 0)):
        return 1.0
    vx, vz = getattr(r, "vx", None), getattr(r, "vz", None)
    if vx is None or bot.pos is None:
        return 1.0 + (STRAFE_MAX - 1.0) * 0.5 if getattr(r, "side", 0) else 1.0
    from runner import coords
    dx, dz = r.x - bot.pos[0], r.z - bot.pos[2]
    n = math.hypot(dx, dz) or 1.0
    cross = abs(vx * (-dz / n) + vz * (dx / n)) / coords.UNITS          # m/s across the line
    deg_s = math.degrees(cross / max(1.0, dist_m))
    return min(STRAFE_MAX, 1.0 + deg_s / STRAFE_DEG_S)


def _wrap(a):
    return (a + math.pi) % (2.0 * math.pi) - math.pi
