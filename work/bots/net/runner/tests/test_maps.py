"""Map and mode from what the host announces (runner/maps.py)."""
import os
import unittest

from runner import maps as M

HERE = os.path.dirname(os.path.abspath(__file__))
HUNT = os.path.join(HERE, '..', '..', '..', '..', 're', 'capture', 'hunt-20261116-030642', 'bot.jsonl')


class MissionTableTests(unittest.TestCase):
    def test_captured_hash_is_silent_canyon_demolition(self):
        m = M.table().by_hash(0x34523B92)
        self.assertEqual((m.number, m.nav_id, m.mode), (101, 'poppy-field', 'DEMOLITION'))

    def test_every_mission_resolves_from_its_game_signal(self):
        t = M.table()
        seen = 0
        for number in range(1, 400):
            m = t.by_number(number)
            if m is None or not getattr(m, 'hash', None):
                continue
            seen += 1
            tr = M.MatchTracker(log=lambda s: None)
            tr.feed_game_signal(M.build_game_signal(m.hash))
            self.assertEqual(tr.current().number, number)
            self.assertIn(tr.current().mode, M.NAV_KEYS)
        self.assertGreaterEqual(seen, 12)

    def test_rotation_change_calls_back(self):
        t = M.table()
        a, b = t.by_number(101), t.by_number(131) or t.by_number(141)
        calls = []
        tr = M.MatchTracker(on_change=lambda old, new, src: calls.append(new.number), log=lambda s: None)
        tr.feed_lobby_info(M.build_lobby_info([a.number, b.number]))
        tr.feed_game_state([(13, 0)])
        tr.feed_game_state([(13, 1)])
        self.assertEqual(calls[-1], b.number)
        self.assertIn(a.number, calls)

    def test_fallback_until_something_is_known(self):
        tr = M.MatchTracker(log=lambda s: None)
        self.assertEqual(tr.current().number, M.FALLBACK_MISSION)


@unittest.skipUnless(os.path.isfile(HUNT), 'live hunt log not present')
class CaptureTests(unittest.TestCase):
    def test_recorded_match(self):
        from ftb2proto.capture import read_capture
        tr = M.MatchTracker(log=lambda s: None)
        for _, dg in read_capture(HUNT):
            for msg in dg.messages:
                tr.feed_message(msg)
        self.assertEqual(tr.current().number, 101)
        self.assertEqual(tr.current().nav_id, 'poppy-field')


if __name__ == '__main__':
    unittest.main()
