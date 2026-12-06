"""Route variety: the same trip takes clearly different routes across lives."""

import math
import random
import sys
import unittest
from pathlib import Path

from runner import bot_runner as R
from runner.routes import RouteVariety, path_length


class RouteTests(unittest.TestCase):
    def test_ten_lives_use_three_routes(self):
        world = R.load_map('poppy-field', 'SUPPRESSION')
        sys.path.insert(0, str(R.BOTS.parent / 'nav'))
        from navmap import NavMap
        nav = NavMap.load('poppy-field')
        merc = nav.spawns('DEM', side=1)[0]
        seal = nav.spawns('DEM', side=0)[0]
        V = R.Vec3
        start = V(merc['x'] / 10, merc['z'] / 10, merc['y'] / 10)
        goal = V(seal['x'] / 10, seal['z'] / 10, seal['y'] / 10)
        rv = RouteVariety(world, random.Random(5), 'flanker')
        mids = []
        for life in range(10):
            rv.new_life()
            path = rv.find_path(start, goal)
            self.assertTrue(path)
            for _ in range(2):                      # FTB225: a detour's legs come one a step
                path = rv.detour_step(start, goal) or path
            # the point of the route half way along it
            half, acc, mid = path_length(path) / 2, 0.0, path[0]
            for a, b in zip(path, path[1:]):
                seg = math.hypot(b.x - a.x, b.y - a.y)
                if acc + seg >= half:
                    mid = b
                    break
                acc += seg
            mids.append(mid)
        distinct = []
        for m in mids:
            if all(math.hypot(m.x - d.x, m.y - d.y) > 15.0 for d in distinct):
                distinct.append(m)
        self.assertGreaterEqual(len(distinct), 3, 'routes: %d distinct' % len(distinct))

    def test_path_vary_varies_inside_one_life(self):
        """FTB347: trips back and forth in one life take different ways; off, one life one way."""
        from brain import switches
        world = R.load_map('poppy-field', 'SUPPRESSION')
        sys.path.insert(0, str(R.BOTS.parent / 'nav'))
        from navmap import NavMap
        nav = NavMap.load('poppy-field')
        V = R.Vec3
        ends = [V(s['x'] / 10, s['z'] / 10, s['y'] / 10) for s in (nav.spawns('DEM', side=1)[0], nav.spawns('DEM', side=0)[0])]
        out = {}
        old = switches._values
        try:
            for on in (False, True):
                switches._values = dict(switches.DEFAULTS, path_vary=on, spread_detours=False)
                rv = RouteVariety(world, random.Random(9), 'tryhard')
                mids = []
                for trip in range(8):
                    a, b = ends[trip % 2], ends[(trip + 1) % 2]
                    if trip % 2:
                        continue                    # the way out each time (the way back resets the trip)
                    path = rv.find_path(a, b)
                    rv.find_path(b, a)
                    mids.append(path[len(path) // 2])
                distinct = []
                for m in mids:
                    if all(math.hypot(m.x - d.x, m.y - d.y) > 10.0 for d in distinct):
                        distinct.append(m)
                out[on] = len(distinct)
        finally:
            switches._values = old
        self.assertEqual(out[False], 1, out)
        self.assertGreaterEqual(out[True], 2, out)


if __name__ == '__main__':
    unittest.main()
