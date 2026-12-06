"""Climbs that undo themselves (FTB321, switches over_level and climb_hold).

Sweep cards c5d1918 and 9328a3c: bots went up and down the same 2 m wall or ladder for 10 to 18 s.
Surge (932, 800): bot 06, 8 climbs up and 7 drops in 15 s, while its grab goal moved 5 m every 1 to
2 s; Bad Habit's ladder at (993, 1208): bots 03, 02 and 08 in two runs; Surge (1000, 795) and
(-516, 760); Siege (743, 778). The route check walker with the same goals climbed once. Two causes:

- over_level: climb._begin_over (the mesh's ledges, for what the grid cannot show) took a ledge
  whenever the path went on in that direction, whatever level the path was on. At Surge's wall the
  path runs along the 100 level past the corner of the 120 block; a body that cut the corner was
  blocked by the block, and the mesh climb put it on top (the grid's own climb test, edge() and
  _wants_level, had said no). On top, the new plan dropped it back to 100. A mesh climb or drop
  to another level now needs one of the next waypoints nearer that level than ours.
- climb_hold: where the best way to two nearby goals runs over different levels (Bad Habit: the
  ladder goes up for goals north of (623, 1478) and down for it), a goal that moves between them
  flips the plan after each climb. A move back over the edge the last move crossed (it lands
  within BACK of where the last one started, and starts within BACK of where it landed) waits
  HOLD_S after the last move ended, unless the goal's own height changed by GOAL_LEVEL.

Hooks in climb.py: _start (remember the move), begin, _begin_over, _try_ladder, _try_ledge and
_try_made_link (ask before starting one).
"""
import math

UNITS = 10.0
STEP = 6.5          # climb.STEP: under this a move is no level change
HOLD_S = 4.0        # seconds after a move's end that the move back waits
BACK = 15.0         # units: a move lands this close to where the last one started
GOAL_LEVEL = 12.0   # units: the goal's height changed this much since the last move


def _sw(name):
    try:
        from brain import switches
        return switches.on(name)
    except ImportError:
        return True


def _goal_y(bot):
    g = getattr(getattr(getattr(bot, "brain", None), "nav", None), "goal", None)
    try:
        return None if g is None else g.z * UNITS
    except AttributeError:
        return None


def over_refuses(bot, y, land_y, levels):
    """over_level: a mesh climb or drop from y to land_y while none of the next waypoints
    (levels: climb._path_levels) is nearer land_y than y. A move on one level (a window, a low
    parapet) is never refused."""
    if not _sw("over_level") or abs(land_y - y) <= STEP or not levels:
        return False
    return not any(abs(wy - land_y) < abs(wy - y) for wy, _ in levels)


def started(bot, now, frm, to, seconds):
    """Remembers a move: where it started and landed, when it ends, the goal's height then."""
    try:
        bot.climb_last = (now + seconds, tuple(frm), tuple(to), _goal_y(bot))
    except AttributeError:
        pass


def holds(bot, now, frm, to):
    """climb_hold: True when a move from frm to to goes back over the last move's edge too soon."""
    if not _sw("climb_hold"):
        return False
    last = getattr(bot, "climb_last", None)
    if last is None:
        return False
    t_end, f0, t0, gy0 = last
    if now - t_end > HOLD_S:
        return False
    if abs(to[1] - frm[1]) <= STEP:
        return False                         # no level change: not a move back
    if math.hypot(to[0] - f0[0], to[2] - f0[2]) > BACK or abs(to[1] - f0[1]) > STEP:
        return False
    if math.hypot(frm[0] - t0[0], frm[2] - t0[2]) > BACK or abs(frm[1] - t0[1]) > STEP:
        return False
    gy = _goal_y(bot)
    if gy is not None and gy0 is not None and abs(gy - gy0) >= GOAL_LEVEL:
        return False                         # the goal itself went to another level
    try:
        if getattr(bot, "climb_held_at", None) != t_end:
            bot.climb_held_at = t_end
            bot.stat("climb_held")
            bot.link.note("climb hold: no move back over (%.0f, %.0f, %.0f) for %.1f s" % (
                frm[0], frm[1], frm[2], max(0.0, HOLD_S - (now - t_end))))
    except Exception:
        pass
    return True
