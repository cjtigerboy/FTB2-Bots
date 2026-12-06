"""Random looks (runner/looks.py): team-legal, varied, deterministic per seed, CRC in step."""
import random
import struct
import unittest

from ftb2proto import client as C
from ftb2proto.messages import parse_messages
from runner import looks


class LookTests(unittest.TestCase):
    def test_500_legal_and_varied(self):
        for mask in (0x40000001, 0x80000100):
            seen = set()
            for seed in range(500):
                lk = looks.make_look(mask, random.Random(seed))
                self.assertEqual(len(lk), 18)
                self.assertTrue(looks.legal(lk, mask), (mask, lk.hex()))
                seen.add(lk)
            self.assertGreater(len(seen), 400)
            types = {struct.unpack_from('<H', lk)[0] for lk in seen}
            self.assertEqual(types, set(looks.TEAM_TYPES[mask]))

    def test_deterministic_and_crc(self):
        a = looks.make_look(0x80000100, random.Random(7))
        b = looks.make_look(0x80000100, random.Random(7))
        self.assertEqual(a, b)
        msg = parse_messages(C.seal_object(1, 102, (0.0, 0.0, 0.0), 0x80000100, look=a))[0]
        f = dict(msg.decoded.fields)
        self.assertEqual(bytes(f[35]), a)
        self.assertEqual(f[3], C.character_crc(a))

    def test_brain_type_honoured(self):
        class App:
            character_type = 'seal_ghillie_mp'
            head = torso = pants = None
        lk = looks.make_look(0x40000001, random.Random(1), App())
        self.assertEqual(struct.unpack_from('<H', lk)[0], 3)


if __name__ == '__main__':
    unittest.main()
