"""The odd player who drops mid-match (switch mid_drop, FTB408).

Player request, 2026-11-19: "Lobby churn: players leave and new ones join between games, and now
and then someone drops mid-match." Leaving between games is coming_going (FTB331); in a real
lobby a man also lost his link or quit in the middle of a game now and then.

At the start of each game (a bot in GameState phase 3 after the lobby or a match end) one draw
decides, with CHANCE, that one player drops during it, at a time AT_S into the game. When the
time comes, a random live bot leaves the way every bot leaves (BotManager.drop, failed=False,
why "drop: ..."), and his seat is taken again by the normal arrivals, as after any leave.
Never the bot whose seat is held open, never a bomb carrier, never while a restart, handover or
stop is under way, never when the room would go below the manager's ANCHORS plus one. At most
one a game. Draws come from a generator of our own (seeded from the manager's seed).
"""
import random
import time

from .churn import anchors

CHANCE = 0.13
AT_S = (45.0, 420.0)


def on():
    from brain import switches
    return switches.on("mid_drop")


class MidDrop:
    def __init__(self, seed=None):
        self.rng = random.Random("%s:mid-drop" % (seed,)) if seed is not None else random.Random()
        self.in_game = False
        self.at = None            # time this game's drop is due, or None
        self.dropped = 0

    def step(self, mgr, now=None):
        if not on() or mgr.stopping or mgr.restart_at or mgr.handover_at:
            return
        now = time.time() if now is None else now
        live = [s for s in mgr.slots if s.state == "active" and s.bot is not None and s.bot.obj_base is not None]
        phases = {s.bot.game_phase for s in live}
        if not self.in_game:
            if 3 in phases and not phases & {1, 6}:
                self.in_game = True
                self.at = now + self.rng.uniform(*AT_S) if self.rng.random() < CHANCE else None
                if self.at is not None:
                    mgr.say("mid_drop: one player will drop %.0f s into this game" % (self.at - now))
            return
        if phases & {1, 6} or not live:
            self.in_game, self.at = False, None       # game over: the next one draws again
            return
        if self.at is None or now < self.at:
            return
        held = mgr.held[0] if mgr.held else None
        pick = [s for s in live if s.bot.game_phase == 3 and (held is None or s.identity is not held)
                and not getattr(getattr(s.bot, "demo", None), "carrying", False)]
        if len(live) <= anchors(mgr) + 1:
            self.at = None
            return
        if not pick:
            return                                    # try again next pass
        slot = self.rng.choice(pick)
        self.at = None
        self.dropped += 1
        mgr.drop(slot, "drop: lost the link mid-match", failed=False)
