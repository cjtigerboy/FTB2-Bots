"""FTB327 learned_routes: lanes learned from the player's walks load after the stored lanes.
Player report, 2026-11-18: bots should learn new paths from the player."""
import json
import os
import tempfile
import unittest

from brain import lane_data as D


def lane(x0, kind=None):
    d = {'length': 10.0, 'points': [[x0, 0.0, 0.0, 1], [x0 + 5.0, 0.0, 0.0, 1]]}
    if kind:
        d['kind'] = kind
    return d


class PlayerLaneTests(unittest.TestCase):
    def setUp(self):
        D.forget()
        self.lanes, self.routes = tempfile.mkdtemp(), tempfile.mkdtemp()
        with open(os.path.join(self.lanes, 'm.json'), 'w') as f:
            json.dump({'map': 'm', 'modes': {'DEM': 0, 'SUP': 1},
                       'sets': [{'seal': [0, 0, 0], 'terr': [100, 0, 0], 'lanes': [lane(0), lane(10, 'flank')]},
                                {'seal': [0, 50, 0], 'terr': [100, 50, 0], 'lanes': [lane(0)]}]}, f)
        with open(os.path.join(self.routes, 'm.json'), 'w') as f:
            json.dump({'map': 'm', 'modes': {'DEM': 0},
                       'sets': {'0': {'seal': [0, 0, 0], 'terr': [100, 0, 0], 'lanes': [lane(20, 'player')]}}}, f)

    def tearDown(self):
        D.forget()

    def test_off_by_default(self):
        s = D.load('m', 'DEM', self.lanes, flanks=True, routes_dir=self.routes)
        self.assertEqual(s['kinds'], ['main', 'flank'])

    def test_player_lanes_come_last(self):
        s = D.load('m', 'DEM', self.lanes, flanks=True, player=True, routes_dir=self.routes)
        self.assertEqual(s['kinds'], ['main', 'flank', 'player'])
        self.assertEqual(s['lanes'][-1][0], (20.0, 0.0, 0.0, 1))
        s = D.load('m', 'DEM', self.lanes, player=True, routes_dir=self.routes)
        self.assertEqual(s['kinds'], ['main', 'player'], 'flank lanes off, the player lanes stay')

    def test_other_set_and_no_file(self):
        s = D.load('m', 'SUP', self.lanes, player=True, routes_dir=self.routes)
        self.assertEqual(s['kinds'], ['main'])
        s = D.load('m', 'DEM', self.lanes, player=True, routes_dir=tempfile.mkdtemp())
        self.assertEqual(s['kinds'], ['main'])

    def test_by_the_learned_files_own_modes(self):
        with open(os.path.join(self.lanes, 'm.json')) as f:
            d = json.load(f)
        d['modes'] = {'DEM': 1, 'SUP': 0}               # the lane file renumbered its sets
        d['sets'] = d['sets'][::-1]
        with open(os.path.join(self.lanes, 'm.json'), 'w') as f:
            json.dump(d, f)
        D.forget()
        self.assertEqual(D.load('m', 'DEM', self.lanes, player=True, routes_dir=self.routes)['kinds'], ['main', 'player'])
        self.assertEqual(D.load('m', 'SUP', self.lanes, player=True, routes_dir=self.routes)['kinds'], ['main'])

    def test_other_bases_load_nothing(self):
        with open(os.path.join(self.routes, 'm.json')) as f:
            d = json.load(f)
        d['sets']['0']['terr'] = [100, 40, 0]
        with open(os.path.join(self.routes, 'm.json'), 'w') as f:
            json.dump(d, f)
        D.forget()
        self.assertEqual(D.load('m', 'DEM', self.lanes, player=True, routes_dir=self.routes)['kinds'], ['main'])

    def test_stored_routes_pass_the_lane_rules(self):
        D.forget()
        for name in sorted(os.listdir(D.ROUTES_DIR)) if os.path.isdir(D.ROUTES_DIR) else ():
            with open(os.path.join(D.ROUTES_DIR, name)) as f:
                data = json.load(f)
            for i, s in data['sets'].items():
                for ln in s['lanes']:
                    self.assertEqual(ln['kind'], 'player')
                    self.assertGreaterEqual(ln['lives'], 2)
                    pts = ln['points']
                    self.assertTrue(all(D._d2(p, q) <= D.GAP_M for p, q in zip(pts, pts[1:])), name)


if __name__ == '__main__':
    unittest.main()
