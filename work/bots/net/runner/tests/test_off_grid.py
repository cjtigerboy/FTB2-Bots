"""FTB172 guards: a bot on a spawn point off the nav grid stood on it until killed (cloud run on
4842364, Silent Canyon (126.7, -16.8, 568.9): 49 s, nine brain resets, no step taken). Every short
step landed in the same off-grid cell and the step rule refused it.

* from the team spawns off the grid on Silent Canyon and Bad Habit, a bot with any goal has
  moved 2 m within 4 s (the respawn pause included: from the on-grid cell beside the Bad Habit
  spawn a bot needs 3.3 s, from the off-grid spawn 3.1 s);
* every spawn of every mode: the first step is taken (FTB2_SPAWN_MAPS=map,map limits the maps;
  the full sweep runs in the cloud);
* a third brain reset at one place moves the bot onto the nearest walkable cell centre.
"""
import json
import math
import os
import types
import unittest

from runner import bot_runner as R
from runner import levels as L
from runner import maps as M
from runner.sight import load_mesh
from runner.tests import test_replay as T
from brain import switches

import sys
sys.path.insert(0, str(R.BOTS.parent / 'nav'))
from navmap import NavMap  # noqa: E402

OFF_GRID = (('poppy-field', (126.7, -16.8, 568.9)),
            ('heroin-complex', (193.4, 2.2, 567.9)),
            ('heroin-complex', (203.4, 0.0, 567.9)))
INDEX = os.path.join(str(R.BOTS.parent), 'nav', 'data', 'index.json')
MAPS = [m['map_id'] for m in json.load(open(INDEX))] if os.path.isfile(INDEX) else []
if os.environ.get('FTB2_SPAWN_MAPS'):
    MAPS = [m for m in MAPS if m in os.environ['FTB2_SPAWN_MAPS'].split(',')]


def bot_on(map_id, start, secs=8.0):
    """A HuntBot of the recorded match, on map_id, put on start with nobody else alive; walks
    secs of play on the simulated clock (the pause a bot draws at its spawn can be over 5 s:
    5.4 s on the Silent Canyon spawn with lanes on). Returns (bot, notes)."""
    bot, _ = T.run_replay(T.HUNT, until=100)
    if map_id != bot.map_nav_id:
        bot.mission_changed(None, M.MissionTable.load().find(map_id, 'DEMOLITION'), 'test')
    notes = []
    bot.link.note = notes.append
    for r in bot.remotes.values():
        r.life = 0
    bot.reset_t = -99.0
    bot.new_round('test')
    bot.pos = start
    t = bot.clock()
    for _ in range(int(secs * 100)):
        t += 0.01
        bot.clock = (lambda v: (lambda: v))(t)
        bot.walk(t)
    return bot, notes


@unittest.skipUnless(os.path.isfile(T.HUNT), 'live hunt log not present')
class OffGridSpawnTests(unittest.TestCase):
    def test_bot_leaves_each_off_grid_spawn(self):
        for map_id, start in OFF_GRID:
            nav = NavMap.load(map_id)
            self.assertIsNone(nav.node_at(*start), (map_id, start, 'the spawn is off the grid'))
            bot, notes = bot_on(map_id, start)
            self.assertEqual(bot.map_nav_id, map_id)
            moved = math.hypot(bot.pos[0] - start[0], bot.pos[2] - start[2])
            self.assertGreaterEqual(moved, 20.0, (map_id, start, moved, notes[-5:]))
            if bot.nav.node_at(*start) is None:      # FTB306 (fill_cells) can put the spawn's cell on the nav
                self.assertTrue(any(n.startswith('off the nav grid') for n in notes), (map_id, notes[-5:]))


class FirstStepSweep(unittest.TestCase):
    """Every spawn of every mode: off the grid, the nearest walkable cell centre is near and a
    step toward it is taken; on the grid, a step of 2 units is allowed in at least one of 8 ways."""

    def test_every_spawn_takes_a_first_step(self):
        stuck = []
        for mid in MAPS:
            mesh = load_mesh(mid)
            nav = NavMap.load(mid)
            L.mask_mesh_blocked(nav, mesh)
            for mode in list(nav._modes):
                for s in nav.spawns(mode):
                    x, y, z = s['x'], s['y'], s['z']
                    if nav.node_at(x, y, z) is None:
                        n = nav.nearest_node(x, y, z)
                        if n is None or math.hypot(nav.pos(n)[0] - x, nav.pos(n)[2] - z) > 30.0:
                            stuck.append((mid, mode, round(x, 1), round(z, 1), 'no cell near'))
                        continue
                    if not any(L.step_height(nav, x, y, z, x + 2.0 * math.cos(a * math.pi / 4),
                                             z + 2.0 * math.sin(a * math.pi / 4), mesh) is not None
                               for a in range(8)):
                        stuck.append((mid, mode, round(x, 1), round(z, 1), 'every step refused'))
        self.assertEqual(stuck, [])


class Stub:
    reset_here = R.HuntBot.reset_here

    def __init__(self, nav):
        self.nav = nav
        self.stats, self.notes = {}, []
        self.link = types.SimpleNamespace(note=self.notes.append)

    def stat(self, k, n=1):
        self.stats[k] = self.stats.get(k, 0) + n


class ResetHereTests(unittest.TestCase):
    def tearDown(self):
        switches._values = None

    def test_third_reset_at_one_place_moves_onto_a_cell(self):
        switches._values = dict(switches.DEFAULTS)
        b = Stub(NavMap.load('poppy-field'))
        start = (126.7, -16.8, 568.9)
        b.pos = start
        b.reset_here(0.0)
        b.reset_here(2.5)
        self.assertEqual(b.pos, start, 'twice is allowed')
        b.reset_here(5.0)
        self.assertNotEqual(b.pos, start)
        self.assertIsNotNone(b.nav.node_at(*b.pos))
        self.assertEqual(b.stats.get('reset_moved'), 1)

    def test_a_wedge_in_its_own_cell_moves_to_the_next_cell(self):
        """FTB266: Rockslide (825, 13, 885), sweep run-20261117-124309: the move went four times
        to the centre of the very cell the bot was wedged in (828.9, 13.1, 888.7)."""
        nav = NavMap.load('morocco-rockslide')
        for on in (True, False):
            switches._values = dict(switches.DEFAULTS, reset_elsewhere=on)
            b = Stub(nav)
            start = (825.0, 13.0, 885.0)
            for t in (0.0, 2.5, 5.0):
                b.pos = start
                b.reset_here(t)
            own = nav.pos(nav.nearest_node(*start))
            moved = math.hypot(b.pos[0] - own[0], b.pos[2] - own[2])
            if on:
                self.assertGreater(moved, 5.0, 'a cell other than its own')
                self.assertIsNotNone(nav.node_at(*b.pos))
            else:
                self.assertAlmostEqual(moved, 0.0, places=3)

    def test_resets_at_other_places_do_not_move(self):
        switches._values = dict(switches.DEFAULTS)
        b = Stub(NavMap.load('poppy-field'))
        for i in range(4):
            b.pos = (126.7 + 40.0 * i, -16.8, 568.9)
            b.reset_here(2.5 * i)
        self.assertNotIn('reset_moved', b.stats)


if __name__ == '__main__':
    unittest.main()
