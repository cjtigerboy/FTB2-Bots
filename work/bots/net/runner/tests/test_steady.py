"""FTB132 steady_steer guards. Before (rig run 1, run-20261116-132821, sent sticks of six bots):
330 stick changes per moving bot-minute, 98 side-only toggles, 73 run-neutral-run blips under
0.3 s, 8 forward and 7 side reversals: the "rubber banding" and "running back and forth".

* the contract: the sticks in a packet, turned by the heading in the same packet, point where
  the soldier actually moved (within 25 degrees) whenever it moved;
* routing with look sweeps and glances: under 40 stick changes per moving minute, no blips, no
  reversals, net speed along the way over 4.5 m/s;
* a refused step: a slide sends the slide's direction; a dead stop sends neutral and holds it
  (no run-neutral-run blips);
* fail-safe stage 1 steps to the open side, never backwards while a side is open.
"""
import math
import random
import types
import unittest

from runner import bot_runner as R
from brain import switches
from brain.interface import Vec3, wrap_angle

UNITS = 10.0


class Body:
    integrate = R.HuntBot.integrate
    steady_sticks = R.HuntBot.steady_sticks
    quantize = R.HuntBot.quantize
    start_spell = R.HuntBot.start_spell
    side_step = R.HuntBot.side_step
    way_free = R.HuntBot.way_free
    unstick = R.HuntBot.unstick
    watchdog = R.HuntBot.watchdog
    wants_to_move = R.HuntBot.wants_to_move

    def __init__(self, seed=1):
        self.pos = (0.0, 0.0, 0.0)
        self.yaw = self.target_yaw = 0.0
        self.stick = (0, 0)
        self.stance = "stand"
        self.nav = object()
        self.world = types.SimpleNamespace(mesh=None)
        self.raised, self.fire_t, self.spotted = False, -99.0, None
        self.last_intent = types.SimpleNamespace(move=Vec3(1.0, 0.0, 0.0))
        self.demo = types.SimpleNamespace(last_goal=types.SimpleNamespace(busy=False))
        self.stats, self.notes = {}, []
        self.link = types.SimpleNamespace(note=self.notes.append)
        self.brain = types.SimpleNamespace(nav=types.SimpleNamespace(clear=lambda: None),
                                           state=types.SimpleNamespace(dest=None),
                                           forget_destination=lambda unreachable=False: None)
        self.rng = random.Random(seed)
        self.steer_mode = ("world", 0.0)
        self.last_int = 0.0

    def stat(self, k, n=1):
        self.stats[k] = self.stats.get(k, 0) + n


class Open:
    """Patch the step rule: open floor, optionally a wall at x = wall (units) facing -x."""

    def __init__(self, wall=None, slide=True, corner=None):
        self.wall, self.slide, self.corner = wall, slide, corner

    def __enter__(self):
        self.saved = (R.LEVELS.step_height, R.LEVELS.slide_step)
        wall, slide, corner = self.wall, self.slide, self.corner

        def step(nav, x, y, z, nx, nz, mesh=None):
            if wall is not None and nx > wall and (corner is None or nz < corner):
                return None
            return y

        def slide_step(nav, x, y, z, dx, dz, mesh=None):
            if not slide or abs(dz) < 1e-6:
                return None
            return x, y, z + math.copysign(math.hypot(dx, dz) * 0.7, dz)
        R.LEVELS.step_height, R.LEVELS.slide_step = step, slide_step
        return self

    def __exit__(self, *a):
        R.LEVELS.step_height, R.LEVELS.slide_step = self.saved


def drive(body, seconds, look=None, way=None, dt=0.01):
    """Run the body for `seconds`; look(t) gives the target heading, way(t) the world way.
    Returns per-pass records (t, heading sent, sticks sent, displacement)."""
    recs, t = [], 0.0
    while t < seconds:
        t += dt
        if look is not None:
            body.target_yaw = look(t)
        if way is not None:
            body.steer_mode = ("world", way(t))
        p0 = body.pos
        body.integrate(t)
        recs.append((t, body.yaw, body.stick, (body.pos[0] - p0[0], body.pos[2] - p0[2])))
    return recs


def stick_dir(stick, heading):
    fwd, side = stick
    fx, fy = math.cos(heading), math.sin(heading)
    return math.atan2(fwd * fy + side * fx, fwd * fx - side * fy)


