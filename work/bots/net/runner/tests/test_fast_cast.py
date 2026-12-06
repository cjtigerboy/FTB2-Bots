"""FTB220 guard: the height test in the sight mesh changes no answer (switch fast_cast).

With the Market Day stalls open (FTB217) a line across the centre square no longer ends at the
first box, and the same line cost 2.3 times as much (27 to 63 millionths of a second); the
fleet's load on that map went up about 5 points of one core. The mesh now tests each
triangle's height span before the intersection arithmetic.
* random lines on three maps: first surface, any surface and the sight rule give the same
  answer with the test on and off, the open stalls included;
* a triangle skipped in one column for its height is still met in another;
* the switch reaches the mesh through runner.sight.load_mesh.
"""
import random
import unittest

from brain import switches
from runner import sight

MAPS = ("morocco-market", "poppy-field", "poland-winter")


def lines(m, n, seed):
    rng = random.Random(seed)
    x1, z1 = m.x0 + m.nx * m.cell, m.z0 + m.nz * m.cell
    ys = sorted(v for v in m.ylo if v == v and abs(v) < 1e6)
    mid = ys[len(ys) // 2] if ys else 0.0
    out = []
    for _ in range(n):
        ax, az = rng.uniform(m.x0, x1), rng.uniform(m.z0, z1)
        reach = rng.choice((40.0, 150.0, 400.0))
        ay = mid + rng.uniform(-10.0, 60.0)
        out.append(((ax, ay, az), (ax + rng.uniform(-reach, reach), ay + rng.uniform(-30.0, 30.0),
                                   az + rng.uniform(-reach, reach))))
    return out


class FastCast(unittest.TestCase):
    def setUp(self):
        switches._values = dict(switches.DEFAULTS)
        for k in MAPS:
            sight._meshes.pop(k, None)

    def tearDown(self):
        switches._values = dict(switches.DEFAULTS)
        for k in MAPS:
            m = sight._meshes.pop(k, None)
            if m is not None:
                m.height_test(True)

    def test_same_answers_on_and_off(self):
        for k in MAPS:
            m = sight.load_mesh(k)
            if m is None:
                self.skipTest("no mesh for %s" % k)
            ps = lines(m, 1500, 220)
            got = {}
            for on in (True, False):
                m.height_test(on)
                got[on] = [(m.first_hit(a, b), m.visible(a, b), m.sight(a, b)) for a, b in ps]
            self.assertEqual(got[True], got[False], k)
            self.assertGreater(sum(1 for r in got[True] if r[1]), 100, k)       # the sample has clear lines
            self.assertGreater(sum(1 for r in got[True] if not r[1]), 100, k)   # and blocked ones

    def test_a_sloping_line_meets_what_it_passed_over_in_an_earlier_column(self):
        m = sight.load_mesh("morocco-market")
        # down through the stall at x 828.5..863.5, z 674.4..694.4: over the counter at the start,
        # onto the floor behind it
        a, b = (846.0, 60.0, 640.0), (846.0, 0.0, 700.0)
        m.height_test(True)
        on = m.first_hit(a, b)
        m.height_test(False)
        self.assertIsNotNone(on)
        self.assertEqual(on, m.first_hit(a, b))

    def test_the_switch_reaches_the_mesh(self):
        m = sight.load_mesh("poppy-field")
        self.assertTrue(all(v > -1e30 for v in m.tylo[:50]))
        switches._values = dict(switches.DEFAULTS, fast_cast=False)
        sight._meshes.pop("poppy-field", None)
        m = sight.load_mesh("poppy-field")
        self.assertTrue(all(v == float("-inf") for v in m.tylo[:50]))


if __name__ == "__main__":
    unittest.main()
