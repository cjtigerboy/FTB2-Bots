"""FTB469 arc_fix: a lobbed frag or flash never bursts overhead (high arc longer than the fuse)."""
import math
import random
import unittest

from runner import bot_runner as R  # noqa: F401  (puts the brain on the path)
from runner import grenades as GR
from brain.tests.roles_rig import switched


class FakeBot:
    stance = "stand"

    def __init__(self):
        self.rng = random.Random(1)
        self.pos = (0.0, 0.0, 0.0)
        self.thrown = []
        self.n = 500

    def hold_item(self, item, mode):
        pass

    def hand_position(self):
        return (0.0, 15.0, 0.0)

    def free_object_id(self):
        self.n += 1
        return self.n

    def grenade_thrown(self, g):
        self.thrown.append(g)


def throw(item, target, cook=0.0):
    b = FakeBot()
    t = GR.Thrower(b)
    t.start(0.0, target, lob=True, item=item, cook=cook)
    t.throw(1.0)
    g = b.thrown[0]
    flight = math.hypot(target[0], target[2]) / math.hypot(g.vel[0], g.vel[2])
    return g, flight


class ArcFixTests(unittest.TestCase):
    def test_lobbed_frag_and_flash_land_before_the_fuse(self):
        with switched(arc_fix=True):
            for item in (GR.FRAG, GR.FLASH):
                for d in (100.0, 200.0, 300.0):
                    for cook in (0.0, 0.8):
                        g, flight = throw(item, (d, 0.0, 0.0), cook)
                        self.assertLess(flight, g.fuse_at - g.t0, (item, d, cook))

    def test_smoke_lands_before_it_pops(self):
        with switched(arc_fix=True):
            for d in (100.0, 300.0):
                g, flight = throw(GR.SMOKE, (d, 0.0, 0.0))
                self.assertLess(flight, g.fuse_at - g.t0)

    def test_guard_switch_off_is_the_old_overhead_burst(self):
        with switched(arc_fix=False):
            g, flight = throw(GR.FRAG, (200.0, 0.0, 0.0))
            self.assertGreater(flight, g.fuse_at - g.t0)


if __name__ == '__main__':
    unittest.main()
