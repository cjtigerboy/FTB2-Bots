"""One pro on the other side (switch pro_bot, FTB350).

Clayton, 2026-11-18: "the enemy team regardless of if I'm on seals or mercs needs to have like 1 pro
player whos just a bot that does its best to mimic me or is just better than all the other bots in
some way that makes it fair still, so the enemy team always has a equal chance to win".

Each bot looks every CHECK_S at the room host's soldier (objects under BLOCK_SIZE: the player's own
soldier when he hosts) for the human's side. Of the bots of this process in the same match on the
other side, the one with the highest seat level (its name breaks a tie) is the pro. All of them
reach the same answer, so there is exactly one. The pro's skill becomes PRO_LEVEL in all three
parts (no weak part, unlike every other bot) with the FTB349 buff on top; its floors keep it a
fast human, not an aimbot. Its name, persona, look and loadout stay its own, so nothing marks it.
If the player changes side, the old pro goes back to its own skill and the new side gets one.
"""
import random
import weakref

# FTB350 fix (rig 3, Tripwire run-20261118-184342): the match's bot list (match_mates) drops a bot
# between its death and its next spawn, so for a moment another bot thought it was the best seat
# and took the pro for 2 s. The pro now comes from a room list of every bot that has ever ticked
# with that host (weak references, so a bot that leaves goes), and a new pick must hold for
# HOLD_CHECKS checks in a row before anyone changes.
HOLD_CHECKS = 2
SETTLE_S = 20.0         # no first pick before a bot has checked this long (the room is still joining)
_rooms = {}             # host key -> WeakSet of bots

CHECK_S = 2.0
PRO_LEVEL = 0.93
BLOCK = 100


def _switch(name):
    try:
        from brain import switches
        return switches.on(name)
    except ImportError:
        return False


def human_team(bot):
    """The host's soldier's side, or None while it is not known."""
    from runner import coords
    from brain.interface import Team
    for r in getattr(bot, "remotes", {}).values():
        if 0 <= r.obj < BLOCK and getattr(r, "team_mask", 0):
            t = coords.team_of(r.team_mask, Team)
            if t != Team.NONE:
                return t
    return None


def rank(bot):
    sk = getattr(bot.ident, "skill", None)
    seat = getattr(sk, "seat", None)
    return (seat if seat is not None else getattr(sk, "level", 0.0), bot.ident.name or "")


def choose(mates, human):
    """The pro among `mates` (bots, this one included) against a human on `human`, or None.
    A player on a weak link (laggy_link) is never the pro."""
    other = [b for b in mates if getattr(getattr(b, "ident", None), "team", None) not in (None, human)]
    steady = [b for b in other if not getattr(getattr(b, "weak_link", None), "weak", False)]
    other = steady or other
    return max(other, key=rank) if other else None


FIELDS = ('reaction_time', 'aim_error_deg', 'flick_error_deg', 'settle_time', 'turn_speed_deg',
          'turn_accel_deg', 'fov_deg', 'view_distance', 'hearing_radius', 'memory_time',
          'trigger_discipline', 'burst_control', 'mistake_rate', 'hesitation')


def _pro_persona(persona):
    try:
        from brain import habits
        return habits.pro_persona(persona)
    except ImportError:
        return persona


def _set_persona(bot, persona):
    """The persona the runner and the brain read (the brain is rebuilt from ident on a respawn)."""
    bot.ident.persona = persona
    brain = getattr(bot, "brain", None)
    if brain is not None and hasattr(brain, "persona"):
        brain.persona = persona
    # the role mind copied the persona when the brain was built and leans every role from that
    # copy, so the swap never reached hunt (learning thread, 2026-11-19: the pro never held)
    roles = getattr(brain, "roles", None) if brain is not None else None
    if roles is not None and hasattr(roles, "base"):
        from brain.roles import lean_of
        roles.base = persona
        role = getattr(getattr(roles, "chooser", None), "role", None)
        roles.lean = lean_of(persona, role, getattr(roles, "last_push", 0.0)) if role else persona


def promote(bot):
    from brain import skill_mix
    from brain.difficulty import Skill
    sk = bot.ident.skill
    sk.pro_was = {f: getattr(sk, f) for f in FIELDS}   # kept on the skill: a bot that rejoins brings it back
    sk.pro_persona_was = bot.ident.persona
    _set_persona(bot, _pro_persona(bot.ident.persona))   # FTB328: the player's habits at full strength (learned_habits)
    pro = Skill.from_level(PRO_LEVEL, random.Random("%s:pro" % (bot.ident.name or "").lower()))
    skill_mix.buff(pro)
    for f in FIELDS:
        setattr(sk, f, getattr(pro, f))
    bot.link.note("pro_bot: this player is the pro on the side against the human (FTB350): "
                  "reaction %.2f s, aim %.2f deg" % (sk.reaction_time, sk.aim_error_deg))


def demote(bot):
    sk = bot.ident.skill
    for f, v in (getattr(sk, "pro_was", None) or {}).items():
        setattr(sk, f, v)
    sk.pro_was = None
    was = getattr(sk, "pro_persona_was", None)
    if was is not None:
        _set_persona(bot, was)
    sk.pro_persona_was = None
    bot.link.note("pro_bot: no longer the pro (another bot holds the best seat, or the human changed side)")


def is_pro(bot):
    return getattr(getattr(getattr(bot, "ident", None), "skill", None), "pro_was", None) is not None


def room(bot, mates):
    """Every bot of this host's room this process has run (mates included)."""
    key = getattr(getattr(bot, "link", None), "peer", None)
    seen = _rooms.setdefault(key, weakref.WeakSet())
    seen.add(bot)
    for b in mates:
        seen.add(b)
    return list(seen)


def tick(bot, now, mates):
    """act() hook: every CHECK_S, promote or demote this bot."""
    if now < getattr(bot, "pro_check", -1e9) + CHECK_S:
        return
    bot.pro_check = now
    want = False
    if _switch("pro_bot"):
        human = human_team(bot)
        if human is not None:
            everyone = room(bot, mates)
            other = [b for b in everyone if getattr(getattr(b, "ident", None), "team", None) not in (None, human)]
            held = [b for b in other if is_pro(b)]
            if held:
                # the pro stays the pro while it plays on the other side: a better seat that ticks
                # later (a late joiner, a bot that spawned after the first check) takes nothing
                # (cloud rig, Surge run-20261118-205025: 3 picks and 2 handovers at the start)
                best = min(held, key=lambda b: (-rank(b)[0], rank(b)[1]))
            elif now - bot.__dict__.setdefault("pro_first", now) < SETTLE_S:
                best = None                      # the room is still filling: no pick yet
            else:
                best = choose(everyone, human)
            want = best is not None and best.ident is bot.ident   # a bot back on a new address is the same player
    if want != is_pro(bot):
        bot.pro_streak = getattr(bot, "pro_streak", 0) + 1
        if bot.pro_streak < HOLD_CHECKS and _switch("pro_bot"):
            return                               # one odd read is not a change
    bot.pro_streak = 0
    if want and not is_pro(bot):
        promote(bot)
    elif not want and is_pro(bot):
        demote(bot)
