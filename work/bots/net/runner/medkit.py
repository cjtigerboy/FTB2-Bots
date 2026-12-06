"""The medkit (FTB401 cover_kit_heal): equipment item 214, 5 uses a life, only when the loadout
carries one. The brain asks with Intent.heal; the soldier stops, crouches and after a short
use the body is whole again (the same full heal the runner already sends after a revive).
A hit, a shot fired or the brain moving on cancels the use and the kit keeps that charge."""
import random

from brain import switches as BSW

ITEM = 214
MODE = 1                    # field 32 for a held single-use item, as for the grenades (FTB403)
USES = 5
USE_S = (2.4, 3.4)          # stop, kit out, health back


def kit_in(loadout):
    return "MEDKIT" in [str(e).upper() for e in (getattr(loadout, "equipment", None) or [])]


class Medkit:
    def __init__(self, name, loadout=None):
        self.rng = random.Random("%s:medkit" % name)
        self.loadout = loadout
        self.uses = 0
        self.done_at = None
        self.refill()

    def refill(self, loadout=None):
        """A new life: a full kit if the loadout has one."""
        if loadout is not None:
            self.loadout = loadout
        self.uses = USES if kit_in(self.loadout) else 0
        self.done_at = None

    @property
    def busy(self):
        return self.done_at is not None

    def left(self):
        return self.uses if BSW.on("cover_kit_heal") else 0

    def ask(self, now, wanted, hurt):
        """The brain's wish this tick. Returns True on the tick the heal lands."""
        if not BSW.on("cover_kit_heal"):
            self.done_at = None
            return False
        if self.done_at is None:
            if wanted and hurt and self.uses > 0:
                self.done_at = now + self.rng.uniform(*USE_S)
            return False
        if not wanted:
            self.done_at = None
            return False
        if now >= self.done_at:
            self.done_at = None
            self.uses -= 1
            return True
        return False

    def cancel(self):
        self.done_at = None

    def spend(self):
        """A heal done another way (after a revive) uses a charge too."""
        self.uses = max(0, self.uses - 1)


def in_hand(bot):
    """FTB403 medkit_in_hand: while a use runs the soldier holds the kit, as a player's does
    (field 8 = 214, field 32 = 1, the same FieldUpdate a grenade pull sends), and the gun comes
    back when it ends or is cancelled. Never over a grenade or launcher already in hand."""
    out = getattr(bot, "kit_out", False)
    if not BSW.on("medkit_in_hand"):
        if out:
            bot.kit_out = False
            bot.hold_item(None, None)
        return
    busy = bot.medkit.busy and bot.alive
    if busy and not out and getattr(bot, "held", None) is None:
        bot.hold_item(ITEM, MODE)
        bot.kit_out = True
    elif out and not busy:
        bot.kit_out = False
        if getattr(bot, "held", None) == ITEM:
            bot.hold_item(None, None)
