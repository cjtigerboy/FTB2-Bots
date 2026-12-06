"""FTB331 coming_going: who leaves when a game ends, and when."""

import os
import random
import tempfile
import types
import unittest

from manager import churn as CH
from manager.fastpath import LazyLog
from brain import switches


def slot(n, deaths=0, kills=0, phase=6):
    bot = types.SimpleNamespace(obj_base=100 * n, game_phase=phase,
                                score=types.SimpleNamespace(game=[deaths, kills, kills * 2]))
    return types.SimpleNamespace(number=n, name="bot%d" % n, state="active", bot=bot,
                                 identity=object())


class FakeManager:
    def __init__(self, slots):
        self.slots = slots
        self.stopping = False
        self.restart_at = None
        self.handover_at = None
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


class ChurnTests(unittest.TestCase):
    def setUp(self):
        switches._values = dict(switches.DEFAULTS, coming_going=True)

    def tearDown(self):
        switches._values = None

    def test_rage_quit_on_the_score_screen_and_leavers_in_the_lobby(self):
        old_rage, old_leave = CH.RAGE_CHANCE, CH.LEAVE_CHANCE
        CH.RAGE_CHANCE, CH.LEAVE_CHANCE = 1.0, 1.0
        try:
            slots = [slot(1, deaths=8, kills=1)] + [slot(n, 3, 3) for n in range(2, 15)]
            m = FakeManager(slots)
            c = CH.Churn(7)
            c.step(m, 100.0)
            self.assertEqual(len(c.plan), CH.MAX_LEAVERS)
            self.assertEqual(sum(1 for p in c.plan if p[1] == "rage"), 1)
            c.step(m, 100.0 + CH.RAGE_DELAY_S[1] + 0.1)
            self.assertEqual([d for d in m.dropped if "rage" in d[1]], [(1, "churn: rage quit after a bad game")])
            m.phase(1)
            c.step(m, 120.0)
            c.step(m, 120.0 + CH.LEAVE_DELAY_S[1] + 0.1)
            self.assertEqual(len(m.dropped), CH.MAX_LEAVERS)
            self.assertEqual(c.plan, [])
        finally:
            CH.RAGE_CHANCE, CH.LEAVE_CHANCE = old_rage, old_leave

    def test_next_game_starting_keeps_the_rest(self):
        old = CH.LEAVE_CHANCE
        CH.LEAVE_CHANCE = 1.0
        try:
            m = FakeManager([slot(n) for n in range(1, 8)])
            c = CH.Churn(3)
            c.step(m, 10.0)
            self.assertTrue(c.plan)
            m.phase(1)
            c.step(m, 12.0)
            m.phase(2)
            c.step(m, 13.0)
            self.assertEqual(c.plan, [])
            self.assertEqual(m.dropped, [])
            m.phase(3)
            c.step(m, 300.0)
            self.assertEqual(m.dropped, [])
            m.phase(6)                                  # the next game's end plans again
            c.step(m, 900.0)
            self.assertTrue(c.plan)
        finally:
            CH.LEAVE_CHANCE = old

    def test_a_bot_still_in_play_at_the_game_end_does_not_cancel_it(self):
        old = CH.LEAVE_CHANCE
        CH.LEAVE_CHANCE = 1.0
        try:
            slots = [slot(n) for n in range(1, 6)]
            slots[4].bot.game_phase = 3
            m = FakeManager(slots)
            c = CH.Churn(3)
            c.step(m, 10.0)
            planned = len(c.plan)
            c.step(m, 10.5)
            self.assertEqual(len(c.plan), planned)
            self.assertTrue(c.game_over)
        finally:
            CH.LEAVE_CHANCE = old

    def test_one_leave_a_pass_spaced_out(self):
        old = CH.LEAVE_CHANCE
        CH.LEAVE_CHANCE = 1.0
        try:
            m = FakeManager([slot(n) for n in range(1, 10)])
            c = CH.Churn(4)
            c.step(m, 0.0)
            for item in c.plan:
                item[2] = 1.0                            # both due at once
            m.phase(1)
            c.step(m, 10.0)
            c.step(m, 12.0)
            self.assertEqual(len(m.dropped), 1)
            c.step(m, 12.0 + CH.DROP_GAP_S - 0.5)
            self.assertEqual(len(m.dropped), 1)
            c.step(m, 12.0 + CH.DROP_GAP_S)
            self.assertEqual(len(m.dropped), 2)
            self.assertTrue(all(why.startswith("churn: ") for _, why in m.dropped))
        finally:
            CH.LEAVE_CHANCE = old

    def test_never_the_held_seat_a_bot_not_in_the_room_or_below_the_anchors(self):
        old = CH.LEAVE_CHANCE
        CH.LEAVE_CHANCE = 1.0
        try:
            slots = [slot(n) for n in range(1, 6)]
            m = FakeManager(slots)
            c = CH.Churn(5)
            c.step(m, 0.0)
            planned = [p[0] for p in c.plan]
            m.held = (planned[0].identity, "seal")      # his seat is held open in the full lobby
            planned[1].bot.obj_base = None               # rejoining: not in the room
            m.phase(1)
            c.step(m, 100.0)
            c.step(m, 200.0)
            self.assertEqual(m.dropped, [])
            m2 = FakeManager([slot(n) for n in range(1, 3)])   # two bots: the anchors
            c2 = CH.Churn(5)
            c2.step(m2, 0.0)
            m2.phase(1)
            c2.step(m2, 100.0)
            self.assertEqual(m2.dropped, [])
            for flag in ("stopping", "restart_at", "handover_at"):
                m3 = FakeManager([slot(n) for n in range(1, 8)])
                c3 = CH.Churn(5)
                c3.step(m3, 0.0)
                setattr(m3, flag, True)
                m3.phase(1)
                c3.step(m3, 100.0)
                self.assertEqual(m3.dropped, [], flag)
        finally:
            CH.LEAVE_CHANCE = old

    def test_a_leave_goes_through_the_managers_drop_and_closes_the_notes_log(self):
        from manager.manager import BotManager
        fd, path = tempfile.mkstemp(suffix=".jsonl")
        os.close(fd)
        try:
            log = LazyLog(open(path, "w", encoding="utf-8"))
            log.write('{"ev": "note", "text": "last words"}\n')
            calls = []
            link = types.SimpleNamespace(log=log)
            link.close = lambda: (link.log.close(), setattr(link, "log", None))
            bot = types.SimpleNamespace(obj_base=100, game_phase=6, link=link,
                                        score=types.SimpleNamespace(game=[0, 0, 0]),
                                        leave=lambda: calls.append("leave"))
            psp = types.SimpleNamespace(ctl=types.SimpleNamespace(online=True), close=lambda: calls.append("psp"))
            s = types.SimpleNamespace(number=1, name="bot1", state="active", bot=bot, psp=psp, team="seal",
                                      identity=object())
            released = []
            mgr = types.SimpleNamespace(slots=[s] + [slot(n) for n in range(2, 6)], stopping=False, restart_at=None,
                                        handover_at=None, held=None, ever_accepted=False, failures=0,
                                        roster=types.SimpleNamespace(release=released.append), lines=[])
            mgr.say = mgr.lines.append
            mgr.drop = lambda sl, why, failed=False: BotManager.drop(mgr, sl, why, failed)
            c = CH.Churn(1)
            c.plan = [[s, "rage", 0.0]]
            c.game_over, c.over_t = True, 0.0
            c.step(mgr, 1.0)
            self.assertEqual(calls, ["leave", "psp"])
            self.assertEqual(s.state, "left")
            self.assertEqual(released, ["seal"])
            self.assertIsNone(link.log)
            with open(path, encoding="utf-8") as fh:
                self.assertIn("last words", fh.read())
            self.assertIn("churn: rage quit", mgr.lines[-1])
        finally:
            os.remove(path)

    def test_a_player_who_left_never_comes_back_as_the_refill(self):
        from brain import regulars
        from brain.names import NameGenerator
        switches._values = dict(switches.DEFAULTS, coming_going=True, regulars=True)
        regulars.reset(rng=random.Random(8))
        try:
            names = NameGenerator(random.Random(9))
            given = []
            for i in range(40):                          # seats taken, players leaving, refills
                team = ("seal", "terr")[i % 2]
                given.append((regulars.seat(team, names) or names.name()).lower())
            self.assertEqual(len(given), len(set(given)))
        finally:
            regulars.reset(rng=random.Random(0))

    def test_rates_a_few_per_game_end(self):
        total, games = 0, 2000
        for g in range(games):
            c = CH.Churn(g)
            total += len(c.pick([slot(n, 3, 3) for n in range(1, 15)]))
        per_game = total / float(games)
        self.assertGreater(per_game, 0.5)
        self.assertLess(per_game, 1.2)

    def test_off_nobody_leaves(self):
        switches._values = dict(switches.DEFAULTS, coming_going=False)
        old = CH.LEAVE_CHANCE
        CH.LEAVE_CHANCE = 1.0
        try:
            m = FakeManager([slot(n) for n in range(1, 6)])
            c = CH.Churn(1)
            for t in range(0, 200, 5):
                c.step(m, float(t))
            m.phase(1)
            for t in range(200, 400, 5):
                c.step(m, float(t))
            self.assertEqual(m.dropped, [])
        finally:
            CH.LEAVE_CHANCE = old


if __name__ == "__main__":
    unittest.main()
