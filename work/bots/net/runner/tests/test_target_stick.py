"""FTB481 target_stick: the runner's own pick stays on the man it is fighting.

Before: the nearest enemy every tick, so two enemies at about the same range made it flick between
them, and each flick restarted the reaction delay and the settling aim.
* two enemies in view, the second a little nearer: the bot stays on the first;
* the second much nearer (past 1.4x + 3 m): it changes;
* back on a man fought in the last 3 s: the short reacquire delay;
* switch off: the nearest, every tick, as before.
"""
import random
import types
import unittest

from runner import bot_runner as R  # noqa: E402
from brain import switches
from brain.interface import Vec3


class Fake:
    return_fire = R.HuntBot.return_fire
    vec = R.HuntBot.vec

    def __init__(self):
        self.pos = (0.0, 0.0, 0.0)
        self.remotes = {}
        self.gun = "AK_47"
        self.trigger = types.SimpleNamespace(max_engage=lambda: 80.0)
        self.rng = random.Random(1)
        self.stance = "stand"
        self.yaw = 0.0

    def add(self, obj, x):
        self.remotes[obj] = types.SimpleNamespace(obj=obj, life=1, x=x, y=0.0, z=0.0, stance="stand",
                                                  sight_seen_t=0.0)

    def enemy(self, r):
        return True

    def revealed(self, r):
        return True

    def in_sight(self, r, now):
        return True


def run(on, steps):
    switches._values = dict(switches.DEFAULTS, target_stick=on)
    b = Fake()
    picks, now = [], 0.0
    for a, bx in steps:
        b.remotes.clear()
        b.add(1, a)
        b.add(2, bx)
        now += 0.1
        b.return_fire(None, now)
        picks.append((b.spotted, round(b.react, 2)))
    return picks


class TargetStickTests(unittest.TestCase):
    def tearDown(self):
        switches._values = None

    def test_switch_is_on(self):
        self.assertIs(switches.DEFAULTS["target_stick"], True)

    def test_stays_on_the_man_being_fought(self):
        # 1 at 10 m is first; 2 comes in at 9 m and 8.5 m: the bot stays on 1
        picks = run(True, [(100.0, 200.0), (100.0, 90.0), (100.0, 85.0), (100.0, 95.0)])
        self.assertEqual([p[0] for p in picks], [1, 1, 1, 1])

    def test_changes_when_the_other_is_much_nearer(self):
        picks = run(True, [(100.0, 200.0), (200.0, 40.0)])
        self.assertEqual([p[0] for p in picks], [1, 2])

    def test_back_on_a_recent_target_is_quick(self):
        # 1, then 2 much nearer, then 1 much nearer again within 3 s
        picks = run(True, [(100.0, 300.0), (300.0, 40.0), (40.0, 300.0)])
        self.assertEqual([p[0] for p in picks], [1, 2, 1])
        self.assertLessEqual(picks[2][1], 0.5)

    def test_switch_off_takes_the_nearest(self):
        picks = run(False, [(100.0, 200.0), (100.0, 90.0), (100.0, 85.0), (100.0, 95.0)])
        self.assertEqual([p[0] for p in picks], [1, 2, 2, 2])


if __name__ == "__main__":
    unittest.main()
