"""Launchers (Clayton, 2026-11-16: "MGL/Airburst ... reduce to like a 10% chance a bot will spawn
with those or use them ... the AI is lethal with those").

* about 1 bot in 10 carries any launcher (under-barrel or tube), never two;
* a launcher fires at most LAUNCH_PER_LIFE rounds a life, 25-40 s apart, never under 15 m;
* rounds land near the target, not on it: well under a quarter land inside the kill radius
  (2.5 m) at 20, 40 and 60 m;
* the kill feed weapon of a launcher round is still the round's own item id.
"""
import math
import random
import unittest

from runner import bot_runner as R
from runner import grenades as GR

KILL_UNITS = 25.0          # full kill inside 2.5 m (bot_runner.explode)


def old_aim(rng, start, target):
    tx, ty, tz = target
    d = math.hypot(tx - start[0], tz - start[2])
    k = 1.0 + rng.gauss(0.0, 0.08)
    a = math.atan2(tz - start[2], tx - start[0]) + math.radians(rng.gauss(0.0, 3.0))
    return (start[0] + math.cos(a) * d * k, ty, start[2] + math.sin(a) * d * k)


def kill_share(aim, dist, n=4000):
    rng = random.Random(9)
    start, target = (0.0, 0.0, 0.0), (dist, 0.0, 0.0)
    hits = sum(1 for _ in range(n) if math.dist(aim(rng, start, target)[::2], target[::2]) <= KILL_UNITS)
    return hits / n


class LauncherTests(unittest.TestCase):
    def test_loadout_share(self):
        from brain.catalog import Catalog
        from brain.interface import Team
        from brain.loadout import LAUNCHERS, pick_loadout
        from brain.personas import pick_persona
        cat = Catalog.load()
        for team in (Team.SEAL, Team.MERC):
            rng = random.Random(5)
            n, with_one = 1000, 0
            for _ in range(n):
                lo = pick_loadout(rng, pick_persona(rng), team, cat, None, 'DEMOLITION')
                k = sum(1 for x in lo.items() if x in LAUNCHERS)
                self.assertLessEqual(k, 1)
                with_one += k
            self.assertTrue(0.06 <= with_one / n <= 0.14, '%s: %.3f carry a launcher' % (team, with_one / n))

    def test_scatter(self):
        shares = {}
        for m in (20, 40, 60):
            before = kill_share(old_aim, m * 10.0)
            after = kill_share(lambda rng, s, t: GR.aim_point(rng, s, t, True), m * 10.0)
            shares[m] = (round(before, 2), round(after, 2))
            self.assertLess(after, 0.25, 'at %d m %.2f of rounds land in the kill radius' % (m, after))
        print('launcher rounds in the kill radius (before, after):', shares)

    def test_use_limits(self):
        self.assertGreaterEqual(R.LAUNCH_COOLDOWN[0], 25.0)
        self.assertLessEqual(R.LAUNCH_PER_LIFE, 3)
        self.assertGreaterEqual(R.LAUNCH_MIN_M, 15.0)

    def test_kill_feed_id_is_the_round(self):
        class Bot:
            rng = random.Random(1)
            stance = 'stand'
            thrown = []

            def hand_position(self):
                return (0.0, 10.0, 0.0)

            def free_object_id(self):
                return 7

            def grenade_thrown(self, g):
                self.thrown.append(g)

            def hold_item(self, *a):
                pass
        b = Bot()
        t = GR.Thrower(b, count=3, speed=GR.TUBE_SPEED, impact=True, windup=(0.0, 0.0), mode=17,
                       cooldown=R.LAUNCH_COOLDOWN)
        self.assertTrue(t.start(0.0, (300.0, 0.0, 0.0), item=172))
        t.throw(0.1)
        self.assertEqual(b.thrown[-1].item, 172)
        self.assertGreaterEqual(t.next_ok, 25.0)


if __name__ == '__main__':
    unittest.main()
