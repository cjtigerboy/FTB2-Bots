"""FTB523 bot_lock_on and FTB524 close_moves."""
import math
import types
import unittest

from runner import bot_runner as R  # noqa: F401  (puts the brain on the path)
from runner import close_moves as CM
from runner import lock_on as LOCK
from brain.interface import Vec3
from brain.tests.roles_rig import switched


def bot(tx=15.0, ty=0.0, yaw=0.0, seen=True, age=2.0):
    r = types.SimpleNamespace(life=1, x=tx, y=0.0, z=ty, stance="stand")
    b = types.SimpleNamespace(name="b", spotted=9, remotes={9: r}, pos=(0.0, 0.0, 0.0), yaw=yaw,
                              spotted_t=0.0, react=0.5, enemy=lambda x: True,
                              in_sight=lambda x, now: seen, vec=lambda x, y, z: Vec3(x, z, y))
    return b, age


class LockOnTests(unittest.TestCase):
    def test_locks_in_front_in_range_after_the_reaction(self):
        with switched(bot_lock_on=True):
            b, now = bot()
            self.assertIsNotNone(LOCK.target(b, now))
            self.assertIsNone(LOCK.target(b, 0.3))                       # still reacting
            self.assertIsNone(LOCK.target(bot(tx=80.0)[0], now))         # too far
            self.assertIsNone(LOCK.target(bot(yaw=math.pi)[0], now))     # behind
            self.assertIsNone(LOCK.target(bot(seen=False)[0], now))      # no clear line
        with switched(bot_lock_on=False):
            self.assertIsNone(LOCK.target(bot()[0], 2.0))

    def test_rounds_stay_inside_the_cone_plus_wobble(self):
        b, _ = bot()
        cone = math.radians(4.0)
        for _ in range(2000):
            dy, dp = LOCK.spread(b, cone)
            self.assertLess(math.hypot(dy, dp), cone * 0.5 + 5 * LOCK.LOCK_SIGMA)

    def test_aim_sits_on_him(self):
        b, _ = bot(tx=10.0, ty=10.0)
        yaw, pitch = LOCK.aim(b, b.remotes[9], 1.6, 1.8, 1.3)
        self.assertAlmostEqual(yaw, math.pi / 4, places=3)


class CloseMovesTests(unittest.TestCase):
    def test_close_fights_mostly_strafe_and_snipers_never_stand_long(self):
        with switched(close_moves=True):
            b = types.SimpleNamespace(name="c", health=1.0)
            moving = still = 0
            t = 0.0
            while t < 60.0:
                f, s = CM.sticks(b, t, 20.0, 0, 0.1, False)
                moving += bool(f or s)
                still += not (f or s)
                t += 0.05
            self.assertGreater(moving / (moving + still), 0.7)
            b = types.SimpleNamespace(name="s", health=1.0)
            run, longest, t = 0.0, 0.0, 0.0
            while t < 60.0:
                f, s = CM.sticks(b, t, 90.0, 0, 0.1, True)
                run = run + 0.05 if not (f or s) else 0.0
                longest = max(longest, run)
                t += 0.05
            self.assertLessEqual(longest, CM.SNIPE_HOLD[1] + 0.1)
            self.assertIsNone(CM.sticks(types.SimpleNamespace(name="r"), 0.0, 90.0, 0, 0.5, False))
        with switched(close_moves=False):
            self.assertIsNone(CM.sticks(types.SimpleNamespace(name="x"), 0.0, 20.0, 0, 0.5, False))


if __name__ == "__main__":
    unittest.main()


class LockStrafeTests(unittest.TestCase):
    """FTB539 lock_strafe."""

    def test_a_crossing_man_widens_the_wobble_close_in(self):
        from runner import coords
        b, _ = bot()
        r = b.remotes[9]                                  # 15 units out along x
        r.side, r.vx, r.vz = 127, 0.0, 3.0 * coords.UNITS   # 3 m/s straight across
        with switched(lock_strafe=True):
            close = LOCK.wobble(b, r, 5.0)
            far = LOCK.wobble(b, r, 40.0)
            self.assertGreater(close, far)
            self.assertGreater(close, 1.5)
            self.assertLessEqual(close, LOCK.STRAFE_MAX)
            r.side = r.fwd = 0
            self.assertEqual(LOCK.wobble(b, r, 5.0), 1.0)    # standing: the lock holds
        r.side = 127
        with switched(lock_strafe=False):
            self.assertEqual(LOCK.wobble(b, r, 5.0), 1.0)
