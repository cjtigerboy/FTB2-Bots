"""FTB166 guards (cloud rig on 3488241 and 73c75ea, Silent Canyon Demolition: a SEAL defender
hovered 50 s at the SEAL spawn exit, x 105-125, z 610-625, logging fail-safe stage 1 every
4-8 s; the step rule refused seven steps into the cells at (137-147, 619) that the mask kept).

* the step rule and the mask test the same thing (the nav cell's centre): the steps of that ring
  are allowed or the cells are out of the nav, and no spawn-to-site path crosses them;
* a refusal one bot meets is learned for the fleet: after two the cell leaves every nav of the map;
* a stage 1 again at the same place soon after goes on to stage 2, then 3 (no 50 s of stage 1).
"""
import types
import unittest

from runner import bot_runner as R
from runner import levels as L
from runner.sight import load_mesh
from brain import switches

import sys
sys.path.insert(0, str(R.BOTS.parent / 'nav'))
from navmap import NavMap  # noqa: E402

RING = ((137, 629), (147, 629), (127, 619), (157, 619), (127, 609), (137, 609), (147, 609))
TRAP = ((137.0, 619.0), (147.0, 619.0))


class SpawnExitTests(unittest.TestCase):
    def setUp(self):
        self.nav = NavMap.load('poppy-field')
        self.mesh = load_mesh('poppy-field')
        L.mask_mesh_blocked(self.nav, self.mesh)

    def test_trap_cell_is_out_of_the_nav(self):
        # FTB169's cell test: (147, 619) is solid and out of the nav, (137, 619) is free floor
        self.assertIsNone(self.nav.node_at(147.0, -17.0, 619.0))
        self.assertIsNotNone(self.nav.node_at(137.0, -17.0, 619.0))

    def test_no_spawn_path_crosses_the_trap(self):
        nav = self.nav
        sites = [(p['x'], p['y'], p['z']) for p in nav.points('DEM') if 'tent' in p['name']]
        crossing = 0
        for s in nav.spawns('DEM'):
            for t in sites:
                for q in nav.find_path((s['x'], s['y'], s['z']), t) or []:
                    if 132 <= q[0] <= 152 and 612 <= q[2] <= 626 and L.step_height(
                            nav, q[0] - 10.0, q[1], q[2], q[0], q[2], self.mesh) is None:
                        crossing += 1
                        break
        self.assertEqual(crossing, 0)

    def test_learned_refusal_masks_for_the_fleet(self):
        # only with the learned_mask switch since FTB172 (off by default: counted only)
        switches._values = dict(switches.DEFAULTS, learned_mask=True)
        self.addCleanup(setattr, switches, '_values', None)
        nav = NavMap.load('poppy-field')
        other = NavMap.load('poppy-field')
        L.register_nav(nav)
        L.register_nav(other)
        n = nav.node_at(1000.0, 0.0, 1000.0) or next(g.base + o for g in nav.grids for o in range(g.size) if g.walk[o])
        x, y, z = nav.pos(n)
        L.REFUSED.get('poppy-field', {}).pop(n, None)
        L._note_refused(nav, x, y, z)
        self.assertIsNotNone(other.node_at(x, y, z), 'one refusal is not enough')
        L._note_refused(nav, x, y, z)
        self.assertIsNone(nav.node_at(x, y, z))
        self.assertIsNone(other.node_at(x, y, z), 'every nav of the map learns it')
        third = NavMap.load('poppy-field')
        L.register_nav(third)
        self.assertIsNone(third.node_at(x, y, z), 'a nav loaded later in the match learns it too')
        L.reset_learned()

    def test_refusals_are_counted_only_by_default(self):
        switches._values = dict(switches.DEFAULTS)
        self.addCleanup(setattr, switches, '_values', None)
        nav = NavMap.load('poppy-field')
        L.register_nav(nav)
        n = next(g.base + o for g in nav.grids for o in range(g.size) if g.walk[o])
        x, y, z = nav.pos(n)
        L.REFUSED.get('poppy-field', {}).pop(n, None)
        for _ in range(4):
            L._note_refused(nav, x, y, z)
        self.assertEqual(L.REFUSED['poppy-field'][n], 4)
        self.assertIsNotNone(nav.node_at(x, y, z), 'FTB172: nothing leaves the nav')
        L.reset_learned()


