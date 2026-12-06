"""Cover kit (FTB400-402): reloads behind cover or crouched, hurt bots heal with the medkit,
quick cover picks when shot at."""
import os
import random
import sys
import unittest

from brain import cover_kit, switches
from brain.interface import Slot, Stance, Team, Vec3, WeaponState, SelfState
from brain.personas import PERSONAS
from brain.states.base import Desire


class _Map:
    """A wall along x = 0: anything at x < 0 is out of sight of a threat at x > 0."""

    def __init__(self, wall=True):
        self.wall = wall

    def random_point(self, rng, near=None, radius=None):
        return Vec3(near.x + rng.uniform(-radius, radius) * 0.3, near.y, 0.0)

    def line_of_sight(self, a, b):
        return not (self.wall and (a.x > 0) != (b.x > 0))

    def spawn_points(self, team):
        return []


class _Contact:
    def __init__(self, seen, visible=False):
        self.last_seen, self.noticed, self.visible = seen, True, visible


class _Perception:
    def __init__(self):
        self.contacts = {}
        self.last_hit_time = -100.0

    def visible_enemies(self):
        return [c for c in self.contacts.values() if c.visible]


class _Ctx:
    def __init__(self, health=0.4, kits=5, persona='objective', wall=True, seed=3):
        self.persona = PERSONAS[persona]
        self.rng = random.Random(seed)
        self.perception = _Perception()
        self.map = _Map(wall)
        self.now = 100.0
        self.me = SelfState(1, Team.SEAL, True, Vec3(1.0, 0.0, 0.0), health=health,
                            weapons={Slot.PRIMARY: WeaponState(Slot.PRIMARY, 'M4A1', 0, 90, 30)})
        self.me.medkits = kits

    def late_round(self):
        return False


class _State:
    stance = Stance.STAND
    push = False
    reposition = None
    reposition_until = -1.0


THREAT = Vec3(15.0, 0.0, 0.0)


class CoverKitTests(unittest.TestCase):
    def setUp(self):
        switches._values = dict(switches.DEFAULTS, cover_kit_reload=True, cover_kit_heal=True,
                                cover_kit_react=True)

    def tearDown(self):
        switches._values = None

    def test_find_cover_picks_a_hidden_spot_close_by(self):
        ctx = _Ctx()
        spot = cover_kit.find_cover(ctx, Vec3(15.0, 0.0, 1.5), 7.0, random.Random(1))
        self.assertIsNotNone(spot)
        self.assertLess(spot.x, 0.0)
        self.assertLess(ctx.me.pos.dist2d(spot), 7.0 * 1.2)

    def test_find_cover_none_in_the_open(self):
        ctx = _Ctx(wall=False)
        self.assertIsNone(cover_kit.find_cover(ctx, Vec3(15.0, 0.0, 1.5), 7.0, random.Random(1)))

    def test_reload_walks_to_cover(self):
        ctx, st, want = _Ctx(), _State(), Desire()
        want.reload = True
        self.assertTrue(cover_kit.reload_move(st, ctx, want, THREAT, 14.0))
        self.assertIsNotNone(want.move_to)
        self.assertEqual(want.stance, Stance.STAND)

    def test_reload_crouches_with_no_cover(self):
        ctx, st, want = _Ctx(wall=False), _State(), Desire()
        ctx.me.reloading = True
        self.assertTrue(cover_kit.reload_move(st, ctx, want, THREAT, 14.0))
        self.assertIsNone(want.move_to)
        self.assertEqual(want.stance, Stance.CROUCH)

    def test_reload_close_in_keeps_juking(self):
        ctx, st, want = _Ctx(), _State(), Desire()
        want.reload = True
        self.assertFalse(cover_kit.reload_move(st, ctx, want, Vec3(4.0, 0.0, 0.0), 4.0))

    def test_reload_off(self):
        switches._values = dict(switches.DEFAULTS, cover_kit_reload=False)
        ctx, st, want = _Ctx(), _State(), Desire()
        want.reload = True
        self.assertFalse(cover_kit.reload_move(st, ctx, want, THREAT, 14.0))

    def test_heal_when_quiet_with_a_kit(self):
        hits = 0
        for seed in range(40):
            ctx, want = _Ctx(seed=seed), Desire()
            want.move_to = Vec3(5.0, 5.0, 0.0)
            if cover_kit.heal_wish(ctx, want):
                hits += 1
                self.assertTrue(want.heal)
                self.assertIsNone(want.move_to)
                self.assertEqual(want.stance, Stance.CROUCH)
        self.assertGreater(hits, 25)

    def test_no_heal_without_kit_or_in_view_or_just_hit(self):
        ctx = _Ctx(kits=0)
        self.assertFalse(cover_kit.heal_wish(ctx, Desire()))
        ctx = _Ctx()
        ctx.perception.contacts[7] = _Contact(99.0, visible=True)
        self.assertFalse(cover_kit.heal_wish(ctx, Desire()))
        ctx = _Ctx()
        ctx.perception.last_hit_time = 99.5
        self.assertFalse(cover_kit.heal_wish(ctx, Desire()))
        ctx = _Ctx(health=0.9)
        self.assertFalse(cover_kit.heal_wish(ctx, Desire()))

    def test_break_asked_once_per_fight(self):
        st = _State()
        ctx = _Ctx(persona='camper' if 'camper' in PERSONAS else 'objective')
        cover_kit.wants_break(st, ctx)
        self.assertFalse(cover_kit.wants_break(st, ctx))

    def test_break_needs_a_kit(self):
        self.assertFalse(cover_kit.wants_break(_State(), _Ctx(kits=0)))

    def test_react_dives_after_a_fresh_hit(self):
        dove = 0
        for seed in range(30):
            ctx, st = _Ctx(health=0.5, seed=seed), _State()
            ctx.perception.last_hit_time = 99.9
            if cover_kit.react_spot(st, ctx, THREAT):
                dove += 1
                self.assertLess(st.reposition.x, 0.0)
                self.assertGreater(st.reposition_until, ctx.now)
        self.assertGreater(dove, 5)

    def test_react_not_on_an_old_hit_or_healthy(self):
        ctx, st = _Ctx(health=0.5), _State()
        ctx.perception.last_hit_time = 98.0
        self.assertFalse(cover_kit.react_spot(st, ctx, THREAT))
        ctx, st = _Ctx(health=0.9), _State()
        ctx.perception.last_hit_time = 99.9
        self.assertFalse(cover_kit.react_spot(st, ctx, THREAT))


