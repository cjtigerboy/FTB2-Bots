"""The sim's bodies stand on the floor under them (brain/sim/navgrid.py).

The fault: NavGrid answered walkable() and height() from the nav node nearest in 3D to a point
asked with z = 0. On raised ground that is the low ground beside it: the step was refused and
the body stood still for the rest of the round (Silent Canyon's east trail, 6 m up).

* asked with z = 0, the height over a floor cell is that cell's height, on high ground too;
* every spawn point of Silent Canyon, Market Day and Bad Habit is put on a floor that has a
  way to the other team's spawn area (looking down a column must not take a roof nobody can
  leave for the floor: Market Day has one over a SEAL spawn point).
"""
import os
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
NAV = os.path.abspath(os.path.join(HERE, '..', '..', '..', 'nav'))


@unittest.skipUnless(os.path.isdir(NAV), 'nav data not present')
class SimFloorTests(unittest.TestCase):
    def test_height_is_the_floor_in_the_column(self):
        from brain.interface import Vec3
        from brain.sim.navgrid import NavGrid
        from brain.worldmap import load_map
        world = load_map('poppy-field', 'SUPPRESSION')
        grid = NavGrid(world)
        nav = world.nav
        g = nav.grids[0]
        high = checked = 0
        low = min(g.h[o] for o in range(g.size) if g.walk[o]) * 0.1
        for o in range(0, g.size, 7):
            if not grid._floor[0][o]:
                continue
            x, h, z = nav.pos(g.base + o)
            p = Vec3(x * 0.1, z * 0.1, 0.0)
            self.assertTrue(grid.walkable(p))
            self.assertAlmostEqual(grid.height(p), h * 0.1, places=3)
            checked += 1
            high += h * 0.1 - low > 4.0
        self.assertGreater(checked, 300)
        self.assertGreater(high, 20)                      # the trail and the ridges are in the sample

    def test_every_spawn_point_stands_on_a_floor_with_a_way_out(self):
        from brain.interface import Team, Vec3
        from brain.sim.navgrid import NavGrid
        from brain.worldmap import load_map
        for map_id in ('poppy-field', 'morocco-market', 'heroin-complex'):
            for mode in ('SUPPRESSION', 'DEMOLITION'):
                world = load_map(map_id, mode)
                grid = NavGrid(world)
                spawns = {t: world.spawn_points(t) for t in (Team.SEAL, Team.MERC)}
                for team, other in ((Team.SEAL, Team.MERC), (Team.MERC, Team.SEAL)):
                    goal = world.nearest_walkable(spawns[other][0])
                    for s in spawns[team]:
                        at = Vec3(s.x, s.y, 0.0)
                        what = '%s %s %s spawn (%.0f, %.0f)' % (map_id, mode, team.value, s.x, s.y)
                        self.assertTrue(grid.walkable(at), what)
                        body = Vec3(s.x, s.y, grid.height(at))
                        self.assertTrue(world.find_path(body, goal), what)


if __name__ == '__main__':
    unittest.main()
