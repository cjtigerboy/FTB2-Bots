"""Situational roles on the maps (FTB127).

* Clayton's screenshot, 2026-11-16 13:14 (goon-96-stuck.png, Market Day Demolition, round clock
  02:44): "this is the last seal on my team and hes just stuck in the bomb site". Goon-96 was a
  sniper holding at his own tent as the last SEAL alive. With the roles on he is up within a
  second and plays the objective within five.
* The persona still shows: over ten minutes a camper spends more time as camper or defender
  than a rusher does, and both play at least three roles.
* single_grabber's guard (run 1's frozen bunch at the bomb on Silent Canyon) passes unchanged
  with the roles on.
"""
import random
import unittest

from brain.catalog import Catalog
from brain.identity import make_bot
from brain.interface import Team, Vec3
from brain.sim import roles_sim
from brain.tests import test_grab
from brain.tests.roles_rig import Rig, switched

try:
    from brain.worldmap import load_map
    MARKET = load_map('morocco-market', 'DEMOLITION')
    MARKS = roles_sim.demolition_marks(MARKET)
except Exception:          # nav data not present
    MARKET = MARKS = None

GOON = (697.0, 46.0, 1382.0)       # where he sat, game units (runner\tests\test_c1.py)
CLOCK = 2 * 60 + 44.0


@unittest.skipIf(MARKET is None, 'Market Day nav not present')
class GoonTest(unittest.TestCase):
    def last_seal(self, seed, enemy_carries):
        rig = Rig(world=MARKET, time_left=CLOCK + 8.0)
        tent, merc_tent, start = MARKS['A'][0], MARKS['B'][0], MARKS['O'][0]
        rig.sites = {Team.SEAL: tent, Team.MERC: merc_tent}
        rig.bomb['pos'] = start
        rig.pickups = False
        spot = MARKET.nearest_walkable(MARKET.from_game(GOON))
        goon = rig.add(Team.SEAL, spot, 'sniper', 'L96A1', seed=seed)
        mates = [rig.add(Team.SEAL, MARKET.random_point(random.Random(seed + k), near=start, radius=30.0), 'rusher')
                 for k in (1, 2)]
        mercs = [rig.add(Team.MERC, MARKET.random_point(random.Random(seed + k), near=merc_tent, radius=20.0),
                         'rusher') for k in (3, 4, 5)]
        if enemy_carries:
            rig.bomb.update(state='carried', carrier=mercs[0].id)
        rig.step(8.0, move=False)                       # everyone settled; the clock reads 02:44
        goon.brain._switch('hold')                      # the sniper's hold at his own base
        goon.brain.states['hold'].until = rig.t + 45.0
        goon.pos = spot
        rig.step(0.5, move=False)
        self.assertEqual(goon.brain.state.name, 'hold')
        for m in mates:
            rig.kill(m)
        return rig, goon, spot

    def test_last_seal_leaves_the_site_and_goes_for_the_bomb(self):
        with switched(situational_roles=True):
            for seed in (1, 2, 3):
                rig, goon, spot = self.last_seal(seed, enemy_carries=False)
                bomb = rig.bomb['pos']
                d0 = goon.pos.dist2d(bomb)
                rig.step(1.0)
                self.assertNotEqual(goon.brain.state.name, 'hold', 'seed %d' % seed)
                self.assertEqual(goon.role, 'carrier')
                rig.step(4.0)
                self.assertEqual(goon.task.note, 'grab')
                self.assertGreater(goon.pos.dist2d(spot), 8.0, 'seed %d: still at the site after 5 s' % seed)
                self.assertLess(goon.pos.dist2d(bomb), d0 - 5.0)
                self.assertTrue(any('last alive' in ln for ln in goon.lines), goon.lines)

    def test_last_seal_hunts_the_enemy_carrier(self):
        with switched(situational_roles=True):
            rig, goon, spot = self.last_seal(4, enemy_carries=True)
            rig.step(5.0)
            self.assertEqual(goon.role, 'rusher')
            self.assertNotEqual(goon.brain.state.name, 'hold')
            self.assertEqual(goon.task.note, 'stop carrier')
            self.assertGreater(goon.pos.dist2d(spot), 8.0)

    def test_with_the_switch_off_he_is_left_to_the_older_rule(self):
        with switched(situational_roles=False):
            rig, goon, spot = self.last_seal(1, enemy_carries=False)
            self.assertIsNone(goon.role)


