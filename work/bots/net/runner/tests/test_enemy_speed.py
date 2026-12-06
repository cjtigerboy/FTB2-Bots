"""FTB538 enemy_speed."""
import types
import unittest

from runner import bot_runner as R
from runner import coords
from runner import enemy_speed as ES
from brain.interface import Vec3
from brain.tests.roles_rig import switched


def bot():
    return types.SimpleNamespace(vec=lambda x, y, z: coords.to_brain(x, y, z, Vec3))


class EnemySpeedTests(unittest.TestCase):
    def test_speed_from_two_updates(self):
        r = R.Remote(5)
        r.apply([(0, 1.0), (1, 0.0), (2, 1.0)])
        r.pos_t -= 0.1                                    # the next update 0.1 s later
        r.apply([(0, 1.0 + 4.0 * coords.UNITS * 0.1)])          # 4 m/s along game x
        with switched(enemy_speed=True):
            v = ES.velocity(bot(), r, Vec3, now=r.pos_t)
            self.assertAlmostEqual(v.x, 4.0, delta=0.6)
            self.assertAlmostEqual(v.y, 0.0, places=3)
            self.assertEqual(ES.velocity(bot(), r, Vec3, now=r.pos_t + 1.0).length2d(), 0.0)   # stale
            r.life = 0
            self.assertEqual(ES.velocity(bot(), r, Vec3, now=r.pos_t).length2d(), 0.0)
        r.life = 1
        with switched(enemy_speed=False):
            self.assertEqual(ES.velocity(bot(), r, Vec3, now=r.pos_t).length2d(), 0.0)

    def test_teleport_capped(self):
        r = R.Remote(6)
        r.apply([(0, 1.0), (2, 1.0)])
        r.pos_t -= 0.1
        r.apply([(0, 5000.0)])
        with switched(enemy_speed=True):
            self.assertLessEqual(ES.velocity(bot(), r, Vec3, now=r.pos_t).length2d(), ES.MAX_MS + 1e-6)


if __name__ == "__main__":
    unittest.main()
