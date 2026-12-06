"""FTB458 door_hold: crouch-holding a choke the enemy used this match, on a clear ring, never
the last one alive, inside the 15-40 s hold rule."""
import random
import unittest
from types import SimpleNamespace as N

from brain import door_hold as D
from brain.interface import Stance, Vec3
from brain.perception import Suspect
from brain.states.hold import HoldState

try:
    from brain.worldmap import load_map
    MAP = load_map('morocco-market', 'DEMOLITION')
except Exception:                                       # pragma: no cover - no nav data
    MAP = None


def _ctx(world, pos, last=False, late=False, persona='rusher', now=10.0):
    ctx = N(map=world, rng=random.Random(5), now=now, dt=0.1,
            me=N(alive=True, pos=pos, yaw=0.0, weapon=None, reloading=False),
            persona=N(key=persona, patience=0.5, camp_seconds=(10.0, 60.0), prone_fight=0.1, aggression=0.5),
            perception=N(visible_enemies=lambda: [], suspects=[], pick_target=lambda me: None,
                         best_suspect=lambda me, now: None, under_fire=lambda now: False),
            heat=[], nav=N(arrived=lambda p, r: True), lives=0)
    ctx.late_round = lambda: late
    ctx.last_alive = lambda: last
    ctx.enemy_spawn_guess = lambda: None
    ctx.wants_objective = lambda: False
    ctx.objective_urgent = lambda: False
    return ctx


@unittest.skipIf(MAP is None, 'nav data missing')
class DoorHoldMapTests(unittest.TestCase):
    def setUp(self):
        D._taken.clear()

    def _with_contacts(self, seed):
        rng = random.Random(seed)
        place = MAP.random_point(rng)
        ctx = _ctx(MAP, MAP.random_point(rng, near=place, radius=25.0))
        ctx.perception.suspects = [Suspect(place, ctx.now, 1.0)]
        D.observe(ctx)
        return ctx, place

    def test_contacts_are_remembered(self):
        ctx, place = self._with_contacts(1)
        self.assertEqual(len(D.memory(ctx).places), 1)
        ctx.now += 1.0
        D.observe(ctx)                                   # the same place: no second entry
        self.assertEqual(len(D.memory(ctx).places), 1)

    def test_door_spots_have_a_clear_ring_and_a_line(self):
        got = 0
        for seed in range(40):
            ctx, place = self._with_contacts(seed)
            opt = D.option(ctx, ctx.persona)
            if opt is None:
                continue
            got += 1
            w, kind, spot = opt
            self.assertEqual(kind, 'door')
            self.assertTrue(D.ring_clear(ctx, spot))
            choke = D.memory(ctx).pending[1]
            self.assertLessEqual(spot.dist2d(choke), D.BACK_M[1] + 1.5)
            self.assertTrue(MAP.line_of_sight(Vec3(spot.x, spot.y, spot.z + 1.0),
                                              Vec3(choke.x, choke.y, choke.z + 1.0)))
        self.assertGreater(got, 5)

    def test_no_door_hold_for_the_last_one_alive_or_late(self):
        ctx, _ = self._with_contacts(3)
        ctx.last_alive = lambda: True
        self.assertIsNone(D.option(ctx, ctx.persona))
        ctx.last_alive = lambda: False
        ctx.late_round = lambda: True
        self.assertIsNone(D.option(ctx, ctx.persona))

    def test_no_contacts_no_door(self):
        ctx = _ctx(MAP, MAP.random_point(random.Random(1)))
        self.assertIsNone(D.option(ctx, ctx.persona))


class DoorHoldStateTests(unittest.TestCase):
    def _hold(self, persona='rusher', last=False):
        world = N(points_of_interest=lambda: [])
        ctx = _ctx(world, Vec3(0.0, 0.0, 0.0), last=last, persona=persona)
        m = D.memory(ctx)
        m.pending = (Vec3(0.0, 0.0, 0.0), Vec3(5.0, 0.0, 0.0), (1, 0, 0))
        hunt = N(dest=Vec3(0.0, 0.0, 0.0))
        return ctx, m, hunt

    def test_hold_is_crouched_on_the_choke_and_timed(self):
        import brain.lanes as lanes
        old = lanes.off_lane
        lanes.off_lane = lambda ctx: False
        try:
            for persona, (lo, hi) in (('rusher', D.HOLD_S), ('camper', D.CAMPER_S)):
                ctx, m, hunt = self._hold(persona)
                self.assertTrue(D.arrived(ctx, hunt))
                h = HoldState()
                h.enter(ctx)
                self.assertTrue(h.door)
                self.assertEqual(h.stance, Stance.CROUCH)
                self.assertAlmostEqual(h.face, 0.0, places=3)        # facing the choke (+x)
                self.assertTrue(lo <= h.until - ctx.now <= hi)
                self.assertTrue(15.0 <= h.until - ctx.now <= 40.0)
        finally:
            lanes.off_lane = old

    def test_becoming_the_last_one_alive_ends_it(self):
        import brain.lanes as lanes
        old = lanes.off_lane
        lanes.off_lane = lambda ctx: False
        try:
            ctx, m, hunt = self._hold()
            self.assertTrue(D.arrived(ctx, hunt))
            h = HoldState()
            h.enter(ctx)
            ctx.last_alive = lambda: True
            self.assertEqual(h.update(ctx, N(look_yaw=None, stance=None, aim=False, move_to=None,
                                             reload=False, note='')), 'hunt')
        finally:
            lanes.off_lane = old

    def test_last_one_alive_never_starts_one(self):
        ctx, m, hunt = self._hold(last=True)
        self.assertFalse(D.arrived(ctx, hunt))


if __name__ == '__main__':
    unittest.main()
