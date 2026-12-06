"""Regulars stay after losing to the player (switch stay_after_loss, FTB489).

Player-side wish, 2026-11-19: in a real lobby the people you just beat mostly stick around for
another game, they want to win one back. Coming and going between games (FTB331, churn.py)
stays as it is, except: after a game the human player's side won, a regular (brain\\regulars.py)
on the losing side is much less likely to leave or rage-quit before the next game, and a few of
them are almost sure to stay. Strangers (non-regulars) leave and rage-quit as before, and after
any other game nothing changes.

Who won is not sent as such. GameState fields 11 and 12 are the two teams' round wins, but which
field is which team is not confirmed (runner\\maps.py). So the manager works it out itself:
  * at every round end (phase 4, or 6 for the last round) the side with somebody still standing
    while the other side has nobody left won that round (what the bots see: our bots' own life,
    everybody else's soldier as the bots last saw it); rounds where both sides still stand
    (bomb, time) are not counted;
  * those rounds also teach which of fields 11 and 12 belongs to which side (the one that went
    up by one when the next round started), kept for the manager's whole run;
  * at the game's end: the side ahead in fields 11/12 once that is learned, else the side that
    won more of the rounds counted; a tie or nothing known means nobody (no change).
The human player's side: the side of the people in the soldiers our bots see who are not ours
(the larger share when people are on both sides; even means nobody).

The veto is applied the moment churn would make a regular leave (BotManager.drop), so the room's
counts and the score screen are read after the host has sent the final round wins. Draws come
from a generator of our own (seeded from the manager's seed), so churn's own draws are the same
whether this switch is on or off.

Between games every bot presses START 5 s after the lobby comes back (net\\bot_join.py: the
manager's ready_delay is used for the first game only), the floor for everyone, so there is no
room to make a staying regular quicker without making the others slower: not done.
"""
import random

from brain import regulars, switches

RAGE_FACTOR = 0.30            # a losing regular's rage-quit chance x this (churn RAGE_CHANCE 0.30 -> 0.09)
LEAVE_FACTOR = 0.25           # his plain leave chance x this (churn LEAVE_CHANCE 0.07 -> about 0.02)
SURE_SHARE = 0.30             # this share of the losing regulars want one back for sure:
SURE_FACTOR = 0.05            # their chance to go x this
SEAL, MERC = "seal", "terr"
TEAM_MASKS = {0x40000001: SEAL, 0x80000100: MERC}


def on():
    return switches.on("stay_after_loss")


def side_of_mask(mask):
    try:
        return TEAM_MASKS.get(int(mask) & 0xFFFFFFFF)
    except (TypeError, ValueError):
        return None


def side_of_slot(slot):
    return side_of_mask(getattr(slot.bot, "team_mask", None)) or getattr(slot, "team", None)


def _ours(live):
    out = set()
    for s in live:
        base = getattr(s.bot, "obj_base", None)
        if base is not None:
            out.add(base + 2)
    return out


def _others(live):
    """{soldier obj: (side, standing)} of everybody in the match who is not one of our bots."""
    ours = _ours(live)
    seen = {}
    for s in live:
        for obj, r in (getattr(s.bot, "remotes", None) or {}).items():
            if obj in ours:
                continue
            side = side_of_mask(getattr(r, "team_mask", None))
            if side is None:
                continue
            up = getattr(r, "life", 0) == 1
            seen[obj] = (side, up or seen.get(obj, (side, False))[1])
    return seen


def round_winner(live):
    """The side with somebody standing while the other side has nobody left, else None."""
    present = {SEAL: 0, MERC: 0}
    up = {SEAL: 0, MERC: 0}
    for s in live:
        side = side_of_slot(s)
        if side not in present or not getattr(s.bot, "spawned", False):
            continue
        present[side] += 1
        up[side] += 1 if getattr(s.bot, "alive", False) else 0
    for side, standing in _others(live).values():
        present[side] += 1
        up[side] += 1 if standing else 0
    if up[SEAL] and not up[MERC] and present[MERC]:
        return SEAL
    if up[MERC] and not up[SEAL] and present[SEAL]:
        return MERC
    return None


def human_side(live):
    """The human player's side: the people (not our bots) in the match, the larger share."""
    count = {SEAL: 0, MERC: 0}
    for side, _ in _others(live).values():
        count[side] += 1
    if count[SEAL] == count[MERC]:
        return None
    return SEAL if count[SEAL] > count[MERC] else MERC


