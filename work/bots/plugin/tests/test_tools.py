"""FTB357: soldier decoding, the position readout and the test tools (spectator cam, mark and
recall), against the fake debugger with three made-up soldiers. No PPSSPP is started.

  python -m unittest discover -s plugin/tests -t .      (from work/bots)
"""
import json
import math
import struct
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from fake_ppsspp import FakePPSSPP, BASE            # noqa: E402
from plugin import soldiers as S                    # noqa: E402
from plugin.dbg import Debugger                     # noqa: E402
from plugin.readout import Readout                  # noqa: E402
from plugin.spectate import TestTools               # noqa: E402

LIST = 0x08D58910


def put(mem, addr, data):
    mem[addr - BASE:addr - BASE + len(data)] = data


def soldier(mem, addr, obj, pos, yaw_deg, team, posture):
    h = math.radians(yaw_deg) / 2
    put(mem, addr, struct.pack("<I", obj))
    put(mem, addr + S.POS, struct.pack("<3f", *pos))
    put(mem, addr + S.QUAT, struct.pack("<4f", 0.0, math.sin(h), 0.0, math.cos(h)))
    put(mem, addr + S.TEAM, struct.pack("<I", team))
    put(mem, addr + S.POSTURE, struct.pack("<I", posture << 18))


class FakeMemory(FakePPSSPP):
    """The fake debugger with a 0x600000 memory so the body list and the focus pointer fit."""

    def __init__(self):
        super().__init__()
        self.mem = bytearray(0x600000)


class ToolsTest(unittest.TestCase):
    def setUp(self):
        self.pp = FakeMemory()
        m = self.pp.mem
        self.ptrs = [0x08A00000, 0x08A08000, 0x08A10000]
        soldier(m, self.ptrs[0], 4, (621.2, 45.6, 1316.8), 0.0, 0x40000001, 1)
        soldier(m, self.ptrs[1], 102, (100.0, 4.6, 200.0), 90.0, 0x80000100, 2)
        soldier(m, self.ptrs[2], 202, (300.0, 4.6, 400.0), 270.0, 0x80000100, 0)
        vec = 0x08B00000
        put(m, vec, struct.pack("<3I", *self.ptrs))
        put(m, LIST, struct.pack("<II", vec, vec + 12))
        put(m, S.FOCUS, struct.pack("<I", self.ptrs[0]))
        self.d = Debugger(self.pp.port)
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        S._cache.clear()

    def tearDown(self):
        self.d.close()
        self.pp.close()
        self.tmp.cleanup()

    def test_decode(self):
        b = S.bodies(self.d)
        self.assertEqual(sorted(b), [4, 102, 202])
        self.assertEqual(b[102][1]["pos"], [100.0, 4.6, 200.0])
        self.assertAlmostEqual(b[102][1]["yaw"], 90.0, places=1)
        self.assertAlmostEqual(b[202][1]["yaw"], 270.0, places=1)
        self.assertEqual(b[4][1]["team"], "seal")
        self.assertEqual(b[102][1]["posture"], 2)

    def test_bad_list_is_empty(self):
        put(self.pp.mem, LIST, struct.pack("<II", 0x12345678, 0x00000004))
        self.assertEqual(S.bodies(self.d), {})

    def test_readout_own_and_everyone(self):
        own, every = Readout(self.root), Readout(self.root, everyone=True)
        own.tick(self.d, 1.0)
        own.tick(self.d, 1.5)                          # same place: no second line
        S._cache.clear()
        every.tick(self.d, 1.0)
        own.stop(self.d), every.stop(self.d)
        lines = own.path.read_text().splitlines()
        self.assertEqual(len(lines), 1)
        self.assertEqual(json.loads(lines[0])["s"], [[4, 621.2, 45.6, 1316.8, 0.0, 1, "seal"]])
        rows = json.loads(every.path.read_text().splitlines()[0])["s"]
        self.assertEqual([r[0] for r in rows], [4, 102, 202])

    def test_own_readout_reads_little_and_follows_a_new_body(self):
        own = Readout(self.root)
        sizes = []
        real = self.d.read
        self.d.read = lambda a, n: (sizes.append(n), real(a, n))[1]
        own.tick(self.d, 1.0)                          # first tick finds the body
        sizes.clear()
        for k in range(1, 5):
            own.tick(self.d, 1.0 + 0.2 * k)
        self.assertLessEqual(max(sizes), 0x624)        # one body, never the heap span
        self.assertLessEqual(len(sizes), 4)
        # new round: the player's soldier is a new body somewhere else
        put(self.pp.mem, self.ptrs[0], struct.pack("<I", 999))
        new = 0x08A20000
        soldier(self.pp.mem, new, 4, (10.0, 1.0, 20.0), 0.0, 0x40000001, 1)
        vec = 0x08B00000
        put(self.pp.mem, vec, struct.pack("<3I", new, self.ptrs[1], self.ptrs[2]))
        own.tick(self.d, 3.0)
        own.stop(self.d)
        last = json.loads(own.path.read_text().splitlines()[-1])["s"]
        self.assertEqual(last, [[4, 10.0, 1.0, 20.0, 0.0, 1, "seal"]])

    def test_own_readout_request_rate(self):
        own = Readout(self.root)
        calls = []
        real = self.d.read
        self.d.read = lambda a, n: (calls.append(a), real(a, n))[1]
        t = 100.0
        for k in range(600):                           # 60 s of host ticks, standing still
            own.tick(self.d, t + 0.1 * k)
        own.stop(self.d)
        self.assertLessEqual(len(calls) / 60.0, 0.8)   # 2 a second for 5 s, then one every 2 s

    def test_follow_mark_recall(self):
        t = TestTools(self.root, log=lambda s: None)
        cmd = self.root / "plugin-cmd.json"
        cmd.write_text(json.dumps({"follow": 102}))
        t.tick(self.d, 1.0)
        self.assertEqual(struct.unpack("<I", self.d.read(S.FOCUS, 4))[0], self.ptrs[1])
        cmd.write_text(json.dumps({"mark": "corner", "follow": None}) + " ")
        t.tick(self.d, 2.0)
        self.assertEqual(struct.unpack("<I", self.d.read(S.FOCUS, 4))[0], self.ptrs[0])
        cmd.write_text(json.dumps({"goto": [1.0, 2.0, 3.0]}))
        t.tick(self.d, 3.0)
        self.assertEqual(struct.unpack("<3f", self.d.read(self.ptrs[0] + S.POS, 12)), (1.0, 2.0, 3.0))
        cmd.write_text(json.dumps({"recall": "corner"}) + "  ")
        t.tick(self.d, 4.0)
        x, y, z = struct.unpack("<3f", self.d.read(self.ptrs[0] + S.POS, 12))
        self.assertAlmostEqual(z, 1316.8, places=1)

    def test_stop_gives_the_camera_back(self):
        t = TestTools(self.root, log=lambda s: None)
        (self.root / "plugin-cmd.json").write_text(json.dumps({"follow": 202}))
        t.tick(self.d, 1.0)
        t.stop(self.d)
        self.assertEqual(struct.unpack("<I", self.d.read(S.FOCUS, 4))[0], self.ptrs[0])


if __name__ == "__main__":
    unittest.main()
