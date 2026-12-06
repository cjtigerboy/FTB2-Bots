"""FTB169 guards: the mesh mask takes every filled cell out, spawn and objective points of every
mode included, and where that cuts a point off it gives back only a corridor.

On every map (FTB2_MASK_MAPS=map,map limits the list, for a quick run on the PC):
* no spawn/objective pair joined before the mask is cut after it;
* fewer than 10 cells given back;
* the filled cells a bot can step into from clear floor are only the given-back ones, so walking
  through crates and walls near spawns (FTB166's ring give-back) cannot come back.
"""
import json
import os
import unittest

from runner import bot_runner as R
from runner import levels as L
from runner.sight import load_mesh

import sys
sys.path.insert(0, str(R.BOTS.parent / 'nav'))
from navmap import NavMap  # noqa: E402

INDEX = os.path.join(str(R.BOTS.parent), 'nav', 'data', 'index.json')
MAPS = [m['map_id'] for m in json.load(open(INDEX))] if os.path.isfile(INDEX) else []
if os.environ.get('FTB2_MASK_MAPS'):
    MAPS = [m for m in MAPS if m in os.environ['FTB2_MASK_MAPS'].split(',')]


def keep_points(nav):
    keep = []
    for mode in list(nav._modes):
        keep += [(p['x'], p['y'], p['z']) for p in nav.points(mode)]
        keep += [(s['x'], s['y'], s['z']) for s in nav.spawns(mode)]
    from runner import stalls, tents             # closed_stalls (FTB236), closed_tents (FTB237): a point in a closed box or tent keeps no cell
    return [p for p in keep if not stalls.closed(nav, *p) and not tents.closed(nav, *p)]


class MaskCorridorTests(unittest.TestCase):
    def test_maps(self):
        for mid in MAPS:
            mesh = load_mesh(mid)
            if mesh is None:
                continue
            fresh, nav = NavMap.load(mid), NavMap.load(mid)
            filled = set()
            for g in fresh.grids:
                for o in range(g.size):
                    if g.walk[o]:
                        x, y, z = fresh.pos(g.base + o)
                        if L.cell_solid(fresh, mesh, g.base + o) and not L.on_stairs(fresh, x, y, z) \
                                :
                            filled.add(g.base + o)
            L.RESTORED.pop(mid, None)
            L.mask_mesh_blocked(nav, mesh)
            rep = L.MASK_REPORT[mid]
            self.assertEqual(rep['cut_after'], 0, (mid, rep))
            self.assertLess(rep['restored'], 10, (mid, rep))
            keys = sorted(L._key_nodes(fresh, keep_points(fresh)))
            r0, r1 = L._roots(fresh), L._roots(nav)
            self.assertEqual(L._cut_pairs(keys, r0, r1), 0, mid)
            given = L.RESTORED.get(mid, set())
            # steps from clear floor into filled cells are allowed only into given-back cells
            stepped = set()
            for n in filled:
                x, y, z = fresh.pos(n)
                for m, _ in fresh.neighbors(n):
                    if m in filled or m in getattr(nav, '_mask_took', ()):
                        continue                 # from clear floor only (FTB172: not from a small piece taken out)
                    mx, my, mz = fresh.pos(m)
                    h = L.step_height(nav, mx, my, mz, x, z, mesh)
                    if h is not None and abs(h - y) < 3.0:   # onto this cell, not a deck above or below
                        stepped.add(n)
                        break
            allowed = set(given) | set(keys) | set(L.KEY_NODES.get(mid, ()))
            self.assertLessEqual(stepped, allowed, (mid, [fresh.pos(n) for n in sorted(stepped - allowed)[:5]]))


class TwoWayBodyTests(unittest.TestCase):
    """FTB172: the mask keeps the main two-way body whole, with the links taken as the planner
    takes them (directed: drops are one way). Tripwire lost 1,052 cells of it on 95abeaf."""

    def test_maps(self):
        counts = []
        for mid in MAPS:
            mesh = load_mesh(mid)
            if mesh is None:
                continue
            nav = NavMap.load(mid)
            body0 = L._main_scc(L._adjacency(nav))
            L.mask_mesh_blocked(nav, mesh)
            adj = L._adjacency(nav)
            body1 = L._main_scc(adj)
            lost = [n for n in body0 if n in adj and n not in body1]
            rep = L.MASK_REPORT[mid]
            counts.append('%s: given %d (two-way %d), small pieces out %d, rule %s' % (
                mid, rep['restored'], rep['two_way_given'], rep['pieces_removed'], rep['two_way_rule']))
            self.assertEqual(lost, [], (mid, len(lost), rep))
            self.assertEqual(rep['cut_after'], 0, (mid, rep))
            self.assertNotEqual(rep['two_way_rule'], 'whole map', (mid, rep))
        for line in counts:
            print(line)


class SolidCellTests(unittest.TestCase):
    """FTB169's cell test: solid means a body cannot be in the cell, not a wall face in its last
    centimetres."""

    def test_market_day_wall_row_is_floor(self):
        nav, mesh = NavMap.load('morocco-market'), load_mesh('morocco-market')
        L.mask_mesh_blocked(nav, mesh)
        for x in (1001.0, 1011.0, 1021.0, 1031.0, 1041.0, 1051.0, 1061.0):
            self.assertIsNotNone(nav.node_at(x, 32.0, 337.0), x)
            self.assertFalse(L.cluttered(mesh, x, nav.height_at(x, 337.0, 32.0), 337.0, nav), x)

    def test_seal_tent_ring_stays_closed(self):
        nav, mesh = NavMap.load('morocco-market'), load_mesh('morocco-market')
        ring = [g.base + o for g in nav.grids for o in range(g.size) if g.walk[o]
                and 671 <= nav.pos(g.base + o)[0] <= 731 and 1367 <= nav.pos(g.base + o)[2] <= 1397
                and L.cell_solid(nav, mesh, g.base + o)]
        self.assertTrue(ring)
        inside = set(ring)
        for n in ring:
            x, y, z = nav.pos(n)
            for m, _ in nav.neighbors(n):
                if m in inside:
                    continue
                mx, my, mz = nav.pos(m)
                if L.enclosed(mesh, mx, my, mz) or L.cell_solid(nav, mesh, m):
                    continue                     # the pocket inside, or the ring itself (out of it is allowed)
                self.assertIsNone(L.step_height(nav, mx, my, mz, x, z, mesh), (m, n))

    def test_silent_canyon_spawn_exit(self):
        nav, mesh = NavMap.load('poppy-field'), load_mesh('poppy-field')
        L.mask_mesh_blocked(nav, mesh)
        self.assertIsNone(nav.node_at(147.0, -17.0, 619.0), 'solid: out of the nav')
        self.assertIsNotNone(nav.node_at(137.0, -17.0, 619.0), 'free floor')


if __name__ == '__main__':
    unittest.main()
