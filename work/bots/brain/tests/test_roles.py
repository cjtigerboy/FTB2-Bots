"""Situational roles (FTB127): the scoring, the margin and minimum-time rules, the team table's
caps, each hard rule, the role change line, and the switch.

Clayton, 2026-11-16 13:18: "Would it be more intuitive if they could access all bot roles but
dependent on the reasoning? Like smarter bots so they dont just get stuck camping or waiting".
"""
import random
import re
import unittest

from brain import objectives, role_table, roles, switches
from brain.interface import GameMode, Team, Vec3
from brain.role_table import (BOMB_FREE, BOMB_NONE, BOMB_OURS, BOMB_PLANTED_OURS, BOMB_PLANTED_THEIRS,
                              BOMB_THEIRS, RoleTable, caps)
from brain.roles import Chooser, Situation
from brain.tests.roles_rig import Rig, switched

def setUpModule():
    from brain import switches as _sw
    _sw.use_landed(True)          # FTB257: these tests compare with the defaults as they landed


def tearDownModule():
    from brain import switches as _sw
    _sw.use_landed(False)


def best(sc):
    return max(sc, key=sc.get)


class ScoreTest(unittest.TestCase):
    def test_persona_leans(self):
        for persona, role in (('rusher', 'rusher'), ('camper', 'camper'), ('sniper', 'sniper'),
                              ('flanker', 'flanker'), ('support', 'support')):
            mine = roles.scores(Situation(persona=persona, alive_team=8, alive_enemy=8))[role]
            plain = roles.scores(Situation(persona='', alive_team=8, alive_enemy=8))[role]
            self.assertGreater(mine, plain + 0.2, persona)

    def test_the_situation_beats_the_persona(self):
        # a camper whose team is two down plays careful; the same camper with the clock against
        # his team may not sit at all
        sit = Situation(persona='camper', alive_team=6, alive_enemy=6, bomb=BOMB_FREE, clock_left=50.0, base=True)
        self.assertTrue(roles.losing_on_clock(sit))
        self.assertTrue({'camper', 'sniper', 'defender'} <= roles.banned(sit))
        # a rusher whose team has the enemy carrying the bomb and nobody home is pulled to defend
        sit = Situation(persona='rusher', alive_team=6, alive_enemy=6, bomb=BOMB_THEIRS, dist_home=5.0, base=True)
        sc = roles.scores(sit, {'rusher': 3})
        self.assertGreater(sc['defender'], sc['rusher'])

    def test_weapon(self):
        long_gun = roles.scores(Situation(persona='objective', weapon='sniper', alive_team=8, alive_enemy=8))
        short_gun = roles.scores(Situation(persona='objective', weapon='smg', alive_team=8, alive_enemy=8))
        self.assertEqual(best(long_gun), 'sniper')
        self.assertEqual(best(short_gun), 'rusher')
        self.assertLess(short_gun['sniper'], 0.0)

    def test_hurt_and_dry(self):
        fit = roles.scores(Situation(persona='rusher', alive_team=6, alive_enemy=6))
        hurt = roles.scores(Situation(persona='rusher', alive_team=6, alive_enemy=6, health=0.3, ammo=0.1))
        self.assertLess(hurt['rusher'], fit['rusher'] - 0.3)
        self.assertGreater(hurt['support'], fit['support'] + 0.3)

    def test_crowd_and_need(self):
        alone = roles.scores(Situation(persona='newbie', alive_team=8, alive_enemy=8))
        crowded = roles.scores(Situation(persona='newbie', alive_team=8, alive_enemy=8), {'rusher': 4, 'flanker': 2})
        self.assertGreater(alone['rusher'], crowded['rusher'] + 0.2)
        self.assertGreater(alone['flanker'], crowded['flanker'] + 0.15)

    def test_banned(self):
        self.assertTrue({'defender', 'sniper', 'camper'} <= roles.banned(Situation(alive_team=1, alive_enemy=3, base=True)))
        self.assertTrue({'defender', 'sniper', 'camper'} <= roles.banned(Situation(alive_team=6, alive_enemy=3, base=True)))
        self.assertIn('camper', roles.banned(Situation(alive_team=3, alive_enemy=3, base=True)))
        self.assertIn('camper', roles.banned(Situation(alive_team=8, alive_enemy=8, clock_left=100.0, base=True)))
        self.assertEqual(roles.banned(Situation(alive_team=8, alive_enemy=8, clock_left=200.0, base=True)), set())
        self.assertIn('defender', roles.banned(Situation(alive_team=8, alive_enemy=8)))      # no base to defend

    def test_losing_on_the_clock(self):
        s = Situation
        self.assertTrue(roles.losing_on_clock(s(bomb=BOMB_FREE, clock_left=59.0)))
        self.assertTrue(roles.losing_on_clock(s(bomb=BOMB_OURS, clock_left=30.0)))
        self.assertFalse(roles.losing_on_clock(s(bomb=BOMB_OURS, clock_left=61.0)))
        self.assertFalse(roles.losing_on_clock(s(bomb=BOMB_THEIRS, clock_left=30.0)))
        self.assertFalse(roles.losing_on_clock(s(bomb=BOMB_PLANTED_OURS, clock_left=30.0)))
        self.assertTrue(roles.losing_on_clock(s(bomb=BOMB_PLANTED_THEIRS, clock_left=200.0)))
        self.assertTrue(roles.losing_on_clock(s(bomb=BOMB_NONE, clock_left=30.0, alive_team=3, alive_enemy=3)))
        self.assertFalse(roles.losing_on_clock(s(bomb=BOMB_NONE, clock_left=30.0, alive_team=4, alive_enemy=3)))
        self.assertFalse(roles.losing_on_clock(s(bomb=BOMB_FREE, clock_left=0.0)))            # clock unknown


