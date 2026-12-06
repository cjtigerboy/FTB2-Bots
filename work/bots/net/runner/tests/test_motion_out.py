"""Motion output with the send clock, played against the other screen's model (the scorer's
Track): late passes give no bursts and no step beyond the real speed, and on a route recorded
from a real session, with stops, turns and wall slides, the sticks describe the movement on
every update."""
import math
import os
import random
import sys
import unittest

NET = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if NET not in sys.path:
    sys.path.insert(0, NET)

from rig.motion_audit import Track, score_track  # noqa: E402
from runner import coords  # noqa: E402
from runner import motion_out as MO  # noqa: E402
from runner.sendclock import SendClock, position_due, PERIOD_S  # noqa: E402
from runner.tests.test_motion_data import ROUTE  # noqa: E402

MAX_TURN = math.radians(150.0)      # the runner's turn rate
DRIFT_TOL = 5.0                     # units: the scorer's "pull" line (0.5 m)
WALL_TOL = 6.0                      # among walls with late passes: the pass that meets the wall is not foreseen


def wrap(a):
    return (a + math.pi) % (2.0 * math.pi) - math.pi


class Steering:
    """Stands in for the runner's steering as agreed for smooth sending: the pad is worked out
    against the heading that is sent, in one of eight directions, at run, and a direction is held
    for 0.3 s before the next one; a release is taken at once."""

    def __init__(self, hold=0.3):
        self.hold = hold
        self.cur = (0, 0)
        self.t = -9.0

    def pad(self, now, line, yaw):
        if line is None:
            self.cur = (0, 0)
            return self.cur
        want = MO.sticks_for(line[0] * 60.0, line[1] * 60.0, yaw)
        if want != self.cur and (self.cur == (0, 0) or now - self.t >= self.hold):
            self.cur, self.t = want, now
        return self.cur


class Sim:
    """A soldier in a world of boxes, sending as the runner does with the two hooks in place
    (hooks=False: the runner before them, for comparison)."""

    def __init__(self, boxes=(), hooks=True):
        self.boxes = boxes
        self.pos = [0.0, 0.0]
        self.yaw = 0.0
        self.out = MO.MotionOut()
        self.clock = SendClock()
        self.seen = Track()                 # the other screen
        self.hooks = hooks
        self.sent_xz = None
        self.sent_head = None
        self.sent_sticks = None
        self.head_t = self.sticks_t = -9.0
        self.old_pos_t = -9.0
        self.t = None
        self.sends = []                     # (t, x, z)
        self.slides = self.blocks = 0
        self.changed = 0                    # passes where the sticks were not the pad although the way was free

    def free(self, x, z):
        return not any(x0 <= x <= x1 and z0 <= z <= z1 for x0, z0, x1, z1 in self.boxes)

    def move(self, dx, dz):
        x, z = self.pos
        if self.free(x + dx, z + dz):
            self.pos = [x + dx, z + dz]
            return dx, dz
        if abs(dx) > 1e-9 and self.free(x + dx, z):          # slide along the wall
            self.pos = [x + dx, z]
            self.slides += 1
            return dx, 0.0
        if abs(dz) > 1e-9 and self.free(x, z + dz):
            self.pos = [x, z + dz]
            self.slides += 1
            return 0.0, dz
        self.blocks += 1
        return None

    def start(self, t, yaw=0.0):
        self.t = t
        self.yaw = yaw
        self.out.reset(t)
        self.clock.reset(t)
        self.seen.update(t, {11: coords.yaw_to_heading(yaw), 0: self.pos[0], 2: self.pos[1]}, respawn=True)
        self.sent_xz = tuple(self.pos)
        self.sent_head = coords.yaw_to_heading(yaw)
        self.clock.due(t)

    def turn_to(self, now, target_yaw):
        dt = now - self.t
        self.t = now
        self.yaw = wrap(self.yaw + max(-MAX_TURN * dt, min(MAX_TURN * dt, wrap(target_yaw - self.yaw))))
        return dt

    def run_pass(self, now, fwd, side, stance="stand", dt=0.02):
        """One pass: the heading was turned already (turn_to), the pad is against it."""
        if self.t is None or self.t < now:
            self.t = now
        if self.hooks:
            slides, blocks = self.slides, self.blocks
            self.out.step(now, fwd, side, self.yaw, stance, self.move)
            sticks = self.out.sticks
            moving = self.out.moving()
            if (slides, blocks) == (self.slides, self.blocks) and sticks != (fwd, side):
                self.changed += 1
            due = self.clock.due(now) and position_due(self.sent_xz, self.pos, moving)
        else:
            # the runner before the hooks: at most 0.1 s walked a pass, position every 0.12 s once
            # it moved 2 units on an axis
            d = MO.pad_direction(fwd, side, self.yaw)
            if d is not None:
                step = MO.stick_speed(fwd, side, stance) * min(0.1, dt)
                self.move(d[0] * step, d[1] * step)
            sticks = (fwd, side)
            far = max(abs(self.pos[0] - self.sent_xz[0]), abs(self.pos[1] - self.sent_xz[1]))
            due = now - self.old_pos_t >= 0.12 and (far > 2.0 or (sticks == (0, 0) and far > 0.0))
            if due:
                self.old_pos_t = now
        # send set, in the runner's order: position, heading and turn stick, sticks
        if due:
            self.seen.update(now, {0: self.pos[0], 2: self.pos[1]})
            self.sent_xz = tuple(self.pos)
            self.sends.append((now, self.pos[0], self.pos[1]))
        head = coords.yaw_to_heading(self.yaw)
        # heading at its own beat, and with every stick change: the sticks were worked out against it
        if head != self.sent_head and (now - self.head_t >= 0.1 or (self.hooks and sticks != self.sent_sticks)):
            self.seen.update(now, {11: head, 19: self.out.turn(now, self.yaw)})
            self.sent_head = head
            self.head_t = now
        if sticks != self.sent_sticks or now - self.sticks_t >= 1.5:
            self.seen.update(now, {18: sticks[0], 20: sticks[1]})
            self.sent_sticks = sticks
            self.sticks_t = now


