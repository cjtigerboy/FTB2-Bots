"""Coming and going between games (switch coming_going, FTB331).

Player report, 2026-11-18: in a real lobby some people leave when a game ends, the odd one
rage-quits after a bad game, and new people come in. The room stays about as full as it was.

When a game ends (GameState phase 6, match over) every bot in the room may leave:
  - the odd rage-quit: a bot that had a bad game (at least RAGE_DEATHS deaths and no more than a
    third as many kills) leaves with RAGE_CHANCE, a few seconds into the score screen;
  - anybody else leaves with LEAVE_CHANCE, some seconds after the room is back in the Game Lobby
    (LEAVE_DELAY_S); if the next game starts first, he stays and plays.
At most MAX_LEAVERS a game (one of them a rage-quit), never the bot whose seat is held open in a
full lobby, never a bot that is not in the room (active, with its object block), never while a
restart or handover is under way or the manager stops, and never when the room is down to the
manager's ANCHORS. One leave per manager pass, DROP_GAP_S apart (drop() can wait up to 1 s for
the host's acks). A leaver leaves the way every bot leaves (BotManager.drop with failed=False,
why "churn: ..."): his objects deleted, ClientLeaves, his link and its notes log closed.
Churn never adds a bot and nobody changes how many bots are wanted, so his seat is taken again
by a new player through the normal arrivals (BotManager.step: arrivals.py, roster.py):
tonight's regulars first (brain\\regulars.py), else a stranger. Every name seated stays taken
in the room's NameGenerator, so a player who left never comes back as his own refill. The room
never ends up with fewer bots than were asked for.
Draws come from a generator of our own (seeded from the manager's seed).
"""
import random
import time

from brain import switches
from .stay_after_loss import StayAfterLoss

RAGE_DEATHS = 5
RAGE_CHANCE = 0.30
LEAVE_CHANCE = 0.07
MAX_LEAVERS = 2
MAX_RAGE = 1
RAGE_DELAY_S = (1.5, 6.0)
LEAVE_DELAY_S = (3.0, 40.0)
DROP_GAP_S = 4.0              # seconds between two leaves (manager: one drop a pass, spaced out)
OVER_S = 30.0                 # a game end with no lobby after it this long is over anyway


def on():
    from brain import switches
    return switches.on("coming_going")


def anchors(mgr):
    """The manager's ANCHORS (bots that always stay): churn never thins the room to that."""
    import sys
    return getattr(sys.modules.get(type(mgr).__module__), "ANCHORS", 2)


def bad_game(deaths, kills):
    return deaths >= RAGE_DEATHS and kills * 3 <= deaths


class Churn:
    def __init__(self, seed=None):
        self.rng = random.Random("%s:coming-going" % (seed,)) if seed is not None else random.Random()
        self.game_over = False        # this game's leavers have been picked
        self.plan = []                # [slot, kind, seconds after (score screen | lobby), start time or None]
        self.lobby_t = None
        self.over_t = None
        self.last_drop_t = -1e9
        self.left = 0
        self.stay = StayAfterLoss(seed)   # FTB489 (switch stay_after_loss): losing regulars stay

    def pick(self, slots, held=None):
        """The game is over: who leaves. slots: the room's live, accepted bots."""
        rage, rest = [], []
        for slot in slots:
            if held is not None and slot.identity is held:
                continue
            game = getattr(getattr(slot.bot, "score", None), "game", None) or [0, 0, 0]
            if bad_game(game[0], game[1]) and self.rng.random() < RAGE_CHANCE:
                rage.append(slot)
            elif self.rng.random() < LEAVE_CHANCE:
                rest.append(slot)
        self.rng.shuffle(rage)
        self.rng.shuffle(rest)
        rage = rage[:MAX_RAGE]
        rest = rest[:MAX_LEAVERS - len(rage)]
        self.plan = [[s, "rage", self.rng.uniform(*RAGE_DELAY_S)] for s in rage] + \
                    [[s, "leave", self.rng.uniform(*LEAVE_DELAY_S)] for s in rest]
        return list(self.plan)

    def step(self, mgr, now=None):
        """Called every manager pass (cheap): plans at a game's end, carries the plan out."""
        if not on() or mgr.stopping or mgr.restart_at or mgr.handover_at:
            return
        now = time.time() if now is None else now
        live = [s for s in mgr.slots if s.state == "active" and s.bot is not None and s.bot.obj_base is not None]
        phases = {s.bot.game_phase for s in live}
        if switches.on("stay_after_loss"):
            self.stay.watch(live)                       # FTB489: round ends, who won the game
        if not self.game_over and 6 in phases:
            self.game_over, self.over_t, self.lobby_t = True, now, None
            held = mgr.held[0] if mgr.held else None
            for slot, kind, after in self.pick([s for s in live if s.bot.game_phase == 6], held):
                mgr.say("bot %02d %s will %s %.0f s after %s" % (
                    slot.number, slot.name, "rage-quit" if kind == "rage" else "leave",
                    after, "the game" if kind == "rage" else "the lobby is back"))
        if not self.game_over:
            return
        if 1 in phases and self.lobby_t is None:
            self.lobby_t = now
        if phases & {2, 3} and (self.lobby_t is not None or now - self.over_t > OVER_S):
            # the next game is loading or running: whoever has not gone yet stays (a bot still
            # in play the moment the others see the game end does not count)
            if self.plan:
                mgr.say("coming_going: the next game started, %d stay after all" % len(self.plan))
            self.plan, self.game_over = [], False
            return
        if now - self.last_drop_t < DROP_GAP_S:
            return
        held = mgr.held[0] if mgr.held else None
        for item in list(self.plan):
            slot, kind, after = item
            start = self.over_t if kind == "rage" else self.lobby_t
            if slot not in live or (held is not None and slot.identity is held):
                self.plan.remove(item)                  # gone already, or his seat is held open
            elif start is not None and now - start >= after:
                if len(live) <= anchors(mgr):
                    self.plan = []                      # never thin a room down to its anchors
                    return
                self.plan.remove(item)
                if switches.on("stay_after_loss") and self.stay.keeps(mgr, slot, kind):
                    continue                            # FTB489: he stays to win one back
                self.left += 1
                self.last_drop_t = now
                mgr.drop(slot, "churn: rage quit after a bad game" if kind == "rage" else "churn: left after the game",
                         failed=False)
                return                                  # one leave a pass: drop() can wait up to 1 s