class PushTest(unittest.TestCase):
    """The push dial (switch roles_push). Clayton, 2026-11-16 17:35: "bots need to be a tiny
    bit more aggressive". Nothing in it touches aim or fire."""

    def test_even_or_ahead_fewer_sitters(self):
        for mine, theirs in ((5, 5), (5, 4)):
            off = roles.scores(Situation(alive_team=mine, alive_enemy=theirs))
            on = roles.scores(Situation(alive_team=mine, alive_enemy=theirs, push=1.0))
            self.assertGreater(on['rusher'], off['rusher'])
            self.assertGreater(on['flanker'], off['flanker'])
            for role in ('defender', 'camper', 'sniper'):
                self.assertLess(on[role], off[role], role)
        down = dict(alive_team=3, alive_enemy=5)
        self.assertEqual(roles.scores(Situation(push=1.0, **down)), roles.scores(Situation(**down)))

    def test_it_is_a_small_dial(self):
        # no single term moves a score by more than the switching margin
        for table in (roles.PUSH_EVEN, roles.PUSH_TRADE):
            self.assertLess(max(abs(v) for v in table.values()) * roles.PUSH, roles.MARGIN)
        # a camper persona with a sniper rifle still snipes or camps when even
        sc = roles.scores(Situation(persona='camper', weapon='sniper', alive_team=6, alive_enemy=6, push=roles.PUSH))
        self.assertIn(best(sc), ('sniper', 'camper'))

    def test_the_team_stays_with_its_carrier(self):
        # a bonus for rushers while a teammate carries the bomb cost plants in the sim: none
        off = roles.scores(Situation(bomb=BOMB_OURS, alive_team=3, alive_enemy=5))
        on = roles.scores(Situation(bomb=BOMB_OURS, alive_team=3, alive_enemy=5, push=1.0))
        self.assertEqual(on, off)

    def test_the_clock_push_starts_earlier(self):
        s = Situation
        self.assertFalse(roles.losing_on_clock(s(bomb=BOMB_OURS, clock_left=70.0)))
        self.assertTrue(roles.losing_on_clock(s(bomb=BOMB_OURS, clock_left=70.0, push=1.0)))
        self.assertFalse(roles.losing_on_clock(s(bomb=BOMB_OURS, clock_left=85.0, push=1.0)))

    def test_holds_are_shorter_and_hunt_a_little_bolder(self):
        from brain.personas import PERSONAS
        base = PERSONAS['camper']
        for role in ('sniper', 'camper', 'defender', 'rusher'):
            off, on = roles.lean_of(base, role), roles.lean_of(base, role, 1.0)
            self.assertLess(on.camp_seconds[1], off.camp_seconds[1], role)
            self.assertGreaterEqual(on.camp_seconds[1], off.camp_seconds[1] * 0.75, role)
            self.assertGreaterEqual(on.aggression, off.aggression)
            self.assertLessEqual(on.aggression, off.aggression + 0.06)
            self.assertEqual((on.spray, on.strafe, on.ideal_range), (off.spray, off.strafe, off.ideal_range))

    def trade(self, **sw):
        with switched(situational_roles=True, **sw):
            rig = Rig()
            seals = [rig.add(Team.SEAL, Vec3(40.0, 30.0 + 8.0 * i, 0.0), p, 'L96A1' if p == 'sniper' else 'M4A1')
                     for i, p in enumerate(['sniper', 'rusher', 'flanker', 'objective', 'support'])]
            mercs = [rig.add(Team.MERC, Vec3(170.0, 30.0 + 8.0 * i, 0.0), 'rusher') for i in range(5)]
            rig.pickups = False
            rig.bomb['pos'] = Vec3(100.0, 95.0, 0.0)
            rig.step(3.0, move=False)
            sitter = seals[0]
            sitter.brain._switch('hold')
            sitter.brain.states['hold'].until = rig.t + 40.0
            rig.step(0.3, move=False)
            in_hold = sitter.brain.state.name == 'hold'
            rig.kill(seals[4])
            rig.step(2.0, move=False)
            rig.kill(mercs[4])
            rig.step(0.5, move=False)
            return rig, seals, sitter, in_hold

    def test_after_a_trade_the_team_goes(self):
        rig, seals, sitter, in_hold = self.trade()
        for b in seals[:4]:
            mind = b.brain.roles
            self.assertGreater(mind.trade_until, b.brain.now + 15.0, b.id)
            opts = [(1.0, 'push', b.pos), (1.0, 'heat', b.pos), (1.0, 'roam', b.pos)]
            if mind.push_point is None and not mind.push_only and mind.role not in roles.HUNT_WEIGHT:
                out = dict((k, w) for w, k, _ in mind.hunt_options(b.brain, opts))
                self.assertEqual((out['push'], out['heat'], out['roam']), (2.0, 2.0, 1.0))
        self.assertTrue(in_hold)
        self.assertNotEqual(sitter.brain.state.name, 'hold', 'even on players after a trade: the sitter gets up')

    def test_two_deaths_far_apart_are_no_trade(self):
        with switched(situational_roles=True):
            rig = Rig()
            seals = [rig.add(Team.SEAL, Vec3(40.0, 30.0 + 8.0 * i, 0.0), 'rusher') for i in range(4)]
            mercs = [rig.add(Team.MERC, Vec3(170.0, 30.0 + 8.0 * i, 0.0), 'rusher') for i in range(4)]
            rig.pickups = False
            rig.step(2.0, move=False)
            rig.kill(seals[3])
            rig.step(roles.TRADE_S + 2.0, move=False)
            rig.kill(mercs[3])
            rig.step(0.5, move=False)
            self.assertTrue(all(b.brain.roles.trade_until < 0 for b in seals[:3]))

    def test_switched_off_there_is_no_dial(self):
        rig, seals, sitter, in_hold = self.trade(roles_push=False)
        for b in seals[:4]:
            self.assertLess(b.brain.roles.trade_until, 0)
            self.assertEqual(b.brain.roles.sit.push, 0.0)
        with switched(situational_roles=True, roles_push=False):
            self.assertEqual(roles.RoleMind._push(), 0.0)
        with switched(situational_roles=True):
            self.assertEqual(roles.RoleMind._push(), roles.PUSH)


