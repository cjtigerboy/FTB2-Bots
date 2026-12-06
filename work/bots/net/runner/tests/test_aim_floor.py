"""FTB309 guards: steady_steer's aims keep to floor (switch aim_floor) and the path smoothing's
lines do not rise more than a step in one stride (switch line_rise).

Frosty's Revenge: the ramp from (1100, 0, 740) up to (1133, 16, 708) runs diagonally 14 over the
ground beside it. Bodies counted its top corner reached 11 units short, aimed on to the next corner
across the drop and stood at the face below, (1121, 2, 711); the smoothed line from (963, 0, 858)
to (1133, 16, 708) was walked by body_lines only by rising 9 in one stride out of the ramp's side.
"""
import os
import sys
import unittest

from runner import bot_runner as R  # noqa: F401  (puts work/bots on the path)
from brain import aim_floor as AF
from brain import switches
from brain.interface import Vec3

TOOLS = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..', '..', '..', 'nav', 'tools'))
if TOOLS not in sys.path:
    sys.path.insert(0, TOOLS)


class Gap(object):
    """A floor at 0 with no floor for 20 <= x < 30 (game units)."""
    def ground_y(self, x, z, y, reach=0.0, depth=0.0):
        if 20.0 <= x < 30.0:
            return None
        top = y + reach
        return 0.0 if top - depth <= 0.0 <= top else None


class Map(object):
    def __init__(self, mesh):
        self.mesh = mesh

    def to_game(self, p):
        return (p[0] * 10.0, p[2] * 10.0, p[1] * 10.0)


class _Switches(unittest.TestCase):
    NAMES = ('aim_floor', 'line_rise', 'body_lines')

    def setUp(self):
        switches.on('aim_floor')
        self.was = {k: switches._values.get(k) for k in self.NAMES}
        for k in self.NAMES:
            switches._values[k] = True

    def tearDown(self):
        for k, v in self.was.items():
            if v is None:
                switches._values.pop(k, None)
            else:
                switches._values[k] = v


class Ok(_Switches):
    def test_line_over_a_gap(self):
        m = Map(Gap())
        self.assertFalse(AF.ok(m, Vec3(1.0, 0.0, 0.0), Vec3(4.0, 0.0, 0.0)))
        self.assertTrue(AF.ok(m, Vec3(0.0, 0.0, 0.0), Vec3(1.8, 0.0, 0.0)))
        self.assertTrue(AF.ok(m, Vec3(3.2, 0.0, 0.0), Vec3(5.0, 0.0, 0.0)))

    def test_off_or_no_mesh(self):
        self.assertTrue(AF.ok(Map(None), Vec3(1.0, 0.0, 0.0), Vec3(4.0, 0.0, 0.0)))
        switches._values['aim_floor'] = False
        self.assertTrue(AF.ok(Map(Gap()), Vec3(1.0, 0.0, 0.0), Vec3(4.0, 0.0, 0.0)))

    def test_keep_puts_back_a_wobble_over_the_gap(self):
        m = Map(Gap())
        path = [Vec3(0.0, 0.0, 0.0), Vec3(1.5, 0.0, 0.0), Vec3(1.5, 3.0, 0.0)]
        moved = Vec3(1.9, 0.0, 0.0)                 # x 19: both its legs keep off the gap
        nudged = [path[0], Vec3(3.5, 0.0, 0.0), path[2]]
        out = AF.keep(m, path, nudged)
        self.assertIs(out[1], path[1])              # 0 to 35 crosses the gap; the plan's 0 to 15 does not
        self.assertIs(AF.keep(m, path, [path[0], moved, path[2]])[1], moved)


class Frosty(_Switches):
    @classmethod
    def setUpClass(cls):
        import dem_check as D
        switches.on('decks')
        cls.D = D
        cls.nav, cls.world = D.prepare('soviet-base')

    def test_line_out_of_the_ramp_side_not_walked(self):
        from runner import body_lines as BL
        mesh = self.world.mesh
        pa = self.nav.pos(self.nav.node_at(963, 0, 858))
        pb = self.nav.pos(self.nav.node_at(1133, 16, 708))
        self.assertFalse(BL.walks(self.nav, mesh, pa, pb))
        switches._values['line_rise'] = False
        self.assertTrue(BL.walks(self.nav, mesh, pa, pb))

    def test_bomb_to_merc_plant_walks(self):
        import route_check as RC
        for seed in (1, 2):
            if hasattr(RC.LEVELS, 'reset_learned'):
                RC.LEVELS.reset_learned()
            ok, secs, w = RC.walk_route(self.nav, self.world, (753.0, 40.0, 958.0), (1188.0, 22.0, 640.0), seed)
            self.assertTrue(ok, 'seed %d stopped at %s' % (seed, w.pos))


if __name__ == '__main__':
    unittest.main()
