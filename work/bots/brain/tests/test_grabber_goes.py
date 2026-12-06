"""FTB210 guard: the team's one grab job goes to a bot that will do it, and he does it (switch
grabber_goes).

Cloud run 022503 (Getaway, edc7408): no bomb carried in 8 minutes. The bomb lay 28 m from the MERC
base. The grab was given to the nearest teammate whatever it was doing: a guard holding 6 m from
the bomb for 20 s, a hunter passing at 2 m. The one MERC that played the objective got 'defend',
because his guard job at 0 m scored higher than the bomb 40 m away, and stood on his base for the
rest of the round.
* the grab goes to the nearest teammate that plays the objective this life, not to a nearer
  hunter; to anyone already within 12 m of the bomb; to the nearest when nobody is keen;
* the bot that has the job gets it from the plan against a guard job right beside it, and its
  brain treats it as urgent (it leaves hunt, hold and investigate for it);
* six MERC brains on Silent Canyon, five of them hunters and guards this life: the bomb is picked
  up, with one grabber at a time (a hand-over aside);
* switch off: the nearest bot is named, as before.
"""
import math
import random
import unittest

from brain import objectives, switches
from brain.brain import BotBrain
from brain.catalog import Catalog
from brain.difficulty import Skill
from brain.interface import (STICK_DEADZONE, GameMode, MatchState, Objective, ObjectiveKind, PlayerView,
                             RoundPhase, SelfState, Slot, Snapshot, Stance, Team, Vec3, WeaponState)
from brain.personas import PERSONAS

try:
    from brain.worldmap import load_map
    WORLD = load_map('poppy-field', 'DEMOLITION')
except Exception:          # nav data not present
    WORLD = None

DT = 0.05
RUN = 5.5
REACH = 1.5
START_BOMB = (14.7, -2.1)
SEAL_TENT, MERC_TENT = (39.0, 37.0), (27.0, -51.0)
GUN = WeaponState(Slot.PRIMARY, 'M4A1', 30, 90, 30)


def snap(pid, t, pos, mates, objs=None):
    me = SelfState(pid, Team.MERC, True, pos, Vec3(), 0.0, 0.0, Stance.STAND, 1.0, Slot.PRIMARY,
                   {Slot.PRIMARY: GUN})
    match = MatchState(GameMode.DEMOLITION, RoundPhase.LIVE, 300.0, False, objs or [])
    return Snapshot(t, me, [PlayerView(q, Team.MERC, True, p) for q, p in mates.items()], match)


class Base(unittest.TestCase):
    def setUp(self):
        self.old = switches._values
        switches._values = dict(switches.DEFAULTS, single_grabber=True, grabber_goes=True)
        objectives._grab.clear()

    def tearDown(self):
        switches._values = self.old
        objectives._grab.clear()


