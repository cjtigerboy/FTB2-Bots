"""slide_keep guards: a wall slide keeps its side while its spell runs."""
import math
import unittest

from runner import bot_runner as R  # noqa: F401  (puts work/bots on the path)
from runner import slide_keep as SK
from runner import levels as L
from brain import switches


class Bot(object):
    def __init__(self, slide):
        self.nav = object()
        self.pos = (0.0, 0.0, 0.0)
        self.slide = slide
        self.stats = []

    def stat(self, name):
        self.stats.append(name)


class KeepTests(unittest.TestCase):
    """A wall along x = 1 (east closed): slides go north or south along it."""

    def setUp(self):
        self.was = L.step_height
        switches.on('slide_keep')
        self.sw = switches._values.get('slide_keep', True)
        switches._values['slide_keep'] = True
        self.closed = set()

        def step(nav, x, y, z, nx, nz, mesh=None):
            if nx > 0.9:
                return None
            if ('south' in self.closed and nz < z - 0.1) or ('north' in self.closed and nz > z + 0.1):
                return None
            return 0.0
        L.step_height = step

    def tearDown(self):
        L.step_height = self.was
        switches._values['slide_keep'] = self.sw

    def test_a_flip_to_the_other_side_keeps_the_spell_side(self):
        b = Bot((10.0, math.pi / 2.0, 'slide'))           # sliding north (z up)
        out = SK.keep(b, 1.0, (0.0, 0.0, -1.5), None)        # the pair's choice flipped south
        self.assertAlmostEqual(out[0], 0.0, places=6)
        self.assertAlmostEqual(out[2], 1.5, places=6)
        self.assertEqual(b.stats, ['slide_keep'])

    def test_the_new_side_stands_when_the_spell_side_is_closed(self):
        self.closed.add('north')
        b = Bot((10.0, math.pi / 2.0, 'slide'))
        self.assertEqual(SK.keep(b, 1.0, (0.0, 0.0, -1.5), None), (0.0, 0.0, -1.5))

    def test_a_slide_near_the_spell_side_stands(self):
        b = Bot((10.0, math.pi / 2.0, 'slide'))
        self.assertEqual(SK.keep(b, 1.0, (0.3, 0.0, 1.4), None), (0.3, 0.0, 1.4))

    def test_no_spell_a_side_step_or_an_ended_spell_change_nothing(self):
        for sl in (None, (10.0, math.pi / 2.0, 'side'), (0.5, math.pi / 2.0, 'slide')):
            self.assertEqual(SK.keep(Bot(sl), 1.0, (0.0, 0.0, -1.5), None), (0.0, 0.0, -1.5))

    def test_switch_off_changes_nothing(self):
        switches._values['slide_keep'] = False
        b = Bot((10.0, math.pi / 2.0, 'slide'))
        self.assertEqual(SK.keep(b, 1.0, (0.0, 0.0, -1.5), None), (0.0, 0.0, -1.5))


if __name__ == '__main__':
    unittest.main()
