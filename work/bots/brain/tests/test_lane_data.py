"""The stored lanes of each map hold against the map itself (brain/lane_data.py).

* every stored map passes lane_data.check(): both ends inside the base areas, every point on a
  walkable cell the collision mesh does not fill, every stretch clear of the mesh at knee and
  chest height, every stop point with room around it and out of clutter, any two lanes sharing
  less than 30 % of their length outside the bases, every stretch walked both ways on the nav
  as the bots have it (the runner's floors, slides, joins and links, then the mesh mask);
* each stored map has at least two lanes for both modes Clayton plays, and both teams walk
  the same lanes, in opposite directions;
* a lane that breaks a rule is reported (a point moved into a wall, an end moved out of its
  base, a lane stored twice, a stretch longer than the gap rule, a stretch up a slide);
* no stored stretch is longer than GAP_M (the builder wrote Siege with an 8.1 m stretch that
  its own check then refused);
* flank lanes (FTB124 part 11) are stored after the main lanes, load only when asked for, and run
  beside every main lane for less than FLANK_SHARE of their length;
* the check passes a cell beside a wall and a linked ladder, climb or step (FTB341);
* one set can be built alone (make_lanes --mode), the others kept as stored;
* a map without a file has no lanes (every map has one since Tripwire's on the rebuilt nav, so
  the test reads an empty data folder).
"""
import copy
import json
import os
import shutil
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
NAV = os.path.abspath(os.path.join(HERE, '..', '..', '..', 'nav'))
STORED = ('poppy-field', 'morocco-market', 'heroin-complex', 'villa', 'fort', 'dam', 'border-town',
          'soviet-base', 'morocco-rockslide', 'chile-neighborhood', 'poland-winter', 'water-rig')
NO_LANES = 'water-rig'           # read from an empty data folder: every map has a file now


