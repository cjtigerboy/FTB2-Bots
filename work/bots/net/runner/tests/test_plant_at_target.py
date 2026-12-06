"""Guard: a carrier plants right at the base's crate structure, facing it (FTB179, switch
plant_at_target).

Clayton (2026-11-16): a player plants from any side of the crates, facing them, about a foot away
at most. Before, the reach rule let a carrier plant in the open up to 88 units (9 m) from the site
node, which the host accepts and no player can do.
* every Demolition map but Bad Habit has the structure at both bases, with stand points all round;
* each stand point is clear floor a body can walk to, with the structure's wall 5 to 10 units in
  front of the body's centre (mesh rays), and its face point is in the structure;
* the four plants of real players we have (Silent Canyon) lie within 8 units of a stand point;
* a carrier in the open does not plant, on a stand point it plants at once and its goal carries
  the point to face; two carriers arriving together take different points;
* switch off, and a map without the structure, keep the rules before.
"""
import json
import math
import os
import random
import unittest

from runner import bot_runner as R
from runner import levels as L
from runner import objectives as O
from runner import targets as T
from runner.sight import load_mesh
from brain import switches
from brain.personas import PERSONAS

import sys
sys.path.insert(0, str(R.BOTS.parent / 'nav'))
from navmap import NavMap  # noqa: E402

INDEX = os.path.join(str(R.BOTS.parent), 'nav', 'data', 'index.json')
MAPS = [m['map_id'] for m in json.load(open(INDEX))] if os.path.isfile(INDEX) else []
NO_STRUCTURE = {'heroin-complex'}        # Bad Habit: nothing of the kind within 3 m of either node
# plants of real players in the captures (Silent Canyon, both bases)
REAL_PLANTS = [(341.572, -17.004, 424.062), (322.489, -17.004, 425.885),
               (255.067, -8.965, -487.376), (270.046, -8.965, -489.562)]


def dem_maps():
    for mid in MAPS:
        nav = NavMap.load(mid)
        try:
            nav.points('DEM')
        except Exception:
            continue
        yield mid, nav


def carrier(nav, side_mask, seal=102):
    d = O.Demolition.for_bot(seal, side_mask, nav, PERSONAS['objective'], random.Random(5))
    d.role = 'carrier'
    d.on_bomb_state([(0, (0.0, 0.0, 0.0)), (1, O.GROUND), (2, 0), (3, 0)], 0.0, full=True)
    d.on_bomb_state([(1, O.CARRIED), (2, seal)], 0.0)
    return d


class Base(unittest.TestCase):
    def setUp(self):
        switches._values = dict(switches.DEFAULTS, site_reach=True, plant_at_target=True)

    def tearDown(self):
        switches._values = None


