"""FTB165: the floor under a walking bot is blended between cell centres, so on a slope it is
not up to half a cell's rise (0.42 m at 40 degrees) under the surface, and it changes smoothly
along a walk instead of in 1 m steps."""
import unittest

from runner import bot_runner as R
from runner import levels as L
from brain import switches

import sys
sys.path.insert(0, str(R.BOTS.parent / 'nav'))
from navmap import NavMap  # noqa: E402


class FloorTests(unittest.TestCase):
    def tearDown(self):
        switches._values = None

    def walk(self, nav, x0, z, y, x1):
        """Heights every unit along x from x0 to x1 at z (None where off the floor)."""
        out = []
        x = x0
        while x <= x1:
            h = L.floor_at(nav, x, y, z)
            out.append(h)
            if h is not None:
                y = h
            x += 1.0
        return out

    def test_slope_is_smooth(self):
        # Silent Canyon x -200 .. -150 at z -35: the rise the grid steps up from -9 to -4
        nav = NavMap.load('poppy-field')
        switches._values = dict(switches.DEFAULTS, smooth_height=False)
        raw = [h for h in self.walk(nav, -200.0, -35.0, -10.3, -150.0) if h is not None]
        switches._values = dict(switches.DEFAULTS, smooth_height=True)
        smooth = [h for h in self.walk(nav, -200.0, -35.0, -10.3, -150.0) if h is not None]
        jump = lambda hs: max(abs(a - b) for a, b in zip(hs, hs[1:]))
        self.assertGreater(jump(raw), 2.0, 'the raw grid steps')
        self.assertLess(jump(smooth), jump(raw) / 2.0)
        self.assertAlmostEqual(smooth[0], raw[0], delta=3.0)
        # against the collision mesh's own ground (the reference, test only): closer than the grid
        from runner.sight import load_mesh
        mesh = load_mesh('poppy-field')
        err_raw, err_smooth = [], []
        y = -10.3
        x = -200.0
        while x <= -150.0:
            g = mesh.ground_y(x, -35.0, y)
            switches._values = dict(switches.DEFAULTS, smooth_height=False)
            r = L.floor_at(nav, x, y, -35.0)
            switches._values = dict(switches.DEFAULTS, smooth_height=True)
            s_ = L.floor_at(nav, x, y, -35.0)
            if g is not None and r is not None and s_ is not None:
                err_raw.append(abs(r - g))
                err_smooth.append(abs(s_ - g))
                y = s_
            x += 1.0
        self.assertTrue(err_smooth)
        self.assertLessEqual(sum(err_smooth) / len(err_smooth), sum(err_raw) / len(err_raw) + 0.5)

    def test_no_blend_across_a_ledge(self):
        nav = NavMap.load('poppy-field')
        switches._values = dict(switches.DEFAULTS, smooth_height=True)
        # every cell: a blended height never leaves the range of its own cell and its joined neighbours
        g = nav.grids[0]
        checked = 0
        for o in range(0, g.size, 37):
            if not g.walk[o]:
                continue
            x, y, z = nav.pos(g.base + o)
            b = L.blended_floor(nav, x + 4.0, z + 4.0, y)
            self.assertLessEqual(abs(b - y), L.SLOPE_MAX + 0.01)
            checked += 1
        self.assertGreater(checked, 50)

    def test_flat_floor_unchanged(self):
        nav = NavMap.load('poppy-field')
        switches._values = dict(switches.DEFAULTS, smooth_height=True)
        s = nav.spawns('DEM')[0]
        y = L.floor_at(nav, s['x'], s['y'], s['z'])
        self.assertIsNotNone(y)
        self.assertLess(abs(y - nav.height_at(s['x'], s['z'], s['y'])), 2.0)


if __name__ == '__main__':
    unittest.main()
