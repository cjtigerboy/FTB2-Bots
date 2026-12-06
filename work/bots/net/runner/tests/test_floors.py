"""FTB147 guards: ground the nav grid holds at the wrong height (mesh_floors).

A nav cell has one height. Where the ground passes under a rock arch or a gateway the game's
grid stores the top; the game's own path search never reads heights, ours does. On Rockslide the
way under the arch at (1300, 830) had cells at 69 to 73 over ground at -20 to 7, so every path
through it climbed a cliff that is not there (60 of 80 routes walked in every setting).

* the listed heights are written into the nav, once per nav object, not with the switch off,
  not into cells that are not walkable, and a missing, broken or unused file changes nothing;
* the "steep run" mark comes off a re-heighted cell and its neighbours;
* the way under the Rockslide arch is a plain walk on the mesh ground, both ways;
* the ramp at the Mercenary spawn on Thin Ice is walked on its surface, and the join of its two
  grids is level; links of cells that were not re-heighted stay as they are;
* the stair on the SEAL side of Thin Ice down to the low floor the bomb lies on is on the mesh,
  its top joins the ground level, and the SEAL spawn's path to the bomb goes down it;
* the stair in the Mercenary base on Getaway has no floor left under it at the ground's height:
  the step rule's floor goes up it from the foot;
* every listed height is a floor of the mesh with room to stand;
* on every map every round-start spawn still has a path to the bomb and both tents.
"""
import json
import os
import sys
import tempfile
import unittest

from runner import bot_runner as R  # noqa: F401  (puts work/bots on the path)
from runner import floors as F
from runner import sweep as S
from runner.sight import load_mesh
from brain import switches

NAV_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..', '..', '..', 'nav'))
if NAV_DIR not in sys.path:
    sys.path.insert(0, NAV_DIR)
try:
    import navmap as NM
    from navmap import NavMap, list_maps
    MAPS = [m['map_id'] for m in list_maps()]
except Exception:
    NM, NavMap, MAPS = None, None, []


def setUpModule():
    switches.on('mesh_floors')
    setUpModule.was = switches._values.get('mesh_floors', False)
    switches._values['mesh_floors'] = True


def tearDownModule():
    switches._values['mesh_floors'] = setUpModule.was


def nav_of(map_id):
    try:
        return NavMap.load(map_id)
    except Exception:
        return None