def round_wins(live):
    """(field 11, field 12) of GameState as a bot in the room has it, or None."""
    for s in live:
        state = getattr(getattr(s.bot, "match", None), "state", None)
        if isinstance(state, dict) and 11 in state and 12 in state:
            try:
                return int(state[11]), int(state[12])
            except (TypeError, ValueError):
                return None
    return None


class StayAfterLoss:
    def __init__(self, seed=None):
        self.rng = random.Random("%s:stay-after-loss" % (seed,)) if seed is not None else random.Random()
        self.edge = False             # a round end is being shown (phase 4 or 6)
        self.pending = None           # that round's winner, until the next round's start shows the fields
        self.before = None            # fields 11/12 at the start of the round being played
        self.votes = {}               # (field, side) -> rounds that agree, the whole run
        self.tally = {SEAL: 0, MERC: 0}
        self.over = False             # the game is over, the gap before the next one
        self.final = None             # this game's (winner, human side), worked out at first need
        self.final_tally = None
        self.human = None
        self.rolls = {}               # slot number -> (wants one back for sure, draw), this gap

    # -- watching the game (every churn pass) -----------------------------------------------
    def watch(self, live):
        phases = {getattr(s.bot, "game_phase", None) for s in live}
        ends = phases & {4, 6}
        if ends and not self.edge:
            self.edge = True
            w = round_winner(live)
            self.pending = w
            if w is not None:
                self.tally[w] += 1
        elif not ends:
            self.edge = False
        if 6 in ends and not self.over:       # the game is over (also 4 -> 6 without a round between)
            self.over, self.final, self.rolls = True, None, {}
            self.final_tally = dict(self.tally)
            self.human = human_side(live)
        if self.over and not ends and phases & {2, 3}:
            # the next game is loading or running: the gap is over, a new game's count starts
            self.over, self.final, self.rolls = False, None, {}
            self.tally = {SEAL: 0, MERC: 0}
            self.before = self.pending = None
        if 3 in phases and not ends:
            snap = round_wins(live)
            if self.pending is not None and self.before is not None and snap is not None:
                self.learn(self.pending, self.before, snap)
            self.pending = None
            if snap is not None:
                self.before = snap

    def learn(self, winner, before, after):
        d11, d12 = after[0] - before[0], after[1] - before[1]
        if (d11, d12) == (1, 0):
            self.votes[(11, winner)] = self.votes.get((11, winner), 0) + 1
        elif (d11, d12) == (0, 1):
            self.votes[(12, winner)] = self.votes.get((12, winner), 0) + 1

    def field11_side(self):
        a = self.votes.get((11, SEAL), 0) + self.votes.get((12, MERC), 0)
        b = self.votes.get((11, MERC), 0) + self.votes.get((12, SEAL), 0)
        return SEAL if a > b else MERC if b > a else None

    def game_winner(self, live):
        f11 = self.field11_side()
        wins = round_wins(live)
        if f11 is not None and wins is not None and wins[0] != wins[1]:
            other = MERC if f11 == SEAL else SEAL
            return f11 if wins[0] > wins[1] else other
        t = self.final_tally or {}
        if t.get(SEAL, 0) != t.get(MERC, 0):
            return SEAL if t.get(SEAL, 0) > t.get(MERC, 0) else MERC
        return None

    # -- the churn hook --------------------------------------------------------------------
    def keeps(self, mgr, slot, kind):
        """Churn is about to make this bot leave (kind "rage" or "leave"): True when he stays
        instead (a regular on the side the player just beat)."""
        if not on() or not self.over:
            return False
        live = [s for s in mgr.slots if s.state == "active" and s.bot is not None
                and getattr(s.bot, "obj_base", None) is not None]
        if self.final is None:
            self.final = (self.game_winner(live), self.human)
        winner, human = self.final
        if winner is None or human is None or winner != human or side_of_slot(slot) == winner:
            return False
        name = getattr(getattr(slot, "identity", None), "name", None) or getattr(slot, "name", "")
        if regulars.find(name) is None:
            return False
        if slot.number not in self.rolls:
            self.rolls[slot.number] = (self.rng.random() < SURE_SHARE, self.rng.random())
        sure, u = self.rolls[slot.number]
        factor = SURE_FACTOR if sure else (RAGE_FACTOR if kind == "rage" else LEAVE_FACTOR)
        if u < factor:
            return False
        say = getattr(mgr, "say", None)
        if say is not None:
            say("stay_after_loss: bot %02d %s stays to win one back (%s lost to the player)" % (
                slot.number, name, "SEALs" if side_of_slot(slot) == SEAL else "Mercs"))
        return True
