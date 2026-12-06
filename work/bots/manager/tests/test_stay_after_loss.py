"""FTB489 stay_after_loss: after the player's side wins, the losing regulars mostly stay."""

import random
import types
import unittest

from manager import churn as CH
from manager import stay_after_loss as SL
from brain import regulars, switches

SEAL_M, MERC_M = 0x40000001, 0x80000100


def remote(mask, life=1):
    return types.SimpleNamespace(team_mask=mask, life=life)


def slot(n, team, name, alive=True, phase=3, deaths=3, kills=3):
    bot = types.SimpleNamespace(obj_base=100 * n, game_phase=phase, team_mask=SEAL_M if team == "seal" else MERC_M,
                                spawned=True, alive=alive, remotes={}, match=types.SimpleNamespace(state={}),
                                score=types.SimpleNamespace(game=[deaths, kills, kills * 2]))
    return types.SimpleNamespace(number=n, name=name, state="active", bot=bot, team=team,
                                 identity=types.SimpleNamespace(name=name))


class FakeManager:
    def __init__(self, slots):
        self.slots = slots
        self.stopping = False
        self.restart_at = self.handover_at = None
        self.held = None
        self.dropped = []
        self.lines = []

    def say(self, text):
        self.lines.append(text)

    def drop(self, s, why, failed=False):
        s.state = "left"
        self.dropped.append((s.number, why))

    def phase(self, p):
        for s in self.slots:
            if s.state == "active":
                s.bot.game_phase = p


class StayTests(unittest.TestCase):
    def setUp(self):
        switches._values = dict(switches.DEFAULTS, coming_going=True, regulars=True, stay_after_loss=True)
        self.world = regulars.make_world(random.Random(5))
        regulars.reset(self.world, rng=random.Random(5))
        self.regs = [r.name for r in self.world.regulars][:12]
        self.old = CH.RAGE_CHANCE, CH.LEAVE_CHANCE

    def tearDown(self):
        CH.RAGE_CHANCE, CH.LEAVE_CHANCE = self.old
        switches._values = None
        regulars._world = regulars._session = None

    def room(self, regular_mercs=True):
        """The player (a SEAL soldier the bots see) and 3 bot SEALs against 6 bot Mercs."""
        seals = [slot(n, "seal", self.regs[n]) for n in range(1, 4)]
        mercs = [slot(n, "terr", self.regs[n] if regular_mercs else "stranger%d" % n) for n in range(4, 10)]
        slots = seals + mercs
        for s in slots:
            s.bot.remotes = {9002: remote(SEAL_M)}                # the player's soldier
        return slots

    def play_rounds(self, c, m, winners, last=6):
        """Rounds won by the given sides (by who is left standing), the last one ending the game."""
        for i, w in enumerate(winners):
            m.phase(3)
            for s in m.slots:
                s.bot.alive = s.team == w
                s.bot.remotes[9002].life = 1 if w == "seal" else 3
            c.step(m, 10.0 * i)
            m.phase(last if i == len(winners) - 1 else 4)
            c.step(m, 10.0 * i + 1)

    def test_round_winner_and_the_players_side(self):
        slots = self.room()
        for s in slots:
            s.bot.alive = s.team == "seal"
        self.assertEqual(SL.round_winner(slots), "seal")
        self.assertEqual(SL.human_side(slots), "seal")
        for s in slots:
            s.bot.alive = True                                    # bomb or time: both still stand
        self.assertIsNone(SL.round_winner(slots))

    def test_fields_11_12_are_learned_and_name_the_winner(self):
        stay = SL.StayAfterLoss(1)
        slots = self.room()
        wins = [0, 0]
        for w, field in (("seal", 1), ("terr", 0), ("seal", 1)):   # field 12 is SEAL here
            for s in slots:
                s.bot.game_phase = 3
                s.bot.match.state.update({11: wins[0], 12: wins[1]})
                s.bot.alive = s.team == w
            stay.watch(slots)
            for s in slots:
                s.bot.game_phase = 4
            stay.watch(slots)
            wins[field] += 1
        for s in slots:
            s.bot.game_phase = 3
            s.bot.match.state.update({11: wins[0], 12: wins[1]})
        stay.watch(slots)
        self.assertEqual(stay.field11_side(), "terr")
        for s in slots:                                       # a round only the fields know (bomb)
            s.bot.alive = True
            s.bot.game_phase = 6
            s.bot.match.state.update({11: 1, 12: 3})
        stay.watch(slots)
        self.assertEqual(stay.game_winner(slots), "seal")

    def test_losing_regulars_mostly_stay_after_the_player_wins(self):
        CH.RAGE_CHANCE, CH.LEAVE_CHANCE = 1.0, 1.0
        stayed = went = 0
        for seed in range(300):
            m = FakeManager(self.room())
            c = CH.Churn(seed)
            self.play_rounds(c, m, ["seal", "terr", "seal"])
            losers = {p[0].number for p in c.plan if p[0].team == "terr"}
            m.phase(1)
            c.step(m, 100.0)
            for t in range(10):
                c.step(m, 200.0 + t * CH.DROP_GAP_S)
            gone = {n for n, _ in m.dropped}
            went += len(losers & gone)
            stayed += len(losers - gone)
        share = stayed / float(stayed + went)
        self.assertGreater(share, 0.70)                       # about 0.8 expected
        self.assertLess(share, 0.92)

    def test_strangers_winners_and_a_player_loss_leave_as_before(self):
        CH.RAGE_CHANCE, CH.LEAVE_CHANCE = 1.0, 1.0
        cases = [(False, ["seal", "seal"]), (True, ["terr", "terr"])]   # strangers lose; the player loses
        for regular_mercs, rounds in cases:
            for seed in range(30):
                m = FakeManager(self.room(regular_mercs))
                c = CH.Churn(seed)
                self.play_rounds(c, m, rounds)
                planned = {p[0].number for p in c.plan}
                m.phase(1)
                c.step(m, 100.0)
                for t in range(10):
                    c.step(m, 200.0 + t * CH.DROP_GAP_S)
                self.assertEqual({n for n, _ in m.dropped}, planned)
        stay = SL.StayAfterLoss(2)
        m = FakeManager(self.room())
        stay.over, stay.final = True, ("seal", "seal")
        self.assertFalse(stay.keeps(m, m.slots[0], "leave"))   # a SEAL regular won: no veto

    def test_churn_draws_are_the_same_with_the_switch_on_or_off(self):
        plans = []
        for flag in (True, False):
            switches._values["stay_after_loss"] = flag
            m = FakeManager(self.room())
            c = CH.Churn(11)
            self.play_rounds(c, m, ["seal", "seal"])
            plans.append([(p[0].number, p[1], round(p[2], 6)) for p in c.plan])
        self.assertEqual(plans[0], plans[1])

    def test_switch_off_nobody_is_kept(self):
        switches._values["stay_after_loss"] = False
        CH.RAGE_CHANCE, CH.LEAVE_CHANCE = 1.0, 1.0
        m = FakeManager(self.room())
        c = CH.Churn(3)
        self.play_rounds(c, m, ["seal", "seal"])
        planned = {p[0].number for p in c.plan}
        m.phase(1)
        c.step(m, 100.0)
        for t in range(10):
            c.step(m, 200.0 + t * CH.DROP_GAP_S)
        self.assertEqual({n for n, _ in m.dropped}, planned)


if __name__ == "__main__":
    unittest.main()