class PersonaShowsTest(unittest.TestCase):
    def test_camper_sits_more_than_rusher_and_both_play_three_roles(self):
        cat = Catalog.load()
        rng = random.Random(5)
        kinds = ['camper', 'rusher', 'camper', 'rusher', 'objective', 'support']
        bots = [make_bot(rng, team, '%s%d' % (team.value, i), 0.45, kinds[i], cat, 'DAM_MP')
                for team in (Team.SEAL, Team.MERC) for i in range(6)]
        with switched(situational_roles=True):
            r = roles_sim.run('compound', 5, seconds=600.0, roles_on=True, bots=bots, keep=True)
        share = {}
        for p in r['world'].players:
            key = p.identity.persona.key
            if key not in ('camper', 'rusher'):
                continue
            t = p.brain.roles.time_in
            whole = sum(t.values())
            self.assertGreater(whole, 60.0)
            share.setdefault(key, []).append((t.get('camper', 0.0) + t.get('defender', 0.0)) / whole)
            self.assertGreaterEqual(len([x for x in t.values() if x > 1.0]), 3, '%s %s: %s' % (p.name, key, t))
        camper = sum(share['camper']) / len(share['camper'])
        rusher = sum(share['rusher']) / len(share['rusher'])
        self.assertGreater(camper, rusher + 0.1, share)
        self.assertEqual(r['camper_at_3_or_fewer_s'], 0.0)
        self.assertEqual(r['held_while_losing_s'], 0.0)


class GrabGuardWithRolesTest(test_grab.SingleGrabberTest):
    """FTB131's guard, unchanged, with the roles switched on."""

    def setUp(self):
        self.on = switched(situational_roles=True, lane_focus=False)   # FTB525: the guard's fixed deal (on: one tick of two at the hand-off)
        self.on.__enter__()

    def tearDown(self):
        self.on.__exit__()

    def test_switch_off_lets_everyone_grab(self):
        self.skipTest('covered in test_grab')


class ShutDoorTest(unittest.TestCase):
    """The nav points leftdoor1..5 (Frosty's Revenge, Thin Ice) sit at doors the collision mesh
    has shut: no role sends a bot to a post there."""

    def test_no_role_post_at_a_shut_door(self):
        from brain import roles
        for map_id, doors in (('soviet-base', 4), ('poland-winter', 5)):
            try:
                world = load_map(map_id, 'DEMOLITION')
            except Exception:
                self.skipTest('%s nav not present' % map_id)
            shut = roles.shut_points(world)
            self.assertEqual(len(shut), doors, map_id)
            with switched(situational_roles=True):
                rig = Rig(world=world)
                rig.sites = {t: world.spawn_points(t)[0] for t in (Team.SEAL, Team.MERC)}
                rig.bomb['pos'] = world.random_point(random.Random(1))
                rig.pickups = False
                bot = rig.add(Team.SEAL, world.spawn_points(Team.SEAL)[0], 'sniper', 'L96A1')
                rig.add(Team.SEAL, world.spawn_points(Team.SEAL)[-1], 'rusher')
                rig.add(Team.MERC, world.spawn_points(Team.MERC)[0], 'rusher')
                rig.step(1.0, move=False)
                mind = bot.brain.roles
                self.assertIsNotNone(mind.role)
                for door in shut:
                    for _ in range(40):
                        out = mind.hunt_options(bot.brain, [(1.0, 'post', door), (1.0, 'roam', door)])
                        for _, kind, pt in out:
                            if kind == 'post':
                                self.assertTrue(all(pt.dist2d(q) > roles.SHUT_M for q in shut), map_id)
                        self.assertTrue(any(kind == 'roam' for _, kind, _ in out), 'other options are kept')

    def test_maps_without_those_doors_are_left_alone(self):
        from brain import roles
        if MARKET is None:
            self.skipTest('Market Day nav not present')
        self.assertEqual(roles.shut_points(MARKET), [])


if __name__ == '__main__':
    unittest.main()