class GrabKeepsTests(Base):
    """FTB214: the job stays with its bot. Cloud runs 033523 (Getaway) and 033514 (Thin Ice) on
    8d60248: two Mercenaries handed the grab to each other every 3 to 10 s for up to 84 s, each
    setting off on a way that first leads away from the bomb."""
    BOMB = Vec3(0, 0, 0)

    def setUp(self):
        Base.setUp(self)
        for pid in (1, 2, 3):
            objectives.set_keen(Team.MERC, pid, True)

    def role(self, pid, t, pos, bomb=None):
        return objectives.grab_role(snap(pid, t, pos[pid], {q: r for q, r in pos.items() if q != pid}),
                                    bomb or self.BOMB, Team.MERC)

    def grabber(self, t, pos, bomb=None):
        for _ in range(2):                             # a hand-over shows in the next pass of the team
            r = {pid: self.role(pid, t, pos, bomb) for pid in sorted(pos)}
        return [pid for pid, v in r.items() if v == 'grab']

    def test_the_way_round_a_wall_does_not_cost_the_job(self):
        pos = {1: Vec3(32, 0, 0), 2: Vec3(34, 0, 0)}
        self.assertEqual(self.grabber(1.0, pos), [1])
        pos[1] = Vec3(45, 10, 0)                       # his path leads away first
        self.assertEqual(self.grabber(2.0, pos), [1])
        pos[1] = Vec3(55, 20, 0)
        self.assertEqual(self.grabber(3.0, pos), [1])
        switches._values = dict(switches._values, grab_keeps=False)
        self.assertEqual(self.grabber(4.0, pos), [2], 'the rule before: 5 m nearer on the map takes it')

    def test_a_mate_standing_at_the_bomb_takes_it(self):
        pos = {1: Vec3(32, 0, 0), 2: Vec3(60, 0, 0)}
        self.assertEqual(self.grabber(1.0, pos), [1])
        pos[2] = Vec3(8, 0, 0.5)                       # he came by another way and is at it
        self.assertEqual(self.grabber(2.0, pos), [2])
        pos[1] = Vec3(6, 0, 0)                         # both at the bomb now: no hand-back
        self.assertEqual(self.grabber(3.0, pos), [2])

    def test_a_mate_on_the_floor_above_is_not_at_the_bomb(self):
        bomb = Vec3(0, 0, -6.8)                        # Thin Ice: the bomb in the tunnel
        pos = {1: Vec3(40, 0, 0), 2: Vec3(70, 0, 0)}
        self.assertEqual(self.grabber(1.0, pos, bomb), [1])
        pos[2] = Vec3(5, 0, 0)                         # right above it on the deck
        self.assertEqual(self.grabber(2.0, pos, bomb), [1])

    def test_passing_above_the_bomb_is_not_standing_at_it(self):
        bomb = Vec3(0, 0, -6.8)
        pos = {1: Vec3(40, 0, 0), 2: Vec3(70, 0, 0)}
        self.assertEqual(self.grabber(1.0, pos, bomb), [1])
        pos[1] = Vec3(6, 0, 0)                         # his way down passes over it
        t = 2.0
        while t < 2.0 + objectives.GRAB_GIVE_UP_S + 4.0:
            self.assertEqual(self.grabber(t, pos, bomb), [1], t)
            t += 0.5
        pos[1] = Vec3(6, 0, -6.8)                      # down at the bomb and still no pickup: the old rule
        t0 = t
        while t < t0 + objectives.GRAB_GIVE_UP_S - 0.5:
            self.assertEqual(self.grabber(t, pos, bomb), [1], t)
            t += 0.5
        self.assertEqual(self.grabber(t0 + objectives.GRAB_GIVE_UP_S + 1.0, pos, bomb), [2])

    def test_a_minute_without_the_pickup_passes_the_job_on(self):
        pos = {1: Vec3(40, 0, 0), 2: Vec3(70, 0, 0)}
        self.assertEqual(self.grabber(1.0, pos), [1])
        self.assertEqual(self.grabber(1.0 + objectives.GRAB_HOLD_S - 1.0, pos), [1])
        self.assertEqual(self.grabber(1.0 + objectives.GRAB_HOLD_S + 1.0, pos), [2])

    def test_a_dead_grabber_does_not_hold_it(self):
        pos = {1: Vec3(40, 0, 0), 2: Vec3(70, 0, 0)}
        self.assertEqual(self.grabber(1.0, pos), [1])
        del pos[1]
        self.assertEqual(self.grabber(2.0, pos), [2])

    def test_a_new_match_clock_does_not_stand_him_down(self):
        pos = {1: Vec3(40, 0, 0), 2: Vec3(70, 0, 0)}
        self.assertEqual(self.grabber(500.0, pos), [1])
        self.assertEqual(self.grabber(5.0, pos), [1])
        self.assertEqual(self.grabber(5.0 + objectives.GRAB_HOLD_S - 2.0, pos), [1])


class GrabTableTests(Base):
    BOMB = Vec3(0, 0, 0)
    POS = {1: Vec3(40, 0, 0), 2: Vec3(60, 0, 0), 3: Vec3(75, 0, 0)}     # 1 is the nearest

    def roles(self, pos=None):
        pos = pos or self.POS
        return {pid: objectives.grab_role(snap(pid, 1.0, p, {q: r for q, r in pos.items() if q != pid}),
                                          self.BOMB, Team.MERC) for pid, p in pos.items()}

    def test_the_keen_one_gets_it_not_the_nearer_hunter(self):
        objectives.set_keen(Team.MERC, 1, False)
        objectives.set_keen(Team.MERC, 2, True)
        objectives.set_keen(Team.MERC, 3, False)
        r = self.roles()
        self.assertEqual(r[2], 'grab')
        self.assertNotEqual(r[1], 'grab')
        self.assertNotEqual(r[3], 'grab')

    def test_a_hunter_beside_the_bomb_takes_it(self):
        objectives.set_keen(Team.MERC, 1, False)
        objectives.set_keen(Team.MERC, 2, True)
        pos = dict(self.POS)
        pos[1] = Vec3(objectives.GRAB_PASS_M - 1.0, 0, 0)
        r = self.roles(pos)
        self.assertEqual(r[1], 'grab')
        self.assertNotEqual(r[2], 'grab')

    def test_nobody_keen_the_nearest_takes_it(self):
        for pid in self.POS:
            objectives.set_keen(Team.MERC, pid, False)
        r = self.roles()
        self.assertEqual(r[1], 'grab')
        self.assertEqual(sum(1 for v in r.values() if v == 'grab'), 1)

    def test_a_dead_keen_one_does_not_hold_the_job(self):
        objectives.set_keen(Team.MERC, 2, True)
        self.assertEqual(self.roles()[2], 'grab')
        pos = {1: self.POS[1], 3: self.POS[3]}       # 2 died
        r = self.roles(pos)
        self.assertEqual(r[1], 'grab')

    def test_switch_off_names_the_nearest(self):
        switches._values = dict(switches.DEFAULTS, single_grabber=True, grabber_goes=False)
        objectives.set_keen(Team.MERC, 2, True)
        r = self.roles()
        self.assertEqual(r[1], 'grab')
        self.assertNotEqual(r[2], 'grab')