@unittest.skipUnless(os.path.isdir(NAV), 'nav data not present')
class LaneDataTests(unittest.TestCase):
    def setUp(self):
        from brain import lane_data, lanes
        lane_data.forget()
        lanes.reset()

    def tearDown(self):
        from brain import lane_data
        lane_data.forget()

    def test_every_stored_map_passes_the_check(self):
        from brain import lane_data
        from brain.worldmap import load_map
        files = sorted(f[:-5] for f in os.listdir(lane_data.DATA_DIR) if f.endswith('.json'))
        self.assertEqual(sorted(STORED), files)
        for map_id in files:
            self.assertEqual(lane_data.check(map_id, load_map), [], map_id)

    def test_two_lanes_or_more_in_both_modes_and_the_same_for_both_teams(self):
        from brain import lanes
        from brain.interface import Team
        from brain.worldmap import load_map
        for map_id in STORED:
            for mode in ('SUPPRESSION', 'DEMOLITION'):
                m = load_map(map_id, mode)
                a = lanes.routes(m, Team.SEAL, Team.MERC)
                b = lanes.routes(m, Team.MERC, Team.SEAL)
                self.assertGreaterEqual(len(a), 2, '%s %s' % (map_id, mode))
                self.assertEqual(len(a), len(b))
                for r, back in zip(a, b):
                    self.assertEqual([(p.x, p.y) for p in r], [(p.x, p.y) for p in back[::-1]])
                base = {t: lanes._centroid(m.spawn_points(t)) for t in (Team.SEAL, Team.MERC)}
                for r in a:
                    self.assertLess(r[0].dist2d(base[Team.SEAL]), lanes.BASE_M)
                    self.assertLess(r[-1].dist2d(base[Team.MERC]), lanes.BASE_M)

    def test_lanes_share_less_than_thirty_percent_outside_the_bases(self):
        from brain import lane_data
        for map_id in STORED:
            for mode in ('SUP', 'DEM'):
                s = lane_data.load(map_id, mode)
                for i, a in enumerate(s['lanes']):
                    for j, b in enumerate(s['lanes']):
                        if i != j:
                            self.assertLess(lane_data.shared(a, b, s['seal'], s['terr']), 0.30,
                                            '%s %s lanes %d and %d' % (map_id, mode, i, j))

    def broken(self, change, map_id='morocco-market'):
        """check()'s faults for a map's file (Market Day's) after `change` worked on its data."""
        from brain import lane_data
        from brain.worldmap import load_map
        with open(os.path.join(lane_data.DATA_DIR, '%s.json' % map_id), encoding='utf-8') as fh:
            data = json.load(fh)
        data = copy.deepcopy(data)
        change(data['sets'][data['modes']['DEM']])
        folder = tempfile.mkdtemp()
        try:
            lane_data.write(data, folder)
            return lane_data.check(map_id, load_map, folder)
        finally:
            shutil.rmtree(folder, ignore_errors=True)

    def test_a_point_off_the_floor_is_reported(self):
        def change(s):
            p = s['lanes'][0]['points']
            k = len(p) // 2
            p[k] = [p[k][0] + 400.0, p[k][1] + 400.0, p[k][2], p[k][3]]
        faults = self.broken(change)
        self.assertTrue(any('not on a walkable cell' in f for f in faults), faults)

    def test_a_stretch_through_the_mesh_is_reported(self):
        def change(s):
            # two points of different lanes joined: the straight line crosses the market's walls
            a, b = s['lanes'][0]['points'], s['lanes'][1]['points']
            s['lanes'][0]['points'] = a[:len(a) // 2] + b[len(b) // 2:]
        faults = self.broken(change)
        self.assertTrue(any('gap' in f or 'mesh blocks' in f for f in faults), faults)

    def test_an_end_outside_its_base_is_reported(self):
        def change(s):
            s['lanes'][0]['points'] = s['lanes'][0]['points'][len(s['lanes'][0]['points']) // 2:]
        faults = self.broken(change)
        self.assertTrue(any('outside its base area' in f for f in faults), faults)

    def test_a_lane_stored_twice_is_reported(self):
        def change(s):
            s['lanes'].append(copy.deepcopy(s['lanes'][0]))
        faults = self.broken(change)
        self.assertTrue(any('shares' in f for f in faults), faults)

    def test_a_stretch_longer_than_the_gap_rule_is_reported(self):
        def change(s):
            p = s['lanes'][0]['points']
            k = len(p) // 2
            del p[k:k + 6]
        faults = self.broken(change)
        self.assertTrue(any('a gap of' in f for f in faults), faults)

    def test_a_stretch_up_a_slide_is_reported(self):
        # Rockslide, the slope under the arch: SEALs slide down it, nobody walks up it. The
        # check's nav carries the runner's slide list, so a lane over the slope is refused.
        from brain import lane_data
        from brain.worldmap import load_map
        gr = lane_data._Ground(load_map('morocco-rockslide', 'DEM'))
        steps = sorted(s for s in gr.nav._slide_steps if not gr.both_ways(*s))
        self.assertTrue(steps, 'no closed step on the slope')
        low, high = (gr.metres(n) for n in steps[len(steps) // 2])
        self.assertGreater(high[2], low[2])

        def change(s):
            p = s['lanes'][0]['points']
            k = len(p) // 2
            p[k:k] = [[round(v, 2) for v in low] + [0], [round(v, 2) for v in high] + [0]]
        faults = self.broken(change, 'morocco-rockslide')
        want = '(%.1f, %.1f) to (%.1f, %.1f) is not walked both ways' % (low[0], low[1], high[0], high[1])
        self.assertTrue(any(want in f for f in faults), faults)

    def test_the_checks_nav_is_the_bots_nav(self):
        # floors (Thin Ice: the Mercenary ramp and the SEAL side stair) and slides (Rockslide)
        from brain import lane_data
        from brain.worldmap import load_map
        self.assertGreater(lane_data._Ground(load_map('poland-winter', 'DEM')).nav._floors_applied, 0)
        self.assertGreater(lane_data._Ground(load_map('morocco-rockslide', 'DEM')).nav._slides_applied, 0)

    def test_no_stored_stretch_is_longer_than_the_gap_rule(self):
        import math
        from brain import lane_data
        for map_id in STORED:
            for mode in ('SUP', 'DEM'):
                for i, lane in enumerate(lane_data.load(map_id, mode)['lanes']):
                    gap = max(math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in zip(lane, lane[1:]))
                    self.assertLessEqual(gap, lane_data.GAP_M, '%s %s lane %d' % (map_id, mode, i))

    def test_flank_lanes_come_last_go_their_own_way_and_load_only_when_asked(self):
        # FTB124 part 11: the wide outer ways are stored after the main lanes, so the main lanes keep
        # their numbers with the switch off or on
        from brain import lane_data
        some = 0
        for map_id in STORED:
            for mode in ('SUP', 'DEM'):
                plain = lane_data.load(map_id, mode)
                full = lane_data.load(map_id, mode, flanks=True)
                self.assertEqual(set(plain['kinds']), {'main'})
                n = len(plain['lanes'])
                self.assertEqual(full['lanes'][:n], plain['lanes'])
                self.assertEqual(set(full['kinds'][n:]), {'flank'} if len(full['lanes']) > n else set())
                self.assertLessEqual(len(full["lanes"]) - n, lane_data.MAX_FLANKS + lane_data.MAX_RAISED)
                for a in full['lanes'][n:]:
                    some += 1
                    for b in full['lanes'][:n]:
                        self.assertLess(lane_data.shared(a, b, full['seal'], full['terr']), lane_data.FLANK_SHARE,
                                        '%s %s' % (map_id, mode))
        self.assertGreaterEqual(some, 8)

    def test_one_set_can_be_built_alone(self):
        # make_lanes --map M --mode X: only the set that serves X is built afresh
        from brain import lane_data
        from brain.worldmap import load_map
        d = tempfile.mkdtemp()
        try:
            shutil.copy(os.path.join(lane_data.DATA_DIR, 'dam.json'), d)
            with open(os.path.join(d, 'dam.json'), encoding='utf-8') as fh:
                old = json.load(fh)
            new = lane_data.rebuild_set('dam', 'TAR', load_map, data_dir=d)
            i = old['modes']['TAR']
            self.assertEqual(new['modes'], old['modes'])
            for k, s in enumerate(old['sets']):
                if k != i:
                    self.assertEqual(new['sets'][k], s)
            self.assertGreaterEqual(len(new['sets'][i]['lanes']), 2)
        finally:
            shutil.rmtree(d)

    def test_the_check_passes_what_the_body_walks(self):
        # FTB341: places the walker passes on both seeds that the check refused. A cell beside a
        # wall is not filled (the runner's cell_solid, not the 1 m world cells), and a ladder, a
        # climb or a step between two linked cells passes; a stretch through a wall still fails
        from brain import lane_data
        from brain.worldmap import load_map
        frosty = lane_data._Ground(load_map('soviet-base', 'DEM'))
        n = frosty.nav.nearest_node(1073.0, -0.1, 1198.0)
        self.assertFalse(frosty.filled(n))
        trip = lane_data._Ground(load_map('water-rig', 'DEM'))
        # the ladder: linked from (1673, 9.8, 1428); the stored stretch starts a cell before it
        foot, top = trip.nav.nearest_node(1673.0, 9.6, 1438.0), trip.nav.nearest_node(1673.0, 69.9, 1428.0)
        self.assertGreater(abs(trip.nav.pos(foot)[1] - trip.nav.pos(top)[1]), 50.0)
        self.assertFalse(trip.linked(foot, top))
        self.assertTrue(trip.clear(foot, top))
        self.assertTrue(trip.clear(top, foot))

    def test_a_map_without_a_file_has_no_lanes(self):
        from brain import lane_data, lanes
        from brain.interface import Team
        from brain.worldmap import load_map
        was, d = lane_data.DATA_DIR, tempfile.mkdtemp()
        try:
            lane_data.DATA_DIR = d
            lane_data.forget()
            lanes.reset()
            self.assertIsNone(lane_data.load(NO_LANES, 'SUP'))
            m = load_map(NO_LANES, 'SUPPRESSION')
            self.assertEqual(lanes.routes(m, Team.SEAL, Team.MERC), [])
            self.assertEqual(lanes.count(m, Team.MERC, Team.SEAL), 0)
        finally:
            lane_data.DATA_DIR = was
            lane_data.forget()
            lanes.reset()
            shutil.rmtree(d)


if __name__ == '__main__':
    unittest.main()
