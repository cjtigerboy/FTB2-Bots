"""FTB513 full_join_list: with full_rows set the room counts never drop under it, even late at
night when the crowd scaling would show fewer, and full_rows 0 leaves the settings as they were."""
import types
import unittest

from lobbies import fake_lobbies as F


class FullJoinList(unittest.TestCase):
    def test_floor(self):
        lob = F.FakeLobbies(F.Settings(rooms_min=3, rooms_start=4, rooms_max=5, full_rows=10))
        self.assertGreaterEqual(lob.s.rooms_min, 10)
        self.assertGreaterEqual(lob.s.rooms_start, 10)
        self.assertGreaterEqual(lob.s.rooms_max, 13)

    def test_off(self):
        lob = F.FakeLobbies(F.Settings(rooms_min=3, rooms_start=4, rooms_max=5, full_rows=0))
        self.assertLessEqual(lob.s.rooms_min, 3)

    def test_gap_filled_at_once(self):
        lob = F.FakeLobbies(F.Settings(full_rows=10))
        opened = []

        def room():
            return types.SimpleNamespace(closes_at=1e9, next_change=1e9, players=8, opened=99.0)

        def fake_open(now, at_start=False):
            opened.append(now)
            lob.rooms.append(room())
        lob.open_room = fake_open
        lob.rooms = [room() for _ in range(6)]
        lob.next_room = 500.0                   # not the first pass; the next ordinary new room is later
        lob.tick(now=100.0)
        self.assertEqual(len(lob.rooms), lob.s.rooms_min)
        self.assertEqual(opened, [100.0] * (lob.s.rooms_min - 6))


if __name__ == "__main__":
    unittest.main()
