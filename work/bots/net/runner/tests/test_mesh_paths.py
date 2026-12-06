"""FTB151 guards (run-20261116-142331, Silent Canyon: fail-safe stage 1 at 4 a bot-minute).

* mesh_paths: the nav cells the collision mesh fills are taken out of the grid, so a path from
  either side of the wall at x = -170 (walkable on the grid, filled on the mesh; 22 stage 1s
  there) no longer crosses those cells; spawns and the bomb stay reachable; once per nav object;
* the fail-safe counts only a move the sticks would really push (over the dead zone) and not
  while a short yield is on.
"""
import types
import unittest

from runner import bot_runner as R
from runner import levels as L
from runner.sight import load_mesh
from brain import switches
from brain.interface import Vec3

try:
    import sys
    sys.path.insert(0, str(R.BOTS.parent / 'nav'))
    from navmap import NavMap
    NAV = NavMap.load('poppy-field')
    MESH = load_mesh('poppy-field')
except Exception:
    NAV = MESH = None


@unittest.skipIf(NAV is None or MESH is None, 'Silent Canyon nav or mesh not present')
class MeshPathTests(unittest.TestCase):
    def test_clutter_cells_out_of_paths(self):
        nav = NavMap.load('poppy-field')
        cells = []
        for g in nav.grids:
            for o in range(g.size):
                if g.walk[o]:
                    p = nav.pos(g.base + o)
                    if L.cell_solid(nav, MESH, g.base + o) and not L.on_stairs(nav, *p):
                        cells.append(p)
        self.assertGreater(len(cells), 50)              # FTB169: cells a body cannot be in (75 on Silent Canyon)
        n = L.mask_mesh_blocked(nav, MESH)
        self.assertGreater(n, len(cells) * 0.5)          # all but those beside spawns and objectives
        gone = [p for p in cells if nav.node_at(*p) is None]
        self.assertGreaterEqual(len(gone), n - 10)      # cells sharing a centre on two levels, key cells counted elsewhere
        self.assertEqual(L.mask_mesh_blocked(nav, MESH), n, 'once per nav object')
        a, b = gone[len(gone) // 2], gone[len(gone) // 3]
        path = nav.find_path((a[0] - 30.0, a[1], a[2]), (a[0] + 30.0, a[1], a[2]))
        for q in path or []:
            self.assertIsNotNone(nav.node_at(*q), 'a path runs only over cells still in the grid')

    def test_step_up_tested_at_the_target_floor(self):
        # Silent Canyon x = -170: the floor of the next cell, not the bot's height, decides
        nav = NavMap.load('poppy-field')
        y = nav.pos(nav.node_at(-171.0, -9.0, -35.0))[1]
        h = L.floor_at(nav, -169.0, y, -35.0)
        self.assertIsNotNone(h)
        blocked_at_floor = L.mesh_blocked(MESH, -169.0, h, -35.0)
        self.assertEqual(L.step_height(nav, -171.0, y, -35.0, -169.0, -35.0, MESH) is None, blocked_at_floor)

    def test_objectives_stay_reachable(self):
        nav = NavMap.load('poppy-field')
        L.mask_mesh_blocked(nav, MESH)
        bomb = next(p for p in nav.points('DEM') if p['name'] == 'StartBomb')
        for s in nav.spawns('DEM')[:6]:
            path = nav.find_path((s['x'], s['y'], s['z']), (bomb['x'], bomb['y'], bomb['z']))
            self.assertTrue(path, s)
            end = path[-1]
            self.assertLess(((end[0] - bomb['x']) ** 2 + (end[2] - bomb['z']) ** 2) ** 0.5, 15.0)


class WantsTests(unittest.TestCase):
    def stub(self, move, yield_until=-1.0):
        b = types.SimpleNamespace(last_intent=types.SimpleNamespace(move=move), yield_until=yield_until)
        return R.HuntBot.wants_to_move(b, 10.0)

    def test_drift_under_the_dead_zone_is_not_wanting(self):
        self.assertFalse(self.stub(Vec3(0.2, 0.1, 0.0)))
        self.assertTrue(self.stub(Vec3(1.0, 0.0, 0.0)))

    def test_short_yield_is_not_counted(self):
        self.assertFalse(self.stub(Vec3(1.0, 0.0, 0.0), yield_until=10.5))


if __name__ == '__main__':
    unittest.main()
