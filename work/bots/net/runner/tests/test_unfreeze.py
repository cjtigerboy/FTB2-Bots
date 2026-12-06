"""FTB131 unfreeze guards (run 1, run-20261116-132821: bots froze with zero sticks around the
lying bomb for 90 s; the yield re-fired every 0.5 s and zero sticks reset the fail-safe).

* a yield to the group lasts YIELD_S and the bot then walks on for YIELD_REST_S;
* with the switch off the old rule still holds the bot as long as the group stays;
* held still by a yield or easing while the brain wants to move, the fail-safe keeps counting
  and fires; standing on purpose (no move wanted) still resets it.
"""
import random
import types
import unittest

from runner import bot_runner as R
from runner import coords
from brain import switches
from brain.interface import Vec3


class Mate:
    def __init__(self, obj, x):
        self.obj, self.life, self.team_mask = obj, 1, 1
        self.x, self.y, self.z = x, 0.0, 0.0


class YieldStub:
    yields = R.HuntBot.yields

    def __init__(self):
        self.pos = (0.0, 0.0, 0.0)
        self.obj_base = 1500                      # highest id in the group: the one who yields
        self.remotes = {1: Mate(302, 20.0), 2: Mate(502, -20.0)}
        self.rng = random.Random(1)
        self.stats = {}

    def vec(self, x, y, z):
        return coords.to_brain(x, y, z, Vec3)

    def enemy(self, r):
        return False

    def stat(self, k, n=1):
        self.stats[k] = self.stats.get(k, 0) + n


def held_share(seconds=12.0):
    b, held, n, t = YieldStub(), 0, 0, 0.0
    while t < seconds:
        held += b.yields(t)
        n += 1
        t += 0.05
    return held / float(n)


class YieldTests(unittest.TestCase):
    def tearDown(self):
        switches._values = None

    def test_capped(self):
        switches._values = dict(switches.DEFAULTS, unfreeze=True)
        share = held_share()
        self.assertLess(share, R.YIELD_S / (R.YIELD_S + R.YIELD_REST_S) + 0.05, share)
        self.assertGreater(share, 0.0)

    def test_old_rule_holds_for_good(self):
        switches._values = dict(switches.DEFAULTS, unfreeze=False)
        self.assertGreater(held_share(), 0.9)


class HeldStub:
    integrate = R.HuntBot.integrate
    unstick = R.HuntBot.unstick
    watchdog = R.HuntBot.watchdog
    wants_to_move = R.HuntBot.wants_to_move

    def __init__(self, move):
        self.pos = (0.0, 0.0, 0.0)
        self.yaw = self.target_yaw = 0.0
        self.stick = (0, 0)
        self.raised, self.fire_t, self.spotted = False, -99.0, None
        self.last_intent = types.SimpleNamespace(move=move)
        self.stats, self.notes, self.calls = {}, [], []
        self.demo = types.SimpleNamespace(last_goal=types.SimpleNamespace(busy=False))
        self.link = types.SimpleNamespace(note=self.notes.append)
        me = self

        class Brain:
            state = types.SimpleNamespace(dest=None)
            nav = types.SimpleNamespace(clear=lambda: me.calls.append('clear'))

            def forget_destination(self, unreachable=False):
                me.calls.append('forget')
        self.brain = Brain()

    def stat(self, k, n=1):
        self.stats[k] = self.stats.get(k, 0) + n


def run_held(move, seconds=5.0):
    b, t = HeldStub(move), 0.0
    b.last_int = 0.0
    while t < seconds:
        t += 0.05
        b.integrate(t)
    return b


class HeldSticksTests(unittest.TestCase):
    def tearDown(self):
        switches._values = None

    def test_held_while_wanting_to_move_fires(self):
        switches._values = dict(switches.DEFAULTS, unfreeze=True)
        b = run_held(Vec3(1.0, 0.0, 0.0))
        self.assertIn('watchdog_1', b.stats)
        self.assertIn('watchdog_2', b.stats)

    def test_standing_on_purpose_is_left_alone(self):
        switches._values = dict(switches.DEFAULTS, unfreeze=True)
        b = run_held(Vec3(0.0, 0.0, 0.0))
        self.assertEqual(b.stats, {})

    def test_old_rule_never_fires(self):
        switches._values = dict(switches.DEFAULTS, unfreeze=False)
        b = run_held(Vec3(1.0, 0.0, 0.0))
        self.assertEqual(b.stats, {})


if __name__ == '__main__':
    unittest.main()
