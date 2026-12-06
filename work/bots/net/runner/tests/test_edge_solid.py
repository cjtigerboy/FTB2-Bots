"""FTB344 guards: no walking into a block's corner inside a cell that straddles its edge (switch edge_solid).

Surge: the 140 block's edge runs on a slant from (840, 837) to (870, 845) through cells stored at
120; a walker (seed 2) stepped at 120 from (838, 834) into the block's corner at (837, 836) and
stood inside it (route check, (972, 80, 575) to (372, 10, 925)).
"""
import os
import sys
import unittest

from runner import bot_runner as R  # noqa: F401  (puts work/bots on the path)
from runner import edge_air as EA
from runner import edge_solid as ES
from brain import switches

TOOLS = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..', '..', '..', 'nav', 'tools'))
if TOOLS not in sys.path:
    sys.path.insert(0, TOOLS)


class Mesh(object):
    """A floor at 0 for z < 0, a block with its top at `top` for z >= 0 (a deck at 18 over a floor at 0 when deck)."""
    def __init__(self, top=20.0, deck=False):
        self.top, self.deck = top, deck

    def ground_y(self, x, z, near_y, reach=20.0, depth=200.0):
        faces = [0.0] if z < 0 or self.deck else [self.top]
        if z >= 0 and self.deck:
            faces = [18.0, 0.0]
        hi, lo = near_y + reach, near_y + reach - depth
        for y in faces:
            if lo <= y <= hi:
                return y
        return None


class _Switch(unittest.TestCase):
    def setUp(self):
        switches.on('edge_solid')
        self.was = switches._values.get('edge_solid', True)
        switches._values['edge_solid'] = True
        ES._cache.clear()
        EA._cache.clear()

    def tearDown(self):
        switches._values['edge_solid'] = self.was
        ES._cache.clear()
        EA._cache.clear()


class Rule(_Switch):
    def test_a_step_into_the_block_is_refused(self):
        self.assertTrue(ES.refuses(None, Mesh(), 0.0, 0.0, -1.0, 0.0, 0.0, 1.0))

    def test_a_step_on_the_floor_is_not(self):
        self.assertFalse(ES.refuses(None, Mesh(), 0.0, 0.0, -3.0, 0.0, 0.0, -1.0))

    def test_a_body_already_inside_steps_out(self):
        self.assertFalse(ES.refuses(None, Mesh(), 0.0, 0.0, 1.0, 0.0, 0.0, 2.0))

    def test_a_low_step_up_or_a_deck_over_a_floor_is_not_a_block(self):
        self.assertFalse(ES.refuses(None, Mesh(top=5.0), 0.0, 0.0, -1.0, 0.0, 0.0, 1.0))
        self.assertFalse(ES.refuses(None, Mesh(deck=True), 0.0, 0.0, -1.0, 0.0, 0.0, 1.0))

    def test_switch_off_or_no_mesh(self):
        self.assertFalse(ES.refuses(None, None, 0.0, 0.0, -1.0, 0.0, 0.0, 1.0))
        switches._values['edge_solid'] = False
        self.assertFalse(ES.refuses(None, Mesh(), 0.0, 0.0, -1.0, 0.0, 0.0, 1.0))


class Surge(_Switch):
    @classmethod
    def setUpClass(cls):
        import dem_check as D
        switches.on('decks')
        cls.nav, cls.world = D.prepare('dam')

    def test_the_step_into_the_140_block_is_refused(self):
        from runner import levels as L
        mesh = self.world.mesh
        self.assertIsNone(L.step_height(self.nav, 837.82, 120.0, 833.59, 837.14, 836.41, mesh))
        switches._values['edge_solid'] = False
        self.assertIsNotNone(L.step_height(self.nav, 837.82, 120.0, 833.59, 837.14, 836.41, mesh))

    def test_the_route_past_the_block_walks(self):
        import route_check as RC
        for seed in (1, 2):
            if hasattr(RC.LEVELS, 'reset_learned'):
                RC.LEVELS.reset_learned()
            ok, secs, w = RC.walk_route(self.nav, self.world, (971.68, 79.98, 575.0), (371.68, 9.97, 925.0), seed)
            self.assertTrue(ok, 'seed %d stopped at %s' % (seed, w.pos))


class FrostysRamp(_Switch):
    """A step down from the ramp's foot into its side is left to line_rise (FTB309): the smoothed
    line out of the side stays unwalked and the bomb to Merc plant route walks."""
    @classmethod
    def setUpClass(cls):
        import dem_check as D
        switches.on('decks')
        cls.nav, cls.world = D.prepare('soviet-base')

    def test_the_step_down_into_the_ramp_side_is_not_refused(self):
        from runner import levels as L
        self.assertIsNotNone(L.step_height(self.nav, 1115.9, 4.7, 723.4, 1117.33, 722.14, self.world.mesh))

    def test_the_line_out_of_the_ramp_side_is_still_not_walked(self):
        from runner import body_lines as BL
        pa = self.nav.pos(self.nav.node_at(963, 0, 858))
        pb = self.nav.pos(self.nav.node_at(1133, 16, 708))
        self.assertFalse(BL.walks(self.nav, self.world.mesh, pa, pb))


if __name__ == '__main__':
    unittest.main()
