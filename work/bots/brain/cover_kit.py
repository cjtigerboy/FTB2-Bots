"""Cover kit (FTB400-402): what a player does with cover in a fight.

cover_kit_reload   FTB400  a reload in a fight goes behind something close, or down to a crouch
                           where nothing is close (reload_spot, reload_move)
cover_kit_heal     FTB401  a hurt bot with a medkit sometimes breaks off to cover or runs, then
                           heals once nobody is on him (wants_break, heal_wish)
cover_kit_react    FTB402  shot at: a quick cover pick within a few metres, picked toward the
                           side away from the shooter, sooner than the old 40%-health back-off
                           (react_spot, retreat_spot)

Only what players did in the original game: reloading out of sight, crouching to reload, the
medkit (equipment item 214, 5 uses) and running. No aim or accuracy change. Own random
generators (fightfeel.own_rng) so other features' draws stay where they were.
"""
import math

from . import switches
from .fightfeel import own_rng
from .interface import Stance, Vec3

RELOAD_COVER_M = 7.0        # a reload goes behind something this close, else crouches
RELOAD_NEAR_M = 6.0         # an enemy this close: no walk, keep juking through the reload
REACT_COVER_M = 8.0         # shot at: cover this close
REACT_HOLD_S = (1.2, 2.6)   # ... kept this long before the fight goes on
REACT_HEALTH = 0.75         # hits only count once health is under this
REACT_GAP_S = 4.0           # one dodge per this many seconds
BREAK_HEALTH = 0.5          # hurt enough to think about breaking off
BREAK_COVER_M = 16.0
HEAL_HEALTH = 0.7           # heal under this share
HEAL_QUIET_S = 1.5          # nothing seen and no hit for this long first
HEAL_CHANCE = 0.85          # most players heal when they get the chance; some forget
SAMPLES = 12


def _rng(ctx, label):
    return own_rng(ctx.rng, "cover-kit-" + label)


def find_cover(ctx, threat_eye, radius, rng):
    """The nearest spot within `radius` the threat cannot see, sampled on a fan that leans away
    from him (players dive back and sideways, not past the shooter). None if nothing turns up."""
    me, m = ctx.me, ctx.map
    away = threat_eye.yaw_to(me.pos) if threat_eye.dist2d(me.pos) > 0.1 else rng.uniform(-math.pi, math.pi)
    best, best_d = None, 1e9
    for i in range(SAMPLES):
        ang = away + math.radians(rng.uniform(-110.0, 110.0))
        r = radius * (0.25 + 0.75 * (i + rng.random()) / SAMPLES)
        spot = Vec3(me.pos.x + math.cos(ang) * r, me.pos.y + math.sin(ang) * r, me.pos.z)
        try:
            cand = m.random_point(rng, near=spot, radius=1.5)
        except Exception:
            continue
        if cand is None or cand.dist2d(me.pos) > radius * 1.2:
            continue
        if m.line_of_sight(threat_eye, cand + (0.0, 0.0, 1.0)):
            continue
        d = me.pos.dist2d(cand)
        if d < best_d:
            best, best_d = cand, d
            if d < radius * 0.4:
                break
    return best


# ---- FTB400 cover_kit_reload ----------------------------------------------------------------
def reload_move(state, ctx, want, threat, dist):
    """In a fight with a reload running or wanted: walk behind something close, or crouch.
    Returns True when it set the movement (the caller then skips its strafe)."""
    if not switches.on("cover_kit_reload"):
        return False
    me = ctx.me
    if not (me.reloading or want.reload):
        reload_done(state)
        return False
    if dist < RELOAD_NEAR_M or state.stance == Stance.PRONE:
        return False
    spot = getattr(state, "_kit_reload_spot", None)
    if spot is None and not getattr(state, "_kit_reload_tried", False):
        state._kit_reload_tried = True
        spot = find_cover(ctx, Vec3(threat.x, threat.y, threat.z + 1.5), RELOAD_COVER_M, _rng(ctx, "reload"))
        state._kit_reload_spot = spot
    if spot is not None and me.pos.dist2d(spot) > 1.0:
        want.move_to = spot
        want.stance = Stance.STAND
        want.note = 'reload behind cover'
    else:
        want.move_dir = Vec3()
        want.stance = Stance.CROUCH
        want.note = 'reload crouched'
    return True


