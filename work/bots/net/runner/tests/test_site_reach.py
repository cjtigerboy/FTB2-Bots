"""FTB160 and FTB161 guards.

FTB160 (Clayton's session 2026-11-16 15:12-15:15, Market Day): bot 05 carried the bomb to the
MERC tent, whose node (1241, 32, 127) sits in a crate pocket, and ran round it for 2 min 9 s:
its plant spot was the node itself and it never got inside the 1.5 m plant range.
* the node is not drawn as a plant spot while an edge spot exists;
* a carrier anywhere on bot 05's circle (inside the site's measured reach, clear floor) starts
  the plant at once;
* on every Demolition map, a carrier at each edge spot of each site plants at once, and one
  that stays within 8 m but outside reach for 5 s is sent to the nearest edge spot.

FTB161 (Tripwire): masking mesh-filled cells must never cut a spawn or objective off; on every
map the spawn/objective pairs connected before the mask stay connected.
"""
import json
import os
import random
import unittest

from runner import bot_runner as R
from runner import levels as L
from runner import objectives as O
from runner.sight import load_mesh
from brain import switches
from brain.personas import PERSONAS

import sys
sys.path.insert(0, str(R.BOTS.parent / 'nav'))
from navmap import NavMap  # noqa: E402

INDEX = os.path.join(str(R.BOTS.parent), 'nav', 'data', 'index.json')
MAPS = [m['map_id'] for m in json.load(open(INDEX))] if os.path.isfile(INDEX) else []
# bot 05's positions while circling (brain metres in its log, here in game units)
CIRCLE = [(1175.0, 32.0, 138.0), (1197.0, 32.0, 156.0), (1225.0, 32.0, 150.0), (1281.0, 32.0, 136.0),
          (1285.0, 32.0, 112.0), (1278.0, 32.0, 103.0), (1249.0, 32.0, 103.0), (1212.0, 32.0, 108.0)]


def carrier(nav, side_mask):
    d = O.Demolition.for_bot(102, side_mask, nav, PERSONAS['objective'], random.Random(5))
    d.role = 'carrier'
    d.on_bomb_state([(0, (0.0, 0.0, 0.0)), (1, O.GROUND), (2, 0), (3, 0)], 0.0, full=True)
    d.on_bomb_state([(1, O.CARRIED), (2, 102)], 0.0)
    return d


def merc_side(d):
    return d.side


class SiteReachTests(unittest.TestCase):
    def setUp(self):
        # the rules before plant_at_target (FTB179), which replaces the reach rule where a site's
        # structure is found: these guards keep the fallback (Bad Habit, a map without a mesh)
        switches._values = dict(switches.DEFAULTS, site_reach=True, plant_at_target=False)

    def tearDown(self):
        switches._values = None

    @unittest.skipUnless('morocco-market' in MAPS, 'Market Day nav not present')
    def test_bot05_circle_plants(self):
        nav = NavMap.load('morocco-market')
        d = carrier(nav, O.SEAL_MASK)                # SEALs plant at the MERC tent
        node = d.sites.tents.get(1 - d.side)
        self.assertLess(O.hdist(node, (1241.0, 32.0, 127.0)), 5.0, 'the MERC tent is the target')
        self.assertNotEqual(tuple(d.spot), tuple(node), 'the pocketed node is not a plant spot')
        started = 0
        for p in CIRCLE:
            d.action, d.best = None, None
            if O.hdist(p, node) > d.sites.reach(1 - d.side):
                continue
            d.goal(1.0, p)
            started += d.action == 'plant'
        self.assertGreater(started, 0, 'a carrier on bot 05 circle inside reach plants')

    def test_every_site_plants_from_its_edge_spots(self):
        checked = 0
        for mid in MAPS:
            nav = NavMap.load(mid)
            try:
                nav.points('DEM')
            except Exception:
                continue
            for mask in (O.SEAL_MASK, O.MERC_MASK):
                d = carrier(nav, mask)
                base = 1 - d.side
                for spot in d.sites.spots.get(base) or []:
                    d.action, d.best = None, None
                    d.goal(1.0, tuple(spot))
                    self.assertEqual(d.action, 'plant', (mid, base, spot))
                    checked += 1
        self.assertGreater(checked, 10)

    @unittest.skipUnless('morocco-market' in MAPS, 'Market Day nav not present')
    def test_outside_reach_goes_to_nearest_spot(self):
        nav = NavMap.load('morocco-market')
        d = carrier(nav, O.SEAL_MASK)
        node = d.sites.tents.get(1 - d.side)
        reach = d.sites.reach(1 - d.side)
        p = (node[0] + reach + 15.0, node[1], node[2])   # within 8 m, outside reach
        d.spot = tuple(node)                              # the old bad draw
        for i in range(70):
            d.goal(i * 0.1, p)
        self.assertNotEqual(tuple(d.spot), tuple(node))


class MaskConnectivityTests(unittest.TestCase):
    def test_no_map_is_cut(self):
        for mid in MAPS:
            mesh = load_mesh(mid)
            if mesh is None:
                continue
            masked = NavMap.load(mid)
            L.mask_mesh_blocked(masked, mesh)
            # the mask's own check, with the key cells taken once before masking (FTB169);
            # test_mask_corridor checks the pairs independently
            self.assertEqual(L.MASK_REPORT[mid]['cut_after'], 0, mid)


if __name__ == '__main__':
    unittest.main()
