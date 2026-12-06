"""FTB408 mid_drop: now and then one player drops mid-match."""
import types
import unittest

from manager import mid_drop as MD
from brain.tests.roles_rig import switched


def slot(n, phase=3, carrying=False):
    bot = types.SimpleNamespace(obj_base=100 * n, game_phase=phase, demo=types.SimpleNamespace(carrying=carrying))
    return types.SimpleNamespace(number=n, name="bot%d" % n, state="active", bot=bot, identity=object())


class FakeManager:
    def __init__(self, slots):
        self.slots, self.stopping, self.restart_at, self.handover_at, self.held = slots, False, None, None, None
        self.dropped, self.lines = [], []

    def say(self, s):
        self.lines.append(s)

    def drop(self, slot, why, failed=True):
        self.dropped.append((slot, why, failed))
        self.slots.remove(slot)


def play(m, mgr, seconds, t0=0.0):
    for i in range(int(seconds)):
        m.step(mgr, t0 + i)


class MidDropTests(unittest.TestCase):
    def test_about_one_game_in_eight_has_one_drop_never_more(self):
        with switched(mid_drop=True):
            games = drops = 0
            for seed in range(200):
                mgr = FakeManager([slot(i) for i in range(10)])
                m = MD.MidDrop(seed)
                play(m, mgr, 500)
                games += 1
                drops += len(mgr.dropped)
                self.assertLessEqual(len(mgr.dropped), 1)
                for s, why, failed in mgr.dropped:
                    self.assertFalse(failed)
                    self.assertTrue(why.startswith("drop:"))
            self.assertTrue(0.06 <= drops / games <= 0.22, drops)

    def test_never_the_carrier_or_held_seat_or_below_anchors(self):
        with switched(mid_drop=True):
            for seed in range(100):
                carrier = slot(0, carrying=True)
                mgr = FakeManager([carrier] + [slot(i) for i in range(1, 6)])
                mgr.held = [mgr.slots[1].identity]
                held = mgr.slots[1]
                m = MD.MidDrop(seed)
                play(m, mgr, 500)
                self.assertNotIn(carrier, [d[0] for d in mgr.dropped])
                self.assertNotIn(held, [d[0] for d in mgr.dropped])
            mgr = FakeManager([slot(i) for i in range(3)])
            m = MD.MidDrop(1)
            m.at = 0.0
            m.in_game = True
            m.step(mgr, 1.0)
            self.assertEqual(mgr.dropped, [])

    def test_game_end_clears_the_plan(self):
        with switched(mid_drop=True):
            mgr = FakeManager([slot(i) for i in range(10)])
            m = MD.MidDrop(1)
            m.in_game, m.at = True, 100.0
            for s in mgr.slots:
                s.bot.game_phase = 6
            m.step(mgr, 50.0)
            self.assertIsNone(m.at)
            self.assertFalse(m.in_game)

    def test_switch_off(self):
        with switched(mid_drop=False):
            mgr = FakeManager([slot(i) for i in range(10)])
            m = MD.MidDrop(1)
            m.in_game, m.at = True, 0.0
            m.step(mgr, 5.0)
            self.assertEqual(mgr.dropped, [])


if __name__ == '__main__':
    unittest.main()
