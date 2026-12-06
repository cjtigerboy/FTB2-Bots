"""FTB457 ammo_aware: low on rounds, a bot plays safer and draws its secondary sooner."""
import random
import unittest
from types import SimpleNamespace

from brain import ammo_aware as A
from brain.interface import Slot, Vec3, WeaponState
from brain.states.base import Desire


def _ctx(mag, reserve, size=30, now=100.0, hit_t=-100.0):
    w = WeaponState(Slot.PRIMARY, "AK_47", mag, reserve, size)
    mate = SimpleNamespace(pos=Vec3(5.0, 5.0, 0.0))
    return SimpleNamespace(me=SimpleNamespace(alive=True, weapon=w), now=now,
                           perception=SimpleNamespace(last_hit_time=hit_t),
                           nearest_teammate=lambda: mate)


class LowTests(unittest.TestCase):
    def test_low_is_the_last_magazine_and_a_half(self):
        self.assertTrue(A.low(WeaponState(Slot.PRIMARY, "x", 20, 20, 30)))
        self.assertFalse(A.low(WeaponState(Slot.PRIMARY, "x", 30, 60, 30)))
        self.assertFalse(A.low(WeaponState(Slot.PRIMARY, "x", 5, 240, 30)))   # endless: never low
        self.assertFalse(A.low(None))


class HuntTests(unittest.TestCase):
    def test_pushes_shrink_and_the_team_grows(self):
        opts = [(2.0, 'push', Vec3()), (2.5, 'flank', Vec3()), (1.0, 'roam', Vec3()), (1.0, 'group', Vec3())]
        out = dict((k, w) for w, k, _ in A.hunt_options(_ctx(10, 10), opts))
        self.assertLess(out['push'], 2.0)
        self.assertLess(out['flank'], 2.5)
        self.assertGreater(out['group'], 1.0)
        self.assertEqual(out['roam'], 1.0)
        same = A.hunt_options(_ctx(30, 200), opts)            # a full gun: untouched
        self.assertEqual(same, opts)

    def test_a_group_option_is_added_when_missing(self):
        out = A.hunt_options(_ctx(5, 0), [(1.0, 'push', Vec3())])
        self.assertIn('group', [k for _, k, _ in out])


class EngageTests(unittest.TestCase):
    def test_no_opening_fire_at_range_when_low(self):
        ctx = _ctx(10, 10)
        st = SimpleNamespace(target_id=7, push=True)
        want = Desire()
        want.fire = True
        A.engage(ctx, st, want, 60.0)
        self.assertFalse(want.fire)
        self.assertFalse(st.push)

    def test_close_or_shot_at_the_fight_is_on(self):
        ctx = _ctx(10, 10)
        st = SimpleNamespace(target_id=7, push=True)
        want = Desire()
        want.fire = True
        A.engage(ctx, st, want, 20.0)                      # close: fights as before
        self.assertTrue(want.fire)
        want.fire = True
        A.engage(ctx, st, want, 60.0)                      # he backed off: still this fight
        self.assertTrue(want.fire)
        ctx2 = _ctx(10, 10, hit_t=99.0)                    # shot at from range: answers
        st2 = SimpleNamespace(target_id=8, push=False)
        w2 = Desire()
        w2.fire = True
        A.engage(ctx2, st2, w2, 60.0)
        self.assertTrue(w2.fire)

    def test_full_gun_untouched(self):
        st = SimpleNamespace(target_id=7, push=True)
        want = Desire()
        want.fire = True
        A.engage(_ctx(30, 200), st, want, 60.0)
        self.assertTrue(want.fire)


class SwapTests(unittest.TestCase):
    def _bot(self, mag, spare, dist=10.0, sec_mag=20):
        from types import SimpleNamespace as N
        prim = N(mag=mag, spare=spare, reload_until=0.0, mag_size=30)
        seco = N(mag=sec_mag, spare=40, reload_until=0.0, mag_size=20)
        return N(slot="primary", guns={"primary": (0, 0, 0, prim, 0), "secondary": (0, 0, 0, seco, 0)},
                 spotted=object(), target_distance=lambda: dist)

    def test_last_rounds_close_draw_the_secondary(self):
        self.assertTrue(A.swap_early(self._bot(3, 0)))
        self.assertFalse(A.swap_early(self._bot(3, 30)))       # a magazine still carried
        self.assertFalse(A.swap_early(self._bot(20, 0)))       # plenty loaded
        self.assertFalse(A.swap_early(self._bot(3, 0, dist=40.0)))
        self.assertFalse(A.swap_early(self._bot(3, 0, sec_mag=0)))
        self.assertFalse(A.swap_early(self._bot(3, None)))     # endless (ammo_count off)


if __name__ == '__main__':
    unittest.main()
