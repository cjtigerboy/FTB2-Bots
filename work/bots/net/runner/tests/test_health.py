"""Health per body part as FTB2 multiplayer keeps it (runner/health.py)."""
import random
import unittest

from runner import health as H
from runner import weapons


class HealthTests(unittest.TestCase):
    def test_captured_9mm_hits(self):
        b = H.Body()
        seen = []
        for _ in range(3):
            b.hit(3, 2)                       # Clayton's 9MM_SUB Hit: damage byte 2, torso
            seen.append(b.byte(3))
        for mine, real in zip(seen, [230, 205, 179]):  # the capture, within the game's rounding
            self.assertLessEqual(abs(mine - real), 1)

    def test_one_head_hit_kills(self):
        b = H.Body()
        b.hit(0, 1)
        self.assertFalse(b.alive)
        self.assertEqual(b.lethal_part(), H.HEAD)

    def test_limb_excess_carries_to_torso(self):
        b = H.Body()
        b.hit(4, 5)                           # 35 points on a 21-point limb
        self.assertEqual(b.hp[4], 0)
        self.assertEqual(b.hp[3], 140 - 14)
        b.hit(4, 5)                           # limb empty: everything carries
        self.assertEqual(b.hp[3], 140 - 14 - 35)

    def test_torso_hits_to_kill_match_the_table(self):
        want = {'M4A1': 4, 'M16A2': 4, 'AK_47': 4, 'HK5': 7, '9MM_SUB': 10}
        for name, n in want.items():
            w = weapons.get(name)
            if w is None:
                continue
            b = H.Body()
            k = 0
            while b.alive:
                b.hit(3, int(w['hit_damage_byte_mp']))
                k += 1
            self.assertEqual(k, n, name)

    def test_wire_fields_and_reactions(self):
        b = H.Body()
        self.assertEqual([f for f, _ in b.fields()], [24, 25, 26, 27, 28, 29])
        rng = random.Random(1)
        self.assertIn(H.reaction_index(3, 'stand', rng), (80, 81))     # real standing flinch: 80
        self.assertIn(H.reaction_index(3, 'crouch', rng), (72, 73))
        self.assertEqual(H.reaction_index(1, 'prone', rng), 1 * 24 + 16)
        self.assertEqual(H.reaction_index(5, 'stand', rng), 128)


if __name__ == '__main__':
    unittest.main()