def counts(recs):
    changes = blips = reversals = 0
    seq = []
    for t, _, s, _ in recs:
        if not seq or seq[-1][1] != s:
            seq.append((t, s))
    changes = len(seq) - 1
    for (tp, a), (t, b), (tn, n) in zip(seq, seq[1:], seq[2:]):
        if b == (0, 0) and a != (0, 0) and n != (0, 0) and tn - t < 0.3:
            blips += 1
    for (tp, a), (t, b) in zip(seq, seq[1:]):
        if a != (0, 0) and b != (0, 0):
            da = abs(wrap_angle(math.atan2(a[1], a[0]) - math.atan2(b[1], b[0])))
            if da > math.radians(120) and t - tp < 0.8:
                reversals += 1
    return changes, blips, reversals


def sweep_look(rng):
    period, phase = rng.uniform(2, 4), rng.uniform(0, 6.28)
    glances = []
    t = rng.uniform(4, 9)
    while t < 120:
        g = rng.uniform(0.4, 1.0)
        glances.append((t, t + g, math.radians(rng.uniform(60, 90)) * rng.choice((-1, 1))))
        t += g + rng.uniform(4, 9)

    def look(t):
        for a, b, off in glances:
            if a <= t < b:
                return off
        return math.radians(15) * math.sin(2 * math.pi * t / period + phase)
    return look


class SteadyTests(unittest.TestCase):
    def setUp(self):
        switches._values = dict(switches.DEFAULTS, steady_steer=True, unfreeze=True)

    def tearDown(self):
        switches._values = None

    def test_contract_sticks_match_motion(self):
        with Open():
            b = Body()
            recs = drive(b, 30.0, look=sweep_look(random.Random(2)))
        bad = [r for r in recs if math.hypot(*r[3]) > 0.2 and
               abs(wrap_angle(stick_dir(r[2], r[1]) - math.atan2(r[3][1], r[3][0]))) > math.radians(25)]
        self.assertEqual(bad, [])

    def test_routing_is_calm_and_quick(self):
        for seed in (1, 2, 3):
            with Open():
                b = Body(seed)
                recs = drive(b, 60.0, look=sweep_look(random.Random(seed)))
            changes, blips, reversals = counts(recs)
            self.assertLess(changes, 40, (seed, changes))
            self.assertEqual(blips, 0)
            self.assertEqual(reversals, 0)
            speed = b.pos[0] / UNITS / 60.0
            self.assertGreater(speed, 4.5, (seed, speed))

    def test_slide_sends_its_direction(self):
        with Open(wall=30.0):
            b = Body()
            b.steer_mode = ("world", math.radians(30.0))
            recs = drive(b, 3.0)
        slid = [r for r in recs if r[3][0] == 0.0 and abs(r[3][1]) > 0.2]
        self.assertTrue(slid, 'never slid')
        for r in slid:
            self.assertLess(abs(wrap_angle(stick_dir(r[2], r[1]) - math.atan2(r[3][1], r[3][0]))), math.radians(25), r)

    def test_slide_ends_past_the_corner(self):
        # a wall at x = 30 that ends at z = 40: sliding along it, the bot is back on its way
        # (30 degrees) within the direction hold once it is past the end
        with Open(wall=30.0, corner=40.0):
            b = Body()
            b.steer_mode = ("world", math.radians(30.0))
            recs = drive(b, 4.0)
        past = [r for r in recs if r[3][0] > 0.0 and b.pos[2] > 40.0]
        self.assertTrue(past)
        self.assertGreater(b.pos[0], 60.0, 'went on along its way after the corner')

    def test_dead_stop_holds_neutral(self):
        with Open(wall=30.0, slide=False):
            b = Body()
            recs = drive(b, 5.0)
        changes, blips, reversals = counts(recs)
        self.assertEqual(blips, 0)
        # never "run" on the sticks over a step that did not happen for more than the one pass
        # that found the wall
        run, worst = 0, 0
        for r in recs:
            run = run + 1 if r[2] != (0, 0) and math.hypot(*r[3]) == 0.0 else 0
            worst = max(worst, run)
        self.assertLessEqual(worst, 1)
        self.assertIn('watchdog_1', b.stats)          # the refusal feeds the fail-safe

    def test_stage_one_steps_aside(self):
        with Open(wall=5.0):
            b = Body()
            b.pos = (0.0, 0.0, 0.0)
            b.side_step(0.0)
        d = b.slide[1]
        self.assertAlmostEqual(abs(wrap_angle(d)), math.pi / 2.0, places=3)

    def test_switch_off_leaves_sticks_alone(self):
        switches._values = dict(switches.DEFAULTS, steady_steer=False)
        with Open():
            b = Body()
            b.steer_mode = None
            b.stick = (127, 127)
            drive(b, 0.5)
        self.assertEqual(b.stick, (127, 127))


if __name__ == '__main__':
    unittest.main()
