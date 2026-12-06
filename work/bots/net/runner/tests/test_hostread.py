"""The watchers' safe host reader: merged reads, backoff, giving up, no fake zero audits."""
import base64
import os
import sys
import unittest

RIG = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'rig')
sys.path.insert(0, os.path.abspath(RIG))
import hostread as H  # noqa: E402


class FakeDbg:
    def __init__(self, mem=None, silent=False):
        self.mem = mem or bytes(range(256)) * 4096          # 1 MB from 0x08800000
        self.silent = silent
        self.calls = []

    def call(self, event, timeout=15, **params):
        self.calls.append((event, params))
        if self.silent:
            raise TimeoutError(event)
        if event == "cpu.status":
            return {"stepping": False}
        a = params["address"] - 0x08800000
        return {"base64": base64.b64encode(self.mem[a:a + params["size"]]).decode()}

    def close(self):
        pass


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


class HostReadTests(unittest.TestCase):
    def test_merge_ranges(self):
        self.assertEqual(H.merge_ranges([(0x100, 0x80), (0x200, 0x80), (0x9000, 0x80)], gap=0x1000),
                         [(0x100, 0x280), (0x9000, 0x9080)])
        spans = H.merge_ranges([(i * 0x1000, 0x80) for i in range(100)], gap=0x1000, cap=0x10000)
        self.assertTrue(all(hi - lo <= 0x10000 for lo, hi in spans))

    def test_read_many_is_few_requests_and_exact(self):
        dbg = FakeDbg()
        h = H.HostReader(1, connect=lambda port: dbg)
        ranges = [(0x08800000 + i * 0x200, 0x80) for i in range(32)]        # 32 soldiers' states
        got = h.read_many(ranges)
        self.assertEqual(len([c for c in dbg.calls if c[0] == "memory.read"]), 1)
        for a, n in ranges:
            o = a - 0x08800000
            self.assertEqual(got[a], dbg.mem[o:o + n])

    def test_backoff_then_give_up(self):
        clock = Clock()
        dbg = FakeDbg(silent=True)
        h = H.HostReader(1, clock=clock, connect=lambda port: dbg)
        for rnd in range(H.ROUNDS_TO_GIVE_UP):
            for _ in range(H.FAILS_PER_ROUND):
                with self.assertRaises(H.HostUnavailable):
                    h.read(0x08800000, 16)
            if rnd < H.ROUNDS_TO_GIVE_UP - 1:
                self.assertFalse(h.available())
                n = len(dbg.calls)
                with self.assertRaises(H.HostUnavailable):
                    h.read(0x08800000, 16)                  # no request while backing off
                self.assertEqual(len(dbg.calls), n)
                clock.t += H.BACKOFF_S
                self.assertTrue(h.available())
        self.assertTrue(h.gave_up)
        self.assertFalse(h.available())

    def test_one_answer_resets_the_count(self):
        dbg = FakeDbg()
        h = H.HostReader(1, connect=lambda port: dbg)
        dbg.silent = True
        for _ in range(H.FAILS_PER_ROUND - 1):
            with self.assertRaises(H.HostUnavailable):
                h.paused()
        dbg.silent = False
        h.paused()
        dbg.silent = True
        for _ in range(H.FAILS_PER_ROUND - 1):
            with self.assertRaises(H.HostUnavailable):
                h.paused()
        self.assertTrue(h.available())


if __name__ == '__main__':
    unittest.main()