def passes(rng, seconds, late=0.15, chance=0.3):
    """Pass times of a 20 ms loop where some passes come up to `late` seconds late."""
    t, out = 0.0, []
    while t < seconds:
        t += 0.02 + (rng.uniform(0.0, late) if late and rng.random() < chance else 0.0)
        out.append(t)
    return out


def route_at(t, i):
    while i + 1 < len(ROUTE) and ROUTE[i + 1][0] <= t:
        i += 1
    return i


class LatePassTests(unittest.TestCase):
    def play(self, seed, late=0.15, hooks=True):
        rng = random.Random(seed)
        sim = Sim(hooks=hooks)
        sim.start(0.0)
        pushed = 0.0
        last = 0.0
        for t in passes(rng, 40.0, late=late):
            # run, with a turn of the heading every few seconds and two stops
            stop = 10.0 <= t < 11.0 or 25.0 <= t < 26.5
            if not stop:
                pushed += t - last
            last = t
            dt = sim.turn_to(t, math.radians(90.0) * int(t // 4.0))
            sim.run_pass(t, 0 if stop else 127, 0, dt=dt)
        return sim, pushed

    def test_no_bursts_and_no_step_beyond_speed(self):
        for seed in range(8):
            sim, pushed = self.play(seed)
            gaps = [b[0] - a[0] for a, b in zip(sim.sends, sim.sends[1:])]
            self.assertGreaterEqual(min(gaps), PERIOD_S * 0.5 - 1e-9, 'burst')
            for a, b in zip(sim.sends, sim.sends[1:]):
                speed = math.hypot(b[1] - a[1], b[2] - a[2]) / (b[0] - a[0])
                self.assertLessEqual(speed, MO.FORWARD + 0.01, 'a step beyond the real speed at %.2f s' % b[0])

    def test_no_time_is_lost_to_late_passes(self):
        """The body before walked at most 0.1 s a pass and fell behind the other screen after every
        late pass. Now the distance covered is the speed times the time the pad was pushed."""
        sim, pushed = self.play(3)
        path = sum(math.hypot(b[1] - a[1], b[2] - a[2]) for a, b in zip(sim.sends, sim.sends[1:]))
        self.assertGreater(path, 0.97 * MO.FORWARD * pushed)
        self.assertEqual(sim.out.stats["dropped_s"], 0.0)
        old, pushed_old = self.play(3, hooks=False)
        path_old = sum(math.hypot(b[1] - a[1], b[2] - a[2]) for a, b in zip(old.sends, old.sends[1:]))
        self.assertLess(path_old, 0.95 * MO.FORWARD * pushed_old, 'the comparison should show the loss')

    def test_other_screen_stays_in_step(self):
        for seed in range(8):
            sim, _ = self.play(seed)
            errs = [i["err"] for i in sim.seen.intervals]
            self.assertGreater(len(errs), 200)
            self.assertLess(max(errs), DRIFT_TOL, 'the other screen would pull the soldier')
            old, _ = self.play(seed, hooks=False)
            self.assertGreater(max(i["err"] for i in old.seen.intervals), DRIFT_TOL, 'the comparison should show pulls')

    def test_stall_is_walked_up_to_the_cap(self):
        sim = Sim()
        sim.start(0.0)
        t = 0.0
        for _ in range(50):
            t += 0.02
            sim.run_pass(t, 127, 0)
        x0 = sim.pos[0]
        sim.run_pass(t + 0.3, 127, 0)                         # the fleet-wide stall seen in the logs: 0.3 s
        self.assertAlmostEqual(sim.pos[0] - x0, MO.FORWARD * 0.3, delta=0.5)
        x1 = sim.pos[0]
        sim.run_pass(t + 0.3 + 3.0, 127, 0)                   # a long freeze is not walked blind
        self.assertAlmostEqual(sim.pos[0] - x1, MO.FORWARD * MO.MAX_CATCH_UP_S, delta=0.5)
        self.assertAlmostEqual(sim.out.stats["dropped_s"], 3.0 - MO.MAX_CATCH_UP_S, places=6)


class RecordedRouteTests(unittest.TestCase):
    # pillars the route runs into: 30 x 30 units every 90
    BOXES = [(x - 15.0, z - 15.0, x + 15.0, z + 15.0) for x in range(-900, 901, 90) for z in range(-900, 901, 90)
             if (x, z) != (0, 0)]

    def play(self, hooks, seed=5, late=0.06):
        """The recorded wishes (where the bot wanted to go and where it looked), steered as agreed,
        through the body and the send set."""
        rng = random.Random(seed)
        sim = Sim(self.BOXES, hooks=hooks)
        steer = Steering()
        sim.pos = [45.0, 45.0]
        sim.start(0.0, coords.heading_to_yaw(ROUTE[0][3]))
        i = 0
        for t in passes(rng, ROUTE[-1][0], late=late, chance=0.2):
            i = route_at(t, i)
            _, fwd, side, head = ROUTE[i]
            look = coords.heading_to_yaw(head)
            dt = sim.turn_to(t, look)
            pad = steer.pad(t, MO.pad_direction(fwd, side, look), sim.yaw)
            sim.run_pass(t, pad[0], pad[1], dt=dt)
        return sim

    def test_sticks_describe_the_movement_on_every_update(self):
        for seed in range(5, 13):
            sim = self.play(True, seed)
            self.assertGreater(sim.slides, 20, 'the route should meet walls')
            errs = sorted(i["err"] for i in sim.seen.intervals)
            self.assertGreater(len(errs), 150)
            worst = max(sim.seen.intervals, key=lambda i: i["err"])
            self.assertLess(worst["err"], WALL_TOL, 'drift %.1f units at %.2f s' % (worst["err"], worst["t1"]))
            self.assertLess(errs[int(len(errs) * 0.95)], 3.0)
            s = score_track(sim.seen, [])
            self.assertLessEqual(sum(s["pulls"].values()), 1)
            self.assertEqual(s["bursts"], 0)
            self.assertEqual(s["spikes"], 0)

    def test_before_the_hooks_walls_pulled(self):
        pulls = sum(score_track(self.play(False, seed).seen, [])["pulls"].get("wall", 0) for seed in (5, 6, 7))
        self.assertGreater(pulls, 6, 'pushing into a wall with the sticks on full: the other screen runs ahead')

    def test_direction_is_never_changed_on_free_ground(self):
        """The steering's pad goes out as it is: the body adds no smoothing and no direction of its
        own. Only a wall (slide or block) changes the sticks."""
        sim = self.play(True)
        self.assertEqual(sim.changed, 0)
        open_ground = Sim()
        open_ground.start(0.0)
        t = 0.0
        for i in range(500):
            t += 0.02
            pad = ((127, 0), (127, 127), (0, -127), (0, 0), (-127, 0), (64, 0), (0, 76))[(i // 7) % 7]
            open_ground.run_pass(t, pad[0], pad[1])
            self.assertEqual(open_ground.out.sticks, pad)

    def test_sent_sticks_match_real_velocity(self):
        """Directly, without the scorer: at full speed the velocity the sent sticks stand for is
        the velocity the body had, or the sticks are released."""
        sim = Sim(self.BOXES)
        steer = Steering()
        sim.pos = [45.0, 45.0]
        sim.start(0.0, coords.heading_to_yaw(ROUTE[0][3]))
        i, off, checked = 0, 0, 0
        t = 0.0
        while t < ROUTE[-1][0]:
            t += 0.02
            i = route_at(t, i)
            _, fwd, side, head = ROUTE[i]
            look = coords.heading_to_yaw(head)
            sim.turn_to(t, look)
            before = sim.out.pad
            pad = steer.pad(t, MO.pad_direction(fwd, side, look), sim.yaw)
            sim.run_pass(t, pad[0], pad[1])
            o = sim.out
            if o.sticks == (0, 0) or o.gain < 1.0 or pad != before:
                continue                                      # released, building up speed, or a new pad from now on
            v = MO.stick_velocity(o.sticks[0], o.sticks[1], sim.yaw, "stand")
            checked += 1
            if math.hypot(v[0] - o.vel[0], v[1] - o.vel[1]) > 0.4 * MO.FORWARD:
                off += 1
        self.assertGreater(checked, 300)
        self.assertLess(off / checked, 0.02)


class PadTests(unittest.TestCase):
    def free(self):
        pos = [0.0, 0.0]

        def move(dx, dz):
            pos[0] += dx
            pos[1] += dz
            return dx, dz
        return pos, move

    def steady(self, pad, stance="stand"):
        """Units/s between 1 s and 3 s of a held pad, and the sticks sent."""
        pos, move = self.free()
        out = MO.MotionOut()
        out.reset(0.0)
        t, at1 = 0.0, None
        for i in range(150):
            t += 0.02
            out.step(t, pad[0], pad[1], 0.0, stance, move)
            if i == 49:
                at1 = tuple(pos)
        return math.hypot(pos[0] - at1[0], pos[1] - at1[1]) / 2.0, out.sticks

    def test_speeds_by_direction(self):
        for pad, speed in (((127, 0), 58.0), ((0, 127), 38.0), ((0, -127), 38.0), ((-127, 0), 40.0), ((127, 127), 62.0)):
            got, sticks = self.steady(pad)
            self.assertAlmostEqual(got, speed, delta=0.05)
            self.assertEqual(sticks, pad)

    def test_stance_and_walk_scale_speed(self):
        self.assertAlmostEqual(self.steady((127, 0), "crouch")[0], 29.0, delta=0.05)
        self.assertAlmostEqual(self.steady((127, 0), "prone")[0], 11.6, delta=0.05)
        self.assertAlmostEqual(self.steady((MO.WALK, 0))[0], 58.0 * 0.826, delta=0.1)

    def test_speed_builds_up_and_runs_down_over_a_few_passes(self):
        pos, move = self.free()
        out = MO.MotionOut()
        out.reset(0.0)
        t = 0.0
        steps = []
        for i in range(30):
            t += 0.02
            x = pos[0]
            out.step(t, 127 if i < 15 else 0, 0, 0.0, "stand", move)
            steps.append(pos[0] - x)
        self.assertEqual(steps[0], 0.0, 'the pad given in a pass counts from that pass on')
        self.assertTrue(0.0 < steps[1] < steps[2] < steps[3] < steps[4] < 58.0 * 0.02 + 1e-9, steps[:6])
        self.assertAlmostEqual(steps[8], 58.0 * 0.02, places=6)
        self.assertEqual(out.sticks, (0, 0))
        tail = sum(steps[16:])
        self.assertTrue(1.0 < tail < 4.0, 'a short slide after the release (real client: about 4 units)')
        self.assertFalse(out.moving())
        self.assertLess(58.0 * 0.3 - sum(steps[:15]), 4.0, 'at most 0.4 m behind a start with no build-up')

    def test_blocked_sends_released_sticks(self):
        out = MO.MotionOut()
        out.reset(0.0)
        t = 0.0
        for _ in range(20):
            t += 0.02
            out.step(t, 127, 0, 0.0, "stand", lambda dx, dz: None)
        self.assertEqual(out.sticks, (0, 0))
        self.assertTrue(out.blocked)

    def test_wall_slide_sends_the_slides_direction(self):
        """Running at 45 degrees into a wall that only lets the soldier move along x: the sticks
        become a walk along the wall, not a run into it."""
        out = MO.MotionOut()
        out.reset(0.0)
        yaw = math.radians(45.0)
        t = 0.0
        for _ in range(30):
            t += 0.02
            out.step(t, 127, 0, yaw, "stand", lambda dx, dz: (dx, 0.0))
        self.assertEqual(out.sticks, (MO.WALK, -MO.WALK), 'forward and right of a soldier facing 45 degrees: along +x')
        v = MO.stick_velocity(out.sticks[0], out.sticks[1], yaw, "stand")
        self.assertLess(math.hypot(v[0] - out.vel[0], v[1] - out.vel[1]), 12.0)

    def test_slow_scrape_sends_released_sticks(self):
        """Almost straight into a wall: the soldier creeps along it; the other screen gets the
        creep as positions, not as a run."""
        out = MO.MotionOut()
        out.reset(0.0)
        yaw = math.radians(80.0)
        t = 0.0
        for _ in range(30):
            t += 0.02
            out.step(t, 127, 0, yaw, "stand", lambda dx, dz: (dx, 0.0))
        self.assertEqual(out.sticks, (0, 0))
        self.assertTrue(out.moving())

    def test_reversal_keeps_no_speed_and_a_small_turn_keeps_it(self):
        pos, move = self.free()
        out = MO.MotionOut()
        out.reset(0.0)
        t = 0.0
        for _ in range(50):
            t += 0.02
            out.step(t, 127, 0, 0.0, "stand", move)
        self.assertEqual(out.gain, 1.0)
        out.step(t + 0.02, 127, 0, math.radians(10.0), "stand", move)      # the heading turned a little
        self.assertEqual(out.gain, 1.0)
        out.step(t + 0.04, -127, 0, math.radians(10.0), "stand", move)
        self.assertEqual(out.gain, 0.0)
        self.assertEqual(out.sticks, (-127, 0))

    def test_late_pass_walks_the_old_pad(self):
        """A new pad counts from now on: the time a late pass took is walked the way the other
        screen was told, not the new way."""
        pos, move = self.free()
        out = MO.MotionOut()
        out.reset(0.0)
        t = 0.0
        for _ in range(50):
            t += 0.02
            out.step(t, 127, 0, 0.0, "stand", move)
        x, z = pos
        out.step(t + 0.15, 0, 127, 0.0, "stand", move)                   # late, and the pad now says left
        self.assertAlmostEqual(pos[0] - x, 58.0 * 0.15, delta=0.01)
        self.assertAlmostEqual(pos[1] - z, 0.0, delta=0.01)
        self.assertEqual(out.sticks, (0, 127))

    def test_turn_stick_returns_to_zero(self):
        out = MO.MotionOut()
        out.reset(0.0)
        out.turn(0.0, 0.0)
        self.assertEqual(out.turn(0.1, math.radians(15.0)), 29)          # 150 deg/s over 5.2 per unit
        self.assertEqual(out.turn(0.2, math.radians(15.0)), 0)
        self.assertEqual(out.turn(0.3, math.radians(-45.0)), -MO.TURN_MAX)

    def test_other_screens_model(self):
        m = MO.PadModel()
        dx, dz = m.advance(0.5, 127, 0, math.radians(90.0))
        self.assertAlmostEqual(dx, 0.0, places=6)
        self.assertAlmostEqual(dz, 29.0, places=6)
        self.assertEqual(m.advance(0.5, 0, 0, 0.0), (0.0, 0.0))


if __name__ == '__main__':
    unittest.main()
