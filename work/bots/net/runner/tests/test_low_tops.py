"""FTB291 guards: a way out from under a low top (switch low_tops).

Market Day, sweep card run-20261117-171751: two bots stood 44 and 16 alive seconds at (900, 10,
902), against the west wall of the closed box at x 900 to 912, z 894 to 903, under the awning
along that wall (a sloped sheet 11.7 over the floor at the wall). A step in from the north
passed under the sweep's ray, and there every step out was refused: the sweep followed the
sheet's top as the ground. Each brain reset's move to the cell at (891, 907) was walked back.
A step in is not refused (Rockslide's Mercenary tent: the nav's way from its cell runs under the
eaves).
"""
import math
import os
import sys
import unittest

from runner import bot_runner as R  # noqa: F401  (puts work/bots on the path)
from runner import levels as L
from runner import low_tops as LT
from runner import tents as TN
from brain import switches

NAV_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..', '..', '..', 'nav'))
for p in (NAV_DIR, os.path.join(NAV_DIR, 'tools')):
    if p not in sys.path:
        sys.path.insert(0, p)
try:
    import build_tents as BT
except Exception:
    BT = None

NAMES = ('low_tops', 'corner_steps', 'closed_tents', 'closed_stalls', 'sweep_steps', 'wall_cuts',
         'mesh_steps', 'mesh_floors', 'mesh_runs', 'slide_ledges', 'link_climbs', 'wall_slide')
MARKET = 'morocco-market'
TRAP = (899.6, 902.0)                    # under the awning, against the box's west wall
IN_STEP = (899.6, 905.0, 899.6, 903.0)   # from the open north, in under the awning
OUT_TO = (891.2, 906.8)                  # the cell the brain reset moved bot 08 to


def setUpModule():
    setUpModule.was = {}
    for name in NAMES:
        switches.on(name)
        setUpModule.was[name] = switches._values.get(name, False)
        switches._values[name] = True


def tearDownModule():
    switches._values.update(setUpModule.was)


class Sheet(object):
    """Floor at 0; for x < 0 a sheet whose height is 12 at x 0, rising 0.5 a unit west."""
    @staticmethod
    def top(x):
        return 12.0 - 0.5 * x if x < 0 else None

    def visible(self, a, b, **kw):
        for i in range(41):
            t = i / 40.0
            x, y = a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t
            top = self.top(x)
            if top is not None:
                ya = a[1] + (b[1] - a[1]) * max(0.0, t - 0.025)
                yb = a[1] + (b[1] - a[1]) * min(1.0, t + 0.025)
                if min(ya, yb) <= top <= max(ya, yb) or abs(y - top) < 1e-3:
                    return False
        return True

    def ground_y(self, x, z, near_y, reach=1.0, depth=30.0):
        top = self.top(x)
        if top is not None and near_y - depth <= top <= near_y + reach:
            return top
        return 0.0 if near_y - depth <= 0.0 <= near_y + reach else None


class Boom(Sheet):
    def visible(self, a, b, **kw):
        raise ValueError('mesh')