class Stub:
    watchdog = R.HuntBot.watchdog

    def __init__(self):
        self.pos = (0.0, 0.0, 0.0)
        self.stats, self.notes = {}, []
        self.demo = types.SimpleNamespace(last_goal=types.SimpleNamespace(busy=False))
        self.link = types.SimpleNamespace(note=self.notes.append)
        self.brain = types.SimpleNamespace(state=types.SimpleNamespace(dest=None),
                                           nav=types.SimpleNamespace(clear=lambda: None),
                                           forget_destination=lambda unreachable=False: None)
        self.ident = types.SimpleNamespace(make_brain=lambda routes, cat: self.brain)
        self.routes = self.catalog = None

    def stat(self, k, n=1):
        self.stats[k] = self.stats.get(k, 0) + n


class EscalationTests(unittest.TestCase):
    def tearDown(self):
        switches._values = None

    def test_repeated_stage_one_climbs(self):
        switches._values = dict(switches.DEFAULTS, goal_progress=True)
        b = Stub()
        t = 0.0
        for episode in range(3):
            b.stuck_mark = None                 # the step back started a new episode
            for i in range(20):                 # 2 s without progress at the same place
                t += 0.1
                b.watchdog(t)
            b.pos = (b.pos[0] + 5.0, 0.0, 0.0)  # it stepped back a little
        self.assertIn('watchdog_2', b.stats)
        self.assertIn('watchdog_3', b.stats)
        self.assertLessEqual(b.stats.get('watchdog_1', 0), 1)


class MovingGoalTests(unittest.TestCase):
    """FTB281 (switch goal_moves): a bot running after a goal that moves on ahead of it is making
    progress (sweep Rockslide run-20261117-171735, carrier bot 13 told "goal unreachable" at a
    run); one going to and fro under a goal that stays put is not (FTB158 unchanged)."""
    def tearDown(self):
        switches._values = None

    def run_bot(self, goal_speed, on=True):
        switches._values = dict(switches.DEFAULTS, goal_progress=True, goal_moves=on)
        b = Stub()
        b.path_left = lambda: 20.0                       # the way left never shrinks
        b.path_progress = R.HuntBot.path_progress.__get__(b)
        gx = [30.0]
        b.brain.state.dest = types.SimpleNamespace(x=gx[0], y=0.0)
        t = 0.0
        for i in range(200):                             # 20 s
            t += 0.1
            b.pos = (b.pos[0] + 4.5 * 10 * 0.1, 0.0, 0.0)  # 4.5 m/s, game units
            gx[0] += goal_speed * 0.1
            b.brain.state.dest = types.SimpleNamespace(x=gx[0], y=0.0)
            b.watchdog(t)
        return b

    def test_a_goal_moving_ahead_is_progress(self):
        b = self.run_bot(4.5)
        self.assertNotIn('watchdog_3', b.stats, b.notes)
        self.assertNotIn('watchdog_1', b.stats, b.notes)

    def test_a_goal_that_stays_is_not(self):
        b = self.run_bot(0.0)
        self.assertIn('watchdog_1', b.stats)

    def test_switch_off_as_before(self):
        b = self.run_bot(4.5, on=False)
        self.assertIn('watchdog_1', b.stats)


if __name__ == '__main__':
    unittest.main()


