"""FTB234 guards: a bot spawned in a room the nav has no cells for walks out (switch spawn_rooms).

Tripwire: two Mercenary spawns are in the oil-rig room at 55, 16 under the deck the nav has at
71 (the ground at 10 is under it). The body was refused every step (no cell at its height) and
stood at its spawn: on the sweep card of b470e99 up to 608 alive bot-seconds by 7 bots within
6 m of (-200, 1250). nav/data/rooms.json holds the room walked on the mesh and each cell's steps
to the nearest exit; rooms.exit_point and exit_step walk the body out, then the plan takes over.
"""
import json
import math
import os
import sys
import tempfile
import unittest

from runner import bot_runner as R  # noqa: F401  (puts work/bots on the path)
from runner import levels as L
from runner import rooms as RM
from runner import room_floor as RF
from brain import switches

NAV_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..', '..', '..', 'nav'))
for p in (NAV_DIR, os.path.join(NAV_DIR, 'tools')):
    if p not in sys.path:
        sys.path.insert(0, p)
try:
    import route_check as RC
    import build_rooms as BR
except Exception:
    RC = BR = None

NAMES = ('spawn_rooms', 'sweep_steps', 'wall_cuts', 'mesh_steps', 'mesh_floors', 'mesh_runs',
         'slide_ledges', 'link_climbs')
TRIPWIRE = 'water-rig'
SPAWNS = ((-176.6, 55.0, 1247.9), (-176.6, 55.0, 1277.9))   # the Mercenaries' two room spawns
SW_REACH = 5.0                                              # the body's radius
FAR_POINTS = ((183, 10, 1318), (-57, 10, 408), (973, -10, 1288), (1603, 8, 998))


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


_NAV = {}


def tripwire():
    """(nav, world, mesh, main two-way part) as the runner has them, once."""
    if RC is None:
        return None
    if 'nav' not in _NAV:
        try:
            nav, mesh, main = BR.runner_nav(TRIPWIRE)
            world = RC.BrainMap(nav, mode='DEM', vec3=RC.Vec3)
            _NAV['nav'] = (nav, world, mesh, main)
        except Exception:
            _NAV['nav'] = None
    return _NAV['nav']


def walk_out(nav, mesh, p, limit=800):
    """Follow exit_point / exit_step from p with the runner's step length. (place, steps)."""
    n = 0
    while n < limit:
        to = RM.exit_point(nav, p[0], p[1], p[2])
        if to is None:
            return p, n
        d = math.atan2(to[2] - p[2], to[0] - p[0])
        nx, nz = p[0] + math.cos(d) * 2.9, p[2] + math.sin(d) * 2.9
        ny = RM.exit_step(nav, p[0], p[1], p[2], to, nx, nz, mesh)
        if ny is None:
            return p, n
        p = (nx, ny, nz)
        n += 1
    return p, n


class Small(object):
    """A nav with no cells and a 3 x 1 room: exits on the east cell."""

    map_id = 'small'

    def __init__(self):
        self.grids = []

    def pos(self, n):
        return (20.0, 0.0, 1.25)


def small_data(tmp, switch_name=None):
    room = {"name": "test", "x_min": 0.0, "z_min": 0.0, "cell": 2.5, "ix0": 0, "iz0": 0, "width": 3, "rows": 1,
            "h": [0.0, 0.0, 0.0], "exits": [[2, 7]]}
    import array, base64, zlib
    room["out"] = base64.b64encode(zlib.compress(array.array("H", [2, 1, 0]).tobytes())).decode("ascii")
    path = os.path.join(tmp, "rooms.json")
    with open(path, "w") as f:
        json.dump({"format": 1, "maps": {"small": {"rooms": [room]}}}, f)
    return tmp


