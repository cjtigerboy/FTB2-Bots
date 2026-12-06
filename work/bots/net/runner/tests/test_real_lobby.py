"""FTB332 laggy_link, FTB333 loadout_swaps (runner side) and FTB334's bad nades."""

import os
import random
import types
import unittest

from runner import bot_runner as R  # noqa: F401  (puts the brain on the path)
from runner import laggy_link as LAG
from runner import kit_change as KITS
from runner.tests import duel_harness as D
from brain import mistakes as MIS
from brain.tests.roles_rig import switched
from ftb2proto.messages import parse_messages


class LaggyLinkTests(unittest.TestCase):
    def test_about_one_player_in_eight_and_always_the_same(self):
        names = ["player%d" % i for i in range(4000)]
        share = sum(LAG.laggy(n) for n in names) / len(names)
        self.assertGreater(share, 0.09)
        self.assertLess(share, 0.15)
        self.assertEqual([LAG.laggy(n) for n in names[:50]], [LAG.laggy(n.upper()) for n in names[:50]])

    def test_stalls_are_short_and_a_few_a_minute(self):
        link = LAG.Link("x")
        link.weak = True
        link.persona = None                              # FTB490's timings: test_lag_personas.py
        t, dt, stalled, stalls, longest, run = 0.0, 0.01, 0.0, 0, 0.0, 0.0
        was = False
        while t < 3600.0:
            s = link.stalled(t, True, None)
            if s:
                stalled += dt
                run += dt
            elif was:
                stalls += 1
                longest = max(longest, run)
                run = 0.0
            was = s
            t += dt
        per_min = stalls / 60.0
        self.assertGreater(per_min, 3.0)
        self.assertLess(per_min, 7.0)
        self.assertLessEqual(longest, LAG.LONG_S[1] + 0.02)
        self.assertLess(stalled / 3600.0, 0.06)          # under 6 % of the time

    def test_no_stall_for_a_good_link_dead_or_just_spawned(self):
        good = LAG.Link("x")
        good.weak = False
        self.assertFalse(any(good.stalled(t * 0.1) for t in range(10000)))
        weak = LAG.Link("y")
        weak.weak = True
        self.assertFalse(any(weak.stalled(t * 0.1, alive=False) for t in range(10000)))
        weak = LAG.Link("z")
        weak.weak = True
        self.assertFalse(any(weak.stalled(t * 0.01, True, 0.0) for t in range(int(LAG.SPAWN_GRACE_S * 100))))


@unittest.skipUnless(os.path.isfile(D.HUNT), 'live hunt log not present')
class InMatchTests(unittest.TestCase):
    def setUp(self):
        self.bot = D.spawned_bot(3, 0.5)
        self.sent = []
        link = self.bot.link
        rel, unrel = link.send_reliable, link.send_unreliable
        link.send_reliable = lambda msgs, *a, **k: (self.sent.append(("rel", list(msgs))), rel(msgs, *a, **k))[1]
        link.send_unreliable = lambda data, *a, **k: (self.sent.append(("unrel", data)), unrel(data, *a, **k))[1]

    def tearDown(self):
        D.switches._values = None

    def fields_sent(self, kind):
        out = set()
        for k, v in self.sent:
            if k != kind:
                continue
            for raw in (v if isinstance(v, list) else [v]):
                for m in parse_messages(raw):
                    if m.decoded is not None and getattr(m.decoded, "fields", None):
                        out.update(i for i, _ in m.decoded.fields)
        return out

    def test_a_stall_holds_movement_but_not_the_shot_counter(self):
        bot = self.bot
        now = bot.clock() + 10.0
        bot.weak_link = LAG.Link(bot.ident.name)
        bot.weak_link.weak = True
        bot.weak_link.until = now + 0.4
        bot.weak_link.next_at = now + 100.0
        bot.pos = (bot.pos[0] + 50.0, bot.pos[1], bot.pos[2] + 50.0)
        bot.yaw += 0.5
        bot.stick = (100, 0)
        bot.pending_shot = True
        bot.shots = 7
        with switched(laggy_link=True):
            bot.send_state(now)
            held = self.fields_sent("unrel")
            self.assertIn(33, held)
            self.assertFalse(held & {0, 2, 11, 18, 19, 20})
            self.sent.clear()
            bot.send_state(now + 0.5)
            self.assertTrue(self.fields_sent("unrel") & {0, 2})
        self.sent.clear()
        with switched(laggy_link=False):
            bot.weak_link.until = now + 100.0
            bot.pos = (bot.pos[0] + 50.0, bot.pos[1], bot.pos[2])
            bot.send_state(now + 1.0)
            self.assertTrue(self.fields_sent("unrel") & {0, 2})

    def test_a_kit_picked_while_dead_goes_on_at_the_round_start(self):
        bot = self.bot
        old = bot.ident.loadout.primary
        old_bytes = bot.loadout_bytes
        with switched(loadout_swaps=True):
            sw = KITS.swaps(bot)
            sw.pending = True
            bot.alive = False
            self.sent.clear()
            bot.round_reset()
        self.assertNotEqual(bot.ident.loadout.primary, old)
        self.assertNotEqual(bot.loadout_bytes, old_bytes)
        self.assertEqual(bot.guns["primary"][0], bot.ident.loadout.primary)
        self.assertIs(bot.guns["primary"][3], bot.trigger)
        self.assertEqual(bot.item, R.SW.item_id(bot.ident.loadout.primary, default=58))
        self.assertFalse(sw.pending)
        self.assertEqual(sw.swaps, 1)
        self.assertIn(34, self.fields_sent("rel"))       # the whole soldier, with the new kit

    def test_switch_off_no_kit_change(self):
        bot = self.bot
        old = bot.ident.loadout.primary
        with switched(loadout_swaps=False):
            for _ in range(30):
                bot.alive = True
                bot.die(4)
            KITS.swaps(bot).pending = True
            bot.round_reset()
        self.assertEqual(bot.ident.loadout.primary, old)


