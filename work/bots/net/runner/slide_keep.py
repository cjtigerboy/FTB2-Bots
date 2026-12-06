"""A wall slide keeps its side while its spell runs (switch slide_keep, FTB303).

A step the rule refuses turns along the wall (levels.slide_step): the first of the slide angles
that is free, and of a free pair the side where the wanted way opens nearer. Each tick asks
again. When the body's heading turns while it slides (the brain's relative sticks in a fight, a
turn toward a new aim), the wanted way swings and the pair's choice flips from one tick to the
next: the body slid one way and the other along the wall, and the sticks sent reversed in turn.
Replay run1 bot 3 (Silent Canyon, the steering replay test): at (518, -170, 1235) the slide
flipped side 9 times in 0.5 s (stick (127, 127) to (-127, -127) and back), 10 reversals.

keep(): while a slide spell runs (bot.slide, kind "slide"), a new slide more than FLIP_DEG off
the spell's direction is made along the spell's direction instead, when the step rule takes that
step (same length). Otherwise the new slide stands.
"""
import math

from . import levels as LEVELS

FLIP_DEG = 90.0


def _on():
    try:
        from brain import switches
        return switches.on("slide_keep")
    except ImportError:
        return True


def keep(bot, now, slid, mesh):
    """The slide to make this tick: slid, or the same length along the running spell's side."""
    if slid is None or not _on():
        return slid
    try:
        sl = getattr(bot, "slide", None)
        if sl is None or len(sl) < 3 or sl[2] != "slide" or now >= sl[0]:
            return slid
        x, y, z = bot.pos
        dx, dz = slid[0] - x, slid[2] - z
        n = math.hypot(dx, dz)
        if n < 1e-6:
            return slid
        off = abs((math.atan2(dz, dx) - sl[1] + math.pi) % (2.0 * math.pi) - math.pi)
        if off <= math.radians(FLIP_DEG):
            return slid
        nx, nz = x + math.cos(sl[1]) * n, z + math.sin(sl[1]) * n
        h = LEVELS.step_height(bot.nav, x, y, z, nx, nz, mesh)
        if h is None:
            return slid
        bot.stat("slide_keep")
        return (nx, h, nz)
    except Exception:
        return slid