class StandPointTests(Base):
    def test_every_base_but_bad_habit_has_the_structure(self):
        seen = 0
        for mid, nav in dem_maps():
            sites = O.Sites.from_nav(nav)
            for side in sorted(sites.tents):
                if mid in NO_STRUCTURE:
                    self.assertNotIn(side, sites.at_target, (mid, side))
                    self.assertTrue(sites.spots.get(side), (mid, side, 'the rules before keep their spots'))
                    continue
                self.assertIn(side, sites.at_target, (mid, side))
                self.assertGreaterEqual(len(sites.spots[side]), 7, (mid, side))
                self.assertTrue(sites.source.startswith('at the target structure'), sites.source)
                seen += 1
        self.assertGreaterEqual(seen, 20)

    def test_structure_is_the_tent_with_its_crates(self):
        """The piece taken as the structure is about 80 by 40 units where it stands alone."""
        alone = 0
        for mid, nav in dem_maps():
            if mid in NO_STRUCTURE:
                continue
            mesh = load_mesh(mid)
            for name in ('seal_tent', 'terrorist_tent'):
                node = next((p['x'], p['y'], p['z']) for p in nav.points('DEM') if p['name'] == name)
                piece, _ = T.find_structure(nav, mesh, node)
                self.assertGreaterEqual(len(piece), T.MIN_CELLS, (mid, name))
                long_side, short_side = T._extent(piece)
                if long_side <= T.BOX_LONG and short_side <= T.BOX_SHORT:
                    alone += 1
                    self.assertGreaterEqual(long_side, 56.0, (mid, name))
                    self.assertGreaterEqual(short_side, 28.0, (mid, name))
        self.assertGreaterEqual(alone, 12)

    def test_stand_points_are_clear_floor_at_the_wall(self):
        checked = 0
        for mid, nav in dem_maps():
            if mid in NO_STRUCTURE:
                continue
            mesh = load_mesh(mid)
            sites = O.Sites.from_nav(nav)
            for side in sorted(sites.at_target):
                node = sites.tents[side]
                for p in sites.spots[side]:
                    where = (mid, side, tuple(round(v) for v in p))
                    self.assertTrue(nav.is_walkable(*p), where)
                    self.assertFalse(L.cluttered(mesh, p[0], p[1], p[2], nav), where)
                    self.assertLessEqual(abs(p[1] - node[1]), T.LEVEL, where)
                    if sites.start is not None:
                        self.assertTrue(nav.reachable(tuple(sites.start), tuple(p)), where)
                    face = sites.face_of(p)
                    self.assertIsNotNone(face, where)
                    self.assertTrue(L.mesh_blocked(mesh, face[0], p[1], face[1]), where + ('face in the structure',))
                    self.assertLessEqual(math.hypot(face[0] - p[0], face[1] - p[2]), 20.0, where)
                    wall = T._wall_dist(mesh, p, face)
                    self.assertIsNotNone(wall, where + ('a wall in front',))
                    self.assertLessEqual(wall, T.AT_WALL, where)
                    self.assertGreaterEqual(wall, 5.0, where + ('the body is not in the wall',))
                    checked += 1
                # all round: the points do not sit on one side only
                xs = [p[0] for p in sites.spots[side]]
                zs = [p[2] for p in sites.spots[side]]
                self.assertGreater(max(max(xs) - min(xs), max(zs) - min(zs)), 30.0, (mid, side))
        self.assertGreater(checked, 200)

    @unittest.skipUnless('poppy-field' in MAPS, 'Silent Canyon nav not present')
    def test_real_players_planted_where_the_stand_points_are(self):
        sites = O.Sites.from_nav(NavMap.load('poppy-field'))
        every = [p for side in sites.at_target for p in sites.spots[side]]
        for real in REAL_PLANTS:
            self.assertLessEqual(min(O.hdist(real, p) for p in every), 8.0, real)

    def test_found_once_per_map(self):
        mid, nav = next(dem_maps())
        mesh = load_mesh(mid)
        node = O.Sites.from_nav(nav).tents[0]
        a = T.target_spots(nav, mesh, node)
        nav.__dict__['_target_spots'][(round(node[0]), round(node[2]))] = a[:1]
        self.assertEqual(T.target_spots(nav, mesh, node), a[:1], 'kept on the nav, not worked out again')
        del nav.__dict__['_target_spots']


@unittest.skipUnless('poppy-field' in MAPS, 'Silent Canyon nav not present')
class CarrierTests(Base):
    def setUp(self):
        Base.setUp(self)
        self.nav = NavMap.load('poppy-field')

    def test_no_plant_from_the_open(self):
        d = carrier(self.nav, O.SEAL_MASK)             # SEALs plant at the MERC base
        base = 1 - d.side
        node = d.sites.tents[base]
        self.assertIsNone(d.sites.reach(base), 'no reach rule at a target site')
        self.assertEqual(d.sites.proven(base), [], 'and no plant places from the old logs')
        nearest = min(O.hdist(node, s) for s in d.sites.spots[base])
        asked = 0
        for dist in (40.0, 60.0, 80.0):                # inside the old reach, in the open
            for deg in range(0, 360, 30):
                p = (node[0] + dist * math.cos(math.radians(deg)), node[1], node[2] + dist * math.sin(math.radians(deg)))
                if min(O.hdist(p, s) for s in d.sites.spots[base]) <= O.TARGET_PLANT_RANGE + 1.0:
                    continue
                d.action, d.best = None, None
                for i in range(40):                    # 4 s standing there
                    g = d.goal(1.0 + i * 0.1, p)
                self.assertNotEqual(d.action, 'plant', (dist, deg))
                self.assertFalse(g.busy, (dist, deg))
                asked += 1
        self.assertGreater(asked, 20)
        self.assertGreater(nearest, 0.0)

    def test_plants_on_a_stand_point_facing_the_structure(self):
        for mask in (O.SEAL_MASK, O.MERC_MASK):
            d = carrier(self.nav, mask)
            base = 1 - d.side
            node = d.sites.tents[base]
            for spot in d.sites.spots[base]:
                d.action, d.best, d.near_pick = None, None, True
                d.spot = tuple(spot)
                g = d.goal(1.0, tuple(spot))
                self.assertEqual(d.action, 'plant', (base, spot))
                self.assertTrue(g.busy)
                self.assertEqual(g.face, d.sites.face_of(spot))
                # the face point is on the structure's side of the planter
                to_face = (g.face[0] - spot[0], g.face[1] - spot[2])
                self.assertLessEqual(math.hypot(*to_face), 20.0)
                self.assertLess(O.hdist((g.face[0], 0.0, g.face[1]), node), 110.0)
            self.assertTrue(any('units from its stand point at the target' in o.text
                                for o in d.outbox if o.kind == 'note'))

    def test_takes_a_point_on_the_side_it_comes_from(self):
        d = carrier(self.nav, O.SEAL_MASK)
        base = 1 - d.side
        node = d.sites.tents[base]
        spots = [tuple(s) for s in d.sites.spots[base]]
        far = (node[0] - 400.0, node[1], node[2])
        d.goal(1.0, far)
        self.assertFalse(d.near_pick, 'no pick from far out')
        me = (node[0] - 120.0, node[1], node[2])       # coming from the west
        d.goal(2.0, me)
        self.assertTrue(d.near_pick)
        three = sorted(spots, key=lambda s: O.hdist(me, s))[:3]
        self.assertIn(tuple(d.spot), three)
        first = tuple(d.spot)
        d.goal(3.0, (me[0] + 20.0, me[1], me[2] + 30.0))
        self.assertEqual(tuple(d.spot), first, 'the point is kept for this carry')
        d.new_round(10.0)
        self.assertFalse(d.near_pick, 'a new round picks again')

    def test_two_carriers_take_different_points(self):
        got = set()
        for seal in (102, 103, 104):
            d = carrier(self.nav, O.SEAL_MASK, seal)
            node = d.sites.tents[1 - d.side]
            d.goal(1.0, (node[0] - 120.0, node[1], node[2]))
            got.add(tuple(d.spot))
        self.assertEqual(len(got), 3)

    def test_walk_ends_on_the_stand_point(self):
        d = carrier(self.nav, O.SEAL_MASK)
        base = 1 - d.side
        d.goal(1.0, d.sites.start)
        from brain.interface import Team, Vec3
        got = d.brain_objectives(lambda x, y, z: Vec3(x / 10.0, z / 10.0, y / 10.0),
                                 lambda side: {0: Team.SEAL, 1: Team.MERC}.get(side, Team.NONE))
        site = [o for o in got if o.obj_id == 'site_%d' % base]
        self.assertTrue(site)
        self.assertLessEqual(site[0].radius, O.TARGET_ARRIVE_M + 1e-9)


