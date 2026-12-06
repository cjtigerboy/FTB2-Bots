"""FTB484 ram_pace: with under 1 GB free (but over 0.3 GB) bots still join, only more slowly;
under 0.3 GB nobody is added. Player report 2026-11-19: on a PC with under 1 GB free only one bot
joined."""
import threading
import time
import unittest
from unittest import mock

from manager import settings as S
from manager import manager as M
from brain import switches


class RamPaceTest(unittest.TestCase):
    def tearDown(self):
        switches._values = None

    def _room(self, free_gb, port, offset):
        from manager.mock_host import MockRoom
        s = S.load("nonexistent.json", bots=3, stagger=0, lobby_cap=0, ready_min=5, ready_max=6, server_port=port,
                   port_offset=offset, first_index=201, wire_log=False, seed=11, seconds=60)
        stop = threading.Event()
        logs = []
        with mock.patch.object(M, "free_ram_gb", return_value=free_gb), \
                MockRoom(port, offset, host_name="Host", auto_match=1.0) as room:
            mgr = M.BotManager(s, on_log=logs.append)
            t = threading.Thread(target=mgr.run, args=(stop,), daemon=True)
            t.start()
            try:
                end = time.time() + 25
                while time.time() < end and len(room.host.report()) < 3:
                    time.sleep(0.25)
                return room.host.report(), logs
            finally:
                stop.set()
                t.join(10)

    def test_low_memory_still_fills(self):
        switches._values = dict(switches.DEFAULTS, ram_pace=True)
        rows, logs = self._room(0.5, 27415, 21200)
        self.assertEqual(len(rows), 3, logs[-10:])

    def test_almost_none_adds_nobody(self):
        switches._values = dict(switches.DEFAULTS, ram_pace=True)
        rows, logs = self._room(0.1, 27416, 21300)
        self.assertEqual(len(rows), 0)
        self.assertTrue(any("not adding more bots" in x for x in logs), logs[-5:])


if __name__ == "__main__":
    unittest.main()