class MedkitTests(unittest.TestCase):
    def setUp(self):
        here = os.path.join(os.path.dirname(__file__), "..", "..", "net")
        if here not in sys.path:
            sys.path.insert(0, here)
        from runner import medkit
        self.M = medkit
        switches._values = dict(switches.DEFAULTS, cover_kit_heal=True)

    def tearDown(self):
        switches._values = None

    def _lo(self, eq):
        class L:
            equipment = eq
        return L()

    def test_use_lands_after_a_moment_and_spends_a_charge(self):
        k = self.M.Medkit("a", self._lo(["MEDKIT", "M67"]))
        self.assertEqual(k.uses, 5)
        self.assertFalse(k.ask(10.0, True, True))
        self.assertTrue(k.busy)
        self.assertFalse(k.ask(11.0, True, True))
        self.assertTrue(k.ask(14.0, True, True))
        self.assertEqual(k.uses, 4)
        self.assertFalse(k.busy)

    def test_letting_go_or_a_hit_keeps_the_charge(self):
        k = self.M.Medkit("a", self._lo(["MEDKIT"]))
        k.ask(10.0, True, True)
        k.ask(11.0, False, True)
        self.assertFalse(k.busy)
        k.ask(12.0, True, True)
        k.cancel()
        self.assertEqual(k.uses, 5)

    def test_no_kit_in_loadout(self):
        k = self.M.Medkit("a", self._lo(["M67"]))
        self.assertEqual(k.left(), 0)
        self.assertFalse(k.ask(10.0, True, True))
        self.assertFalse(k.busy)

    def test_off_reports_no_kit(self):
        switches._values = dict(switches.DEFAULTS, cover_kit_heal=False)
        k = self.M.Medkit("a", self._lo(["MEDKIT"]))
        self.assertEqual(k.left(), 0)

    def _bot(self):
        M = self.M

        class Bot:
            alive, held, sent = True, None, None

            def hold_item(b, item, mode):
                b.held = item
                b.sent = (item, mode)
        b = Bot()
        b.medkit = M.Medkit("a", self._lo(["MEDKIT"]))
        return b

    def test_kit_in_hand_while_used_then_gun_back(self):
        switches._values = dict(switches.DEFAULTS, cover_kit_heal=True, medkit_in_hand=True)
        b = self._bot()
        b.medkit.ask(10.0, True, True)
        self.M.in_hand(b)
        self.assertEqual(b.sent, (214, 1))
        self.assertTrue(b.medkit.ask(14.0, True, True))
        self.M.in_hand(b)
        self.assertEqual(b.sent, (None, None))

    def test_cancel_brings_the_gun_back_and_grenade_wins(self):
        switches._values = dict(switches.DEFAULTS, cover_kit_heal=True, medkit_in_hand=True)
        b = self._bot()
        b.medkit.ask(10.0, True, True)
        self.M.in_hand(b)
        b.medkit.cancel()
        self.M.in_hand(b)
        self.assertIsNone(b.held)
        b = self._bot()
        b.held = 121
        b.medkit.ask(10.0, True, True)
        self.M.in_hand(b)
        self.assertEqual(b.held, 121)

    def test_in_hand_off(self):
        switches._values = dict(switches.DEFAULTS, cover_kit_heal=True, medkit_in_hand=False)
        b = self._bot()
        b.medkit.ask(10.0, True, True)
        self.M.in_hand(b)
        self.assertIsNone(b.sent)


if __name__ == "__main__":
    unittest.main()
