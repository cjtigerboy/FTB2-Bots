"""FTB149 guards: joins between nav grids at their full width (wide_seams).

Two grids of a map overlap where they meet, and the game's data links them at one cell of the
overlap. Our nav hopped only there, so every path between the grids ran through one 1 m cell
(Getaway, the way out of the SEAL yard at (-495, 597): three cells wide, one linked).

* every cell of an overlap that holds one of the game's links is linked, both ways, as a plain
  hop between two cells at the same place and height; an overlap without a link is left alone;
* once per nav object, not with the switch off, and a map of one grid is untouched;
* the Getaway yard opening is three cells wide, and bots coming from its two sides cross at
  different cells;
* no new link joins places further apart than a cell or a step in height.
"""
import os
import sys
import unittest

from runner import bot_runner as R  # noqa: F401  (puts work/bots on the path)
from runner import seams as S
from brain import switches

NAV_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..', '..', '..', 'nav'))
if NAV_DIR not in sys.path:
    sys.path.insert(0, NAV_DIR)
try:
    from navmap import NavMap, list_maps
    MAPS = [m['map_id'] for m in list_maps()]
except Exception:
    NavMap, MAPS = None, []


def setUpModule():
    switches.on('wide_seams')
    setUpModule.was = switches._values.get('wide_seams', False)
    switches._values['wide_seams'] = True


def tearDownModule():
    switches._values['wide_seams'] = setUpModule.was


def nav_of(map_id):
    try:
        return NavMap.load(map_id)
    except Exception:
        return None


def hops(nav):
    return {(a, b) for a, ls in nav.links.items() for b, _dy, vert in ls if not vert}


@unittest.skipIf(nav_of('villa') is None, 'no Getaway nav')
class GetawayYard(unittest.TestCase):
    def setUp(self):
        self.nav = nav_of('villa')
        self.gate = [(x, 597.0) for x in (-505.0, -495.0, -485.0)]

    def cells(self, nav):
        """The cells of the opening that have a hop to the other grid."""
        out = []
        for x, z in self.gate:
            a, b = nav.node_at(x, -35.0, z), None
            for m, _dy, vert in nav.links.get(a, ()):
                if not vert and nav._split(m)[0] is not nav._split(a)[0]:
                    b = m
            if b is not None:
                out.append(x)
        return out

    def test_the_opening_is_three_cells_wide(self):
        nav = self.nav
        self.assertEqual(self.cells(nav), [-495.0], 'the data links one cell')
        before = hops(nav)
        self.assertEqual(S.apply(nav), 5)
        self.assertEqual(self.cells(nav), [-505.0, -495.0, -485.0])
        added = hops(nav) - before
        self.assertEqual(len(added), 10, 'both ways')
        for a, b in added:
            self.assertIn((b, a), added)

    def test_two_sides_cross_at_different_cells(self):
        nav = self.nav
        south_w, south_e = (-525.0, -36.0, 545.0), (-475.0, -36.0, 545.0)
        north_w, north_e = (-505.0, -40.0, 665.0), (-475.0, -40.0, 665.0)

        def crossing(a, b):
            path = nav.find_path(a, b, smooth=False)
            self.assertTrue(path)
            return sorted({round(p[0]) for p in path if abs(p[2] - 597.0) < 1.0})

        self.assertEqual(crossing(south_w, north_w), crossing(south_e, north_e), 'one cell for all')
        S.apply(nav)
        self.assertNotEqual(crossing(south_w, north_w), crossing(south_e, north_e))

    def test_once_and_switch_off(self):
        nav = self.nav
        switches._values['wide_seams'] = False
        try:
            before = hops(nav)
            self.assertEqual(S.apply(nav), 0)
            self.assertEqual(hops(nav), before)
        finally:
            switches._values['wide_seams'] = True
        other = nav_of('villa')
        other._comp = 'stale'
        self.assertEqual(S.apply(other), 5)
        self.assertIsNone(other._comp)
        n = len(hops(other))
        self.assertEqual(S.apply(other), 5, 'the count again, nothing added twice')
        self.assertEqual(len(hops(other)), n)


class AllMaps(unittest.TestCase):
    def test_new_hops_stay_in_place(self):
        for m in MAPS:
            nav = nav_of(m)
            if nav is None:
                continue
            before = hops(nav)
            S.apply(nav)
            for a, b in hops(nav) - before:
                pa, pb = nav.pos(a), nav.pos(b)
                self.assertIsNot(nav._split(a)[0], nav._split(b)[0], m)
                self.assertLess(max(abs(pa[0] - pb[0]), abs(pa[2] - pb[2])), 10.0, (m, pa, pb))
                self.assertLessEqual(abs(pa[1] - pb[1]), S.STEP, (m, pa, pb))

    def test_one_grid_and_unlinked_overlaps_are_left(self):
        for m in ('fort', 'morocco-rockslide'):
            nav = nav_of(m)
            if nav is not None:
                self.assertEqual(S.apply(nav), 0, m)
        nav = nav_of('villa')
        if nav is None:
            self.skipTest('no Getaway nav')
        # the overlap of the second and third grid at (25, -493) has no link in the data
        a = nav.node_at(25.0, 0.0, -493.0)
        S.apply(nav)
        self.assertFalse([m for m, _dy, _v in nav.links.get(a, ())])


if __name__ == '__main__':
    unittest.main()