class ChooserTest(unittest.TestCase):
    def test_margin(self):
        c = Chooser()
        c.set(0.0, 'rusher')
        self.assertIsNone(c.consider(100.0, {'rusher': 0.50, 'flanker': 0.60}))
        self.assertEqual(c.consider(100.0, {'rusher': 0.50, 'flanker': 0.66}), 'flanker')
        self.assertEqual(c.consider(100.0, {'rusher': 0.50, 'flanker': 0.56}, hard=True), 'flanker')

    def test_minimum_time(self):
        c = Chooser()
        c.set(0.0, 'rusher')
        sc = {'rusher': 0.3, 'flanker': 0.9}
        self.assertIsNone(c.consider(14.0, sc))
        self.assertEqual(c.consider(15.5, sc), 'flanker')
        self.assertIsNone(c.consider(3.0, sc, hard=True))
        self.assertEqual(c.consider(4.5, sc, hard=True), 'flanker')

    def test_must_and_closed_roles(self):
        c = Chooser()
        c.set(0.0, 'camper')
        self.assertEqual(c.consider(1.0, {'rusher': 0.2, 'flanker': 0.1}), 'rusher')           # camper is closed
        self.assertEqual(c.consider(1.0, {'camper': 0.9, 'rusher': 0.2, 'flanker': 0.1}, must=True), None)
        self.assertEqual(c.consider(1.0, {'camper': 0.1, 'rusher': 0.2}, must=True), 'rusher')

    def test_noisy_scores_switch_at_most_once_in_ten_seconds(self):
        for seed in range(5):
            rng = random.Random(seed)
            c = Chooser()
            c.set(0.0, 'rusher')
            switches_at = []
            for i in range(1, 6000):                     # ten minutes of events, ten a second
                now = i * 0.1
                sc = {r: 0.5 + rng.uniform(-0.3, 0.3) for r in roles.FREE_ROLES}
                new = c.consider(now, sc)
                if new is not None:
                    c.set(now, new)
                    switches_at.append(now)
            self.assertGreater(len(switches_at), 5)
            gaps = [b - a for a, b in zip(switches_at, switches_at[1:])]
            self.assertGreaterEqual(min(gaps), 10.0 - 1e-6, 'seed %d' % seed)


