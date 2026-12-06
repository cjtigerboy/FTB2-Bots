"""FTB213 guard: the planner's kept neighbour lists (switch fast_paths).

Cloud cards on 8d60248: Thin Ice 33 and Getaway 24 of 300 thirty-second windows held a bot tick
over 100 ms, each one long path search (3,400 cells on Thin Ice, the neighbour list of every
cell rebuilt from the grid).
* the paths are the same, node for node, with the switch on and off;
* a cell taken out of the grid during play (a learned bad cell) is gone from the lists at once;
* the table belongs to one nav object and stays under its size limit;
* a search over cells already seen builds no list again.
"""
import random
import sys
import unittest

from runner import bot_runner as R
from runner import levels as L
from runner.sight import load_mesh
from brain import switches

sys.path.insert(0, str(R.BOTS.parent / 'nav'))
from navmap import NavMap  # noqa: E402

MAP = 'poland-winter'      # Thin Ice


def masked_nav(fast):
    switches._values = dict(switches.DEFAULTS, fast_paths=fast)
    nav = NavMap.load(MAP)
    L.register_nav(nav)
    L.mask_mesh_blocked(nav, load_mesh(MAP))
    return nav


def pairs(nav, n, seed=3):
    rng = random.Random(seed)
    nodes = [nav.random_node(rng, min_clearance=1) for _ in range(n * 2)]
    return list(zip(nodes[::2], nodes[1::2]))


@unittest.skipUnless(load_mesh(MAP) is not None, 'no mesh for Thin Ice')
class FastPathTests(unittest.TestCase):
    def tearDown(self):
        switches._values = None

    def test_same_paths_on_and_off(self):
        slow = masked_nav(False)
        want = [slow.find_path_nodes(a, b) for a, b in pairs(slow, 25)]
        self.assertIsNone(getattr(slow.neighbors, '_kept', None), 'switch off: nothing kept')
        fast = masked_nav(True)
        for _ in range(2):                             # filling the table, then reading from it
            got = [fast.find_path_nodes(a, b) for a, b in pairs(fast, 25)]
            self.assertEqual(got, want)
        self.assertIsNotNone(getattr(fast.neighbors, '_kept', None))
        self.assertGreater(len(fast.neighbors._kept['lists']), 1000)
        self.assertGreater(sum(1 for p in want if p), 15)

    def test_a_cell_taken_out_is_gone_from_the_lists(self):
        nav = masked_nav(True)
        a, b = next((a, b) for a, b in pairs(nav, 25) if len(nav.find_path_nodes(a, b) or ()) > 30)
        path = nav.find_path_nodes(a, b)
        mid = path[len(path) // 2]
        self.assertTrue(any(mid in [m for m, _ in nav.neighbors(n)] for n in path))
        L._mask_node(nav, mid)                         # as a learned bad cell goes
        again = nav.find_path_nodes(a, b)
        self.assertTrue(again is None or mid not in again)
        for n in path:
            self.assertNotIn(mid, [m for m, _ in nav.neighbors(n)])

    def test_the_table_stays_under_its_limit(self):
        nav = masked_nav(True)
        old = L.NB_KEEP
        L.NB_KEEP = 500
        try:
            for a, b in pairs(nav, 10):
                nav.find_path_nodes(a, b)
                self.assertLessEqual(len(nav.neighbors._kept['lists']), 501)
        finally:
            L.NB_KEEP = old

    def test_one_table_per_nav(self):
        nav = masked_nav(True)
        a, b = pairs(nav, 1)[0]
        nav.find_path_nodes(a, b)
        first = nav.neighbors._kept
        base = nav.neighbors
        nav.neighbors = lambda node, use_ladders=True, allow_drops=True: base(node, use_ladders, allow_drops)   # a wrapper added later
        nav.find_path_nodes(a, b)
        self.assertIsNot(nav.neighbors._kept, first)
        self.assertFalse(first['on'])
        self.assertEqual(first['lists'], {})

    def test_the_second_search_builds_no_list(self):
        nav = masked_nav(True)
        base, calls = nav.neighbors, [0]

        def counted(node, use_ladders=True, allow_drops=True):
            calls[0] += 1
            return base(node, use_ladders, allow_drops)
        nav.neighbors = counted                        # under the table, which goes on at the first search
        ps = pairs(nav, 12)
        for a, b in ps:
            nav.find_path_nodes(a, b)
        first = calls[0]
        self.assertGreater(first, 1000)
        for a, b in ps:
            nav.find_path_nodes(a, b)
        self.assertEqual(calls[0], first)


if __name__ == '__main__':
    unittest.main()