class BadNadeTests(unittest.TestCase):
    def test_bad_throws_short_or_wide_never_near_self_or_mates(self):
        src, holder = random.Random(1), types.SimpleNamespace()
        start, target = (0.0, 0.0, 0.0), (300.0, 0.0, 0.0)
        mate = (180.0, 0.0, 0.0)
        kinds = {}
        with switched(human_mistakes=True):
            for _ in range(3000):
                aim, kind = MIS.bad_throw(holder, src, 0.14, start, target, [mate])
                kinds[kind] = kinds.get(kind, 0) + 1
                if kind is not None:
                    self.assertGreaterEqual((aim[0] ** 2 + aim[2] ** 2) ** 0.5, MIS.SELF_M * MIS.UNITS)
                    self.assertGreaterEqual(((aim[0] - mate[0]) ** 2 + (aim[2] - mate[2]) ** 2) ** 0.5,
                                            MIS.MATE_M * MIS.UNITS)
                else:
                    self.assertEqual(aim, target)
        bad = sum(v for k, v in kinds.items() if k is not None) / 3000.0
        self.assertGreater(bad, 0.08)
        self.assertLess(bad, MIS.NADE_MAX + 0.03)

    def test_good_players_rarely_and_off_never(self):
        src, holder = random.Random(2), types.SimpleNamespace()
        with switched(human_mistakes=True):
            bad = sum(MIS.bad_throw(holder, src, 0.015, (0, 0, 0), (300.0, 0, 0))[1] is not None for _ in range(4000))
        self.assertLess(bad / 4000.0, 0.06)
        with switched(human_mistakes=False):
            self.assertEqual(MIS.bad_throw(holder, src, 0.14, (0, 0, 0), (300.0, 0, 0)), ((300.0, 0, 0), None))




class LaggyWeakTest(unittest.TestCase):
    """FTB351 laggy_weak: the weak link goes to the bad-seat player, not by name."""

    def test_bad_seat_lags_others_do_not(self):
        with switched(laggy_weak=True):
            self.assertTrue(LAG.Link("anyone", 0.10).weak)
            self.assertFalse(LAG.Link("anyone", 0.45).weak)
            self.assertFalse(LAG.Link("anyone", 0.90).weak)

    def test_off_or_no_seat_by_name(self):
        names = ["p%d" % i for i in range(200)]
        with switched(laggy_weak=False):
            self.assertEqual([LAG.Link(n, 0.10).weak for n in names], [LAG.laggy(n) for n in names])
        with switched(laggy_weak=True):
            self.assertEqual([LAG.Link(n).weak for n in names], [LAG.laggy(n) for n in names])


if __name__ == "__main__":
    unittest.main()