class SnugTests(Base):
    """FTB212: the plant starts on the stand point; the defuser walks to the bomb's own place."""

    def setUp(self):
        Base.setUp(self)
        self.nav = NavMap.load('poppy-field')

    def off(self, spot, units):
        return (spot[0] + units, spot[1], spot[2])

    def test_the_plant_waits_for_the_stand_point(self):
        d = carrier(self.nav, O.SEAL_MASK)
        base = 1 - d.side
        spot = tuple(d.sites.spots[base][0])
        d.spot, d.near_pick = spot, True
        for i in range(15):                            # 1.5 s six units short, still walking in
            g = d.goal(1.0 + i * 0.1, self.off(spot, 6.0 - i * 0.2))
            self.assertNotEqual(d.action, 'plant', i)
            self.assertFalse(g.busy)
        g = d.goal(2.6, self.off(spot, 2.0))
        self.assertEqual(d.action, 'plant')
        self.assertTrue(g.busy)

    def test_a_carrier_that_gets_no_nearer_plants_where_it_stands(self):
        d = carrier(self.nav, O.SEAL_MASK)
        base = 1 - d.side
        spot = tuple(d.sites.spots[base][0])
        d.spot, d.near_pick = spot, True
        at = self.off(spot, 6.0)
        t = 1.0
        while t < 1.0 + O.STUCK_TIME - 0.05:
            d.goal(t, at)
            self.assertNotEqual(d.action, 'plant', t)
            t += 0.1
        d.goal(1.0 + O.STUCK_TIME + 0.1, at)
        self.assertEqual(d.action, 'plant')

    def test_switch_off_plants_a_step_short_as_before(self):
        switches._values = dict(switches.DEFAULTS, site_reach=True, plant_at_target=True, plant_snug=False)
        d = carrier(self.nav, O.SEAL_MASK)
        base = 1 - d.side
        spot = tuple(d.sites.spots[base][0])
        d.spot, d.near_pick = spot, True
        d.goal(1.0, self.off(spot, 6.0))
        self.assertEqual(d.action, 'plant')

    def defender(self):
        d = O.Demolition.for_bot(102, O.SEAL_MASK, self.nav, PERSONAS['objective'], random.Random(5))
        d.role = 'defend'
        bomb = tuple(d.sites.spots[d.side][0])         # planted at the defender's own base
        d.on_bomb_state([(0, bomb), (1, O.GROUND), (2, 0), (3, 0)], 0.0, full=True)
        d.on_bomb_state([(0, bomb), (1, O.PLANTED), (2, 1104)], 10.0)
        self.assertEqual(d.state, O.PLANTED)
        return d, bomb

    def test_the_defusers_walk_ends_at_the_bomb(self):
        from brain.interface import Team, Vec3
        d, bomb = self.defender()
        vec = lambda x, y, z: Vec3(x / 10.0, z / 10.0, y / 10.0)
        team = lambda side: {0: Team.SEAL, 1: Team.MERC}.get(side, Team.NONE)
        job = [o for o in d.brain_objectives(vec, team) if o.obj_id == 'planted'][0]
        self.assertLessEqual(job.radius, O.DEFUSE_AT_M + 1e-9)
        switches._values = dict(switches.DEFAULTS, plant_snug=False)
        job = [o for o in d.brain_objectives(vec, team) if o.obj_id == 'planted'][0]
        self.assertAlmostEqual(job.radius, O.DEFUSE_RANGE / 10.0)

    def test_no_defuse_from_where_a_fight_left_the_bot(self):
        d, bomb = self.defender()
        at = self.off(bomb, 15.0)                      # inside defuse range, 1.5 m from the bomb
        t = 10.5
        while t < 14.5:                                # four seconds fighting there
            g = d.act(t, at, None, interact=False, defusing=False)
            self.assertNotEqual(d.action, 'defuse', t)
            self.assertFalse(g.busy)
            t += 0.1
        d.act(t, at, None, interact=False, defusing=True)      # the brain turns to the bomb
        self.assertNotEqual(d.action, 'defuse', 'the wait starts now, not four seconds ago')
        g = d.act(t + 0.3, self.off(bomb, 6.0), None, interact=False, defusing=True)
        self.assertEqual(d.action, 'defuse', 'at the bomb')
        self.assertTrue(g.busy)

    def test_a_defuser_that_cannot_get_nearer_defuses_where_it_stands(self):
        d, bomb = self.defender()
        at = self.off(bomb, 15.0)
        t = 10.5
        while t < 10.5 + O.STUCK_TIME - 0.05:
            d.act(t, at, None, interact=False, defusing=True)
            self.assertNotEqual(d.action, 'defuse', t)
            t += 0.1
        d.act(10.5 + O.STUCK_TIME + 0.1, at, None, interact=False, defusing=True)
        self.assertEqual(d.action, 'defuse')

    def test_on_the_bomb_any_defender_defuses(self):
        d, bomb = self.defender()
        g = d.act(10.5, self.off(bomb, 5.0), None, interact=False, defusing=False)
        self.assertEqual(d.action, 'defuse')
        self.assertTrue(g.busy)

    def test_stand_points_are_a_body_from_the_wall(self):
        for mid in ('poppy-field', 'morocco-market'):
            nav = NavMap.load(mid)
            mesh = load_mesh(mid)
            sites = O.Sites.from_nav(nav)
            dists = []
            for side in sites.at_target:
                for spot in sites.spots[side]:
                    w = T._wall_dist(mesh, tuple(spot), sites.face_of(spot))
                    if w is not None:
                        dists.append(w)
            self.assertGreater(len(dists), 10, mid)
            dists.sort()
            self.assertGreaterEqual(dists[0], 5.0, (mid, 'never inside the wall'))
            self.assertLessEqual(dists[len(dists) // 2], T.STAND_SNUG + 0.6, (mid, dists))


class FallbackTests(unittest.TestCase):
    def tearDown(self):
        switches._values = None

    def test_switch_off_is_the_rules_before(self):
        switches._values = dict(switches.DEFAULTS, site_reach=True, plant_at_target=False)
        for mid, nav in dem_maps():
            sites = O.Sites.from_nav(nav)
            self.assertEqual(sites.at_target, set(), mid)
            self.assertEqual(sites.faces, {}, mid)
            self.assertFalse(sites.source.startswith('at the target structure'), mid)
            for side in sites.tents:
                self.assertEqual(sites.plant_range(side), O.PLANT_RANGE)

    @unittest.skipUnless('heroin-complex' in MAPS, 'Bad Habit nav not present')
    def test_bad_habit_keeps_the_rules_before(self):
        switches._values = dict(switches.DEFAULTS, site_reach=True, plant_at_target=True)
        nav = NavMap.load('heroin-complex')
        on = O.Sites.from_nav(nav)
        switches._values = dict(switches.DEFAULTS, site_reach=True, plant_at_target=False)
        off = O.Sites.from_nav(nav)
        self.assertEqual(on.at_target, set())
        self.assertEqual(on.spots, off.spots)
        d = carrier(nav, O.SEAL_MASK)
        self.assertIsNone(d.goal(1.0, d.sites.start).face)


if __name__ == '__main__':
    unittest.main()
