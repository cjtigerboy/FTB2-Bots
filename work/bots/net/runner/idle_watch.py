"""A bot never stands still with no purpose (switch idle_watch, FTB289).

Player report, 2026-11-17: real players do not stop and stall; they move or think ahead all the
time, and stop only on purpose, to camp, hide or hold an angle. The fail-safe (watchdog) only
counts a bot that WANTS to move and cannot. This watch counts the other kind: a bot whose body
stood within IDLE_M for IDLE_S while nothing gives it a reason to (no fight, no hold or camp,
no plant or defuse, no planned wait). Then the brain moves on: the goal is dropped and the
state this bot would pick now starts afresh (brain.move_on). Twice at one spot inside
AGAIN_S, the goal is also kept out of the next picks for a while.

Purpose, as the bot itself knows it (a bot that wants to move and cannot is the watchdog's):
  - hands busy (planting, defusing), a yield to the group, downed or dead, round not live;
  - a fight: gun raised, a shot in the last FIGHT_S, an enemy spotted;
  - brain state hold (camp, hold an angle, watch), and the objective's holds (defend, guard
    the bomb, cover the bomb or the defuser, clear the blast);
  - engage notes of a fight in hand (fighting, prone, confirming, grenade);
  - a short look around (investigate) up to LOOK_S.
Nothing here touches aim or fire; it only picks the next goal sooner.
"""
import math

IDLE_S = 4.0          # standing this long with no purpose: move on
IDLE_M = 0.5          # metres; inside this from where the spell began counts as standing
LOOK_S = 6.0          # investigate "looking around" may stand this long
FIGHT_S = 3.0         # a shot this recent is a fight
AGAIN_S = 30.0        # a second move-on at one spot this soon: the goal is kept out a while
AGAIN_M = 2.0
UNITS = 10.0          # game units per metre

HOLD_STATES = ('hold',)
HOLD_NOTES = {
    'objective': ('defend', 'guard the bomb', 'cover the bomb', 'cover the defuser', 'clear the blast',
                  'guard', 'plant', 'defuse', 'escort', 'revive'),
    'engage': ('fighting', 'prone', 'confirming', 'grenade'),
}


def _on():
    try:
        from brain import switches
        return switches.on("idle_watch")
    except ImportError:
        return True


def purpose(bot, now):
    """Why this bot may stand still, or None when nothing gives it a reason."""
    br = getattr(bot, "brain", None)
    me = getattr(br, "me", None)
    if me is None or not getattr(me, "alive", False):
        return "not alive"
    snap = getattr(br, "snap", None)
    try:
        from brain.interface import RoundPhase
        if snap is None or snap.match.phase != RoundPhase.LIVE:
            return "round not live"
    except (ImportError, AttributeError):
        return "round not live"
    if getattr(me, "downed", False) or getattr(bot, "down", False):
        return "downed"
    try:
        if bot.wants_to_move(now):
            return "wants to move"               # held while it wants to go: the watchdog's case
    except Exception:
        pass
    goal = getattr(getattr(bot, "demo", None), "last_goal", None)
    if goal is not None and getattr(goal, "busy", False):
        return "hands busy"
    if getattr(getattr(bot, "reviver", None), "at", None) is not None:
        return "revive"
    if now < getattr(bot, "yield_until", -1.0):
        return "yield"
    if getattr(bot, "raised", False) or now - getattr(bot, "fire_t", -99.0) < FIGHT_S \
            or getattr(bot, "spotted", None) is not None:
        return "fight"
    state, note = getattr(bot, "last_state", (None, None)) or (None, None)
    if state in HOLD_STATES:
        return "hold"
    if note in HOLD_NOTES.get(state, ()):
        return "%s: %s" % (state, note)
    if state == 'investigate' and note == 'looking around':
        return "look" if now - _spell_t(bot, now) < LOOK_S else None
    return None


def _spell_t(bot, now):
    sp = getattr(bot, "idle_spell", None)
    return sp[0] if sp is not None else now


def check(bot, now):
    """Every tick: track the standing spell; move on after IDLE_S without purpose."""
    if not _on() or getattr(bot, "pos", None) is None:
        return False
    x, z = bot.pos[0], bot.pos[2]
    sp = getattr(bot, "idle_spell", None)
    if sp is None or math.hypot(x - sp[1], z - sp[2]) >= IDLE_M * UNITS or now < sp[0]:
        bot.idle_spell = (now, x, z)
        return False
    why = purpose(bot, now)
    if why is not None:
        if why != "look":
            bot.idle_spell = (now, x, z)         # standing on purpose: the spell starts again
        return False
    if now - sp[0] < IDLE_S:
        return False
    state, note = getattr(bot, "last_state", (None, None)) or (None, None)
    last = getattr(bot, "idle_last", None)
    again = last is not None and 0.0 <= now - last[0] <= AGAIN_S and \
        math.hypot(x - last[1], z - last[2]) <= AGAIN_M * UNITS
    br = bot.brain
    try:
        if again and hasattr(br, "forget_destination"):
            br.forget_destination(unreachable=True)
        if hasattr(br, "move_on"):
            br.move_on()
        else:
            br.forget_destination()
    except Exception:
        pass
    bot.idle_last = (now, x, z)
    bot.idle_spell = (now, x, z)
    try:
        bot.stat("idle_move_on")
        bot.link.note("idle_watch: %.1f s standing in %s: %s at (%.0f, %.0f, %.0f) with no purpose: %s" % (
            now - sp[0], state, note, bot.pos[0], bot.pos[1], bot.pos[2],
            "move on, goal kept out" if again else "move on"))
    except Exception:
        pass
    return True
