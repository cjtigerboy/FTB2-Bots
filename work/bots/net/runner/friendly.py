"""Friendly fire off spares team mates (FTB227; switch friendly_fire_rule).

Player report, 2026-11-16 11:52 PM: with friendly fire OFF the player's grenades and other explosives
killed the bots on the player's team. In a real room nothing a team mate throws, fires or sets off hurts you
while the room has friendly fire off; the bots did not know the room's rule. A bot works out its
own splash damage (bot_runner.explode: no Hit is sent for a blast), so it took every blast in reach
whoever threw it.

The rule (room screen "Friendly Fire", default Off): the host's lobby record, rotation slot word 1
bit 16. Seen live 2026-11-16 (FTB193): 0x000EFE06 = respawn Off, friendly fire off;
0x000FFF06 = Captive, friendly fire on. A room we know nothing of counts as off, the game's
default, as the revive and respawn rules count an unknown room as off.

Spared, with friendly fire off: a frag, 40 mm round, C4, claymore or mine of a known team mate,
and a team mate's Hit. Not spared: your own blast (it still hurts you), a soldier whose team is
not known yet (team mask not arrived: the damage is taken as before, since we cannot tell),
anything in free for all (every soldier is an enemy there). Flash and gas: with friendly fire off
a team mate's, or your own, does nothing to you (player's answer, 2026-11-17 12:03 AM: "flashbangs
and gas etc should only effect teammates or me when FF is ON"). Smoke is unchanged (a cloud
blocks sight for everyone).
"""
import struct

from brain import switches as BSW

FRIENDLY_FIRE_BIT = 16       # rotation slot word 1


def slot_friendly_fire(slot):
    """True or False from a rotation slot's raw bytes; None when the slot is unknown or short."""
    raw = getattr(slot, "raw", b"") if slot is not None else b""
    if len(raw) < 8:
        return None
    return bool(struct.unpack_from("<I", raw, 4)[0] >> FRIENDLY_FIRE_BIT & 1)


def current_slot(bot):
    """The rotation slot of the mission being played, from the host's lobby record (the lookup of
    revive_rule; FTB226's HuntBot.room_slot replaces it once it lands), or None."""
    room_slot = getattr(bot, "room_slot", None)
    if callable(room_slot):
        return room_slot()
    lobby = getattr(getattr(bot, "match", None), "lobby", None)
    if lobby is None or not lobby.slots:
        return None
    try:
        number = bot.match.current().number
    except Exception:
        number = None
    slot = next((x for x in lobby.slots if number is not None and x.mission == (number & 0xFF)), None)
    if slot is None:
        slot = lobby.slots[lobby.current_slot] if 0 <= lobby.current_slot < len(lobby.slots) else lobby.slots[0]
    return slot


def friendly_fire_on(bot):
    """The room's friendly fire; an unknown room counts as off."""
    return bool(slot_friendly_fire(current_slot(bot)))


def spared(bot, attacker, own=False):
    """True when this damage or daze from soldier `attacker` (its object number) does not count:
    the switch is on, the room has friendly fire off, and the attacker is a known team mate.
    Our own blast counts (a frag still hurts its thrower), except with own=True (a flash or gas
    grenade: with friendly fire off it touches nobody on the thrower's side, the thrower too)."""
    if not BSW.on("friendly_fire_rule") or attacker is None:
        return False
    if bot.obj_base is not None and attacker == bot.obj_base + 2:
        return own and not friendly_fire_on(bot)
    r = bot.remotes.get(attacker)
    if r is None or not r.team_mask or bot.enemy(r):
        return False
    return not friendly_fire_on(bot)
