"""FTB346 (switch room_stall): a walk out of a spawn room that gets nowhere is given up, so the
fail-safe can run.

Cloud test rig, Tripwire run-20261118-110756: bots 01 and 06 came down off the deck into the pit
under it at (89 to 104, 10, 1566 to 1587), inside the oil-rig room's walked lattice. exit_point
kept giving a place a step off that the body never reached; the walk mutes the fail-safe
(room_noted), and they stood 97 s and 86 s with no stage.
"""
import types
import unittest

from runner import bot_runner as R
from brain.tests.roles_rig import switched

PIT = (89.0, 11.0, 1583.0)
NEXT = (99.7, 10.3, 1586.7)


class Rooms(object):
    """exit_point stand-in: a place to walk to anywhere x < 300 (the room), else None."""
    def exit_point(self, nav, x, y, z):
        return NEXT if x < 300.0 else None


def body(pos=PIT):
    notes, stats = [], []
    b = types.SimpleNamespace(pos=pos, nav=object(), room_noted=False,
                              stat=stats.append, link=types.SimpleNamespace(note=notes.append))
    b.notes, b.stats = notes, stats
    return b


class RoomStallTests(unittest.TestCase):
    def setUp(self):
        self.was = R.ROOMS
        R.ROOMS = Rooms()

    def tearDown(self):
        R.ROOMS = self.was

    def walk(self, b, t0, t1, step=0.1):
        got, t = [], t0
        while t <= t1 + 1e-9:
            got.append((round(t, 1), R.HuntBot.room_exit(b, t)))
            t += step
        return got

    def test_a_walk_that_gets_nowhere_is_given_up_after_five_seconds(self):
        with switched(room_stall=True):
            b = body()
            got = self.walk(b, 0.0, 6.0)
            live = [t for t, to in got if to is not None]
            self.assertTrue(live and max(live) < R.ROOM_STALL_S + 0.11, live[-3:])
            self.assertIsNone(got[-1][1])
            self.assertFalse(b.room_noted)                   # the fail-safe runs again
            self.assertEqual(b.stats.count("room_stall"), 1)
            self.assertTrue(any("room walk stalled" in n for n in b.notes))
            # still given up a step away; walked again once 3 m off
            b.pos = (PIT[0] + 15.0, PIT[1], PIT[2])
            self.assertIsNone(R.HuntBot.room_exit(b, 6.2))
            b.pos = (PIT[0] + 40.0, PIT[1], PIT[2])
            self.assertEqual(R.HuntBot.room_exit(b, 6.3), NEXT)

    def test_a_walk_that_moves_goes_on(self):
        with switched(room_stall=True):
            b = body()
            for i in range(80):
                b.pos = (PIT[0] + 1.5 * i, PIT[1], PIT[2])    # 1.5 units a pass: 1 m in under a second
                self.assertEqual(R.HuntBot.room_exit(b, 0.1 * i), NEXT)
            self.assertEqual(b.stats.count("room_stall"), 0)

    def test_off_as_before(self):
        with switched(room_stall=False):
            b = body()
            self.assertTrue(all(to == NEXT for _, to in self.walk(b, 0.0, 8.0)))
            self.assertTrue(b.room_noted)


if __name__ == "__main__":
    unittest.main()
