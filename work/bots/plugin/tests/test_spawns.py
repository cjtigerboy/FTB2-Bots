"""FTB364: the player's own spawn record moves on after every placement, against a made-up
spawn table in a plain memory fake. No PPSSPP is started.

  python -m unittest discover -s plugin/tests -t .      (from work/bots)
"""
import json
import random
import struct
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from plugin import soldiers as S                    # noqa: E402
from plugin.spawns import SpawnRotate, CELL_OFF     # noqa: E402

LO = 0x08800000


class Mem:
    def __init__(self):
        self.b = bytearray(0x0A000000 - LO)

    def read(self, a, n):
        return bytes(self.b[a - LO:a - LO + n])

    def write(self, a, d):
        self.b[a - LO:a - LO + len(d)] = d


def cell(ix, iz, grid=0):
    return grid | (ix << 6) | (iz << 19)


TABLE = 0x09067294
BODY = 0x09C6B240
VEC = 0x09B00000


class SpawnRotateTest(unittest.TestCase):
    def setUp(self):
        self.m = Mem()
        recs = []
        for side in (0, 1):
            for alt in (0, 1):
                for slot in range(16):
                    ix = 100 + slot + 40 * side
                    iz = 200 + 2 * alt
                    recs.append((cell(ix, iz), (alt << 4) | (side << 5) | 2, 0, slot))
        recs.append((cell(5, 5), 0, 1, 0))           # a group-1 record: never used
        for k, (c, fl, g, s) in enumerate(recs):
            self.m.write(TABLE + 12 * k, struct.pack("<IHBBI", c, fl, g, s, 0))
        self.recs = recs
        self.m.write(BODY, struct.pack("<I", S.HOST_OBJECT))
        self.m.write(VEC, struct.pack("<I", BODY))
        self.m.write(S.BODY_LIST, struct.pack("<II", VEC, VEC + 4))
        self.place(cell(101, 200))                   # slot 1, set 0, SEAL side
        self.tmp = tempfile.TemporaryDirectory()
        self.f = SpawnRotate(self.tmp.name, rng=random.Random(3), nav_dir="/nonexistent")

    def tearDown(self):
        self.tmp.cleanup()

    def place(self, c):
        self.m.write(BODY + CELL_OFF, struct.pack("<I", c))

    def table(self):
        return [struct.unpack("<IHBB", self.m.read(TABLE + 12 * k, 8)) for k in range(len(self.recs))]

    def test_moves_after_each_placement_and_stays_a_permutation(self):
        mine0, mine1 = TABLE + 12 * 1, TABLE + 12 * 17      # slot 1 of set 0 and of set 1
        self.f.tick(self.m, 1.0)
        self.place(cell(0, 0))                       # out of the base after the first sight
        seen = []
        for k in range(8):
            nxt = struct.unpack("<I", self.m.read(mine0, 4))[0]
            self.assertNotIn(nxt, seen[-1:])
            seen.append(nxt)
            self.place(nxt)                          # the game puts him on his slot's record
            t0 = 2.0 + 10 * k
            self.f.tick(self.m, t0)
            self.assertEqual(struct.unpack("<I", self.m.read(mine0, 4))[0], nxt)   # held while the bots pick
            self.f.tick(self.m, t0 + 7.0)
        self.assertGreaterEqual(len(set(seen)), 5)
        t = self.table()
        self.assertEqual(sorted(r[0] for r in t), sorted(r[0] for r in self.recs))   # cells only swapped
        self.assertEqual([r[2:] for r in t], [r[2:] for r in self.recs])             # group, slot untouched
        for (c, fl, g, s), orig in zip(t, self.recs):
            self.assertEqual(fl & 0x30, orig[1] & 0x30)                               # same side and set
        self.assertNotEqual(struct.unpack("<I", self.m.read(mine1, 4))[0], cell(101, 202))
        out = json.loads((Path(self.tmp.name) / "logs" / "plugin" / "next-spawn.json").read_text())
        self.assertEqual(sorted(s["set"] for s in out["spots"]), [0, 1])

    def test_no_body_no_search(self):
        self.m.write(S.BODY_LIST, struct.pack("<II", 0, 0))
        self.f.tick(self.m, 1.0)
        self.assertIsNone(self.f.table)


if __name__ == "__main__":
    unittest.main()