class RuleTests(unittest.TestCase):
    def test_a_step_out_from_under_the_sheet_is_free(self):
        self.assertIs(LT.judge(None, Sheet(), -1.0, 0.0, 0.0, 2.0, 0.0), False)

    def test_under_it_toward_more_room_is_free_and_toward_less_is_left_to_the_other_rules(self):
        self.assertIs(LT.judge(None, Sheet(), -1.0, 0.0, 0.0, -3.0, 0.0), False)
        self.assertIsNone(LT.judge(None, Sheet(), -1.8, 0.0, 0.0, -0.5, 0.0))

    def test_a_step_in_under_it_and_open_ground_are_left_to_the_other_rules(self):
        self.assertIsNone(LT.judge(None, Sheet(), 2.0, 0.0, 0.0, -1.0, 0.0))
        self.assertIsNone(LT.judge(None, Sheet(), 2.0, 0.0, 0.0, 4.0, 0.0))

    def test_a_low_top_is_one_the_sweep_reads_as_ground(self):
        self.assertAlmostEqual(LT.headroom(Sheet(), -1.0, 0.0, 0.0, 0.0), 12.5, places=1)
        self.assertIsNone(LT.headroom(Sheet(), -3.0, 0.0, 0.0, 0.0))          # 13.5: past the reach
        self.assertIsNone(LT.headroom(Sheet(), -1.0, 0.0, 0.0, -2.0))         # out of reach from lower
        self.assertIsNone(LT.headroom(Sheet(), 2.0, 0.0, 0.0, 0.0))

    def test_switch_off_no_mesh_or_a_mesh_error_give_no_say(self):
        self.assertIsNone(LT.judge(None, None, -1.0, 0.0, 0.0, 2.0, 0.0))
        self.assertIsNone(LT.judge(None, Boom(), -1.0, 0.0, 0.0, 2.0, 0.0))
        switches._values['low_tops'] = False
        try:
            self.assertIsNone(LT.judge(None, Sheet(), -1.0, 0.0, 0.0, 2.0, 0.0))
        finally:
            switches._values['low_tops'] = True


def _y(nav, x, z):
    return nav.height_at(x, z, nav.pos(nav.node_at(x, 10.0, z))[1])


def _with(on, fn):
    switches._values['low_tops'] = on
    try:
        return fn()
    finally:
        switches._values['low_tops'] = True


def _all_refused(nav, mesh, x, z):
    y = _y(nav, x, z)
    return all(L.step_height(nav, x, y, z, x + math.cos(math.pi * k / 8) * 2.0,
                             z + math.sin(math.pi * k / 8) * 2.0, mesh) is None for k in range(16))


def _walk(nav, mesh, x, z, to, steps=60, size=1.9):
    """A body pushing toward `to` by the step rule and the wall slide; where it ends."""
    y = _y(nav, x, z)
    for _ in range(steps):
        dx, dz = to[0] - x, to[1] - z
        d = math.hypot(dx, dz)
        if d < size:
            break
        nx, nz = x + dx / d * size, z + dz / d * size
        ny = L.step_height(nav, x, y, z, nx, nz, mesh)
        if ny is not None:
            x, y, z = nx, ny, nz
            continue
        s = L.slide_step(nav, x, y, z, nx - x, nz - z, mesh)
        if s is None:
            break
        x, y, z = s
    return x, z


@unittest.skipIf(BT is None, 'nav tools not present')
class MarketAwningTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        TN._lists.clear()
        cls.nav, cls.mesh, cls.main = BT.runner_nav(MARKET, TN.load(MARKET))

    def test_the_fault_in_under_the_awning_and_no_step_out(self):
        nav, mesh = self.nav, self.mesh
        x, z, nx, nz = IN_STEP
        self.assertIsNotNone(_with(False, lambda: L.step_height(nav, x, _y(nav, x, z), z, nx, nz, mesh)))
        self.assertTrue(_with(False, lambda: _all_refused(nav, mesh, *TRAP)))
        self.assertTrue(_with(False, lambda: _all_refused(nav, mesh, nx, nz)))

    def test_from_under_it_steps_out_are_free(self):
        nav, mesh = self.nav, self.mesh
        for x, z in (TRAP, IN_STEP[2:]):
            self.assertFalse(_all_refused(nav, mesh, x, z), (x, z))

    def test_a_body_under_it_walks_out_to_the_reset_cell(self):
        x, z = _walk(self.nav, self.mesh, TRAP[0], TRAP[1], OUT_TO)
        self.assertLess(math.hypot(x - OUT_TO[0], z - OUT_TO[1]), 2.0, (x, z))

    def test_with_the_switch_off_the_body_stays(self):
        x, z = _with(False, lambda: _walk(self.nav, self.mesh, TRAP[0], TRAP[1], OUT_TO))
        self.assertLess(math.hypot(x - TRAP[0], z - TRAP[1]), 1.0, (x, z))


if __name__ == '__main__':
    unittest.main()
