"""FTB284 (switch learned_cost): doubtful spots cost more to plan through, learned from many runs
(rig/learn_cells.py -> brain/data/learned/<map>.json) and in the match (fail-safe stages, reset
moves); nothing leaves the nav. FTB285 (switch wedge_out): a bot not moved from fail-safe stage 1
to stage 3 is moved out at stage 3 (cloud test rig, 6e26445 cards: Cutoff bot 08 40 s, Market Day
bot 10 55 s, freed only by the third reset's move)."""
import json
import os
import sys
import tempfile
import types
import unittest

from runner import bot_runner as R
from runner import learned_cost as LC
from brain import switches

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..', '..', '..', 'nav')))
from navmap import NavMap  # noqa: E402

RIG = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..', 'rig'))
sys.path.insert(0, RIG)
import learn_cells  # noqa: E402

MAP = 'poppy-field'


def fresh_nav():
    nav = NavMap.load(MAP)
    return nav


def path_cost(nav, nodes):
    total = 0.0
    for a, b in zip(nodes, nodes[1:]):
        total += dict(nav.neighbors(a)).get(b, 0.0)
    return total


class LearnedCostTests(unittest.TestCase):
    def setUp(self):
        switches._values = dict(switches.DEFAULTS, learned_cost=True)
        LC.FILE_W.clear(); LC.MATCH_W.clear(); LC.NAVS.clear()
        self.tmp = tempfile.mkdtemp()

    def tearDown(self):
        switches._values = None
        LC.FILE_W.clear(); LC.MATCH_W.clear(); LC.NAVS.clear()

    def a_path(self, nav):
        walk = [g.base + o for g in nav.grids for o in range(g.size) if g.walk[o]]
        for i in range(0, len(walk), 997):
            for j in range(len(walk) - 1, 0, -1301):
                p = nav.find_path_nodes(walk[i], walk[j])
                if p and len(p) > 40:
                    return p
        self.fail('no long path on the test map')

    def write(self, weights):
        with open(os.path.join(self.tmp, MAP + '.json'), 'w') as f:
            json.dump({"cell_u": 20.0, "runs": 3, "weights": weights}, f)

    def test_a_doubtful_step_costs_more_and_the_route_goes_round(self):
        nav = fresh_nav()
        base = self.a_path(nav)
        mid = base[len(base) // 2]
        x, _, z = nav.pos(mid)
        cx, cz = LC.cell(x, z)
        self.write({"%d,%d" % (cx + dx, cz + dz): 1.5 for dx in (-1, 0, 1) for dz in (-1, 0, 1)})
        plain = dict(nav.neighbors(base[len(base) // 2 - 1])).get(mid)
        LC.apply(nav, self.tmp)
        self.assertAlmostEqual(dict(nav.neighbors(base[len(base) // 2 - 1])).get(mid), plain * 1.5, places=6)
        again = nav.find_path_nodes(base[0], base[-1])
        self.assertIsNotNone(again, 'a doubtful spot never cuts a route')
        through = [n for n in again if LC.cell(nav.pos(n)[0], nav.pos(n)[2]) == (cx, cz)]
        self.assertTrue(not through or path_cost(nav, again) <= path_cost(nav, base) + 1e-6,
                        'it goes round, or through when that is still cheapest')
        self.assertTrue(nav.node_at(*nav.pos(mid)) is not None, 'the cell stays in the nav')

    def test_match_notes_reach_every_nav_and_reset_clears(self):
        a, b = fresh_nav(), fresh_nav()
        LC.apply(a, self.tmp); LC.apply(b, self.tmp)
        walk = next(g.base + o for g in a.grids for o in range(g.size) if g.walk[o])
        x, _, z = a.pos(walk)
        LC.note(a, x, z, LC.STAGE_W)
        LC.note(a, x, z, LC.RESET_W)
        self.assertAlmostEqual(b._lc_nodes.get(walk), 1.3, places=6)
        for _ in range(10):
            LC.note(a, x, z, LC.RESET_W)
        self.assertAlmostEqual(b._lc_nodes.get(walk), LC.MAX_W, places=6)
        LC.reset_match()
        self.assertNotIn(walk, b._lc_nodes)

    def test_lines_do_not_cut_across_a_doubtful_spot(self):
        nav = fresh_nav()
        LC.apply(nav, self.tmp)
        walk = [g.base + o for g in nav.grids for o in range(g.size) if g.walk[o]]
        pair = None
        for a in walk[::503]:
            ax, _, az = nav.pos(a)
            for b in walk[::211]:
                bx, _, bz = nav.pos(b)
                if 80 < abs(bx - ax) + abs(bz - az) < 160 and nav._walk_line(a, b):
                    pair = (a, b); break
            if pair:
                break
        self.assertIsNotNone(pair)
        a, b = pair
        (ax, _, az), (bx, _, bz) = nav.pos(a), nav.pos(b)
        LC.note(nav, (ax + bx) / 2.0, (az + bz) / 2.0, LC.RESET_W)
        self.assertFalse(nav._walk_line(a, b))

    def test_switch_off_changes_nothing(self):
        switches._values = dict(switches.DEFAULTS, learned_cost=False)
        nav = fresh_nav()
        LC.apply(nav, self.tmp)
        self.assertNotIn('neighbors', nav.__dict__)
        self.assertNotIn('_walk_line', nav.__dict__)


class LearnCellsTests(unittest.TestCase):
    def run_dir(self, root, name, cells, notes):
        d = os.path.join(root, name)
        os.makedirs(d)
        with open(os.path.join(d, 'stats.json'), 'w') as f:
            json.dump({"map": MAP, "cell_m": 2.0, "cells": cells}, f)
        with open(os.path.join(d, 'bot-01.notes.jsonl'), 'w') as f:
            for t in notes:
                f.write(json.dumps({"t": 1.0, "ev": "note", "text": t}) + "\n")
        return d

    def test_a_busy_cell_is_not_a_spot(self):
        root = tempfile.mkdtemp()
        runs = [self.run_dir(root, 'b%d' % i, {"45,45": [50, 6.0 if i < 2 else 0.0, 0.0, 0]}, []) for i in range(12)]
        self.assertNotIn("45,45", learn_cells.learn(runs)[MAP]["weights"], 'bad in 2 of 12 runs that went there')

    def test_only_repeats_are_doubtful(self):
        root = tempfile.mkdtemp()
        r1 = self.run_dir(root, 'r1', {"45,45": [10, 8.0, 0.0, 0], "10,10": [5, 9.0, 0.0, 0]},
                          ["watchdog 3 after 9.0 s at (305, 8, 305) goal (1, 1): goal unreachable, pick anew",
                           "watchdog 2 after 4.5 s at (505, 8, 505) goal (1, 1): another goal"])
        r2 = self.run_dir(root, 'r2', {"45,45": [10, 6.0, 0.0, 0]},
                          ["brain reset 3 times at (301, 8, 309): moved to the cell at (310.0, 8.0, 300.0)"])
        r3 = self.run_dir(root, 'r3', {"45,45": [10, 7.0, 0.0, 0]}, [])
        out = learn_cells.learn([r1, r2, r3])[MAP]
        self.assertEqual(out["runs"], 3)
        self.assertEqual(out["weights"].get("45,45"), 1.2, 'bad in 3 runs')
        self.assertEqual(out["weights"].get("15,15"), 1.1, 'a stage 3 and a reset move in two runs')
        self.assertNotIn("25,25", out["weights"], 'stage 2 is crowd noise')
        self.assertNotIn("10,10", out["weights"], 'one run is not a spot')


class Stub:
    watchdog = R.HuntBot.watchdog

    def __init__(self):
        self.pos = (0.0, 0.0, 0.0)
        self.stats, self.notes, self.moves = {}, [], []
        self.demo = types.SimpleNamespace(last_goal=types.SimpleNamespace(busy=False))
        self.link = types.SimpleNamespace(note=self.notes.append)
        self.brain = types.SimpleNamespace(state=types.SimpleNamespace(dest=None),
                                           nav=types.SimpleNamespace(clear=lambda: None),
                                           forget_destination=lambda unreachable=False: None)
        self.ident = types.SimpleNamespace(make_brain=lambda routes, cat: self.brain)
        self.routes = self.catalog = None
        self.reset_here = lambda now: self.moves.append((now, getattr(self, 'resets_at', None)))

    def stat(self, k, n=1):
        self.stats[k] = self.stats.get(k, 0) + n


class WedgeOutTests(unittest.TestCase):
    def tearDown(self):
        switches._values = None

    def run_bot(self, on=True, drift=0.0):
        switches._values = dict(switches.DEFAULTS, wedge_out=on, learned_cost=False)
        b = Stub()
        t = 0.0
        for i in range(120):                    # 12 s, not moving (or drifting a little)
            t += 0.1
            b.pos = (b.pos[0] + drift, 0.0, 0.0)
            b.watchdog(t)
        return b

    def test_wedged_bot_is_moved_out_at_stage_three(self):
        b = self.run_bot()
        self.assertIn('watchdog_3', b.stats)
        self.assertEqual(b.stats.get('wedge_out'), 1)
        self.assertEqual(len(b.moves), 1)
        self.assertEqual(b.moves[0][1][2], R.RESETS_HERE, 'the move comes on this reset, not the third')

    def test_switch_off_waits_as_before(self):
        b = self.run_bot(on=False)
        self.assertNotIn('wedge_out', b.stats)
        self.assertEqual(b.moves, [])



class MoveMainTests(unittest.TestCase):
    """FTB287 (switch move_main): a reset's move goes onto the nav's main part, never back to a
    cell it just tried (6e26445 Tripwire: 14 moves between the two cells of one pocket)."""
    def setUp(self):
        from runner.tests import test_plan_start as TP
        self.TP = TP
        switches._values = dict(switches.DEFAULTS, move_main=True, plan_start=True)

    def tearDown(self):
        switches._values = None

    def bot(self, x):
        b = types.SimpleNamespace(nav=self.TP.Nav(), pos=(x, 0.0, 5.0), notes=[], stats={})
        b.link = types.SimpleNamespace(note=b.notes.append)
        b.stat = lambda k, n=1: b.stats.__setitem__(k, b.stats.get(k, 0) + n)
        return b

    def test_out_of_a_pocket_onto_the_main_part(self):
        b = self.bot(36.0)                                  # in the pocket (cells 3 and 4)
        got = R.main_exit(b, 4, 100.0)
        self.assertIsNotNone(got)
        self.assertEqual(got[0], 1, 'the nearest cell of the main part')
        self.assertEqual(b.stats.get('move_main'), 1)

    def test_not_back_to_a_cell_just_tried(self):
        b = self.bot(16.0)                                  # on the main part, cell 1
        b.moves_tried = {1: 90.0}
        got = R.main_exit(b, 1, 100.0)
        self.assertEqual(got[0], 0)
        b.moves_tried = {1: 10.0}                           # long ago: forgotten
        self.assertIsNone(R.main_exit(b, 1, 100.0), 'a fresh main cell is kept as it was')

    def test_never_onto_another_level(self):
        b = self.bot(36.0)                                  # in the pocket; the main part is a deck 6 m up
        nav = b.nav
        nav.pos = lambda n: (n * 10.0 + 5.0, 0.0 if n in (3, 4) else 60.0, 5.0)
        self.assertIsNone(R.main_exit(b, 4, 100.0), 'no main cell on its level: the move stays as it was')
        nav.pos = lambda n: (n * 10.0 + 5.0, 0.0 if n in (3, 4) else 12.0, 5.0)
        self.assertEqual(R.main_exit(b, 4, 100.0)[0], 1, 'a climb up is fine')

    def test_switch_off_in_reset_here(self):
        switches._values = dict(switches.DEFAULTS, move_main=False)
        self.assertFalse(switches.on('move_main'))


if __name__ == '__main__':
    unittest.main()
