"""free_landing guards: a climb, drop or window lands the body where the step rule takes a step on."""
import math
import unittest

from runner import bot_runner as R  # noqa: F401  (puts work/bots on the path)
from runner import free_landing as FL
from runner import levels as L
from brain import switches


class Bot(object):
    def __init__(self):
        self.nav = object()
        self.world = type('W', (), {'mesh': object()})()
        self.stats = []

    def stat(self, name):
        self.stats.append(name)


class RuleTests(unittest.TestCase):
    """A pin at (0, 0): from within 0.5 of it every step is refused but one (west)."""

    def setUp(self):
        self.was = (L.step_height, L.floor_at)
        switches.on('free_landing')
        self.sw = switches._values.get('free_landing', True)
        switches._values['free_landing'] = True

        def step(nav, x, y, z, nx, nz, mesh=None):
            if math.hypot(x, z) < 0.5:
                return 0.0 if nx < x - 1.5 else None
            return 0.0
        L.step_height = step
        L.floor_at = lambda nav, x, y, z: 0.0

    def tearDown(self):
        L.step_height, L.floor_at = self.was
        switches._values['free_landing'] = self.sw

    def test_a_trapped_landing_moves_to_the_nearest_free_point(self):
        b = Bot()
        x, y, z = FL.fix(b, (0.0, 0.0, 0.0))
        self.assertAlmostEqual(math.hypot(x, z), 1.0, places=6)
        self.assertEqual(b.stats, ['free_landing'])

    def test_a_free_landing_is_kept(self):
        self.assertEqual(FL.fix(Bot(), (3.0, 0.0, 0.0)), (3.0, 0.0, 0.0))

    def test_no_floor_near_keeps_the_landing(self):
        L.floor_at = lambda nav, x, y, z: None
        self.assertEqual(FL.fix(Bot(), (0.0, 0.0, 0.0)), (0.0, 0.0, 0.0))

    def test_a_mesh_landing_off_the_nav_height_is_moved_and_keeps_its_height(self):
        # FTB315: Frosty's parapet, the landing on the mesh at 22.5 over the nav's climb cell at 24
        x, y, z = FL.fix(Bot(), (0.0, -1.5, 0.0))
        self.assertAlmostEqual(math.hypot(x, z), 1.0, places=6)
        self.assertAlmostEqual(y, -1.5, places=6)

    def test_with_landing_level_off_a_mesh_landing_off_the_nav_height_stays(self):
        was = switches._values.get('landing_level', True)
        switches._values['landing_level'] = False
        try:
            self.assertEqual(FL.fix(Bot(), (0.0, -1.5, 0.0)), (0.0, -1.5, 0.0))
        finally:
            switches._values['landing_level'] = was

    def test_with_the_switch_off_or_no_mesh_nothing_changes(self):
        b = Bot()
        b.world.mesh = None
        self.assertEqual(FL.fix(b, (0.0, 0.0, 0.0)), (0.0, 0.0, 0.0))
        switches._values['free_landing'] = False
        self.assertEqual(FL.fix(Bot(), (0.0, 0.0, 0.0)), (0.0, 0.0, 0.0))


if __name__ == '__main__':
    unittest.main()
