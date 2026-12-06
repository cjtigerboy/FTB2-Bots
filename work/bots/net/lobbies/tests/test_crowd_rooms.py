"""FTB311: tonight's regulars and clans in the Join list. Run from work/bots/net."""
import datetime as dt
import os
import random
import sys
import unittest
from unittest import mock

NET = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
for p in (NET, os.path.dirname(NET)):
    if p not in sys.path:
        sys.path.insert(0, p)

from adhoc.mock_server import MockAdhocServer             # noqa: E402
from brain import regulars as REG, switches               # noqa: E402
from lobbies import crowd_rooms as C                      # noqa: E402
from lobbies.fake_lobbies import FakeLobbies, Settings    # noqa: E402
from lobbies.room_names import MAX_BYTES, MAX_LEN, drawable, encode  # noqa: E402

FRI_PRIME = dt.datetime(2026, 11, 20, 21, 0)
OFFSET = 23000 + os.getpid() % 2000


def on(**extra):
    return mock.patch.object(switches, '_values', dict(switches.DEFAULTS, regulars=True, regular_rooms=True, **extra))


class Stub:
    """FakeLobbies without sockets: what crowd_rooms reads."""

    def __init__(self, seed):
        from lobbies.room_names import RoomNameGenerator
        from runner.maps import table
        self.rng = random.Random(seed)
        self.names = RoomNameGenerator(self.rng)
        self.missions = table()

    def _pick_mission(self):
        return self.missions.by_number(101)

    def _start_players(self, at_start):
        return 5


def busy_session(seed):
    """A crowd and a Friday night with at least two clans in rooms of their own."""
    for k in range(200):
        s = REG.reset(REG.make_world(random.Random(seed * 1000 + k)), FRI_PRIME, random.Random(k))
        if len(s.clans_away) >= 2:
            return s
    raise AssertionError('no busy night')


class CrowdRoomTests(unittest.TestCase):
    def tearDown(self):
        C.reset()
        C._owner[0] = None
        REG._session = REG._world = None

    def test_shipped_on(self):
        self.assertIs(switches.SHIPPED['regular_rooms'], True)
        self.assertIs(switches.LANDED['regular_rooms'], False)

    def test_off_gives_nothing(self):
        with mock.patch.object(switches, '_values', dict(switches.DEFAULTS, regulars=True, regular_rooms=False)):
            busy_session(1)
            self.assertIsNone(C.pick(Stub(1), True))

    def test_clans_out_tonight_have_rooms_first(self):
        with on():
            s = busy_session(2)
            lob = Stub(2)
            picks = [C.pick(lob, True) for _ in range(len(s.clans_away))]
            tags = [s.world.clans[i].tag for i in s.clans_away]
            # a clan war takes two of them in one room, so a later pick can find none waiting
            self.assertIsNotNone(picks[0])
            self.assertEqual(C._clan_rooms, set(s.clans_away))
            for p in picks:
                if p is None or C._hosts.get(p.name.lower(), (None, None))[1] is None:
                    continue                                   # none waiting: no room, or a player's room
                self.assertTrue(any(t in p.name for t in tags), p.name)
                self.assertIn(p.mission.map_name, [m for i in s.clans_away for m in s.world.clans[i].maps])

    def test_names_fit_the_list(self):
        with on():
            for seed in range(10):
                busy_session(seed)
                lob = Stub(seed)
                for _ in range(12):
                    p = C.pick(lob, True)
                    if p:
                        self.assertTrue(len(p.name) <= MAX_LEN and len(encode(p.name)) <= MAX_BYTES, p.name)
                        self.assertTrue(drawable(p.name), p.name)
                C.reset()
                C._owner[0] = None

    def test_host_is_not_seated_while_hosting_and_freed_when_room_ends(self):
        with on():
            s = busy_session(3)
            lob = Stub(3)
            hosts = []
            for _ in range(20):
                p = C.pick(lob, True)
                if p and REG.find(p.host):
                    hosts.append((p.name, p.host))
            self.assertTrue(hosts)
            free = {g.name for g in s.free()}
            for _, h in hosts:
                self.assertNotIn(h, free)
            name, h = hosts[-1]
            C.closed(name, 'closed')
            self.assertIn(h, {g.name for g in s.free()})

    def test_stand_down_keeps_hosts_busy(self):
        with on():
            s = busy_session(4)
            lob = Stub(4)
            p = next(p for p in (C.pick(lob, True) for _ in range(20)) if p and REG.find(p.host))
            C.closed(p.name, 'stood down')
            self.assertNotIn(p.host, {g.name for g in s.free()})

    def test_new_list_new_rooms(self):
        with on():
            busy_session(5)
            a = [C.pick(Stub(1), True) for _ in range(1)][0]
            b = C.pick(Stub(2), True)          # another list (a new FakeLobbies): last list's rooms are over
            self.assertIsNotNone(a)
            self.assertIsNotNone(b)

    def test_kept_tags_in_room_names(self):
        with on():
            w = REG.reset(REG.make_world(random.Random(6)), FRI_PRIME, random.Random(1)).world
            from lobbies.room_names import RoomNameGenerator
            gen = RoomNameGenerator(random.Random(1))
            kept = {c.tag for c in w.clans}
            n = 0
            for _ in range(200):
                tag = gen._tag()
                n += any(t in tag for t in kept)
                self.assertFalse(any(t in tag and not t.isalnum() and t != tag for t in kept), tag)  # no double wrap
            self.assertGreater(n, 110)

    def test_fewer_rooms_late_at_night(self):
        with on():
            w = REG.make_world(random.Random(8))
            REG.reset(w, dt.datetime(2026, 11, 18, 4, 0), random.Random(1))
            late = C.scaled(Settings())
            REG.reset(w, FRI_PRIME, random.Random(1))
            prime = C.scaled(Settings())
            self.assertLess(late.rooms_start, prime.rooms_start)
            self.assertLessEqual(prime.rooms_start, Settings().rooms_start)
            self.assertGreaterEqual(late.rooms_min, 2)
            self.assertLess(late.rooms_min, late.rooms_max)


class LiveListTests(unittest.TestCase):
    """The real service on the mock server with the crowd on: rooms open, regulars host some."""

    def setUp(self):
        self.server = MockAdhocServer(port=0)
        self.server.start()
        self.notes = []

    def tearDown(self):
        self.server.stop()
        C.reset()
        C._owner[0] = None
        REG._session = REG._world = None

    def test_list_opens_with_clan_and_regular_rooms(self):
        with on():
            s = busy_session(7)
            st = Settings(rooms_start=8, rooms_min=8, rooms_max=10, server=self.server.address, port_offset=OFFSET)
            lob = FakeLobbies(st, random.Random(3), self.notes.append)
            try:
                lob.start()
                names = [r.name for r in lob.rooms]
                self.assertEqual(len(names), 8)
                tags = [s.world.clans[i].tag for i in s.clans_away]
                self.assertTrue(any(t in n for n in names for t in tags), names)
            finally:
                lob.close()
            self.assertFalse(C._hosts)


if __name__ == '__main__':
    unittest.main()