class RuleTests(unittest.TestCase):
    def setUp(self):
        RM._lists.clear()
        self.tmp = tempfile.mkdtemp()

    def tearDown(self):
        RM._lists.clear()
        switches._values['spawn_rooms'] = True

    def test_the_next_cell_is_the_one_nearer_the_exit_and_the_exit_cell_gives_the_nav_cell(self):
        d = small_data(self.tmp)
        nav = Small()
        self.assertEqual(RM.exit_point(nav, 1.25, 0.0, 1.25, d), (3.75, 0.0, 1.25))
        self.assertEqual(RM.exit_point(nav, 3.75, 0.0, 1.25, d), (6.25, 0.0, 1.25))
        self.assertEqual(RM.exit_point(nav, 6.25, 0.0, 1.25, d), (20.0, 0.0, 1.25))

    def test_not_in_the_room_another_floor_or_the_switch_off_gives_nothing(self):
        d = small_data(self.tmp)
        nav = Small()
        self.assertIsNone(RM.exit_point(nav, 30.0, 0.0, 1.25, d))
        self.assertIsNone(RM.exit_point(nav, 1.25, 40.0, 1.25, d))     # FTB290: from over FALL; under it the body comes back
        switches._values['spawn_rooms'] = False
        self.assertIsNone(RM.exit_point(nav, 1.25, 0.0, 1.25, d))

    def test_a_missing_or_broken_list_or_another_map_gives_nothing(self):
        nav = Small()
        self.assertIsNone(RM.exit_point(nav, 1.25, 0.0, 1.25, self.tmp))
        RM._lists.clear()
        with open(os.path.join(self.tmp, "rooms.json"), "w") as f:
            f.write("{broken")
        self.assertIsNone(RM.exit_point(nav, 1.25, 0.0, 1.25, self.tmp))
        RM._lists.clear()
        d = small_data(self.tmp)
        nav.map_id = 'other'
        self.assertIsNone(RM.exit_point(nav, 1.25, 0.0, 1.25, d))

    def test_a_step_closer_or_ending_by_the_next_cell_is_taken_one_away_or_off_the_room_is_not(self):
        d = small_data(self.tmp)
        nav = Small()
        nav.node_at = lambda x, y, z: None
        to = (3.75, 0.0, 1.25)
        self.assertIsNotNone(RM.exit_step(nav, 1.25, 0.0, 1.25, to, 2.5, 1.25, None, d))
        self.assertIsNotNone(RM.exit_step(nav, 2.5, 0.0, 1.25, to, 5.4, 1.25, None, d))    # passes it within a cell
        self.assertIsNone(RM.exit_step(nav, 3.0, 0.0, 1.25, to, 0.1, 1.25, None, d))       # away from it
        self.assertIsNone(RM.exit_step(nav, 3.75, 0.0, 1.25, (6.25, 0.0, 1.25), 6.25, 6.0, None, d))  # off the room