@unittest.skipIf(nav_of('morocco-market') is None, 'no Market Day nav')
class ApplyTests(unittest.TestCase):
    def setUp(self):
        self.nav = nav_of('morocco-market')
        bomb = next(p for p in self.nav.points('DEM') if p['name'] == 'StartBomb')
        self.a = self.nav.nearest_node(bomb['x'] + 60.0, bomb['y'], bomb['z'])
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.addCleanup(F._lists.clear)
        F._lists.clear()

    def write(self, cells, fmt=1, use=True):
        with open(os.path.join(self.dir.name, 'morocco-market.floors.json'), 'w') as f:
            json.dump({'format': fmt, 'map_id': 'morocco-market', 'use': use, 'cells': cells}, f)
        F._lists.clear()

    def test_heights_are_written_once(self):
        nav, a = self.nav, self.a
        y = nav.pos(a)[1]
        self.write([a, round(y - 40.0, 1)])
        nav._comp = 'stale'
        self.assertEqual(F.apply(nav, self.dir.name), 1)
        self.assertAlmostEqual(nav.pos(a)[1], round(y - 40.0, 1), places=3)
        self.assertIsNone(nav._comp, 'reach is worked out again')
        self.write([a, 500.0])
        self.assertEqual(F.apply(nav, self.dir.name), 1, 'once per nav object')
        self.assertAlmostEqual(nav.pos(a)[1], round(y - 40.0, 1), places=3)

    def test_the_step_in_follows_the_new_height(self):
        nav, a = self.nav, self.a
        b = next(n for n, _ in nav.neighbors(a))
        self.write([a, round(nav.pos(a)[1] - 40.0, 1)])
        F.apply(nav, self.dir.name)
        self.assertNotIn(a, [n for n, _ in nav.neighbors(b, True, False)])

    def test_steep_run_marks_come_off(self):
        nav, a = self.nav, self.a
        g, lx, lz = nav._split(a)
        g.run_x = bytes(1 for _ in range(g.size))
        g.run_z = bytes(1 for _ in range(g.size))
        self.write([a, round(nav.pos(a)[1] - 40.0, 1)])
        F.apply(nav, self.dir.name)
        for dz in (-1, 0, 1):
            for dx in (-1, 0, 1):
                o = (lz + dz) * g.width + lx + dx
                self.assertEqual((g.run_x[o], g.run_z[o]), (0, 0))
        far = (lz + 2) * g.width + lx
        self.assertEqual((g.run_x[far], g.run_z[far]), (1, 1), 'only round the cell')
        b = next(n for n, _ in nav.neighbors(a)) if nav.neighbors(a) else None
        self.assertIsNone(b, 'no steep run up out of the new floor')

    def test_switch_off(self):
        a = self.a
        y = self.nav.pos(a)[1]
        self.write([a, round(y - 40.0, 1)])
        switches._values['mesh_floors'] = False
        try:
            self.assertEqual(F.apply(self.nav, self.dir.name), 0)
            self.assertEqual(self.nav.pos(a)[1], y)
        finally:
            switches._values['mesh_floors'] = True

    def test_cells_that_are_not_walkable_are_left(self):
        nav = self.nav
        g = nav.grids[0]
        o = next(i for i in range(g.size) if not g.walk[i])
        before = g.h[o]
        self.write([g.base + o, 7.0, 10 ** 9, 7.0])
        self.assertEqual(F.apply(nav, self.dir.name), 0)
        self.assertEqual(g.h[o], before)

    def test_no_file_or_a_broken_one_changes_nothing(self):
        y = self.nav.pos(self.a)[1]
        self.assertIsNone(F.load('morocco-market', self.dir.name))
        self.assertEqual(F.apply(self.nav, self.dir.name), 0)
        other = nav_of('morocco-market')
        self.write([self.a, 3.0], fmt=2)
        self.assertEqual(F.apply(other, self.dir.name), 0)
        unused = nav_of('morocco-market')
        self.write([self.a, 3.0], use=False)
        self.assertEqual(F.apply(unused, self.dir.name), 0, 'a list marked not to be used')
        self.assertEqual(unused.pos(self.a)[1], y)
        third = nav_of('morocco-market')
        with open(os.path.join(self.dir.name, 'morocco-market.floors.json'), 'w') as f:
            f.write('{"format": 1, "cells": [12')
        F._lists.clear()
        self.assertEqual(F.apply(third, self.dir.name), 0)
        self.assertEqual(third.pos(self.a)[1], y)