class PlanWatchTests(unittest.TestCase):
    """FTB282 (switch plan_watch): a bot whose plans to its goal keep failing asks for no move,
    so the fail-safe never counted (Tripwire run-20261117-201059, bot 05, 180 s by the SEAL
    spawn). A plan failure within PLAN_WATCH_S with a goal now counts as wanting to move."""
    def tearDown(self):
        switches._values = None

    def bot(self, on=True):
        switches._values = dict(switches.DEFAULTS, plan_watch=on)
        b = Stub()
        b.nav = types.SimpleNamespace(_plan_fail=0)
        b.brain.state.dest = types.SimpleNamespace(x=80.0, y=140.0)
        return b

    def test_failing_plans_count(self):
        b = self.bot()
        self.assertFalse(R.plan_blocked(b, 0.0), 'no failure yet')
        b.nav._plan_fail = 1
        self.assertTrue(R.plan_blocked(b, 1.0))
        self.assertTrue(R.plan_blocked(b, 3.9))
        self.assertFalse(R.plan_blocked(b, 4.1), 'no failure for PLAN_WATCH_S')

    def test_no_goal_or_switch_off(self):
        b = self.bot()
        b.brain.state.dest = None
        b.nav._plan_fail = 5
        self.assertFalse(R.plan_blocked(b, 1.0), 'standing with no goal is standing on purpose')
        b = self.bot(on=False)
        b.nav._plan_fail = 5
        self.assertFalse(R.plan_blocked(b, 1.0))

    def test_stages_climb_while_plans_fail(self):
        b = self.bot()
        t = 0.0
        for i in range(300):                    # 30 s standing, a plan failing every second
            t += 0.1
            if i % 10 == 0:
                b.nav._plan_fail += 1
            if R.plan_blocked(b, t):
                b.watchdog(t)
        for k in ('watchdog_1', 'watchdog_2', 'watchdog_3'):
            self.assertIn(k, b.stats)


class DitherTests(unittest.TestCase):
    """FTB283 (switch dither_watch): a bot going to and fro by 2 m with its goal far off is
    stuck, though each swing toward the goal shortens the way left by WATCH_M (Cutoff
    run-20261117-182139, bot 09, 47 s at (574, 1210), one watchdog stage)."""
    def tearDown(self):
        switches._values = None

    def run_bot(self, on=True, goal_x=32.0, swing=20.0, speed=0.0):
        switches._values = dict(switches.DEFAULTS, goal_progress=True, dither_watch=on)
        b = Stub()
        b.brain.state.dest = types.SimpleNamespace(x=goal_x, y=0.0)
        b.path_left = lambda: goal_x - b.pos[0] / 10.0     # the way left: straight to the goal (m)
        b.path_progress = R.HuntBot.path_progress.__get__(b)
        t = 0.0
        for i in range(400):                                # 40 s
            t += 0.1
            if speed:
                b.pos = (b.pos[0] + speed * 10 * 0.1, 0.0, 0.0)
            else:                                           # 2 m swings, one second each way
                phase = (i // 10) % 2
                b.pos = (b.pos[0] + (swing / 10.0 if phase == 0 else -swing / 10.0), 0.0, 0.0)
            if i % 10 == 0:                                 # the turn: a pass with no move asked
                if not R.dither_held(b, t):
                    b.stuck_mark = None                     # as the runner's standing branch
                continue
            b.watchdog(t)
        return b

    def test_to_and_fro_climbs_the_stages(self):
        b = self.run_bot()
        for k in ('watchdog_1', 'watchdog_2', 'watchdog_3'):
            self.assertIn(k, b.stats)

    def test_switch_off_as_before(self):
        b = self.run_bot(on=False)
        self.assertNotIn('watchdog_2', b.stats, 'the live miss: each turn started the count again')

    def test_walking_on_is_not_dithering(self):
        b = self.run_bot(goal_x=400.0, speed=4.5)
        self.assertEqual(b.stats, {})

    def test_shuffling_at_the_goal_is_left_alone(self):
        b = self.run_bot(goal_x=0.3)
        self.assertNotIn('watchdog_2', b.stats)