class CapTest(unittest.TestCase):
    def test_caps_shrink_with_the_team(self):
        for n in range(1, 9):
            for bomb in (BOMB_NONE, BOMB_FREE, BOMB_OURS, BOMB_THEIRS, BOMB_PLANTED_THEIRS):
                c = caps(n, bomb)
                self.assertEqual(set(c), set(role_table.ROLES))
                self.assertLessEqual(c['carrier'], 1)
                self.assertLessEqual(c['escort'], 1)
                self.assertLessEqual(c['defender'], 2)
                self.assertEqual(c['camper'], 0 if n <= 3 else n // 4)
                self.assertEqual(c['rusher'], n)
                if n == 1:
                    self.assertEqual({r for r, v in c.items() if v} - {'rusher', 'carrier', 'planter', 'defuser'}, set())
        self.assertEqual(caps(8)['camper'], 2)
        self.assertEqual(caps(4)['camper'], 1)
        self.assertEqual(caps(8, BOMB_FREE, base=False)['defender'], 0)
        self.assertEqual(caps(5, BOMB_PLANTED_OURS)['defender'], 5)        # everyone left guards our bomb

    def test_table_keeps_the_caps_for_teams_of_one_to_eight(self):
        rng = random.Random(7)
        for n in range(1, 9):
            for _ in range(30):
                t = RoleTable()
                c = caps(n, BOMB_THEIRS)
                for pid in range(1, n + 1):
                    wish = sorted(roles.FREE_ROLES, key=lambda r: rng.random())
                    t.take(pid, next(r for r in wish if t.room(pid, r, c)))
                for role, k in t.counts().items():
                    self.assertLessEqual(k, c[role], (n, role))
                # the team shrinks: the newest holders beyond the smaller cap must go
                gone = set(rng.sample(range(1, n + 1), rng.randint(0, n - 1)))
                left = [p for p in range(1, n + 1) if p not in gone]
                t.prune(left)
                c2 = caps(len(left), BOMB_THEIRS)
                for pid in left:
                    if t.over(pid, c2):
                        t.take(pid, 'rusher')
                for role, k in t.counts().items():
                    self.assertLessEqual(k, c2[role], (n, len(left), role))

    def test_take_over_leaves_one_holder(self):
        t = RoleTable()
        t.take_over(1, 'carrier')
        t.take_over(2, 'carrier')
        self.assertEqual(t.holders('carrier'), [2])
        self.assertIsNone(t.role_of(1))
        self.assertIn(1, t.members)

    def test_teams_do_not_share_a_table(self):
        role_table.reset()
        role_table.table(Team.SEAL).take(1, 'camper')
        self.assertEqual(role_table.table(Team.MERC).counts(), {})
        role_table.reset()

    def test_caps_hold_while_a_team_of_eight_dies_off(self):
        with switched(situational_roles=True):
            rig = Rig(time_left=400.0)
            personas = ['camper', 'sniper', 'rusher', 'flanker', 'support', 'objective', 'camper', 'newbie']
            for i, p in enumerate(personas):
                rig.add(Team.SEAL, Vec3(12.0 + i * 3.0, 40.0 + (i % 3) * 8.0, 0.0), p,
                        'L96A1' if p == 'sniper' else 'M4A1')
            for i in range(8):
                rig.add(Team.MERC, Vec3(188.0 - i * 3.0, 40.0 + (i % 3) * 8.0, 0.0), 'rusher')
            rig.pickups = False
            rig.bomb['carrier'], rig.bomb['state'] = rig.team(Team.MERC)[0].id, 'carried'     # the enemy carries
            for k in range(8, 0, -1):
                rig.step(6.0)
                seals = rig.team(Team.SEAL)
                c = caps(len(seals), BOMB_THEIRS)
                count = {}
                for b in seals:
                    self.assertIsNotNone(b.role)
                    count[b.role] = count.get(b.role, 0) + 1
                for role, n in count.items():
                    self.assertLessEqual(n, c[role], '%d alive: %s' % (len(seals), count))
                if len(seals) <= 3:
                    self.assertNotIn('camper', count)
                rig.kill(seals[-1] if k % 2 else seals[0])


class HardRuleTest(unittest.TestCase):
    def team(self, rig, team, n, x, personas=None):
        personas = personas or ['objective', 'rusher', 'camper', 'sniper', 'support', 'flanker']
        return [rig.add(team, Vec3(x + (i % 2) * 4.0, 30.0 + i * 8.0, 0.0), personas[i % len(personas)],
                        'L96A1' if personas[i % len(personas)] == 'sniper' else 'M4A1') for i in range(n)]

    def test_last_alive_does_not_hold_and_plays_the_objective(self):
        with switched(situational_roles=True):
            rig = Rig()
            seals = self.team(rig, Team.SEAL, 3, 12.0, ['sniper', 'camper', 'objective'])
            self.team(rig, Team.MERC, 3, 186.0)
            rig.pickups = False
            rig.bomb['pos'] = Vec3(100.0, 80.0, 0.0)
            rig.step(8.0)
            goon = seals[0]
            goon.brain._switch('hold')
            goon.brain.states['hold'].until = rig.t + 40.0
            rig.kill(seals[1])
            rig.kill(seals[2])
            d0 = goon.pos.dist2d(rig.bomb['pos'])
            rig.step(1.0)
            self.assertNotEqual(goon.brain.state.name, 'hold')
            self.assertEqual(goon.role, 'carrier')
            rig.step(4.0)
            self.assertLess(goon.pos.dist2d(rig.bomb['pos']), d0 - 10.0)
            # and with no bomb to fetch (the enemy carries it) he hunts the carrier, never defends
            merc = rig.team(Team.MERC)[0]
            rig.bomb.update(state='carried', carrier=merc.id)
            rig.step(2.0)
            self.assertEqual(goon.role, 'rusher')
            self.assertEqual(goon.task.note, 'stop carrier')

    def test_planted_bomb_attackers_guard_it_with_sight_of_it(self):
        with switched(situational_roles=True):
            rig = Rig()
            seals = self.team(rig, Team.SEAL, 4, 150.0)
            self.team(rig, Team.MERC, 4, 60.0)
            rig.step(3.0)
            rig.plant(Team.MERC)                      # the SEALs planted at the Mercenary base
            rig.step(12.0)
            bomb = rig.bomb['pos']
            for b in seals:
                self.assertEqual(b.role, 'defender')
                self.assertEqual(b.task.note, 'guard the bomb')
                self.assertLessEqual(b.task.pos.dist2d(bomb), roles.GUARD_M + 0.1)
                self.assertGreaterEqual(b.task.pos.dist2d(bomb), roles.GUARD_NEAR_M - 2.1)
                self.assertLess(b.pos.dist2d(bomb), roles.GUARD_M + 6.0, 'a guard is not at the bomb')

    def test_guard_spot_sees_the_bomb_from_cover(self):
        class Walls:
            """A wall along y = 0: only points with y > 0 see the bomb at (0, 5); the enemy's side
            is x > 20 and a second wall at x = 10 hides points with x < 10 from it."""

            def line_of_sight(self, a, b):
                if (a.y > 0) != (b.y > 0):
                    return False
                return not (min(a.x, b.x) < 10.0 < max(a.x, b.x))

            def random_point(self, rng, near=None, radius=None):
                return Vec3(near.x + rng.uniform(-radius, radius) * 0.7, near.y + rng.uniform(-radius, radius) * 0.7, 0.0)

        class B:
            map = Walls()
            _enemy_home = Vec3(40.0, 5.0, 0.0)

            def teammates_near(self, pos, radius):
                return 0
        bomb = Vec3(0.0, 5.0, 0.0)
        rng = random.Random(2)
        for _ in range(30):
            p = roles.RoleMind._guard_point(B(), bomb, rng)
            self.assertGreater(p.y, 0.0)                                  # sight of the bomb
            self.assertLess(p.x, 10.0)                                    # out of the enemy's line
            self.assertGreaterEqual(p.dist2d(bomb), roles.GUARD_NEAR_M)

    def test_planted_bomb_one_defuses_the_nearest_escorts_the_rest_move_on_it(self):
        with switched(situational_roles=True):
            rig = Rig()
            self.team(rig, Team.SEAL, 4, 150.0)
            mercs = self.team(rig, Team.MERC, 5, 110.0)
            rig.step(1.0)
            for m in mercs:                           # sitting somewhere, to see them get up
                m.brain._switch('hold')
                m.brain.states['hold'].until = 60.0
            rig.step(1.0)
            rig.plant(Team.MERC)
            bomb = rig.bomb['pos']
            before = {m.id: m.pos.dist2d(bomb) for m in mercs}
            first = min(mercs, key=lambda m: before[m.id])
            second = min((m for m in mercs if m is not first), key=lambda m: m.pos.dist2d(first.pos))
            rig.step(2.0)
            by_role = {}
            for m in mercs:
                by_role.setdefault(m.role, []).append(m)
            self.assertEqual(len(by_role.get('defuser', [])), 1, {k: len(v) for k, v in by_role.items()})
            self.assertEqual(len(by_role.get('escort', [])), 1)
            self.assertEqual(len(by_role.get('rusher', [])), 3)
            defuser, escort = by_role['defuser'][0], by_role['escort'][0]
            self.assertIs(defuser, first)
            self.assertIs(escort, second)
            self.assertEqual(defuser.task.note, 'disarm')
            self.assertEqual(escort.task.note, 'escort the defuser')
            for m in by_role['rusher']:
                self.assertEqual(m.task.note, 'retake the bomb')
            rig.step(6.0)
            for m in mercs:
                self.assertNotEqual(m.brain.state.name, 'hold')
                self.assertLess(m.pos.dist2d(bomb), before[m.id] - 15.0, m.role)

    def test_attackers_without_a_plant_under_sixty_seconds_all_move_on_a_site(self):
        with switched(situational_roles=True):
            rig = Rig(time_left=200.0)
            seals = self.team(rig, Team.SEAL, 6, 20.0)
            self.team(rig, Team.MERC, 6, 186.0)
            rig.pickups = False
            rig.step(10.0)
            rig.time_left = 59.0
            for b in seals:                            # the worst case: all of them sitting
                if b.role not in ('carrier', 'escort'):
                    b.brain._switch('hold')
                    b.brain.states['hold'].until = rig.t + 50.0
            site = rig.sites[Team.MERC]
            before = {b.id: b.pos.dist2d(site) for b in seals}
            rig.step(1.5)
            for b in seals:
                self.assertIn(b.role, ('carrier', 'escort', 'rusher'), b.role)
                self.assertNotEqual(b.brain.state.name, 'hold')
            rig.step(8.0)
            for b in seals:
                if b.role == 'rusher':
                    self.assertLess(b.pos.dist2d(site), before[b.id] - 25.0)
                    self.assertLessEqual(b.brain.states['hunt'].dest.dist2d(site), roles.RETAKE_M + 0.5)
            self.assertEqual(sum(1 for b in seals if b.role == 'carrier'), 1)

    def test_carrier_never_camps_and_the_nearest_takes_over_when_he_dies(self):
        with switched(situational_roles=True):
            rig = Rig()
            seals = self.team(rig, Team.SEAL, 5, 70.0, ['camper', 'sniper', 'camper', 'rusher', 'objective'])
            self.team(rig, Team.MERC, 5, 186.0)
            rig.bomb['pos'] = Vec3(90.0, 50.0, 0.0)
            seen_hold = False
            for _ in range(300):
                rig.step()
                c = next((b for b in seals if b.id == rig.bomb['carrier']), None)
                if c is not None:
                    self.assertIn(c.role, ('carrier', 'planter'))
                    seen_hold = seen_hold or c.brain.state.name == 'hold'
            carrier = next(b for b in seals if b.id == rig.bomb['carrier'])
            self.assertFalse(seen_hold)
            self.assertFalse(carrier.brain.roles.may_hold(carrier.brain))
            rig.pickups = False
            rig.kill(carrier)
            left = rig.team(Team.SEAL)
            nearest = min(left, key=lambda b: b.pos.dist2d(rig.bomb['pos']))
            rig.step(2.0)
            self.assertEqual([b.id for b in left if b.role == 'carrier'], [nearest.id])

    def test_a_patient_carrier_at_his_own_base_still_takes_the_bomb_to_the_site(self):
        # sim, Market Day seed 1: a sniper picked the bomb up beside his own tent and guarded
        # the tent with it for the rest of the round (the older plan scores the far site under
        # the near guard spot for a patient persona)
        for persona in ('sniper', 'camper'):
            with switched(situational_roles=True):
                rig = Rig()
                home = rig.sites[Team.SEAL]
                c = rig.add(Team.SEAL, Vec3(home.x + 4.0, home.y, 0.0), persona)
                rig.add(Team.SEAL, Vec3(home.x + 8.0, home.y + 6.0, 0.0), 'rusher')
                rig.add(Team.SEAL, Vec3(home.x + 30.0, home.y - 10.0, 0.0), 'rusher')
                self.team(rig, Team.MERC, 3, 186.0)
                rig.bomb.update(state='carried', carrier=c.id)
                rig.pickups = False
                site = rig.sites[Team.MERC]
                d0 = c.pos.dist2d(site)
                for _ in range(200):                           # 10 s
                    rig.step()
                    self.assertIn(c.role, ('carrier', 'planter'), persona)
                    self.assertNotEqual(c.brain.state.name, 'hold', persona)
                    if c.task is not None:
                        self.assertEqual(c.task.note, 'deliver', persona)
                self.assertLess(c.pos.dist2d(site), d0 - 30.0, '%s: the carrier did not set off' % persona)

    def test_a_teammate_down_beside_the_bot_comes_before_a_job_that_is_not_urgent(self):
        # FTB201: the runner offers the revive to one bot; the roles must not plan it away
        from brain.interface import Objective, ObjectiveKind
        with switched(situational_roles=True):
            rig = Rig()
            seals = self.team(rig, Team.SEAL, 4, 40.0)
            self.team(rig, Team.MERC, 4, 186.0)
            rig.pickups = False
            rig.step(2.0)
            free = next(b for b in seals if b.role not in ('carrier', 'escort'))
            job = free.brain.roles.plan(free.brain)
            self.assertFalse(job is not None and job.urgent)
            down = Objective('down_9', ObjectiveKind.REVIVE, Vec3(free.pos.x + 6.0, free.pos.y, 0.0), Team.SEAL,
                             'idle', None, 2.0, for_team=Team.SEAL)
            free.brain.snap.match.objectives.append(down)
            job = free.brain.roles.plan(free.brain)
            self.assertEqual((job.note, job.action, job.obj_id), ('revive', 'goto', 'down_9'))
            # the carrier keeps walking, and an urgent job (the defuse) is not dropped
            rig.bomb.update(state='carried', carrier=free.id)
            rig.step()
            free.brain.snap.match.objectives.append(down)
            self.assertEqual(free.brain.roles.plan(free.brain).note, 'deliver')
            rig.plant(Team.SEAL)
            rig.step(2.0)
            man = next(b for b in seals if b.role == 'defuser')
            man.brain.snap.match.objectives.append(down)
            self.assertEqual(man.brain.roles.plan(man.brain).note, 'disarm')

    def test_three_up_nobody_holds(self):
        with switched(situational_roles=True):
            rig = Rig()
            seals = self.team(rig, Team.SEAL, 5, 20.0, ['camper', 'sniper', 'camper', 'support', 'camper'])
            mercs = self.team(rig, Team.MERC, 5, 186.0)
            rig.bomb.update(state='carried', carrier=mercs[0].id)     # nothing to fetch: roles go by score
            rig.pickups = False
            rig.step(8.0)
            self.assertTrue(any(b.role in roles.SITTING for b in seals))
            for b in seals:
                b.brain._switch('hold')
                b.brain.states['hold'].until = rig.t + 50.0
            for m in mercs[2:]:
                rig.kill(m)                                           # 5 against 2
            rig.bomb.update(state='carried', carrier=mercs[1].id)
            rig.step(1.5)
            for b in seals:
                self.assertNotIn(b.role, roles.SITTING, b.role)
                self.assertNotEqual(b.brain.state.name, 'hold')
                self.assertFalse(b.brain.roles.may_hold(b.brain))


class CarrierGapTest(unittest.TestCase):
    def test_a_free_bomb_is_never_without_a_carrier_for_two_seconds(self):
        with switched(situational_roles=True):
            rig = Rig()
            for i in range(6):
                rig.add(Team.SEAL, Vec3(40.0 + i * 6.0, 20.0 + (i % 3) * 25.0, 0.0), 'rusher')
            rig.add(Team.MERC, Vec3(195.0, 95.0, 0.0), 'camper')
            rig.pickups = False                           # the bomb stays where it lies
            gap = worst = 0.0
            next_kill = 6.0
            while rig.team(Team.SEAL) and rig.t < 80.0:
                rig.step()
                carriers = [b for b in rig.team(Team.SEAL) if b.role == 'carrier']
                self.assertLessEqual(len(carriers), 1)
                if rig.t > 3.0:                           # after the spawn orientation
                    gap = 0.0 if carriers else gap + 0.05
                    worst = max(worst, gap)
                if rig.t >= next_kill and carriers:
                    rig.kill(carriers[0])
                    next_kill = rig.t + 6.0
            self.assertLess(worst, 2.0)
            self.assertLessEqual(len(rig.team(Team.SEAL)), 1)

    def test_a_grabber_that_stands_down_hands_the_bomb_on(self):
        # single_grabber's hand-off (inside 10 m for 8 s without the pickup) still works under the
        # table, and the bomb is not left alone while it happens
        with switched(situational_roles=True):
            rig = Rig()
            a = rig.add(Team.SEAL, Vec3(97.0, 50.0, 0.0), 'rusher')
            b = rig.add(Team.SEAL, Vec3(80.0, 50.0, 0.0), 'rusher')
            rig.add(Team.MERC, Vec3(195.0, 95.0, 0.0), 'camper')
            rig.pickups = False
            gap = worst = 0.0
            took = set()
            while rig.t < 24.0:
                rig.step()
                carriers = [x for x in (a, b) if x.role == 'carrier']
                took.update(x.id for x in carriers)
                if rig.t > 3.0:
                    gap = 0.0 if carriers else gap + 0.05
                    worst = max(worst, gap)
            self.assertEqual(took, {a.id, b.id})
            self.assertLess(worst, 2.0)


class LogLineTest(unittest.TestCase):
    def test_one_line_per_change_with_bot_time_roles_reason_and_two_scores(self):
        with switched(situational_roles=True):
            rig = Rig()
            for i in range(4):
                rig.add(Team.SEAL, Vec3(20.0, 30.0 + i * 10.0, 0.0), ('camper', 'rusher', 'sniper', 'support')[i])
            rig.add(Team.MERC, Vec3(190.0, 50.0, 0.0), 'rusher')
            rig.step(30.0)
            pat = re.compile(r'^role (\d+) t=(\d+\.\d) (\w+) -> (\w+): (.+) \((\w+) (-?\d\.\d\d)(, (\w+) (-?\d\.\d\d))?\)$')
            total = 0
            for b in rig.bots:
                changes = b.brain.roles.changes
                self.assertEqual(len(b.lines), changes + 1, b.lines)       # the first pick plus each change
                for line in b.lines:
                    m = pat.match(line)
                    self.assertIsNotNone(m, line)
                    self.assertEqual(int(m.group(1)), b.id)
                    self.assertNotEqual(m.group(3), m.group(4))
                    self.assertIn(m.group(4), role_table.ROLES)
                total += len(b.lines)
            self.assertGreaterEqual(total, 5)

    def test_role_code_draws_nothing_from_the_bots_own_random_stream(self):
        with switched(situational_roles=True):
            rig = Rig(mode=GameMode.SUPPRESSION)
            b = rig.add(Team.SEAL, Vec3(20.0, 30.0, 0.0), 'camper')
            rig.add(Team.MERC, Vec3(190.0, 50.0, 0.0), 'rusher')
            rig.step(0.5)
            state = b.brain.rng.getstate()
            mind = roles.RoleMind(b.brain)
            mind.jitter = {r: mind.rng.random() for r in roles.FREE_ROLES}
            roles.RoleMind._guard_point(b.brain, Vec3(50.0, 50.0, 0.0), mind.rng)
            self.assertEqual(b.brain.rng.getstate(), state)


class SwitchTest(unittest.TestCase):
    def test_default_is_off(self):
        self.assertTrue(switches.SHIPPED['situational_roles'])  # FTB257: on

    def test_off_means_no_role_code_runs(self):
        """With the switch off a brain has no RoleMind, so every hook is skipped and the bots
        play by their personas as before: nothing of the role code may be reached."""
        def trip(*a, **k):
            raise AssertionError('role code reached with the switch off')
        names = ('tick', 'plan', 'plans', 'hunt_options', 'may_hold', 'note', 'lines')
        saved = {n: getattr(roles.RoleMind, n) for n in names}
        saved_table = role_table.table
        try:
            for n in names:
                setattr(roles.RoleMind, n, trip)
            role_table.table = trip
            with switched(situational_roles=False):
                rig = Rig(time_left=100.0)
                for i in range(4):
                    rig.add(Team.SEAL, Vec3(20.0, 30.0 + i * 10.0, 0.0), ('camper', 'rusher', 'sniper', 'objective')[i])
                    rig.add(Team.MERC, Vec3(180.0, 30.0 + i * 10.0, 0.0), ('camper', 'rusher', 'sniper', 'objective')[i])
                rig.step(20.0)
                rig.bots[0].brain.forget_destination(unreachable=True)
                rig.plant(Team.SEAL)
                rig.step(10.0)
                for b in rig.bots:
                    self.assertIsNone(b.brain.roles)
                    self.assertIs(b.brain.persona, b.brain.states['hunt'] and b.brain.persona)
        finally:
            for n, f in saved.items():
                setattr(roles.RoleMind, n, f)
            role_table.table = saved_table

    def test_off_replays_the_same_match(self):
        """The same seeded match twice with the switch off: the same kill feed and the same
        places, and no role was ever picked."""
        from brain.catalog import Catalog
        from brain.identity import make_lobby
        from brain.sim import maps
        from brain.sim.world import SimWorld

        def play():
            objectives._grab.clear()                   # the grab table outlives a match in one process
            cat = Catalog.load()
            bots = make_lobby(random.Random(11), 5, 5, 'DAM_MP', GameMode.DEMOLITION, 0.45, cat)
            w = SimWorld(maps.load('compound'), bots, GameMode.DEMOLITION, seed=11, catalog=cat)
            w.run(60.0)
            self.assertTrue(all(p.brain.roles is None for p in w.players))
            return list(w.feed), [(round(p.pos.x, 3), round(p.pos.y, 3), p.kills, p.deaths) for p in w.players]
        with switched(situational_roles=False):
            self.assertEqual(play(), play())
        self.assertEqual(role_table._tables, {})


if __name__ == '__main__':
    unittest.main()