class MapGuards(unittest.TestCase):
    def test_rockslide_arch(self):
        nav, mesh = nav_of('morocco-rockslide'), load_mesh('morocco-rockslide')
        if nav is None or mesh is None or not F.load('morocco-rockslide'):
            self.skipTest('no Rockslide data')
        west, east = nav.node_at(1279.0, -27.0, 839.0), nav.node_at(1349.0, 11.0, 839.0)
        old = nav.find_path_nodes(west, east)
        self.assertTrue(old is None or max(nav.pos(n)[1] for n in old) > 40.0
                        or len(old) > 30, 'the grid alone goes over the top or round')
        self.assertGreater(F.apply(nav), 10)
        for a, b in ((west, east), (east, west)):
            path = nav.find_path_nodes(a, b)
            self.assertTrue(path and len(path) <= 12, 'straight under the arch')
            for p, q in zip(path, path[1:]):
                pp, pq = nav.pos(p), nav.pos(q)
                self.assertLessEqual(abs(pq[1] - pp[1]), NM.MAX_STEP * NM._SQRT2, (pp, pq))
                self.assertLess(pq[1], 30.0, 'under the arch, not on it')
                g = S.ground(mesh, pq[0], pq[1], pq[2])
                self.assertTrue(g is not None and abs(g - pq[1]) <= 2.0, (pq, g))
                self.assertIs(S.blocked(mesh, pp[0], pp[1], pp[2], pq[0], pq[2]), False, (pp, pq))
        top = nav.node_at(1319.0, 73.0, 819.0)
        self.assertNotEqual(nav.component(top), nav.component(west), 'the top of the arch is on its own')

    def test_thin_ice_ramp(self):
        # the ramp at the Mercenary spawn, x 814 to 874: its lower half (z 242 to 282) is
        # floor-change cells the grid keeps at -1 under a ramp surface of 6 to 23, and the two
        # grids meet at (844, 242) with a link the old heights made a 2.4 m ladder. Bots walked
        # through the ramp (Clayton: "the bots just clip through the ramp at merc spawn").
        nav, mesh = nav_of('poland-winter'), load_mesh('poland-winter')
        if nav is None or mesh is None or not F.load('poland-winter'):
            self.skipTest('no Thin Ice data')
        foot, top = nav.nearest_node(844.0, -1.0, 322.0), nav.nearest_node(844.0, 50.0, 162.0)
        inside = nav.node_at(844.0, -1.0, 262.0)
        self.assertLess(nav.pos(inside)[1], 2.0, 'the grid alone: under the ramp surface')
        self.assertGreater(mesh.ground_y(844.0, 262.0, 40.0, reach=1.0, depth=60.0), 10.0)
        self.assertGreaterEqual(F.apply(nav), 30)
        for a, b in ((foot, top), (top, foot)):
            path = nav.find_path_nodes(a, b)
            self.assertTrue(path and len(path) <= 20, 'straight up the ramp')
            for p, q in zip(path, path[1:]):
                pp, pq = nav.pos(p), nav.pos(q)
                self.assertLessEqual(abs(pq[1] - pp[1]), NM.MAX_STEP, (pp, pq))
                g = mesh.ground_y(pq[0], pq[2], pq[1] + 10.0, reach=3.0, depth=40.0)
                self.assertTrue(g is not None and abs(g - pq[1]) <= 3.0, ('on the ramp, not in it', pq, g))
        # the join of the two grids on the ramp is a level one now, not a ladder
        joins = [(b, dy, vert) for n in (nav.node_at(844.0, 23.0, 242.0),) for b, dy, vert in nav.links.get(n, ())]
        self.assertTrue(joins)
        for b, dy, vert in joins:
            self.assertFalse(vert)
            self.assertLess(abs(dy), 1.0)

    def test_thin_ice_stair_to_the_low_floor(self):
        # the SEAL side way down to the low floor the bomb lies on: a stair at x 1324 to 1334,
        # z 882 to 972, from the corridor at -29 up to the ground at 27. The grid keeps its 20
        # cells at -79, where the mesh has no floor at all, and joins the top to the ground with a
        # link the stored heights made a 10.6 m ladder (longer than any the runner climbs). The
        # only way to the bomb was through the Mercenary base, for both teams: 282 m from the
        # SEAL spawn, and no bomb was picked up on Thin Ice (cloud run-20261117-024009 on 4aff321).
        from runner import climb as C
        nav, mesh = nav_of('poland-winter'), load_mesh('poland-winter')
        if nav is None or mesh is None or not F.load('poland-winter'):
            self.skipTest('no Thin Ice data')
        stair = [nav.node_at(float(x), -79.0, float(z)) for x in (1324, 1334) for z in range(882, 973, 10)]
        self.assertEqual(sum(1 for n in stair if n is not None and nav.pos(n)[1] < -75.0), 20, 'the grid alone: all at -79')
        seal, bomb = nav.nearest_node(924.0, 38.0, 1622.0), nav.nearest_node(1164.0, -68.0, 472.0)
        old = nav.find_path_nodes(seal, bomb)
        self.assertGreater(nav.path_length([nav.pos(n) for n in old]), 2500.0, 'the fault: round by the Mercenary base')
        self.assertGreaterEqual(F.apply(nav), 55)
        for n in stair:
            x, y, z = nav.pos(n)
            g = mesh.ground_y(x, z, y + 10.0, reach=3.0, depth=40.0)
            self.assertTrue(g is not None and abs(g - y) <= 3.0, ('on the stair', (x, y, z), g))
        for a, b in ((seal, bomb), (bomb, seal)):
            path = nav.find_path_nodes(a, b)
            self.assertIsNotNone(path)
            self.assertLess(nav.path_length([nav.pos(n) for n in path]), 1700.0)
            self.assertGreaterEqual(len(set(stair).intersection(path)), 8, 'down the stair')
            for p, q in zip(path, path[1:]):
                self.assertLessEqual(abs(nav.pos(q)[1] - nav.pos(p)[1]), NM.MAX_STEP_STEEP, (nav.pos(p), nav.pos(q)))
        top = nav.node_at(1334.0, 27.0, 972.0)
        joins = [(b, dy, vert) for b, dy, vert in nav.links.get(top, ())]
        self.assertTrue(joins)
        for b, dy, vert in joins:
            self.assertFalse(vert, 'the join at the top is a level one, not a ladder')
            self.assertLess(abs(dy), 2.0)
        self.assertEqual(C.ladder(nav, *nav.pos(top)), [])

    def test_getaway_base_stair(self):
        # the stair in the Mercenary base along z = -553, from (-35, 3) up to the tent level at
        # (-105, 44). The upper floor's grid has the stair; the ground floor's grid has
        # floor-change cells at 0 under it (x -45 to -95). A bot at height 0 kept the floor
        # nearest its own height and walked in under the stair (cloud run-20261117-022503 on
        # edc7408: bots 01, 05 and 15, 256 watchdog notes within 6 m of (-100, -580), height -0.0).
        from runner import levels as L
        nav, mesh = nav_of('villa'), load_mesh('villa')
        if nav is None or mesh is None or not F.load('villa'):
            self.skipTest('no Getaway data')
        under = [nav.node_at(float(x), 0.0, float(z)) for x in range(-95, -44, 10) for z in (-563, -553, -543)]
        self.assertEqual(sum(1 for n in under if n is not None and nav.pos(n)[1] < 1.0), 18,
                         'the grid alone: at 0 under the stair')
        self.assertIsNotNone(L.floor_at(nav, -75.0, 0.0, -553.0), 'the fault: a floor at 0 under the stair')
        self.assertGreaterEqual(F.apply(nav), 18)
        for n in under:
            x, y, z = nav.pos(n)
            self.assertGreater(y, 8.0, 'on the stair')
            g = mesh.ground_y(x, z, y + 10.0, reach=3.0, depth=40.0)
            self.assertTrue(g is not None and abs(g - y) <= 3.0, ('on the stair, not under it', (x, y, z), g))
        # the step rule's floor from the foot goes up the stair, a step at a time, to the top
        y = 0.0
        for x in range(-36, -104, -2):
            h = L.floor_at(nav, float(x), y, -553.0)
            self.assertIsNotNone(h, 'a floor within a step at x %d from height %.1f' % (x, y))
            self.assertGreaterEqual(h, y - 3.0, 'never back down to the ground under the stair')
            y = h
        self.assertGreater(y, 40.0)
        foot, top = nav.nearest_node(-25.0, 0.0, -543.0), nav.nearest_node(-115.0, 44.0, -543.0)
        for a, b in ((foot, top), (top, foot)):
            path = nav.find_path_nodes(a, b)
            self.assertTrue(path and len(path) <= 14, 'straight up the stair')

    def test_links_of_other_cells_are_left(self):
        nav = nav_of('poland-winter')
        if nav is None or not F.load('poland-winter'):
            self.skipTest('no Thin Ice data')
        cells = {n for n, _ in F.load('poland-winter')}
        before = {a: list(v) for a, v in nav.links.items()}
        F.apply(nav)
        for a, v in nav.links.items():
            for old, new in zip(before[a], v):
                if a not in cells and old[0] not in cells:
                    self.assertEqual(old, new)

    def test_every_listed_height_is_a_floor_with_room_to_stand(self):
        for m in MAPS:
            nav, mesh, cells = nav_of(m), load_mesh(m), F.load(m)
            if nav is None or mesh is None or not cells:
                continue
            for node, y in cells:
                x, _, z = nav.pos(node)
                g = mesh.ground_y(x, z, y, reach=3.0, depth=8.0)
                self.assertTrue(g is not None and abs(g - y) <= 1.0, (m, x, y, z, g))
                self.assertIsNone(mesh.first_hit((x, y + 1.0, z), (x, y + 17.5, z)), (m, x, y, z))

    def test_spawns_keep_their_paths(self):
        for m in MAPS:
            nav = nav_of(m)
            if nav is None or not F.load(m):
                continue
            F.apply(nav)
            goals = [p for p in nav.points('DEM') if p['name'] in ('StartBomb', 'seal_tent', 'terrorist_tent')]
            for side in (0, 1):
                sp = nav.spawns('DEM', side=side, group=0)
                if not sp:
                    continue
                s = sp[0]
                for gl in goals:
                    self.assertTrue(nav.find_path((s['x'], s['y'], s['z']), (gl['x'], gl['y'], gl['z'])),
                                    '%s side %d to %s' % (m, side, gl['name']))


if __name__ == '__main__':
    unittest.main()
