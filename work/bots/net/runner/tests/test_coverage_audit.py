"""The map coverage scorer (rig/coverage_audit.py) on a small run folder written the way the
bots write their notes, over a made-up yard of ground (no map files needed):

    a flat yard 80 m east by 20 m north, in 5 m tiles; SEAL home at its west end, Mercs' east

* a bot's 1 Hz samples are joined by 1 m steps, so walking along a row visits every tile on it;
  samples further apart than 12 m (a respawn) are not joined;
* the visited share counts tiles and ground; a team's share counts only its own bots;
* unvisited tiles form dead zones, cut at 20 m squares, and the mostly unvisited 20 m squares
  join into dead regions; both name their place in game units (x10, the game's x and z);
* several run folders of one map and mode add up into one entry.
"""
import json
import os
import shutil
import sys
import tempfile
import unittest

NET = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if NET not in sys.path:
    sys.path.insert(0, NET)

from rig import coverage_audit as C  # noqa: E402

MAP_NOTE = 'map: Test Yard Demolition (mission 1, test-yard DEM)'


def yard(map_id, mode):
    tiles = {(i, j, 0): 25 for i in range(16) for j in range(4)}     # 80 x 20 m, full tiles
    return tiles, {'seal': (2.5, 10.0), 'terr': (77.5, 10.0)}, [[(x, 10.0, 0.0) for x in range(0, 81, 4)]]


class Run:
    def __init__(self):
        self.dir = tempfile.mkdtemp()
        self.bots, self.teams = {}, []

    def bot(self, num, team):
        self.bots[num] = [{'t': 0, 'ev': 'start', 'epoch': 1000.0, 'port': 1},
                          {'t': 0.1, 'ev': 'note', 'text': MAP_NOTE}]
        self.teams.append({'number': num, 'team': team})

    def walk(self, num, t0, points, alive='alive'):
        for k, (x, y) in enumerate(points):
            self.bots[num].append({'t': t0 + k, 'ev': 'note',
                                   'text': 'pos %.1f %.1f 0.0 hunt %s goal -' % (x, y, alive)})

    def write(self):
        for num, lines in self.bots.items():
            with open(os.path.join(self.dir, 'bot-%02d.notes.jsonl' % num), 'w', encoding='utf-8') as fh:
                for e in lines:
                    fh.write(json.dumps(e) + '\n')
        with open(os.path.join(self.dir, 'status.json'), 'w', encoding='utf-8') as fh:
            json.dump({'bots': self.teams}, fh)
        return self.dir

    def close(self):
        shutil.rmtree(self.dir, ignore_errors=True)


class CoverageAuditTests(unittest.TestCase):
    def run_(self):
        r = Run()
        self.addCleanup(r.close)
        return r

    def test_a_walk_along_a_row_visits_that_row(self):
        r = self.run_()
        r.bot(1, 'seal')
        r.walk(1, 1.0, [(1.0 + 2.0 * k, 2.0) for k in range(20)])        # x 1 to 39 along y 2, 2 m a second
        [res] = C.audit([r.write()], load=yard)
        self.assertEqual((res['map'], res['mode']), ('test-yard', 'DEM'))
        self.assertEqual(res['tiles'], 64)
        self.assertAlmostEqual(res['all']['visited'], 8 / 64.0)             # tiles 0..7 of row 0
        self.assertAlmostEqual(res['teams']['seal']['visited'], 8 / 64.0)
        self.assertEqual(res['teams']['terr']['visited'], 0.0)
        self.assertAlmostEqual(res['all']['bot_s'], 20.0, delta=1.0)
        # the rest of the yard is dead: the 20 m squares east of x 40 whole, and the west ones
        # three quarters unvisited
        big = res['regions'][0]
        self.assertEqual(big['span'], [0, 80, 0, 20])
        self.assertEqual(big['area_m2'], 1600 - 200)
        self.assertAlmostEqual(big['middle_game'][0], big['middle'][0] * 10, delta=10)
        self.assertTrue(all(z['span'][1] - z['span'][0] <= C.BLOCK_M for z in res['zones']))
        self.assertTrue(all(z['tiles'] >= C.MIN_ZONE_TILES for z in res['zones']))
        text = '\n'.join(C.card([res], 'test'))
        self.assertIn('visited 12 % of the tiles', text)
        self.assertIn('dead regions', text)

    def test_a_jump_is_not_walked_and_runs_add_up(self):
        a, b = self.run_(), self.run_()
        a.bot(1, 'seal')
        a.walk(1, 1.0, [(2.0, 2.0), (40.0, 2.0)])                           # 38 m in a second: a respawn
        b.bot(2, 'terr')
        b.walk(2, 1.0, [(78.0, 17.0 - k) for k in range(15)])                # the east column, Mercs
        res = C.audit([a.write(), b.write()], load=yard)
        self.assertEqual(len(res), 1)
        res = res[0]
        self.assertEqual(len(res['runs']), 2)
        self.assertAlmostEqual(res['teams']['seal']['visited'], 2 / 64.0)     # the two ends only
        self.assertAlmostEqual(res['teams']['terr']['visited'], 4 / 64.0)
        self.assertAlmostEqual(res['all']['visited'], 6 / 64.0)

    def test_dead_samples_do_not_count(self):
        r = self.run_()
        r.bot(1, 'seal')
        r.walk(1, 1.0, [(1.0 + 2.0 * k, 2.0) for k in range(20)], alive='dead')
        self.assertEqual(C.audit([r.write()], load=yard), [])


if __name__ == '__main__':
    unittest.main()
