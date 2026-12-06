"""FTB390 ammo_count: a gun carries the game's magazines; a spent primary brings the secondary out."""
import random
import unittest
from types import SimpleNamespace

from runner import bot_runner as R
from runner.firing import Trigger


class TriggerSupplyTests(unittest.TestCase):
    def test_runs_dry_after_its_magazines(self):
        t = Trigger("assault_rifle", "rusher", random.Random(1))
        t.apply_profile(600.0, 30, True, 1)
        t.carry(3)                                  # 90 rounds in all
        now, shots = 0.0, 0
        while now < 300.0:
            now += 0.01
            if t.want_shot(now, True, 10.0):
                shots += 1
        self.assertEqual(shots, 90)
        self.assertTrue(t.empty())
        t.reset()                                   # a new life: full again
        self.assertFalse(t.empty())
        self.assertEqual(t.spare, 60)

    def test_endless_without_supply(self):
        t = Trigger("assault_rifle", "rusher", random.Random(1))
        t.apply_profile(600.0, 30, True, 1)
        now, shots = 0.0, 0
        while now < 120.0:
            now += 0.01
            shots += t.want_shot(now, True, 10.0)
        self.assertGreater(shots, 200)
        self.assertFalse(t.empty())

    def test_partial_reload_takes_what_is_left(self):
        t = Trigger("assault_rifle", "rusher", random.Random(1))
        t.apply_profile(600.0, 30, True, 1)
        t.carry(2)
        t.spare = 10
        t.mag = 0
        t.start_reload(0.0)
        t.reloading(100.0)
        self.assertEqual((t.mag, t.spare), (10, 0))


class SwitchTests(unittest.TestCase):
    def bot(self, prim_empty, sec_empty, slot="primary"):
        def trig(empty):
            t = Trigger("assault_rifle", "rusher", random.Random(2))
            t.carry(2)
            if empty:
                t.mag, t.spare = 0, 0
            return t
        p, s = trig(prim_empty), trig(sec_empty)
        b = SimpleNamespace(held=None, switch_until=0.0, slot=slot, used=[], notes=[],
                            guns={"primary": ("AK_47", 58, 1, p, "assault_rifle"), "secondary": ("9MM_SUB", 60, 1, s, "smg")},
                            trigger=p if slot == "primary" else s, spotted=None, lost_t=0.0,
                            link=SimpleNamespace(note=lambda x: b.notes.append(x)))
        b.use_gun = lambda slot, now: b.used.append(slot)
        b.target_distance = lambda: 50.0
        return b

    def test_spent_primary_draws_secondary_with_nobody_close(self):
        b = self.bot(True, False)
        R.HuntBot.maybe_switch(b, 10.0)
        self.assertEqual(b.used, ["secondary"])

    def test_stays_on_secondary_while_primary_spent(self):
        b = self.bot(True, False, slot="secondary")
        b.trigger.mag = 0
        R.HuntBot.maybe_switch(b, 10.0)
        self.assertEqual(b.used, [])
        self.assertTrue(b.trigger.reload_until > 0)

    def test_both_spent_nothing_to_draw(self):
        b = self.bot(True, True)
        R.HuntBot.maybe_switch(b, 10.0)
        self.assertEqual(b.used, [])


if __name__ == "__main__":
    unittest.main()
