"""FTB298 guards: the path smoothing's straight lines are walked by the body's own step rule (switch body_lines)."""
import math
import os
import sys
import unittest

from runner import bot_runner as R  # noqa: F401  (puts work/bots on the path)
from runner import body_lines as BL
from runner import levels as L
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

NAMES = ('body_lines', 'slide_lines', 'pocket_joins', 'pocket_exit', 'up_edges', 'plan_start', 'closed_tents',
         'closed_stalls', 'sweep_steps', 'wall_cuts', 'mesh_steps', 'mesh_floors', 'mesh_runs',
         'slide_ledges', 'link_climbs', 'mesh_paths')


def setUpModule():
    setUpModule.was = {}
    for name in NAMES:
        switches.on(name)
        setUpModule.was[name] = switches._values.get(name, False)
        switches._values[name] = True


def tearDownModule():
    switches._values.update(setUpModule.was)


class Nav(object):
    """Cells 0 to 9 in a row at height 0; a post at x 42 stops the body."""
    def pos(self, n):
        return (n * 10.0 + 5.0, 0.0, 5.0)

    def _walk_line(self, a, b):
        return True

    def is_walkable(self, x, y, z):                   # flat floor everywhere (a slide asks levels.floor_at)
        return True

    def height_at(self, x, z, y=None):
        return 0.0

    def node_at(self, x, y, z):
        return None


class RuleTests(unittest.TestCase):
    def setUp(self):
        self.was = L.step_height
        self.calls = 0

        def step(nav, x, y, z, nx, nz, mesh=None):
            self.calls += 1
            return None if min(x, nx) <= 42.0 <= max(x, nx) else 0.0
        L.step_height = step

    def tearDown(self):
        L.step_height = self.was

    def test_a_line_past_the_post_is_refused_once_walked(self):
        nav = Nav()
        BL.apply(nav, object())
        self.assertTrue(nav._walk_line(0, 3))          # 5 to 35
        self.assertFalse(nav._walk_line(2, 6))         # 25 to 65, past the post
        n = self.calls
        self.assertFalse(nav._walk_line(2, 6))         # kept: not walked again
        self.assertEqual(self.calls, n)

    def test_the_grid_says_no_first(self):
        nav = Nav()
        nav._walk_line = lambda a, b: False
        BL.apply(nav, object())
        self.assertFalse(nav._walk_line(0, 3))
        self.assertEqual(self.calls, 0)

    def test_with_the_switch_off_or_no_mesh_nothing_changes(self):
        nav = Nav()
        BL.apply(nav, None)
        self.assertTrue(nav._walk_line(2, 6))
        switches._values['body_lines'] = False
        try:
            nav = Nav()
            BL.apply(nav, object())
            self.assertTrue(nav._walk_line(2, 6))
        finally:
            switches._values['body_lines'] = True


    def test_a_post_the_line_grazes_is_slid_past(self):
        def step(nav, x, y, z, nx, nz, mesh=None):        # a post of radius 2 at (42, 3.5): the line at z 5 grazes it
            return None if math.hypot(nx - 42.0, nz - 3.5) < 2.0 else 0.0
        L.step_height = step
        nav = Nav()
        BL.apply(nav, object())
        self.assertTrue(nav._walk_line(2, 6))
        switches._values['slide_lines'] = False
        try:
            nav = Nav()
            BL.apply(nav, object())
            self.assertFalse(nav._walk_line(2, 6))
        finally:
            switches._values['slide_lines'] = True

    def test_a_slide_off_the_line_is_refused(self):
        def step(nav, x, y, z, nx, nz, mesh=None):        # the wall's end is 6 off the line
            return None if min(x, nx) <= 42.0 <= max(x, nx) and min(z, nz) < 11.0 else 0.0
        L.step_height = step
        nav = Nav()
        BL.apply(nav, object())
        self.assertFalse(nav._walk_line(2, 6))


@unittest.skipIf(BT is None, 'nav tools not present')
class FrostyTests(unittest.TestCase):
    def test_plans_are_smoothed_only_along_lines_the_body_walks(self):
        TN._lists.clear()
        nav, mesh, main = BT.runner_nav('soviet-base', TN.load('soviet-base'))
        path = nav.find_path((1223.45, 0.0, 1127.93), (443.45, 0.0, 787.93))
        self.assertIsNotNone(path)
        for a, b in zip(path, path[1:]):
            na, nb = nav.nearest_node(*a), nav.nearest_node(*b)
            if (na, nb) in nav._body_lines:
                self.assertTrue(nav._body_lines[(na, nb)], (a, b))
        self.assertTrue(any(v is False for v in nav._body_lines.values()))


if __name__ == '__main__':
    unittest.main()
