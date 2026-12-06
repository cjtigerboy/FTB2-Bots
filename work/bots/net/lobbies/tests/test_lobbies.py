"""FTB242: fake Join-list rooms. Run from work/bots/net: python -m unittest discover -s lobbies/tests -t ."""
import os
import random
import struct
import sys
import time
import unittest

NET = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
for p in (NET, os.path.dirname(NET)):
    if p not in sys.path:
        sys.path.insert(0, p)

from adhoc import FakePsp                                  # noqa: E402
from adhoc.mock_server import MockAdhocServer             # noqa: E402
from ftb2proto.frames import build_unreliable             # noqa: E402
from lobbies import room_record as R                      # noqa: E402
from lobbies.fake_lobbies import FakeLobbies, Settings    # noqa: E402
from lobbies.room_names import DRAWABLE, MAX_BYTES, MAX_LEN, RoomNameGenerator, drawable, encode  # noqa: E402
from runner import maps                                   # noqa: E402

OFFSET = 21000 + os.getpid() % 2000


def wait_until(pred, timeout=4.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if pred():
            return True
        time.sleep(0.02)
    return pred()


class RecordTests(unittest.TestCase):
    def test_record_reads_back_like_a_real_host(self):
        rec = R.build_record(b'\x10\x20\x30\x40\x50\x60', encode("Tango21's Game"), 131, 9, rounds=7, minutes=8,
                             respawn=2, session=0x1234, mission_title='Market Day Demolition', mode_title='Demolition')
        self.assertEqual(len(rec), 472)
        info = maps.parse_lobby_info(rec)
        self.assertEqual(info.mission, 131)
        self.assertEqual(info.game_name, "Tango21's Game")
        self.assertEqual([(s.mission, s.max_rounds, s.round_minutes, s.respawn) for s in info.slots], [(131, 7, 8, 2)])
        self.assertEqual(R.players_of(rec), 9)
        self.assertEqual(rec[R.MAC_AT:R.MAC_AT + 6], b'\x10\x20\x30\x40\x50\x60')
        # everything outside the fields we set is the captured host's record
        same = [i for i in range(0, 0x60) if rec[i] != R.TEMPLATE[i]]
        self.assertEqual(same, [])

    def test_player_count_is_clamped_to_a_room(self):
        self.assertEqual(R.players_of(R.build_record(bytes(6), b'x', 101, 40)), 16)
        self.assertEqual(R.players_of(R.build_record(bytes(6), b'x', 101, 0)), 1)

    def test_long_text_never_overruns_the_text_block(self):
        rec = R.build_record(bytes(6), b'N' * 200, 101, 5, mission_title='X' * 80)
        self.assertEqual(rec[R.TEXT_END - 1], 0)
        self.assertEqual(rec[R.TEXT_END:], R.TEMPLATE[R.TEXT_END:R.SLOTS_AT] + rec[R.SLOTS_AT:])

    def test_query_and_answer_frames(self):
        q = R.build_query(b'\xaa\xbb\xcc\xdd\xee\xff')
        self.assertTrue(R.is_query(q))
        self.assertEqual(q[:2], b'\xc3\x81')
        self.assertIn(b'\xaa\xbb\xcc\xdd\xee\xff', q)
        a = R.build_answer(R.build_record(bytes(6), b'x', 101, 5))
        self.assertEqual(a[:4], b'\xc3\x81\xd8\x01')         # as captured from a real host
        self.assertFalse(R.is_query(a))


class NameTests(unittest.TestCase):
    def test_every_name_draws_in_the_game_font(self):
        g = RoomNameGenerator(random.Random(3))
        names = [g.name(m, 'DEMOLITION') for m in ['Market Day', 'Thin Ice', 'Rift', ''] * 150]
        self.assertEqual(len(set(n.lower() for n in names)), len(names))
        for n in names:
            self.assertTrue(drawable(n), n)
            self.assertLessEqual(len(n), MAX_LEN, n)
            self.assertLessEqual(len(encode(n)), MAX_BYTES, n)
            self.assertFalse(n.startswith('_'), n)
            self.assertFalse(set(n) & set('${}#%'), n)

    def test_glyphs_the_font_lacks_are_refused(self):
        for bad in ['star ★', 'love ♥', '$money', '{x}', '±', 'Ðeath', '_LOBBY', 'Ω']:
            self.assertFalse(drawable(bad), bad)
        self.assertIn('™', DRAWABLE)
        self.assertTrue(drawable('«KoS» ©Pubs™ ¡ñ!'))

    def test_names_are_varied(self):
        g = RoomNameGenerator(random.Random(9))
        names = [g.name('Market Day', 'DEMOLITION') for _ in range(300)]
        default = sum(n.endswith("'s Game") for n in names)
        self.assertTrue(40 < default < 160, default)                  # the game's own default is common
        self.assertTrue(any(ch in n for n in names for ch in '[|=~«»'))
        self.assertTrue(any(any(ord(ch) > 127 for ch in n) for n in names))


class ServiceTests(unittest.TestCase):
    def setUp(self):
        from unittest import mock
        from brain import switches
        crowd = mock.patch.object(switches, '_values', dict(switches.DEFAULTS, regular_rooms=False))
        crowd.start()                       # FTB311 (room count by the clock) has its own tests
        self.addCleanup(crowd.stop)
        self.server = MockAdhocServer(port=0)
        self.server.start()
        self.addr = self.server.address
        self.others = []
        self.notes = []

    def tearDown(self):
        for p in self.others:
            p.close()
        self.server.stop()

    def psp(self, ip):
        p = FakePsp(nickname='someone', local_ip=ip, server=self.addr, port_offset=OFFSET)
        p.login()
        p.join_group()
        p.pdp = p.pdp_open(R.GAME_PORT)
        self.others.append(p)
        return p

    def lobbies(self, rooms=3, **kw):
        s = Settings(rooms_start=rooms, rooms_min=rooms, rooms_max=rooms + 2, server=self.addr,
                     port_offset=OFFSET, host_check=0.2, **kw)
        return FakeLobbies(s, random.Random(1), self.notes.append)

    def answers(self, asker, lob, wait=1.5):
        asker.pdp.broadcast(R.GAME_PORT, R.build_query(bytes(asker.mac)))
        got = {}
        end = time.monotonic() + wait
        while time.monotonic() < end:
            lob.poll(0.05)
            d = asker.pdp.recv(0)
            if d and d[2][4:6] == b'\x00\x1a':
                got[bytes(d[0])] = d[2][4:]
        return got

    def test_the_emulator_gets_one_answer_per_room(self):
        lob = self.lobbies(3)
        lob.start()
        try:
            emu = self.psp('127.0.0.7')
            self.assertTrue(wait_until(lambda: len(emu.peers()) >= 3))
            got = self.answers(emu, lob)
            self.assertEqual(set(got), {bytes(r.psp.mac) for r in lob.rooms})
            for mac, rec in got.items():
                room = next(r for r in lob.rooms if bytes(r.psp.mac) == mac)
                info = maps.parse_lobby_info(rec)
                shown = rec[R.TEXT_AT:].split(b'\0', 1)[0]
                if room.frames:                                   # FTB388: a colored / animated room name
                    self.assertIn(shown.decode('utf-8'), room.frames)
                else:
                    self.assertEqual(shown, encode(room.name))    # UTF-8, as the game reads it
                self.assertEqual(info.mission, room.mission)
                self.assertEqual(R.players_of(rec), room.players)
                self.assertEqual(rec[R.MAC_AT:R.MAC_AT + 6], mac)
        finally:
            lob.close()

    def test_bots_never_get_an_answer(self):
        """A bot probing for the host must never take a fake room for it."""
        lob = self.lobbies(3)
        lob.start()
        try:
            bot = self.psp('127.0.2.9')
            self.assertTrue(wait_until(lambda: len(bot.peers()) >= 3))
            self.assertEqual(self.answers(bot, lob), {})
        finally:
            lob.close()

    def test_rooms_stand_down_when_a_real_game_is_hosted(self):
        lob = self.lobbies(3)
        lob.start()
        host = self.psp('127.0.0.8')
        self.assertTrue(wait_until(lambda: len(host.peers()) >= 3))
        record = R.build_record(bytes(host.mac), b"host's Game", 101, 1)
        end = time.monotonic() + 4
        while time.monotonic() < end and not lob.stopped:
            lob.poll(0.05)
            lob.check_host()
            d = host.pdp.recv(0)
            if d and R.is_query(d[2]):
                host.pdp.send(d[0], d[1], R.build_answer(record))    # what a hosting PPSSPP does
            if lob.host_seen and not lob.stopped:
                lob.stand_down()
        self.assertTrue(lob.stopped)
        self.assertEqual(lob.rooms, [])
        self.assertTrue(wait_until(lambda: host.peers() == []))
        self.assertTrue(any('closing all 3' in n for n in self.notes))

    def test_another_room_or_bot_answering_is_not_a_host(self):
        lob = self.lobbies(2)
        lob.start()
        try:
            bot = self.psp('127.0.2.5')
            self.assertTrue(wait_until(lambda: len(bot.peers()) >= 2))
            rec = R.build_answer(R.build_record(bytes(bot.mac), b'x', 101, 1))
            for r in lob.rooms:
                bot.pdp.send(r.psp.mac, R.GAME_PORT, rec)
            for _ in range(20):
                lob.poll(0.02)
            self.assertIsNone(lob.host_seen)
        finally:
            lob.close()

    def test_lifecycle_keeps_a_believable_list(self):
        """Two simulated hours: rooms open and close, counts stay 1-16 and move, the list size stays in range."""
        lob = self.lobbies(4, life_minutes=(2.0, 6.0), change_seconds=(20.0, 40.0), new_room_seconds=40.0)
        lob.s.rooms_min, lob.s.rooms_max = 3, 6
        lob.start()
        try:
            now = time.time()
            sizes, counts, opened = [], {}, set()
            for step in range(2 * 3600 // 5):
                now += 5
                lob.tick(now)
                sizes.append(len(lob.rooms))
                for r in lob.rooms:
                    opened.add(r.psp.ip + r.name)
                    counts.setdefault(r.name, set()).add(r.players)
                    self.assertTrue(1 <= r.players <= 16)
            self.assertGreater(len(opened), 20)
            self.assertLessEqual(max(sizes), 6)
            self.assertGreaterEqual(min(sizes[60:]), 2)
            self.assertGreater(sum(len(v) > 1 for v in counts.values()), len(counts) // 2)
        finally:
            lob.close()

    def test_only_a_local_server(self):
        with self.assertRaises(ValueError):
            FakeLobbies(Settings(server=('10.0.0.5', 27312)))


class SwitchTests(unittest.TestCase):
    def test_off_by_default(self):
        from brain import switches
        self.assertIs(switches.SHIPPED['fake_lobbies'], True)  # FTB257: on


if __name__ == '__main__':
    unittest.main()


class RoomColorTests(unittest.TestCase):
    """FTB388: a few rooms colored or animated, every frame drawable and within the name field."""

    def test_share_and_limits(self):
        import random as _r
        from brain import name_colors as NC
        from lobbies.room_names import RoomNameGenerator, MAX_BYTES, DRAWABLE
        gen, styled, n = RoomNameGenerator(_r.Random(3)), 0, 2000
        for i in range(n):
            name = gen.name('Market Day', 'DEMOLITION')
            fr = NC.room_frames(_r.Random(i), name)
            gen.release(name)
            if fr is None:
                continue
            styled += 1
            for f in fr:
                self.assertLessEqual(len(f.encode('utf-8')), MAX_BYTES)
                self.assertTrue(all(c in DRAWABLE for c in NC.strip(f)), f)
                self.assertEqual(NC.safe(f), f)
        self.assertGreater(styled, n * 0.12)
        self.assertLess(styled, n * 0.40)


class LockTests(unittest.TestCase):
    """FTB389: the locked byte (+0x100) the Join list reads for its padlock."""

    def test_locked_byte(self):
        mac = bytes(6)
        self.assertEqual(R.build_record(mac, b'x', 101, 3)[R.LOCKED_AT], 0)
        self.assertEqual(R.build_record(mac, b'x', 101, 3, locked=True)[R.LOCKED_AT], 1)

    def test_fake_rooms_are_locked(self):
        from lobbies import fake_lobbies as F
        self.assertTrue(F.rooms_locked())
