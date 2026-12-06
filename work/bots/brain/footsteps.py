"""FTB426 footstep discipline (switch footsteps).

A player who thinks the other team is close stops running: he walks (the analog nub part way
over) or crouch-walks, so his footsteps carry less. Away from the enemy, or when the clock says
go (the carrier on a late plant, the defenders racing a planted bomb), he runs as before.

Who does it goes by the persona: each life a bot rolls whether it is the quiet kind this life
(QUIET_BASE plus caution and sneak; rushers seldom, snipers and sneakers most lives). When it
is, and it is out of a fight, and an enemy is thought near (a contact last seen or a suspect
within NEAR_M, or it walks the enemy half within SITE_M of a bomb site), it walks. A bot with a
high sneak and a threat inside CROUCH_M may crouch-walk instead. A bot on a spawn rush
(brain/spawn_rush.py) sprints regardless.

Hooks:
    brain.py _to_intent      footsteps.apply(brain, want, out): sets out.quiet ('walk', 'crouch'
                             or ''), slows out.move for a walk, crouches for a crouch-walk
    bot_runner.py decide     a crouch-walk keeps its crouch outside a fight
    bot_runner.py movement   footsteps.stick(stick): a walk sends WALK_STICK instead of a full push

Random numbers: its own generator per bot (LABEL and the player id), never the brain's stream.
"""
import math
import random
import zlib

from .interface import ObjectiveKind, RoundPhase, Stance, Team, Vec3

LABEL = zlib.crc32(b'footsteps')
NEAR_M = 28.0            # an enemy thought this close (m) is near
SUSPECT_S = 10.0         # ... a suspect (a shot heard, a hit) counts this long
SITE_M = 30.0            # in the enemy half this close to a bomb site counts as near too
CROUCH_M = 15.0          # a crouch-walk only with the threat this close
QUIET_BASE = 0.05        # a life's chance to walk near enemies: this + caution/2 + sneak/2
CROUCH_SHARE = 0.6       # times sneak: the share of quiet stretches done crouched
WALK_SPEED = 0.8         # the brain's share of speed for a walk (measured: part stick is about 80 %)
WALK_STICK = 56          # pad units sent for a walk (of 127): about 80 % of a run
RECHECK_S = (0.6, 1.2)   # how often the choice is looked at again (no flicker)
LATE_S = 120.0           # the carrier runs in the last two minutes


def _rng(brain):
    r = getattr(brain, '_foot_rng', None)
    if r is None:
        pid = int(getattr(brain.me, 'player_id', 0) or 0)
        r = brain._foot_rng = random.Random(LABEL ^ (pid * 7919))
    return r


def quiet_chance(persona):
    return max(0.0, min(0.95, QUIET_BASE + 0.5 * persona.caution + 0.5 * persona.sneak))


def _life(brain):
    """The per-life roll: (quiet kind this life, crouch share)."""
    lives = getattr(brain, 'lives', 0)
    st = getattr(brain, '_foot_life', None)
    if st is None or st[0] != lives:
        r = _rng(brain)
        p = brain.persona
        st = brain._foot_life = (lives, r.random() < quiet_chance(p), CROUCH_SHARE * p.sneak)
    return st[1], st[2]


def _centroid(pts):
    if not pts:
        return None
    return Vec3(sum(p.x for p in pts) / len(pts), sum(p.y for p in pts) / len(pts), 0.0)


def threat_distance(brain):
    """Metres to the nearest enemy this bot believes is about, or None."""
    me, now = brain.me, brain.now
    per = brain.perception
    best = None
    for c in per.contacts.values():
        if not c.noticed:
            continue
        d = me.pos.dist2d(c.predicted(now))
        best = d if best is None else min(best, d)
    for s in per.suspects:
        if now - s.time < SUSPECT_S:
            d = me.pos.dist2d(s.pos)
            best = d if best is None else min(best, d)
    if best is not None and best <= NEAR_M:
        return best
    # the enemy half, near a bomb site: someone is likely watching it
    try:
        own = _centroid(brain.map.spawn_points(me.team))
        other = Team.MERC if me.team == Team.SEAL else Team.SEAL
        far = _centroid(brain.map.spawn_points(other))
    except Exception:
        own = far = None
    if own is not None and far is not None and me.pos.dist2d(far) < me.pos.dist2d(own):
        for o in brain.snap.match.objectives:
            if o.kind in (ObjectiveKind.DELIVER, ObjectiveKind.DEFEND) and me.pos.dist2d(o.pos) < SITE_M:
                return NEAR_M
    return best if best is not None and best <= NEAR_M else None


def clock_says_run(brain):
    """The objective clock: a carrier late in the round, or a planted bomb on our own site."""
    me, m = brain.me, brain.snap.match
    if me.carrying and 0.0 < getattr(m, 'time_left', 0.0) < LATE_S:
        return True
    for o in m.objectives:
        if o.kind == ObjectiveKind.DISARM and getattr(o, 'for_team', None) in (me.team, Team.NONE):
            return True                      # the defuse race
    return False


def mode(brain, want):
    """'walk', 'crouch' or '' for this tick."""
    me, now = brain.me, brain.now
    if not me.alive or brain.snap.match.phase != RoundPhase.LIVE:
        return ''
    if brain.state.name in ('engage', 'respawn') or want.target_id is not None or want.fire \
            or brain.perception.under_fire(now, 3.0):
        return ''
    if getattr(brain, 'rushing', False) and brain.state.name == 'hunt':
        return ''                            # FTB437 spawn rush: a sprint
    if want.interact or want.move_to is None and want.move_dir is None:
        return ''
    quiet_kind, crouch_share = _life(brain)
    if not quiet_kind or clock_says_run(brain) or brain.late_round() and me.carrying:
        brain._foot_mode = ''
        return ''
    if now < getattr(brain, '_foot_next', -1.0):
        return getattr(brain, '_foot_mode', '')
    r = _rng(brain)
    brain._foot_next = now + r.uniform(*RECHECK_S)
    d = threat_distance(brain)
    old = getattr(brain, '_foot_mode', '')
    if d is None:
        out = ''
    elif old in ('walk', 'crouch'):
        out = 'walk' if old == 'crouch' and d > CROUCH_M + 3.0 else old
    else:
        out = 'crouch' if d <= CROUCH_M and r.random() < crouch_share else 'walk'
    brain._foot_mode = out
    return out


def apply(brain, want, out):
    """brain.py hook: mark the intent and slow the move."""
    m = mode(brain, want)
    out.quiet = m
    if not m:
        return
    if m == 'walk':
        n = math.hypot(out.move.x, out.move.y)
        if n > WALK_SPEED:
            out.move = out.move.scale(WALK_SPEED / n)
    elif out.stance == Stance.STAND:
        out.stance = Stance.CROUCH


def stick(st):
    """bot_runner hook: a walk sends a part push on each axis that is pushed (idempotent)."""
    f, s = st
    return (WALK_STICK if f > 0 else -WALK_STICK if f < 0 else 0,
            WALK_STICK if s > 0 else -WALK_STICK if s < 0 else 0)
