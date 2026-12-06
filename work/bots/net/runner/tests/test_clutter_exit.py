"""clutter_exit guards: a step out of clutter or a taken cell lands where the body has a way on."""
import math
import unittest

from runner import bot_runner as R  # noqa: F401  (puts work/bots on the path)
from runner import clutter_exit as CE
from brain import switches


def corner(nav, x, y, z, nx, nz, mesh=None):
    """A dead end at (10, 0): from within 0.5 of it only the step back west is taken."""
    if math.hypot(x - 10.0, z) < 0.5:
        return 0.0 if nx < x - 1.5 else None
    return 0.0


class TrapTests(unittest.TestCase):

    def setUp(self):
        switches.on('clutter_exit')
        self.sw = switches._values.get('clutter_exit', True)
        switches._values['clutter_exit'] = True

    def tearDown(self):
        switches._values['clutter_exit'] = self.sw

    def test_a_step_into_a_dead_end_is_a_trap(self):
        self.assertTrue(CE.traps(None, object(), 8.0, 0.0, 0.0, 10.0, 0.0, 0.0, corner))

    def test_the_way_back_is_not_a_way_on(self):
        self.assertEqual(CE.ways(None, object(), 10.0, 0.0, 0.0, corner), 1)
        self.assertEqual(CE.ways(None, object(), 10.0, 0.0, 0.0, corner, math.pi), 0)

    def test_open_ground_is_no_trap(self):
        self.assertFalse(CE.traps(None, object(), 0.0, 0.0, 0.0, 3.0, 0.0, 0.0, corner))

    def test_switch_off_no_trap(self):
        switches._values['clutter_exit'] = False
        self.assertFalse(CE.traps(None, object(), 8.0, 0.0, 0.0, 10.0, 0.0, 0.0, corner))

    def test_no_look_further_on_inside_the_test(self):
        seen = []

        def nested(nav, x, y, z, nx, nz, mesh=None):
            seen.append(CE.traps(nav, mesh, x, y, z, nx, y, nz, corner))
            return 0.0
        self.assertFalse(CE.traps(None, object(), 0.0, 0.0, 0.0, 2.0, 0.0, 0.0, nested))
        self.assertEqual(seen, [False] * 5)           # 8 ways, the 3 within 60 degrees of straight back left out


class RuleHookTests(unittest.TestCase):
    """levels.step_height asks traps() only for a step out of a taken cell or out of clutter."""

    def test_the_hook_is_in_the_step_rule(self):
        import inspect
        from runner import levels as L
        src = inspect.getsource(L.step_height)
        self.assertIn('CLUTTEREXIT.traps', src)
        self.assertIn('masked_at(nav, x, y, z)', src)


if __name__ == '__main__':
    unittest.main()