class TripwireRoom(unittest.TestCase):
    def setUp(self):
        self.t = tripwire()
        if self.t is None:
            self.skipTest('no Tripwire data')

    def test_the_fault_no_step_from_the_spawn_in_any_direction(self):
        nav, world, mesh, main = self.t
        for x, y, z in SPAWNS:
            n = nav.node_at(x, y, z)
            self.assertGreater(abs(nav.pos(n)[1] - y), 10.0, 'no cell at the room floor')
            for a in range(0, 360, 30):
                nx, nz = x + 2.9 * math.cos(math.radians(a)), z + 2.9 * math.sin(math.radians(a))
                self.assertIsNone(L.step_height(nav, x, y, z, nx, nz, mesh), (x, z, a))

    def test_from_both_spawns_the_body_walks_out_onto_the_main_nav(self):
        nav, world, mesh, main = self.t
        for p in SPAWNS:
            at, steps = walk_out(nav, mesh, p)
            self.assertLess(steps, 800, p)
            n = nav.node_at(*at)
            self.assertIsNotNone(n, at)
            self.assertIn(n, main, at)
            self.assertLessEqual(abs(nav.pos(n)[1] - at[1]), 3.5, at)

    def test_every_step_out_stays_on_the_room_floor(self):
        nav, world, mesh, main = self.t
        p = SPAWNS[0]
        for _ in range(500):
            to = RM.exit_point(nav, *p)
            if to is None:
                break
            d = math.atan2(to[2] - p[2], to[0] - p[0])
            nx, nz = p[0] + math.cos(d) * 2.9, p[2] + math.sin(d) * 2.9
            ny = RM.exit_step(nav, p[0], p[1], p[2], to, nx, nz, mesh)
            self.assertIsNotNone(ny, p)
            self.assertLessEqual(ny - p[1], L.SWEEP.STEP + 0.01, p)
            self.assertGreaterEqual(ny - p[1], -RF.DROP - 0.01, p)        # FTB290: down to a small fall
            # the body stays on a walked cell of the room or next to one (a ramp's or a
            # stairwell's edge, under the body's radius), and that cell's centre is on the floor
            room = RM.rooms(nav)[0]
            c = room.at(nx, ny, nz)
            if c is None:
                self.assertIsNotNone(RM.exit_point(nav, nx, ny, nz) is None and nav.node_at(nx, ny, nz), (nx, ny, nz))
                break                                 # out of the room, onto the nav
            cx, cz = room.centre(c[0], c[1])
            self.assertLessEqual(math.hypot(cx - nx, cz - nz), SW_REACH, (nx, ny, nz))
            g = mesh.ground_y(cx, cz, room.h[c[2]], reach=0.5, depth=1.5)
            self.assertIsNotNone(g, (cx, cz))
            p = (nx, ny, nz)

    def test_the_walker_gets_from_both_spawns_to_points_across_the_map(self):
        nav, world, mesh, main = self.t
        for s in SPAWNS:
            for b in FAR_POINTS:
                pb = nav.pos(nav.nearest_node(*b))
                w = RC.Walker(nav, world, s, 1)
                goal = RC.Vec3(pb[0] / RC.UNITS, pb[2] / RC.UNITS, pb[1] / RC.UNITS)
                t, ok = 0.0, False
                while t < 120.0 and not w.gave_up:
                    t += RC.DT
                    w.step(goal, t)
                    if math.hypot(w.pos[0] - pb[0], w.pos[2] - pb[2]) <= 40.0 and abs(w.pos[1] - pb[1]) <= 12.0:
                        ok = True
                        break
                self.assertTrue(ok, (s, b, w.pos))

    def test_with_the_switch_off_the_walker_stays_at_the_spawn(self):
        nav, world, mesh, main = self.t
        switches._values['spawn_rooms'] = False
        try:
            s, b = SPAWNS[0], FAR_POINTS[0]
            pb = nav.pos(nav.nearest_node(*b))
            w = RC.Walker(nav, world, s, 1)
            goal = RC.Vec3(pb[0] / RC.UNITS, pb[2] / RC.UNITS, pb[1] / RC.UNITS)
            t = 0.0
            while t < 20.0 and not w.gave_up:
                t += RC.DT
                w.step(goal, t)
            self.assertLess(math.hypot(w.pos[0] - s[0], w.pos[2] - s[2]), 15.0)
        finally:
            switches._values['spawn_rooms'] = True


class BotTests(unittest.TestCase):
    """The runner itself (HuntBot.integrate through room_exit), on the recorded match."""

    def test_the_bot_walks_out_of_the_room_from_both_spawns(self):
        from runner.tests import test_off_grid as OG
        if not os.path.isfile(OG.T.HUNT):
            self.skipTest('live hunt log not present')
        for start in SPAWNS:
            bot, notes = OG.bot_on(TRIPWIRE, start, secs=8.0)
            self.assertEqual(bot.map_nav_id, TRIPWIRE)
            moved = math.hypot(bot.pos[0] - start[0], bot.pos[2] - start[2])
            self.assertGreaterEqual(moved, 60.0, (start, bot.pos, notes[-5:]))
            self.assertTrue(any(n.startswith('in a room the nav does not have') for n in notes), notes[-5:])
            self.assertEqual(sum(1 for n in notes if n.startswith('in a room the nav does not have')), 1)


class DataTests(unittest.TestCase):
    def test_the_list_is_what_the_tool_makes(self):
        if BR is None:
            self.skipTest('no tool')
        with open(BR.PATH) as f:
            d = json.load(f)
        self.assertEqual(d['format'], 1)
        self.assertEqual(sorted(d['maps']), [TRIPWIRE])
        rooms = BR.build(TRIPWIRE, verbose=False)
        self.assertEqual(len(rooms), 1)
        for k in ('h', 'out', 'exits', 'ix0', 'iz0', 'width', 'rows'):
            self.assertEqual(rooms[0][k], d['maps'][TRIPWIRE]['rooms'][0][k], k)


if __name__ == '__main__':
    unittest.main()
