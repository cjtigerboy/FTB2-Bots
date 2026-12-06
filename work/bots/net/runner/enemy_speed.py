"""FTB538 enemy_speed: the brain gets each soldier's speed, not a standing still.

Review finding (2026-11-21, item 8): the runner's snapshot gave every player a velocity of zero,
so the brain's guess of where a man went after he broke the line (Contact.predicted), its "lost
him" look, the investigate walk and the engage cross-speed all used the spot he was last seen
on. A bot never followed a man round a corner; it looked at where he had been.

With the switch on, the velocity is the change between the soldier's last two position updates
(Remote.apply keeps them), in brain metres per second, held to a running player's speed and
dropped to zero once the position is STALE_S old (he stopped sending moves) or he is dead.

Hook: bot_runner.snapshot. No random numbers.
"""
import time

from brain import switches as BSW

MAX_MS = 8.0       # metres a second: nothing on foot is faster
STALE_S = 0.6


def on():
    return BSW.on("enemy_speed")


def velocity(bot, r, Vec3, now=None):
    if not on() or r.life != 1:
        return Vec3()
    vx, vz = getattr(r, "vx", None), getattr(r, "vz", None)
    if vx is None:
        return Vec3()
    now = time.time() if now is None else now
    if now - getattr(r, "pos_t", now) > STALE_S:
        return Vec3()
    a = bot.vec(r.x, r.y, r.z)
    b = bot.vec(r.x + vx, r.y, r.z + vz)
    v = Vec3(b.x - a.x, b.y - a.y, 0.0)
    n = v.length2d()
    return v.scale(MAX_MS / n) if n > MAX_MS else v
