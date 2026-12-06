"""FTB305 guards: the Demolition route check (work/nav/tools/dem_check.py) builds the routes a
Demolition round asks for, from the runner's own plant spots, and walks each on every seed."""
import os
import sys
import unittest

from runner import bot_runner as R  # noqa: F401  (puts work/bots on the path)

TOOLS = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..', '..', '..', 'nav', 'tools'))
if TOOLS not in sys.path:
    sys.path.insert(0, TOOLS)

import dem_check as D                    # noqa: E402
from runner.objectives import Sites      # noqa: E402


class Routes(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.nav = D.NavMap.load('soviet-base')
        cls.routes = D.routes_for(cls.nav, hunt=4)

    def test_every_fixed_kind(self):
        kinds = {r[0] for r in self.routes}
        for k in ('spawn>bomb', 'spawn>enemy', 'spawn>own', 'bomb>site', 'spawn>hunt', 'hunt>site', 'hunt>hunt'):
            self.assertIn(k, kinds)

    def test_plant_spots_are_the_runners(self):
        sites = Sites.from_nav(self.nav)
        spots = {D._key(p) for s in (0, 1) for p in sites.spots[s]}
        goals = {D._key(r[3]) for r in self.routes if r[0] in ('spawn>enemy', 'bomb>site')}
        self.assertTrue(goals)
        self.assertTrue(goals <= spots)

    def test_carrier_goes_to_the_other_side(self):
        sites = Sites.from_nav(self.nav)
        for kind, side, a, b in self.routes:
            if kind == 'spawn>enemy':
                self.assertIn(D._key(b), {D._key(p) for p in sites.spots[1 - side]})

    def test_no_route_twice_or_to_itself(self):
        keys = [(r[0], D._key(r[2]), D._key(r[3])) for r in self.routes]
        self.assertEqual(len(keys), len(set(keys)))
        self.assertTrue(all(k[1] != k[2] for k in keys))

    def test_same_routes_each_run(self):
        again = D.routes_for(D.NavMap.load('soviet-base'), hunt=4)
        self.assertEqual([(r[0], D._key(r[2]), D._key(r[3])) for r in again],
                         [(r[0], D._key(r[2]), D._key(r[3])) for r in self.routes])


class Walk(unittest.TestCase):
    def test_one_route_on_two_seeds(self):
        from brain import switches
        switches.on('decks')
        nav, world = D.prepare('morocco-market')
        rows = [r for r in D.routes_for(nav, hunt=0) if r[0] == 'spawn>bomb'][:1]
        self.assertTrue(rows)
        import route_check as RC
        for seed in (1, 2):
            ok, secs, w = RC.walk_route(nav, world, rows[0][2], rows[0][3], seed)
            self.assertTrue(ok)


if __name__ == '__main__':
    unittest.main()
