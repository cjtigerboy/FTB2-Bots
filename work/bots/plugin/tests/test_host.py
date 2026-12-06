"""FTB355 plugin host: the standard-library debugger client and the host loop, against a fake
PPSSPP debugger on 127.0.0.1. No PPSSPP is started.

  python -m unittest discover -s plugin/tests -t .      (from work/bots)
"""
import sys
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from fake_ppsspp import FakePPSSPP                  # noqa: E402
from plugin import host as H                        # noqa: E402
from plugin.dbg import Debugger, DebuggerGone      # noqa: E402


class Counter:
    def __init__(self, name="counter", fail=False):
        self.name, self.fail, self.n, self.started = name, fail, 0, 0

    def start(self, dbg):
        self.started += 1

    def tick(self, dbg, now):
        self.n += 1
        if self.fail:
            raise ValueError("boom")
        dbg.write(0x08800010, bytes([self.n & 0xFF]))


def wait(cond, secs=5.0):
    end = time.time() + secs
    while time.time() < end:
        if cond():
            return True
        time.sleep(0.02)
    return False


class DebuggerTest(unittest.TestCase):
    def setUp(self):
        self.pp = FakePPSSPP()

    def tearDown(self):
        self.pp.close()

    def test_read_write_and_status(self):
        d = Debugger(self.pp.port)
        self.assertEqual(d.game_id(), "UCUS98645")
        d.write(0x08800100, b"\x01\x02\x03\x04")
        self.assertEqual(d.read(0x08800100, 4), b"\x01\x02\x03\x04")
        self.assertEqual(d.read_u32(0x08800100), 0x04030201)
        big = bytes(range(256)) * 300                  # a frame over 65535 bytes each way
        d.write(0x08800000, big)
        self.assertEqual(d.read(0x08800000, len(big)), big)
        with self.assertRaises(RuntimeError):
            d.read(0x07000000, 4)
        d.close()

    def test_nobody_listening(self):
        import socket
        s = socket.socket()
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
        s.close()                                      # a port nobody listens on
        with self.assertRaises(DebuggerGone):
            Debugger(port)


class HostTest(unittest.TestCase):
    def setUp(self):
        self.pp = FakePPSSPP()
        self.lines = []

    def tearDown(self):
        self.pp.close()

    def test_runs_features_about_ten_times_a_second(self):
        c = Counter()
        h = H.PluginHost(self.pp.port, ".", self.lines.append, features=[c])
        self.assertTrue(h.start())
        time.sleep(1.0)
        h.stop()
        self.assertTrue(6 <= c.n <= 13, c.n)
        self.assertEqual(c.started, 1)
        self.assertEqual(self.pp.mem[0x10], c.n & 0xFF)

    def test_a_failing_feature_is_switched_off_others_go_on(self):
        bad, good = Counter("bad", fail=True), Counter("good")
        h = H.PluginHost(self.pp.port, ".", self.lines.append, hz=100, features=[bad, good])
        h.start()
        self.assertTrue(wait(lambda: bad not in h.active))
        n = good.n
        self.assertTrue(wait(lambda: good.n > n + 5))
        h.stop()
        self.assertEqual(bad.n, H.FAIL_LIMIT)
        self.assertEqual(sum("bad error" in l for l in self.lines), 1)          # logged once, not every tick
        self.assertTrue(any("bad switched off" in l for l in self.lines))

    def test_reconnects_after_ppsspp_drops(self):
        c = Counter()
        h = H.PluginHost(self.pp.port, ".", self.lines.append, hz=50, features=[c])
        h.start()
        self.assertTrue(wait(lambda: c.n > 3))
        self.pp.drop_all()
        self.assertTrue(wait(lambda: c.started == 2, 8.0))
        h.stop()
        self.assertTrue(any("connection lost" in l for l in self.lines))

    def test_other_games_are_left_alone(self):
        self.pp.game_id = "ULUS10000"
        c = Counter()
        h = H.PluginHost(self.pp.port, ".", self.lines.append, features=[c])
        h.start()
        time.sleep(0.5)
        h.stop()
        self.assertEqual(c.n, 0)

    def test_switches_decide_the_features(self):
        from brain import switches
        self.assertIn("plugin_host", switches.DEFAULTS)
        for name, _ in H.registry("."):
            self.assertIn(name, switches.DEFAULTS)       # on() is True for unknown names: every feature is known
        self.assertFalse(H._switch("no_such_switch"))
        h = H.PluginHost(self.pp.port, ".", self.lines.append)
        old = switches._values
        switches._values = dict(switches.DEFAULTS, **{name: False for name, _ in H.registry(".")})
        try:
            self.assertEqual(h.build(), [])
            self.assertFalse(h.start())
        finally:
            switches._values = old


if __name__ == "__main__":
    unittest.main()
