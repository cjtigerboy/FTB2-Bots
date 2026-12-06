"""FTB172 guards for the heavy fleet on run-20261116-162457: FTB166's learned refusals took free
cells out of every nav during a match (a move_free refusal was counted against its free target
cell), cutting maps apart, and every plan to a cut-off goal searched the whole map (Bad Habit:
147-190 ms a plan).

* every map (FTB2_ROUTE_MAPS=map,map limits the list; FTB2_ROUTES sets the count, 80): walk 80
  spawn-to-objective routes with the step rule on; afterwards no cell has left the nav and no
  spawn/objective pair joined before the walks is apart;
* a plan to a walled-in cell on Bad Habit returns in under 5 ms.
"""
import json
import math
import os
import random
import time
import unittest

from runner import bot_runner as R
from runner import levels as L
from runner.sight import load_mesh
from brain import switches

import sys
sys.path.insert(0, str(R.BOTS.parent / 'nav'))
from navmap import NavMap  # noqa: E402

INDEX = os.path.join(str(R.BOTS.parent), 'nav', 'data', 'index.json')
MAPS = [m['map_id'] for m in json.load(open(INDEX))] if os.path.isfile(INDEX) else []
if os.environ.get('FTB2_ROUTE_MAPS'):
    MAPS = [m for m in MAPS if m in os.environ['FTB2_ROUTE_MAPS'].split(',')]
ROUTES = int(os.environ.get('FTB2_ROUTES', '80'))


def masked(mid):
    nav, mesh = NavMap.load(mid), load_mesh(mid)
    L.mask_mesh_blocked(nav, mesh)
    L.register_nav(nav)
    return nav, mesh


def ends(nav):
    spawns, points = [], []
    for mode in list(nav._modes):
        spawns += [(s['x'], s['y'], s['z']) for s in nav.spawns(mode)]
        points += [(p['x'], p['y'], p['z']) for p in nav.points(mode)]
    return spawns, points


def walk(nav, mesh, path, step=3.0, tries=40):
    """Follow a waypoint list with the step rule (and the wall slide), as the body does."""
    x, y, z = path[0]
    refused = 0
    for wx, wy, wz in path[1:]:
        while math.hypot(wx - x, wz - z) > step and refused < tries:
            d = math.hypot(wx - x, wz - z)
            dx, dz = (wx - x) / d * step, (wz - z) / d * step
            h = L.step_height(nav, x, y, z, x + dx, z + dz, mesh)
            if h is not None:
                x, y, z = x + dx, h, z + dz
                continue
            refused += 1
            s = L.slide_step(nav, x, y, z, dx, dz, mesh)
            if s is None:
                break
            x, y, z = s
        x, y, z = wx, wy, wz                     # the next leg starts on the waypoint
    return refused


class RouteWalkTests(unittest.TestCase):
    def tearDown(self):
        switches._values = None
        L.reset_learned()

    def test_routes_remove_nothing(self):
        switches._values = dict(switches.DEFAULTS)
        rng = random.Random(172)
        for mid in MAPS:
            L.reset_learned()
            nav, mesh = masked(mid)
            if mesh is None:
                continue
            walk0 = [bytes(g.walk) for g in nav.grids]
            spawns, points = ends(nav)
            keys = sorted(L._key_nodes(nav, spawns + points))
            roots0 = L._roots(nav)
            refused = 0
            for _ in range(ROUTES):
                a, b = rng.choice(spawns), rng.choice(points or spawns)
                p = nav.find_path(a, b)
                if p:
                    refused += walk(nav, mesh, p)
            self.assertEqual([bytes(g.walk) for g in nav.grids], walk0, (mid, 'cells left the nav'))
            self.assertEqual(L._cut_pairs(keys, roots0, L._roots(nav)), 0, (mid, refused))


class FailedPlanTests(unittest.TestCase):
    def test_plan_to_a_walled_in_cell_is_quick(self):
        nav, mesh = masked('heroin-complex')
        spawns, _ = ends(nav)
        roots = L._roots(nav)
        start = nav.nearest_node(*spawns[0])
        main = roots[start]
        sizes = {}
        for n, r in roots.items():
            sizes[r] = sizes.get(r, 0) + 1
        other = min((n for n, r in roots.items() if r != main), key=lambda n: sizes[roots[n]])
        self.assertIsNotNone(getattr(nav, '_comp', None), 'the mask builds the component table')
        t = time.perf_counter()
        got = nav.find_path(nav.pos(start), nav.pos(other), max_snap=0)
        dt = (time.perf_counter() - t) * 1000.0
        self.assertIsNone(got)
        self.assertLess(dt, 5.0)


if __name__ == '__main__':
    unittest.main()
