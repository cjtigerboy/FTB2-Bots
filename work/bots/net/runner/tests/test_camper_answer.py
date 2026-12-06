"""FTB330 (switch camper_answer): bots answer a man lying still who drops their teammates.

Player report, 2026-11-17: prone in a good spot he wipes the whole team, one bot after another
walking into his line; "lets add that, its worth the realism".
"""
import random
import types
import unittest

from runner import bot_runner as R  # noqa: F401  (puts the brain on the path)
from runner import camper_answer as CA
from runner import routes as RT
from brain.interface import Vec3
from brain.tests.roles_rig import switched


class Remote:
    def __init__(self, obj, x, z, stance="stand", enemy=True):
        self.obj, self.x, self.y, self.z, self.stance = obj, x, 0.0, z, stance
        self.life, self.team_mask, self.is_enemy = 1, 1, enemy


class Thrower:
    def __init__(self):
        self.busy, self.count, self.started = False, 2, []

    def start(self, now, target, lob=False, item=None, cook=0.0):
        self.started.append((target, lob))
        return True


class FakeBot:
    def __init__(self):
        self.remotes = {}
        self.pos = (0.0, 0.0, 0.0)
        self.alive, self.spotted, self.reset_t = True, None, 1.0
        self.notes, self.stats = [], []
        self.link = types.SimpleNamespace(note=self.notes.append)
        self.brain = types.SimpleNamespace(forget_destination=lambda: self.notes.append("forgot"))
        self.thrower = Thrower()
        self.rng = random.Random(1)
        self.routes = types.SimpleNamespace(camper=None)
        self.t = [0.0]
        self.clock = lambda: self.t[0]

    def enemy(self, r):
        return r.is_enemy

    def stat(self, k):
        self.stats.append(k)

    @staticmethod
    def vec(x, y, z):
        return Vec3(x / 10.0, z / 10.0, y / 10.0)


def lie_still(bot, r, seconds):
    t = bot.t[0]
    while bot.t[0] < t + seconds:
        CA.track(r, bot.t[0])
        bot.t[0] += 0.1


class CamperAnswerTests(unittest.TestCase):
    def test_prone_or_still_killer_is_marked_a_walker_is_not(self):
        with switched(camper_answer=True):
            b = FakeBot()
            prone = b.remotes[4] = Remote(4, 200.0, 0.0, "prone")
            self.assertTrue(CA.seen_kill(b, 4, 0.0))
            self.assertEqual(b.camper["obj"], 4)
            self.assertIn("camper_marked", b.stats)
            self.assertIn("forgot", b.notes)
            self.assertIsNotNone(b.routes.camper)
            b = FakeBot()
            walker = b.remotes[5] = Remote(5, 200.0, 0.0)
            for i in range(40):
                walker.x += 5.0
                CA.track(walker, b.t[0])
                b.t[0] += 0.1
            self.assertFalse(CA.seen_kill(b, 5, b.t[0]))
            still = b.remotes[6] = Remote(6, 300.0, 0.0)
            lie_still(b, still, 4.0)
            self.assertTrue(CA.seen_kill(b, 6, b.t[0]))
            self.assertIs(prone.stance, "prone")

    def test_mark_ends_after_mark_s_or_his_death_or_a_round_reset(self):
        with switched(camper_answer=True):
            b = FakeBot()
            r = b.remotes[4] = Remote(4, 200.0, 0.0, "prone")
            CA.seen_kill(b, 4, 0.0)
            self.assertIsNotNone(CA.active(b, CA.MARK_S - 1.0))
            self.assertIsNone(CA.active(b, CA.MARK_S + 0.1))
            CA.seen_kill(b, 4, 50.0)
            r.life = 2
            self.assertIsNone(CA.active(b, 51.0))
            r.life = 1
            CA.seen_kill(b, 4, 60.0)
            b.reset_t = 59.0
            self.assertIsNone(CA.active(b, 61.0))

    def test_one_frag_at_his_spot_in_range_none_near_a_mate(self):
        with switched(camper_answer=True):
            b = FakeBot()
            b.remotes[4] = Remote(4, 200.0, 0.0, "prone")
            CA.seen_kill(b, 4, 0.0)
            self.assertTrue(CA.maybe_nade(b, 1.0))
            self.assertEqual(b.thrower.started[0], ((200.0, 0.0, 0.0), True))
            self.assertFalse(CA.maybe_nade(b, 2.0))              # one a mark
            b = FakeBot()
            b.remotes[4] = Remote(4, 200.0, 0.0, "prone")
            b.remotes[7] = Remote(7, 230.0, 0.0, enemy=False)     # a mate 3 m from him
            CA.seen_kill(b, 4, 0.0)
            self.assertFalse(CA.maybe_nade(b, 1.0))
            b = FakeBot()
            b.remotes[4] = Remote(4, 600.0, 0.0, "prone")         # 60 m: too far
            CA.seen_kill(b, 4, 0.0)
            self.assertFalse(CA.maybe_nade(b, 1.0))

    def test_crouch_only_on_him_past_12_m(self):
        with switched(camper_answer=True):
            b = FakeBot()
            b.remotes[4] = Remote(4, 200.0, 0.0, "prone")
            CA.seen_kill(b, 4, 0.0)
            self.assertFalse(CA.low(b, 1.0))
            b.spotted = 4
            self.assertTrue(CA.low(b, 1.0))
            b.remotes[4].x = 100.0
            self.assertFalse(CA.low(b, 1.0))

    def test_switch_off(self):
        with switched(camper_answer=False):
            b = FakeBot()
            b.remotes[4] = Remote(4, 200.0, 0.0, "prone")
            self.assertFalse(CA.seen_kill(b, 4, 0.0))
            self.assertIsNone(getattr(b, "camper", None))