def reload_done(state):
    """A reload finished or the fight changed: the next reload looks for cover again."""
    state._kit_reload_tried = False
    state._kit_reload_spot = None


# ---- FTB402 cover_kit_react -----------------------------------------------------------------
def react_spot(state, ctx, threat):
    """Shot at and hurt: a close cover spot to dive to, now and then (cautious players more).
    Sets state.reposition / reposition_until (the engage state's own 'new angle' move)."""
    if not switches.on("cover_kit_react"):
        return False
    me, now, perc = ctx.me, ctx.now, ctx.perception
    if now - perc.last_hit_time > 0.3 or me.health >= REACT_HEALTH or me.carrying:
        return False
    if getattr(state, "push", False) and me.health > 0.45:
        return False
    if now - getattr(state, "_kit_react_t", -99.0) < REACT_GAP_S:
        return False
    state._kit_react_t = now
    rng = _rng(ctx, "react")
    if rng.random() > 0.25 + 0.6 * ctx.persona.caution:
        return False
    spot = find_cover(ctx, Vec3(threat.x, threat.y, threat.z + 1.5), REACT_COVER_M, rng)
    if spot is None:
        return False
    state.reposition = spot
    state.reposition_until = now + rng.uniform(*REACT_HOLD_S)
    return True


def retreat_spot(ctx, threat_eye, fallback):
    """The back-off spot: the fan search first (cover_kit_react), else the old pick."""
    if switches.on("cover_kit_react"):
        spot = find_cover(ctx, threat_eye, 14.0, _rng(ctx, "retreat"))
        if spot is not None:
            return spot
    return fallback(ctx, threat_eye)


# ---- FTB401 cover_kit_heal ------------------------------------------------------------------
def has_kit(me):
    return getattr(me, "medkits", 0) > 0


def wants_break(state, ctx):
    """Hurt with a medkit: break off to heal, decided once per fight (caution-weighted)."""
    if not switches.on("cover_kit_heal"):
        return False
    me = ctx.me
    if me.health >= BREAK_HEALTH or not has_kit(me) or me.carrying or getattr(state, "_kit_break_asked", False):
        return False
    state._kit_break_asked = True
    late = ctx.late_round() if hasattr(ctx, "late_round") else False
    k = 0.15 + 0.7 * ctx.persona.caution - (0.2 if late else 0.0)
    if switches.on("medkit_common"):
        k += 0.2                                  # FTB527: more players pull out to heal
    return _rng(ctx, "break").random() < k


def break_spot(ctx, threat_eye):
    return find_cover(ctx, threat_eye, BREAK_COVER_M, _rng(ctx, "break-spot"))


def heal_wish(ctx, want):
    """Any state, after its update: hurt, a medkit left, nothing seen and no hit for a moment,
    hands free: stop, crouch and heal. Sets want.heal; the runner plays the medkit."""
    if not switches.on("cover_kit_heal"):
        return False
    me, now, perc = ctx.me, ctx.now, ctx.perception
    if not me.alive or me.health >= HEAL_HEALTH or not has_kit(me) or me.carrying or me.reloading:
        return False
    if want.interact or want.fire or perc.visible_enemies():
        ctx._kit_heal_since = None
        return False
    if now - perc.last_hit_time < HEAL_QUIET_S:
        ctx._kit_heal_since = None
        return False
    seen = [c.last_seen for c in perc.contacts.values() if c.noticed]
    if seen and now - max(seen) < HEAL_QUIET_S:
        return False
    since = getattr(ctx, "_kit_heal_since", None)
    if since is None:
        ctx._kit_heal_since = since = now
        ctx._kit_heal_go = _rng(ctx, "heal").random() < HEAL_CHANCE
    if not ctx._kit_heal_go:
        return False
    want.heal = True
    want.move_to = None
    want.move_dir = Vec3()
    want.stance = Stance.CROUCH
    want.note = 'medkit'
    return True