class PlanTests(Base):
    """The Getaway case: the keen bot stands on its own base, the bomb is 40 m away."""

    def objs(self, me):
        return [Objective('bomb', ObjectiveKind.PICKUP, Vec3(40, 0, 0), Team.NONE, 'idle', None, REACH),
                Objective('site_0', ObjectiveKind.DELIVER, Vec3(200, 0, 0), Team.SEAL, 'idle', None, 1.0, Team.MERC),
                Objective('guard_1', ObjectiveKind.DEFEND, me, Team.MERC, 'idle', None, 8.0, Team.MERC)]

    def plans(self, n=40):
        me = Vec3(0, 0, 0)
        out = []
        for seed in range(n):
            objectives._grab.clear()
            objectives.set_keen(Team.MERC, 1, True)
            s = snap(1, 1.0, me, {2: Vec3(20, 0, 0)}, self.objs(me))     # 2 is nearer and hunts
            out.append(objectives.plan(s, PERSONAS['camper'], random.Random(seed)).note)
        return out

    def test_the_grabber_goes_for_the_bomb(self):
        self.assertEqual(set(self.plans()), {'grab'})

    def test_sticky_guard_does_not_keep_him(self):
        me = Vec3(0, 0, 0)
        objectives.set_keen(Team.MERC, 1, True)
        s = snap(1, 1.0, me, {2: Vec3(20, 0, 0)}, self.objs(me))
        t = objectives.plan(s, PERSONAS['camper'], random.Random(3), sticky_id='guard_1')
        self.assertEqual(t.note, 'grab')

    def test_switch_off_he_guards(self):
        switches._values = dict(switches.DEFAULTS, single_grabber=True, grabber_goes=False)
        me = Vec3(0, 0, 0)
        notes = []
        for seed in range(40):
            objectives._grab.clear()
            s = snap(1, 1.0, me, {2: Vec3(60, 0, 0)}, self.objs(me))     # 1 is the nearest: named
            notes.append(objectives.plan(s, PERSONAS['camper'], random.Random(seed)).note)
        self.assertIn('defend', notes, 'the fault this change is for')

    def test_a_carrier_is_not_touched(self):
        me = Vec3(0, 0, 0)
        gun = {Slot.PRIMARY: GUN}
        st = SelfState(1, Team.MERC, True, me, Vec3(), 0.0, 0.0, Stance.STAND, 1.0, Slot.PRIMARY, gun, carrying='bomb')
        objs = self.objs(me)
        objs[0] = Objective('bomb', ObjectiveKind.PICKUP, me, Team.NONE, 'carried', 1, REACH)
        s = Snapshot(1.0, st, [], MatchState(GameMode.DEMOLITION, RoundPhase.LIVE, 300.0, False, objs))
        self.assertEqual(objectives.plan(s, PERSONAS['camper'], random.Random(1)).note, 'deliver')


class DashTests(Base):
    def test_takes_the_bomb_first_only_when_close_and_the_enemy_is_not(self):
        task = objectives.Task('goto', Vec3(10, 0, 0), 'bomb', REACH, False, 'grab')
        me = SelfState(1, Team.MERC, True, Vec3(0, 0, 0), Vec3(), 0.0, 0.0, Stance.STAND, 1.0, Slot.PRIMARY,
                       {Slot.PRIMARY: GUN})
        self.assertTrue(objectives.grab_dash(task, me, 30.0))
        self.assertFalse(objectives.grab_dash(task, me, 10.0), 'an enemy on top of him: he fights')
        far = objectives.Task('goto', Vec3(30, 0, 0), 'bomb', REACH, False, 'grab')
        self.assertFalse(objectives.grab_dash(far, me, 30.0), 'the bomb is not a few steps away')
        cover = objectives.Task('hold', Vec3(10, 0, 0), 'bomb', 10.0, False, 'cover the bomb')
        self.assertFalse(objectives.grab_dash(cover, me, 30.0))
        switches._values = dict(switches.DEFAULTS, grabber_goes=False)
        self.assertFalse(objectives.grab_dash(task, me, 30.0))


