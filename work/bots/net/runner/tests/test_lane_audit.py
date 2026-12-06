"""The lane scorer (rig/lane_audit.py) on a small run folder written the way the bots write
their notes, with a lane file made for the test (two lanes on flat ground):

    SEAL base (0, 0) ---- lane 0 straight east ------------------------- Mercenary base (200, 0)
                        \\--- lane 1 leaves it at x = 40: north to y = 60, east, back south --/

* a bot's alive seconds are shared out between its own base, the enemy base, each lane, the
  stretches lanes share and no lane; dead seconds and seconds before the map note do not count;
* traffic gives a shared stretch to the lane the bot came off, or goes onto next;
* a lane counts as used in a round with five seconds of the team on it; the last round is left
  out when there are others;
* the first bot past the middle of a lane gives the lane's time, per team and direction;
* time near the bot's own start counts spawn places away from the bases;
* round notes of several bots within 20 s are one round start; a map change starts a new block;
* a map without a lane file is named as such; the capture log is read when no notes file exists.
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

from rig import lane_audit as A  # noqa: E402

LANE0 = [[x, 0.0, 0.0, 1] for x in range(0, 201, 4)]
LANE1 = ([[x, 0.0, 0.0, 1] for x in range(0, 41, 4)] + [[40.0, y, 0.0, 1] for y in range(4, 61, 4)]
         + [[x, 60.0, 0.0, 1] for x in range(44, 201, 4)] + [[200.0, y, 0.0, 1] for y in range(56, -1, -4)])
LANES = {'map': 'test-yard', 'base_m': 30.0, 'modes': {'DEM': 0},
         'sets': [{'seal': [0.0, 0.0, 0.0], 'terr': [200.0, 0.0, 0.0],
                   'lanes': [{'length': 200.0, 'points': LANE0}, {'length': 320.0, 'points': LANE1}]}]}


class Run:
    """A run folder: notes per bot, written as the bots write them."""

    def __init__(self):
        self.dir = tempfile.mkdtemp()
        self.lanes = os.path.join(self.dir, 'lanes')
        os.makedirs(self.lanes)
        with open(os.path.join(self.lanes, 'test-yard.json'), 'w', encoding='utf-8') as fh:
            json.dump(LANES, fh)
        self.bots = {}

    def bot(self, num, team, name='notes', map_note='map: Test Yard Demolition (mission 1, test-yard DEM)'):
        lines = self.bots[num] = [name, [{'t': 0, 'ev': 'start', 'epoch': 1000.0, 'port': 1}]]
        self.say(num, 0.1, map_note)
        self.say(num, 0.2, "in the game lobby as 'x' (%s)" % team)
        return lines

    def say(self, num, t, text):
        self.bots[num][1].append({'t': t, 'ev': 'note', 'text': text})

    def walk(self, num, t0, points, alive='alive'):
        """One pos note a second along the given (x, y) points."""
        for k, (x, y) in enumerate(points):
            self.say(num, t0 + k, 'pos %.1f %.1f 0.0 hunt %s goal -' % (x, y, alive))

    def write(self):
        for num, (name, lines) in self.bots.items():
            ext = '.notes.jsonl' if name == 'notes' else '.jsonl'
            with open(os.path.join(self.dir, 'bot-%02d%s' % (num, ext)), 'w', encoding='utf-8') as fh:
                for e in lines:
                    fh.write(json.dumps(e) + '\n')
        return A.audit(self.dir, self.lanes)

    def close(self):
        shutil.rmtree(self.dir, ignore_errors=True)


class LaneAuditTests(unittest.TestCase):
    def setUp(self):
        self.run_ = Run()
        self.addCleanup(self.run_.close)
        self.addCleanup(A.lane_data().forget)

    def test_alive_time_is_shared_out_by_place(self):
        r = self.run_
        r.bot(1, 'SEALs')
        r.say(1, 1.0, 'spawned soldier 2 at (0.0, 0.0, 0.0), rusher with M4A1')
        # 10 s in the own base, 10 s where both lanes still run together, 10 s on lane 0 alone,
        # 10 s on no lane, 10 s in the enemy base, then 10 s dead on lane 0
        r.walk(1, 2.0, [(5.0, 0.0)] * 10)
        r.walk(1, 12.0, [(35.0, 2.0)] * 10)
        r.walk(1, 22.0, [(60.0, 0.0)] * 10)
        r.walk(1, 32.0, [(100.0, 30.0)] * 10)
        r.walk(1, 42.0, [(190.0, 0.0)] * 10)
        r.walk(1, 52.0, [(60.0, 0.0)] * 10, alive='dead')
        out = r.write()
        self.assertEqual(len(out), 1)
        s = out[0]['teams']['seal']
        self.assertEqual((out[0]['map'], out[0]['mode'], out[0]['lanes'], s['samples']), ('test-yard', 'DEM', 2, 50))
        self.assertAlmostEqual(s['own_base'], 0.2)
        self.assertAlmostEqual(s['enemy_base'], 0.2)
        self.assertEqual([round(v, 2) for v in s['on_lane']], [0.2, 0.0])
        self.assertAlmostEqual(s['shared'], 0.2)
        self.assertAlmostEqual(s['no_lane'], 0.2)
        self.assertAlmostEqual(out[0]['near_bases'], 0.4)
        self.assertEqual(out[0]['teams']['terr']['samples'], 0)

    def test_a_shared_stretch_counts_for_the_lane_the_bot_goes_onto_or_came_off(self):
        r = self.run_
        r.bot(1, 'SEALs')
        r.say(1, 1.0, 'spawned soldier 2 at (0.0, 0.0, 0.0), rusher with M4A1')
        r.walk(1, 2.0, [(35.0, 2.0)] * 4)            # shared, before any lane: waits for the next lane
        r.walk(1, 6.0, [(40.0, 50.0)] * 6)           # lane 1
        r.walk(1, 12.0, [(35.0, 2.0)] * 2)           # shared again: lane 1's
        r.bot(2, 'SEALs')
        r.walk(2, 2.0, [(80.0, 0.0)] * 4)            # lane 0
        s = r.write()[0]['teams']['seal']
        self.assertEqual([round(v, 3) for v in s['traffic']], [0.25, 0.75])

    def test_lanes_used_per_round_and_the_last_round_left_out(self):
        r = self.run_
        r.bot(1, 'Mercenaries')
        r.say(1, 1.0, 'spawned soldier 2 at (2000.0, 0.0, 0.0), rusher with AK47')
        r.walk(1, 2.0, [(120.0, 0.0)] * 6 + [(150.0, 60.0)] * 4)        # lane 0 used, lane 1 too short
        r.say(1, 100.0, 'round reset: respawned at (2000.0, 0.0, 0.0)')
        r.walk(1, 101.0, [(120.0, 0.0)] * 5 + [(150.0, 60.0)] * 5)      # both
        r.say(1, 200.0, 'new round (spawn reset of soldier 2)')
        r.walk(1, 201.0, [(120.0, 0.0)] * 3)                            # the cut-off last round
        out = r.write()[0]
        self.assertEqual(out['rounds'], 3)
        self.assertEqual(out['teams']['terr']['lanes_used'], [1, 2])

    def test_first_past_the_middle_by_team_and_direction(self):
        r = self.run_
        r.bot(1, 'SEALs')
        r.say(1, 1.0, 'spawned soldier 2 at (0.0, 0.0, 0.0), rusher with M4A1')
        r.walk(1, 2.0, [(40.0 + 5.0 * k, 0.0) for k in range(20)])       # east along lane 0: x = 100 at k = 12
        r.bot(2, 'Mercenaries')
        r.walk(2, 2.0, [(160.0 - 5.0 * k, 0.0) for k in range(8)])       # west along lane 0, stops at x = 125
        r.bot(3, 'Mercenaries')
        r.walk(3, 2.0, [(200.0, 40.0), (190.0, 60.0), (170.0, 60.0), (150.0, 60.0), (130.0, 60.0),
                        (110.0, 60.0), (90.0, 60.0), (70.0, 60.0)])       # lane 1 from its end: half at x = 100
        out = r.write()[0]
        seal = out['teams']['seal']['first_past_middle']
        terr = out['teams']['terr']['first_past_middle']
        self.assertEqual(seal[0], {'rounds': 1, 'median_s': 13.0})        # 2 + 12 s, round start at 1 s
        self.assertEqual(seal[1]['rounds'], 0)
        self.assertEqual(terr[0]['rounds'], 0)                           # never reached the middle
        self.assertEqual(terr[1], {'rounds': 1, 'median_s': 7.0})

    def test_time_near_the_bots_own_start_counts_spawns_away_from_the_base(self):
        r = self.run_
        r.bot(1, 'SEALs')
        r.say(1, 1.0, 'spawned soldier 2 at (500.0, 0.0, -400.0), rusher with M4A1')
        r.walk(1, 2.0, [(50.0, -40.0)] * 8 + [(50.0, 0.0)] * 2)          # a spawn place 64 m from the base
        s = r.write()[0]['teams']['seal']
        self.assertAlmostEqual(s['near_start'], 0.8)
        self.assertAlmostEqual(s['own_base'], 0.0)
        self.assertAlmostEqual(s['no_lane'], 0.8)

    def test_round_notes_of_several_bots_are_one_round_and_a_map_change_is_a_new_block(self):
        r = self.run_
        for num in (1, 2, 3):
            r.bot(num, 'SEALs')
            r.say(num, 1.0 + 4.0 * num, 'spawned soldier 2 at (0.0, 0.0, 0.0), rusher with M4A1')
            r.walk(num, 20.0, [(60.0, 0.0)] * 5)
            r.say(num, 90.0 + 3.0 * num, 'round reset: respawned at (0.0, 0.0, 0.0)')
            r.walk(num, 100.0, [(60.0, 0.0)] * 5)
            r.say(num, 300.0, 'map: Other Yard Suppression (mission 2, other-yard SUP) (lobby rotation)')
            r.walk(num, 310.0, [(60.0, 0.0)] * 5)
        out = r.write()
        self.assertEqual([(o['map'], o['mode'], o['rounds'], o['samples']) for o in out],
                         [('test-yard', 'DEM', 2, 30), ('other-yard', 'SUP', 0, 15)])
        self.assertEqual(out[1]['lanes'], 0)
        card = '\n'.join(A.card(out, 'run'))
        self.assertIn('no stored lanes for this map and mode', card)
        self.assertIn('traffic by lane 100 % / 0 %', card)

    def test_the_capture_log_is_read_when_there_is_no_notes_file(self):
        r = self.run_
        r.bot(1, 'SEALs', name='capture')
        r.say(1, 1.0, 'spawned soldier 2 at (0.0, 0.0, 0.0), rusher with M4A1')
        r.walk(1, 2.0, [(60.0, 0.0)] * 5)
        r.bots[1][1].insert(3, {'t': 1.5, 'ev': 'recv', 'hex': '00'})
        out = r.write()
        self.assertEqual(out[0]['teams']['seal']['samples'], 5)

    def test_a_folder_without_position_notes_says_so(self):
        r = self.run_
        r.bot(1, 'SEALs')
        self.assertEqual(r.write(), [])
        self.assertIn('no "map:" and "pos" notes', '\n'.join(A.card([], 'run')))


if __name__ == '__main__':
    unittest.main()
