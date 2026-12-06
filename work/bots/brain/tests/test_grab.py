"""FTB131 guard: run 1 (run-20261116-132821, Silent Canyon Demolition) had five or six MERC bots
standing around the lying bomb for 90 s with nobody picking it up (22 % of bot time bunched).

Six MERC brains spawn on Silent Canyon with the bomb at StartBomb. Exactly one goes for it, it
gets inside the pickup reach within the time it takes to walk there, and under 10 % of bot
time in the first 120 s is bunched (3 or more of the team inside 6 m). Movement follows the
runner's rule that a move shorter than the stick dead zone is no move at all.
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
RUN = 5.5                  # m/s, a full stick run
REACH = 1.5                # m, the pickup reach the runner asks inside (PICKUP_RANGE 15 units)
START_BOMB = (14.7, -2.1)  # game units / 10, from the round's bomb object
SEAL_TENT, MERC_TENT = (39.0, 37.0), (27.0, -51.0)

def setUpModule():
    from brain import switches as _sw
    _sw.use_landed(True)          # FTB257: these tests compare with the defaults as they landed


def tearDownModule():
    from brain import switches as _sw
    _sw.use_landed(False)


@unittest.skipIf(WORLD is None, 'Silent Canyon nav not present')
class SingleGrabberTest(unittest.TestCase):
    def run_round(self, seconds=120.0, seed=5):
        objectives._grab.clear()
        rng = random.Random(seed)
        spawns = WORLD.spawn_points(Team.MERC)
        rng.shuffle(spawns)
        names = ['objective', 'rusher', 'sneaker', 'flanker', 'camper', 'objective']
        bots = []
        for i in range(6):
            sp = spawns[i % len(spawns)]
            bots.append(dict(id=1000 + i * 100 + 2, pos=Vec3(sp.x + (i // len(spawns)) * 1.5, sp.y, sp.z), yaw=0.0,
                             b=BotBrain(PERSONAS[names[i]], Skill.from_level(0.5), WORLD, random.Random(seed + i),
                                        Catalog.load())))
        z = bots[0]['pos'].z
        bomb = Vec3(START_BOMB[0], START_BOMB[1], z)
        gun = WeaponState(Slot.PRIMARY, 'M4A1', 30, 90, 30)
        carrier, picked_t, t = None, None, 0.0
        bunched = alive = 0
        grabbers_seen = []
        while t < seconds:
            t += DT
            if carrier is not None:
                bomb = next(b['pos'] for b in bots if b['id'] == carrier)
            objs = [Objective('bomb', ObjectiveKind.PICKUP, bomb, Team.NONE, 'carried' if carrier else 'idle',
                              carrier, REACH),
                    Objective('site_0', ObjectiveKind.DELIVER, Vec3(SEAL_TENT[0], SEAL_TENT[1], z), Team.SEAL,
                              'idle', None, 1.0, Team.MERC),
                    Objective('guard_1', ObjectiveKind.DEFEND, Vec3(MERC_TENT[0], MERC_TENT[1], z), Team.MERC,
                              'idle', None, 8.0, Team.MERC)]
            grabbing = []
            for s in bots:
                mates = [PlayerView(o['id'], Team.MERC, True, o['pos']) for o in bots if o is not s]
                me = SelfState(s['id'], Team.MERC, True, s['pos'], Vec3(), s['yaw'], 0.0, Stance.STAND, 1.0,
                               Slot.PRIMARY, {Slot.PRIMARY: gun}, carrying='bomb' if carrier == s['id'] else None)
                out = s['b'].tick(Snapshot(t, me, mates, MatchState(GameMode.DEMOLITION, RoundPhase.LIVE, 300.0,
                                                                      False, objs)))
                s['yaw'] = out.yaw
                task = getattr(s['b'].state, 'task', None)
                if carrier is None and task is not None and task.note == 'grab':
                    grabbing.append(s['id'])
                mv = out.move
                n = math.hypot(mv.x, mv.y)
                if n > STICK_DEADZONE:                       # the runner's stick rule
                    s['pos'] = Vec3(s['pos'].x + mv.x / n * RUN * DT, s['pos'].y + mv.y / n * RUN * DT, s['pos'].z)
                if carrier is None and s['pos'].dist2d(bomb) <= REACH:
                    carrier, picked_t = s['id'], t
            if carrier is None:
                grabbers_seen.append(len(grabbing))
            for s in bots:
                alive += 1
                near = sum(1 for o in bots if o is not s and o['pos'].dist2d(s['pos']) <= 6.0)
                bunched += near >= 2
        return dict(picked_t=picked_t, bunched=bunched / float(alive), grabbers=grabbers_seen, bots=bots)

    def test_one_grabber_quick_pickup_little_bunching(self):
        r = self.run_round()
        self.assertIsNotNone(r['picked_t'], 'nobody reached the bomb')
        spawns = WORLD.spawn_points(Team.MERC)
        far = max(Vec3(START_BOMB[0], START_BOMB[1], s.z).dist2d(s) for s in spawns)
        self.assertLess(r['picked_t'], far * 1.6 / RUN + 6.0)  # path detours plus spawn orientation
        settled = r['grabbers'][int(4.0 / DT):]          # after the spawn orientation
        self.assertTrue(settled and max(settled) <= 1, 'more than one bot on the grab: %s' % max(settled))
        self.assertLess(r['bunched'], 0.10, r['bunched'])

    def test_switch_off_lets_everyone_grab(self):
        old = switches._values
        try:
            switches._values = dict(switches.DEFAULTS, single_grabber=False)
            r = self.run_round(seconds=8.0)
            self.assertGreater(max(r['grabbers']), 1)
        finally:
            switches._values = old


class GrabTableTest(unittest.TestCase):
    """The hand-off: a grabber inside 10 m for 8 s without the pickup stands down."""

    def snap(self, pid, t, pos, mates):
        gun = WeaponState(Slot.PRIMARY, 'M4A1', 30, 90, 30)
        me = SelfState(pid, Team.MERC, True, pos, Vec3(), 0.0, 0.0, Stance.STAND, 1.0, Slot.PRIMARY,
                       {Slot.PRIMARY: gun})
        return Snapshot(t, me, [PlayerView(q, Team.MERC, True, p) for q, p in mates.items()], MatchState())

    def test_hand_off_after_eight_seconds(self):
        objectives._grab.clear()
        bomb = Vec3(0, 0, 0)
        a, b = Vec3(3, 0, 0), Vec3(12, 0, 0)
        roles = []
        for i in range(200):
            t = i * 0.1
            ra = objectives.grab_role(self.snap(1, t, a, {2: b}), bomb, Team.MERC)
            rb = objectives.grab_role(self.snap(2, t, b, {1: a}), bomb, Team.MERC)
            roles.append((round(t, 1), ra, rb))
        self.assertEqual(roles[5][1:], ('grab', 'cover'))
        after = [r for r in roles if r[0] >= 8.5]
        self.assertTrue(all(r[1] != 'grab' for r in after[:50]), after[:3])
        self.assertTrue(any(r[2] == 'grab' for r in after), 'the grab never passed on')

    def test_carried_resets(self):
        objectives._grab.clear()
        objectives._table(Team.MERC)['banned'][1] = 0.0
        objectives.grab_reset(Team.MERC)
        self.assertEqual(objectives._table(Team.MERC)['banned'], {})


if __name__ == '__main__':
    unittest.main()