@unittest.skipIf(WORLD is None, 'Silent Canyon nav not present')
class TeamOfHuntersTest(Base):
    """Six MERC brains at their base; whoever is keen this life, the bomb is picked up."""

    def run_round(self, seed, names, seconds=90.0, keen=None):
        objectives._grab.clear()
        rng = random.Random(seed)
        spawns = WORLD.spawn_points(Team.MERC)
        rng.shuffle(spawns)
        bots = []
        for i in range(6):
            sp = spawns[i % len(spawns)]
            b = BotBrain(PERSONAS[names[i]], Skill.from_level(0.5), WORLD, random.Random(seed + i), Catalog.load())
            bots.append(dict(id=1000 + i * 100 + 2, pos=Vec3(sp.x + (i // len(spawns)) * 1.5, sp.y, sp.z), yaw=0.0, b=b))
        z = bots[0]['pos'].z
        bomb = Vec3(START_BOMB[0], START_BOMB[1], z)
        carrier, picked_t, t, over = None, None, 0.0, 0
        while t < seconds and carrier is None:
            t += DT
            objs = [Objective('bomb', ObjectiveKind.PICKUP, bomb, Team.NONE, 'idle', None, REACH),
                    Objective('site_0', ObjectiveKind.DELIVER, Vec3(SEAL_TENT[0], SEAL_TENT[1], z), Team.SEAL,
                              'idle', None, 1.0, Team.MERC),
                    Objective('guard_1', ObjectiveKind.DEFEND, Vec3(MERC_TENT[0], MERC_TENT[1], z), Team.MERC,
                              'idle', None, 8.0, Team.MERC)]
            grabbing = 0
            for i, s in enumerate(bots):
                if keen is not None and t > 2 * DT:
                    s['b'].rng_life = 0.0 if i in keen else 0.999     # who plays the objective this life
                mates = [PlayerView(o['id'], Team.MERC, True, o['pos']) for o in bots if o is not s]
                me = SelfState(s['id'], Team.MERC, True, s['pos'], Vec3(), s['yaw'], 0.0, Stance.STAND, 1.0,
                               Slot.PRIMARY, {Slot.PRIMARY: GUN})
                out = s['b'].tick(Snapshot(t, me, mates, MatchState(GameMode.DEMOLITION, RoundPhase.LIVE, 300.0,
                                                                      False, objs)))
                s['yaw'] = out.yaw
                task = getattr(s['b'].state, 'task', None)
                grabbing += task is not None and task.note == 'grab'
                mv = out.move
                n = math.hypot(mv.x, mv.y)
                if n > STICK_DEADZONE:
                    s['pos'] = Vec3(s['pos'].x + mv.x / n * RUN * DT, s['pos'].y + mv.y / n * RUN * DT, s['pos'].z)
                if s['pos'].dist2d(bomb) <= REACH:
                    carrier, picked_t = s['id'], t
            if t > 4.0:
                over += grabbing > 1                 # a hand-over leaves the old task for up to 1.4 s
        return picked_t, over * DT

    def test_nobody_keen_the_bomb_is_still_picked_up(self):
        names = ['sniper', 'camper', 'rusher', 'sneaker', 'flanker', 'camper']
        for seed in (1, 2, 3):
            picked, two = self.run_round(seed, names, keen=())
            self.assertIsNotNone(picked, 'seed %d: nobody took the bomb' % seed)
            self.assertLessEqual(two, 3.0, 'seed %d: two grabbers for %.1f s' % (seed, two))

    def test_one_keen_bot_far_back_takes_it(self):
        names = ['sniper', 'camper', 'rusher', 'sneaker', 'flanker', 'objective']
        for seed in (1, 2, 3):
            picked, two = self.run_round(seed, names, keen=(5,))
            self.assertIsNotNone(picked, 'seed %d: nobody took the bomb' % seed)
            self.assertLessEqual(two, 3.0, 'seed %d: two grabbers for %.1f s' % (seed, two))


if __name__ == '__main__':
    unittest.main()