class OpenWorld:
    """A flat field with a wall along y = 5 from x = -100 to 100 that blocks lines across it,
    except that the planner walks straight lines (no walls for walking)."""
    def find_path(self, a, b):
        return [a, b]

    def nearest_walkable(self, p):
        return p

    def line_of_sight(self, a, b):
        return (a.y - 5.0) * (b.y - 5.0) > 0 or not (-100 < a.x < 100)


class RoundCamperTests(unittest.TestCase):
    def test_a_way_in_his_line_goes_round_on_the_far_side(self):
        with switched(camper_answer=True):
            rv = RT.RouteVariety(OpenWorld(), random.Random(1), "rusher")
            rv.detour = False
            start, goal = Vec3(-20.0, 0.0, 0.0), Vec3(20.0, 0.0, 0.0)
            camper = Vec3(0.0, -10.0, 0.0)                         # south of the way, same side of the wall
            rv.camper = (camper, 100.0, lambda: 0.0)
            path = rv.find_path(start, goal)
            self.assertGreater(len(path), 2)
            self.assertTrue(any(p.y > 5.0 for p in path))          # by the far side of the wall
            self.assertLess(CA.exposure(rv.world, Vec3(0.0, -10.0, 0.5), path),
                            CA.exposure(rv.world, Vec3(0.0, -10.0, 0.5), [start, goal]))

    def test_no_mark_or_no_line_is_the_plain_way(self):
        with switched(camper_answer=True):
            rv = RT.RouteVariety(OpenWorld(), random.Random(1), "rusher")
            rv.detour = False
            start, goal = Vec3(-20.0, 0.0, 0.0), Vec3(20.0, 0.0, 0.0)
            self.assertEqual(rv.find_path(start, goal), [start, goal])
            rv.camper = (Vec3(0.0, 30.0, 0.0), 100.0, lambda: 0.0)   # behind the wall: no line
            self.assertEqual(rv.find_path(start, goal), [start, goal])
            rv.camper = (Vec3(0.0, -10.0, 0.0), 100.0, lambda: 200.0)  # mark over
            self.assertEqual(rv.find_path(start, goal), [start, goal])
            self.assertIsNone(rv.camper)


if __name__ == "__main__":
    unittest.main()
