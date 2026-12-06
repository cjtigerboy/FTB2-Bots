"""FTB290 guards: a body walking out of a spawn room stays on the walked floor (switch room_floor).

Tripwire, sweep card run-20261117-155446, bot 05: out of the oil-rig room (FTB234) and up the steep
face at x 148 to 160, z 1485 to 1516, the body stood at (148, 64, 1515) over a walked cell at about
48 (the height eased toward the next place where the mesh had no floor within a step). On no
walked cell and on no floor of the nav, it stood 32 s until the brain reset moved it.
"""
import math
import os
import random
import sys
import unittest

from runner import bot_runner as R  # noqa: F401  (puts work/bots on the path)
from runner import room_floor as RF
from runner import rooms as RM
from brain import switches

NAV_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..', '..', '..', 'nav'))
for p in (NAV_DIR, os.path.join(NAV_DIR, 'tools')):
    if p not in sys.path:
        sys.path.insert(0, p)
try:
    import build_rooms as BR
except Exception:
    BR = None

NAMES = ('room_floor', 'spawn_rooms', 'sweep_steps', 'wall_cuts', 'mesh_steps', 'mesh_floors',
         'mesh_runs', 'slide_ledges', 'link_climbs')
TRIPWIRE = 'water-rig'
CARD = (148.0, 64.0, 1515.0)                        # where bot 05 stood 32 s
SPAWNS = ((-176.6, 55.0, 1247.9), (-176.6, 55.0, 1277.9))


def setUpModule():
    setUpModule.was = {}
    for name in NAMES:
        switches.on(name)
        setUpModule.was[name] = switches._values.get(name, False)
        switches._values[name] = True
    RM._lists.clear()


def tearDownModule():
    switches._values.update(setUpModule.was)
    RM._lists.clear()


class Room(object):
    """A 5 x 1 lattice of 2.5-unit cells from x 0: heights 0, 2, None, 30, 4; cell 4 has no way out."""
    cell, width, rows = 2.5, 5, 1

    def __init__(self):
        self.h = [0.0, 2.0, None, 30.0, 4.0]
        self.out = [1, 0, 0, 2, RF.FAR]

    def key(self, x, z):
        return int(math.floor(x / self.cell)), int(math.floor(z / self.cell))

    def centre(self, lx, lz):
        return (lx + 0.5) * self.cell, (lz + 0.5) * self.cell


class NoNav(object):
    def node_at(self, x, y, z):
        return None


class RuleTests(unittest.TestCase):
    def test_the_cell_height_is_the_walked_cells_up_to_a_step_over_and_a_small_fall(self):
        rooms = [Room()]
        self.assertEqual(RF.cell_height(rooms, 1.0, 0.0, 1.0), 0.0)
        self.assertEqual(RF.cell_height(rooms, 4.0, 8.0, 1.0), 2.0)           # a step down
        self.assertEqual(RF.cell_height(rooms, 4.0, 15.0, 1.0), 2.0)          # a small fall (DROP)
        self.assertIsNone(RF.cell_height(rooms, 4.0, 20.0, 1.0))              # more than DROP down
        self.assertEqual(RF.cell_height(rooms, 4.0, 20.0, 1.0, RF.FALL), 2.0)  # off the walked floor
        self.assertIsNone(RF.cell_height(rooms, 6.0, 0.0, 1.0))               # not walked
        self.assertIsNone(RF.cell_height(rooms, 8.0, 0.0, 1.0))               # more than a step over
        self.assertIsNone(RF.cell_height(rooms, 11.0, 4.0, 1.0))              # no way out
        self.assertIsNone(RF.cell_height(rooms, 30.0, 0.0, 1.0))              # off the lattice

    def test_back_to_the_nearest_walked_cell_no_more_than_a_step_over(self):
        rooms = [Room()]
        self.assertEqual(RF.back_to_floor(NoNav(), rooms, 6.5, 10.0, 1.0), (3.75, 2.0, 1.25))
        self.assertEqual(RF.back_to_floor(NoNav(), rooms, 8.0, 40.0, 1.0), (8.75, 30.0, 1.25))
        self.assertIsNone(RF.back_to_floor(NoNav(), rooms, 1.0, 70.0, 1.0))   # another floor, over FALL

    def test_switch_off_gives_nothing(self):
        switches._values['room_floor'] = False
        try:
            self.assertIsNone(RF.cell_height([Room()], 1.0, 0.0, 1.0))
            self.assertIsNone(RF.back_to_floor(NoNav(), [Room()], 6.5, 10.0, 1.0))
        finally:
            switches._values['room_floor'] = True


_NAV = {}


def tripwire():
    if 'nav' not in _NAV:
        nav, mesh, main = BR.runner_nav(TRIPWIRE)
        nav.map_id = TRIPWIRE
        _NAV['nav'] = (nav, mesh, main)
    return _NAV['nav']


def on_main(nav, main, p):
    n = nav.node_at(*p)
    return n is not None and n in main and abs(nav.pos(n)[1] - p[1]) <= 3.5


def walk_out(nav, mesh, p, rng=None, limit=5000):
    """Follow exit_point / exit_step from p (headings and step lengths jittered by rng). (place, worst
    height off the walked cell under the body while not on the nav)."""
    room = RM.rooms(nav)[0]
    worst = 0.0
    for _ in range(limit):
        to = RM.exit_point(nav, p[0], p[1], p[2])
        if to is None:
            break
        d = math.atan2(to[2] - p[2], to[0] - p[0]) + (rng.gauss(0, 0.35) if rng else 0.0)
        s = rng.uniform(0.8, 2.9) if rng else 2.9
        nx, nz = p[0] + math.cos(d) * s, p[2] + math.sin(d) * s
        ny = RM.exit_step(nav, p[0], p[1], p[2], to, nx, nz, mesh)
        if ny is None:
            if rng is None:
                break
            continue
        p = (nx, ny, nz)
        lx, lz = room.key(nx, nz)
        h = room.h[lz * room.width + lx] if 0 <= lx < room.width and 0 <= lz < room.rows else None
        n = nav.node_at(*p)
        if h is not None and not (n is not None and abs(nav.pos(n)[1] - ny) <= 3.5):
            worst = max(worst, abs(ny - h))
    return p, worst


@unittest.skipIf(BR is None, 'nav tools not present')
class TripwireTests(unittest.TestCase):
    def test_the_fault_at_the_card_spot_no_way_on(self):
        nav, mesh, main = tripwire()
        switches._values['room_floor'] = False
        try:
            self.assertIsNone(RM.exit_point(nav, *CARD))
            self.assertFalse(on_main(nav, main, CARD))
        finally:
            switches._values['room_floor'] = True

    def test_from_the_card_spot_the_body_walks_out_onto_the_main_nav(self):
        nav, mesh, main = tripwire()
        p, _ = walk_out(nav, mesh, CARD)
        self.assertTrue(on_main(nav, main, p), p)

    def test_walks_from_both_spawns_get_out_and_keep_to_the_walked_floor(self):
        nav, mesh, main = tripwire()
        rng = random.Random('ftb290-room-floor')
        for i in range(10):
            s = SPAWNS[i % 2]
            p, worst = walk_out(nav, mesh, (s[0] + rng.uniform(-3, 3), s[1], s[2] + rng.uniform(-3, 3)), rng)
            self.assertTrue(on_main(nav, main, p), (i, p))
            self.assertLessEqual(worst, 8.5, i)


if __name__ == '__main__':
    unittest.main()
