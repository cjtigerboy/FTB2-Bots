"""Manager tests. From work/bots: python -m unittest discover -s manager/tests -t .

The live test uses a mock ad hoc server and mock FTB2 host on test ports
(27413, port offset 21000), never the game or the real server port.
"""

import random
import threading
import time
import unittest

from manager import settings as S
from manager import arrivals
from manager.roster import Roster, SEAL, MERC
from manager.bot import random_conn, RESERVED_CONN


class RosterTest(unittest.TestCase):
    def fill(self, **kw):
        s = S.load("nonexistent.json", **kw)
        r = Roster(s, random.Random(3))
        teams = []
        while True:
            t = r.next_team()
            if t is None:
                return r, teams
            r.take(t)
            teams.append(t)

    def test_fill_to_16_is_8v8_with_host(self):
        r, teams = self.fill()
        self.assertEqual(len(teams), 15)
        self.assertEqual((r.count(SEAL), r.count(MERC)), (8, 8))

    def test_fill_to_8(self):
        r, teams = self.fill(fill_to=8)
        self.assertEqual(len(teams), 7)
        self.assertEqual((r.count(SEAL), r.count(MERC)), (4, 4))
        self.assertEqual(teams[0], MERC)          # first bot goes to the empty side

    def test_stays_balanced_while_arriving(self):
        r = Roster(S.load("nonexistent.json"), random.Random(5))
        for _ in range(15):
            t = r.next_team()
            r.take(t)
            self.assertLessEqual(abs(r.count(SEAL) - r.count(MERC)), 1)

    def test_team_size_cap(self):
        r, teams = self.fill(team_size=3)
        self.assertEqual((r.count(SEAL), r.count(MERC)), (3, 3))

    def test_exact_sides(self):
        r, teams = self.fill(seals=2, mercs=5)
        self.assertEqual((r.bots[SEAL], r.bots[MERC]), (2, 5))

    def test_exact_total(self):
        r, teams = self.fill(bots=3)
        self.assertEqual(len(teams), 3)

    def test_never_past_16(self):
        r, teams = self.fill(bots=40)
        self.assertEqual(r.total(), 16)

    def test_release_reopens_a_seat(self):
        r, teams = self.fill(fill_to=4)
        r.release(teams[0])
        self.assertEqual(r.next_team(), teams[0])

    def test_humans_seen_rebalance(self):
        s = S.load("nonexistent.json", fill_to=8)
        r = Roster(s, random.Random(1))
        r.set_humans(0, 2)                          # two people on Mercs
        self.assertEqual(r.next_team(), SEAL)


class ArrivalTest(unittest.TestCase):
    def test_gaps(self):
        s = S.load("nonexistent.json")
        rng = random.Random(2)
        gaps = [arrivals.gap(rng, s) for _ in range(2000)]
        self.assertTrue(all(0.8 <= g <= s.stagger * 4 for g in gaps))
        mean = sum(gaps) / len(gaps)
        self.assertTrue(3.0 < mean < 9.0, mean)
        self.assertTrue(any(g < 3.0 for g in gaps))   # friends right behind each other

    def test_instant(self):
        s = S.load("nonexistent.json", stagger=0)
        self.assertLess(arrivals.gap(random.Random(), s), 0.1)

    def test_ready_delay(self):
        s = S.load("nonexistent.json")
        rng = random.Random(4)
        for key in ("rusher", "newbie", "flanker"):
            for _ in range(200):
                d = arrivals.ready_delay(rng, s, key)
                self.assertTrue(5.0 <= d <= s.ready_max)
        quick = sum(arrivals.ready_delay(rng, s, "tryhard") for _ in range(500))
        slow = sum(arrivals.ready_delay(rng, s, "newbie") for _ in range(500))
        self.assertLess(quick, slow)


class ConnTest(unittest.TestCase):
    def test_distinct(self):
        rng = random.Random(9)
        taken = []
        for _ in range(15):
            c = random_conn(rng, taken)
            self.assertTrue(0 < c[1] < 0x400 and 0 < c[2] < 0x400)
            self.assertNotIn(c[1], RESERVED_CONN)
            taken.append(c)
        values = [v for c in taken for v in c[1:]]
        self.assertEqual(len(values), len(set(values)))
        self.assertEqual(len({c[0] for c in taken}), 15)


class SettingsTest(unittest.TestCase):
    def test_merc_alias_and_checks(self):
        self.assertEqual(S.load("nonexistent.json", human_team="merc").human_team, "terr")
        with self.assertRaises(ValueError):
            S.load("nonexistent.json", fill_to=17)

    def test_loopback_only(self):
        from manager.manager import BotManager
        from adhoc.addresses import LoopbackOnlyError
        with self.assertRaises(LoopbackOnlyError):
            BotManager(S.load("nonexistent.json", server_host="10.0.0.5"))


class SlotRulesTest(unittest.TestCase):
    """The room line prints Respawn Style and friendly fire from the rotation slot's bits."""

    def test_bits(self):
        import struct
        from runner import maps
        from manager.manager import slot_rules

        def slot(word1):
            raw = struct.pack("<II", 131 | 11 << 8, word1) + bytes(8)
            return maps.Slot(131, 11, word1 & 0x1F, (word1 >> 7) & 3, raw)

        self.assertEqual(slot_rules(slot(0x000EFE06)), ("Off", False, 0x000EFE06))        # the default room
        self.assertEqual(slot_rules(slot(0x000FFF06)), ("Captive", True, 0x000FFF06))     # live, 2026-11-16
        self.assertEqual(slot_rules(slot(0x000EFE86))[0], "Classic")
        self.assertEqual(slot_rules(slot(0x000EFF86))[0], "style 3")
        self.assertEqual(slot_rules(None), ("?", None, None))
        self.assertEqual(slot_rules(maps.Slot(131, 11, 6, 0, b"")), ("Off", None, None))

    def test_room_line(self):
        import tempfile
        from runner import maps
        from manager.manager import BotManager
        lines = []
        with tempfile.TemporaryDirectory() as tmp:
            m = BotManager(S.load("nonexistent.json", log_dir=tmp), on_log=lines.append)
            body = bytearray(maps.build_lobby_info([131], text=("X's Game", "MARKET DAY DEMOLITION", "I'LL M", "taunt")))
            import struct
            struct.pack_into("<I", body, maps.LOBBY_SLOTS + 4, 0x000FFF06)
            m.use_room(maps.parse_lobby_info(bytes(body)))
        line = next(x for x in lines if "room: X's Game is" in x)
        self.assertIn("respawn Captive, 11 rounds, 6 minutes, rotation [131], friendly fire on, "
                      "slot word 1 0x000FFF06", line)


class PairSeatsTest(unittest.TestCase):
    """FTB258: the two bots of each close pair of levels play on opposite sides, whatever the
    join order (the all-on card had team skill means of 0.60 against 0.35 by join number)."""

    def manager(self, tmp):
        from manager.manager import BotManager
        m = BotManager(S.load("nonexistent.json", log_dir=tmp), on_log=lambda t: None)
        m.levels = [0.95, 0.93, 0.80, 0.78, 0.60, 0.58, 0.50, 0.48, 0.45, 0.43, 0.30, 0.28, 0.15, 0.13, 0.08, 0.06]
        return m

    def test_pairs_split_across_sides(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            m = self.manager(tmp)
            order = [MERC, MERC, SEAL, MERC, SEAL, SEAL, MERC, SEAL, MERC, SEAL, MERC, SEAL, SEAL, MERC, MERC]
            got = {SEAL: [], MERC: []}
            for n, team in enumerate(order, 1):
                got[team].append(m.level_for(team, n))
            seal, merc = got[SEAL], got[MERC]
            for k in range(min(len(seal), len(merc))):          # pair k: one on each side
                self.assertEqual({seal[k], merc[k]}, {m.levels[2 * k], m.levels[2 * k + 1]})
            self.assertEqual(seal[:2], [0.95, 0.78])            # snake: SEAL first of pair 0, second of pair 1
            self.assertEqual(merc[:2], [0.93, 0.80])
            mean = lambda xs: sum(xs) / len(xs)
            self.assertLess(abs(mean(seal[:7]) - mean(merc[:7])), 0.02)

    def test_switch_off_is_join_order(self):
        import tempfile
        from brain import switches
        with tempfile.TemporaryDirectory() as tmp:
            m = self.manager(tmp)
            old = switches._values
            switches._values = dict(old or switches._load(), pair_seats=False)
            try:
                self.assertEqual([m.level_for(SEAL, n) for n in (1, 2, 3)], [0.95, 0.93, 0.80])
            finally:
                switches._values = old


class AddressTest(unittest.TestCase):
    """A bot never rejoins on an address used moments ago (the host keeps a ghost entry)."""

    def test_no_quick_reuse(self):
        import tempfile
        from manager.manager import BotManager, Slot
        with tempfile.TemporaryDirectory() as tmp:
            s = S.load("nonexistent.json", log_dir=tmp, first_index=10)
            a = BotManager(s, on_log=lambda t: None)
            a.slots.append(Slot(1, a.free_index(), SEAL, None, bytes(6), None, 5))
            a.slots[0].state = "left"
            self.assertEqual(a.free_index(), 11)          # the left bot's address stays retired
            a.save_recent()
            b = BotManager(s, on_log=lambda t: None)      # a restart right after
            self.assertEqual(b.free_index(), 11)

    def test_record_index(self):
        import struct
        from manager.bot import ManagedBot
        from manager.mock_host import peer_record

        class Fake:
            pass
        bot = ManagedBot.__new__(ManagedBot)
        bot.peer_table, bot.client, bot.client_from_host = [], 1, None
        bot.psp = Fake()
        bot.psp.mac = bytes.fromhex("0a0b0c0d0e0f")
        bot.link = Fake()
        bot.link.note = lambda text: None
        bot.read_peer_record(peer_record(bytes(6), 0, 0, host=True))
        bot.read_peer_record(peer_record(bytes.fromhex("020202020202"), 1, 0x1111))
        bot.read_peer_record(peer_record(bot.psp.mac, 7, 0x2222))
        self.assertEqual(bot.client, 7)                   # from the record, not the position (2)


class RoomRecordTest(unittest.TestCase):
    """The room record's text must never switch timed respawn on (live bug, 2026-11-16: the
    host's taunt line sat in the field read as "respawn" and bots respawned mid-round)."""

    def test_respawn_not_taken_from_text(self):
        import tempfile
        from manager.manager import BotManager
        from runner import maps
        with tempfile.TemporaryDirectory() as tmp:
            mgr = BotManager(S.load("nonexistent.json", log_dir=tmp), on_log=lambda t: None)
            body = maps.build_lobby_info([101], text=("Somebody's Game", "SILENT CANYON DEMOLITION", "",
                                                      "YOU COULDN'T HIT A BUS STUCK IN TRAF"))
            mgr.use_room(maps.parse_lobby_info(body))
            self.assertEqual(mgr.mission_number, 101)
            self.assertEqual(mgr.s.respawn_seconds, 0.0)


class LiveMockTest(unittest.TestCase):
    """Three bots against the mock host: join, sides, ready, spawn, hit, round reset, leave."""

    def setUp(self):
        from brain import switches
        self._sw = switches._values
        # FTB486 lobby_life: about 1 bot in 9 is 35-90 s slow to press START, which this test's
        # 30 s wait must not draw by luck (as the package self-test, FTB485)
        switches._values = dict(switches._values or switches._load(), lobby_life=False, mid_drop=False)

    def tearDown(self):
        from brain import switches
        switches._values = self._sw

    def test_three_bots(self):
        from manager.manager import BotManager
        from manager.mock_host import MockRoom
        s = S.load("nonexistent.json", bots=3, stagger=0, lobby_cap=0, ready_min=5, ready_max=6, server_port=27413,
                   port_offset=21000, first_index=201, wire_log=False, seed=11, seconds=70)
        stop = threading.Event()
        logs = []
        with MockRoom(27413, 21000, host_name="ClaytonC", auto_match=1.0) as room:
            mgr = BotManager(s, on_log=logs.append)
            t = threading.Thread(target=mgr.run, args=(stop,), daemon=True)
            t.start()
            try:
                end = time.time() + 30
                while time.time() < end:
                    rows = room.host.report()
                    if len(rows) == 3 and all(r["seal"] for r in rows):
                        break
                    time.sleep(0.25)
                rows = room.host.report()
                self.assertEqual(len(rows), 3, logs[-10:])
                self.assertEqual(sorted(r["block"] for r in rows), [100, 200, 300])
                self.assertTrue(all(r["ready"] and r["seal"] for r in rows), rows)
                teams = sorted(r["team"] for r in rows)
                self.assertEqual(teams.count("terr"), 2)          # host is a SEAL: 2v2
                names = [r["name"] for r in rows]
                self.assertEqual(len(set(names)), 3)
                self.assertTrue(any("ClaytonC" in line for line in logs))   # the room was read
                clients = sorted(s.bot.client for s in mgr.slots)
                self.assertEqual(clients, [1, 2, 3])
                # a head shot kills one bot; the round reset brings it back
                victim = room.host.clients[next(iter(room.host.clients))]
                time.sleep(2.0)
                room.host.hit(victim, part=3, damage=2)        # a torso wound
                time.sleep(0.5)
                self.assertTrue(all(s.bot.alive for s in mgr.slots))
                room.host.hit(victim, part=0, damage=20)       # a head shot
                time.sleep(1.0)
                dead = [s for s in mgr.slots if not s.bot.alive]
                self.assertEqual(len(dead), 1)
                # a fourth bot arrives during the round: it waits for the next one
                (mgr.run_dir / "set-bots").write_text("4")
                end = time.time() + 15
                while time.time() < end and not (len(mgr.slots) == 4 and mgr.slots[3].bot is not None
                                                 and mgr.slots[3].bot.waiting_since):
                    time.sleep(0.25)
                late = mgr.slots[3].bot
                self.assertTrue(late.waiting_since and not late.spawned)
                self.assertEqual(late.client, 4)
                time.sleep(max(0.0, 10.5 - (time.time() - mgr.slots[0].bot.spawned_at)))   # round signals within
                room.host.kill_host_soldier()                                             # 10 s of a spawn are ignored
                time.sleep(0.5)
                room.host.round_reset()
                time.sleep(1.5)
                self.assertTrue(all(s.bot.alive for s in mgr.slots))
                self.assertTrue(late.spawned)
                time.sleep(2.0)
                self.assertTrue(all(r["updates"] > 10 for r in room.host.report()))
            finally:
                stop.set()
                t.join(timeout=10)
            self.assertTrue(all(s.state == "left" for s in mgr.slots))
            self.assertTrue(all(r["stage"] == "left" for r in room.host.report()))
            time.sleep(0.5)
            self.assertEqual(len(room.server.group_members("SOCOMPSP")), 1)   # only the host is left



class JoinTimerTest(unittest.TestCase):
    """The host's accept is awaited from the moment the room was found, not from the moment
    the slot was made (the player may host a game minutes after the fleet started)."""

    def test_timer_starts_when_the_room_is_found(self):
        import tempfile
        from manager.manager import BotManager, Slot
        with tempfile.TemporaryDirectory() as tmp:
            m = BotManager(S.load("nonexistent.json", log_dir=tmp, join_timeout=40), on_log=lambda t: None)
            m.ever_accepted = True                     # the host has taken somebody before
            slot = Slot(1, m.free_index(), SEAL, None, bytes(6), None, 5)
            now = slot.started + 110.0                 # the fleet waited 110 s for a room
            self.assertTrue(m.join_overdue(slot, now))             # never adopted: the old clock
            slot.adopted = now                         # the room appeared this second
            self.assertFalse(m.join_overdue(slot, now + 1.0))
            self.assertFalse(m.join_overdue(slot, now + 39.0))
            self.assertTrue(m.join_overdue(slot, now + 41.0))

    def test_clock_stands_still_while_the_host_loads(self):
        import tempfile
        from types import SimpleNamespace as NS
        from manager.manager import BotManager, Slot
        with tempfile.TemporaryDirectory() as tmp:
            m = BotManager(S.load("nonexistent.json", log_dir=tmp, join_timeout=40), on_log=lambda t: None)
            seated = Slot(1, m.free_index(), SEAL, None, bytes(6), None, 5)
            seated.state = "active"
            seated.bot = NS(obj_base=100, game_phase=2)            # in the room, host loading
            m.slots.append(seated)
            m.ever_accepted = True
            late = Slot(2, m.free_index(), MERC, None, bytes(6), None, 5)
            late.adopted = t0 = late.started
            self.assertFalse(m.join_overdue(late, t0 + 60.0))      # loading for a minute: keep waiting
            seated.bot.game_phase = 3                              # in play at t0 + 61
            self.assertFalse(m.join_overdue(late, t0 + 61.0))
            self.assertFalse(m.join_overdue(late, t0 + 99.0))      # 39 s after the loading ended
            self.assertTrue(m.join_overdue(late, t0 + 101.0))

    def test_first_bot_and_slow_hosts(self):
        import tempfile
        from types import SimpleNamespace as NS
        from manager.manager import BotManager, Slot, SCOUT_PATIENCE
        with tempfile.TemporaryDirectory() as tmp:
            m = BotManager(S.load("nonexistent.json", log_dir=tmp, join_timeout=40), on_log=lambda t: None)
            scout = Slot(1, m.free_index(), SEAL, None, bytes(6), None, 5)
            scout.adopted = t0 = scout.started
            scout.bot = NS(state="connect", t_state=t0)
            self.assertFalse(m.join_overdue(scout, t0))            # (the first look stamps the state)
            self.assertFalse(m.join_overdue(scout, t0 + 43.0))     # the cloud case: 43 s, host busy
            self.assertFalse(m.join_overdue(scout, t0 + 40.0 * SCOUT_PATIENCE - 1))
            self.assertTrue(m.join_overdue(scout, t0 + 40.0 * SCOUT_PATIENCE + 1))
            m.ever_accepted = True                     # later bots: 40 s without any real step
            late = Slot(2, m.free_index(), MERC, None, bytes(6), None, 5)
            late.adopted = t0
            late.bot = NS(state="connect", t_state=t0)
            self.assertFalse(m.join_overdue(late, t0))
            self.assertTrue(m.join_overdue(late, t0 + 41.0))
            late.bot.state = "connected"               # the join moved on at 30 s
            self.assertFalse(m.join_overdue(late, t0 + 30.0))
            self.assertFalse(m.join_overdue(late, t0 + 41.0))
            self.assertTrue(m.join_overdue(late, t0 + 71.0))

    def test_only_a_closed_connection_turns_a_join_away(self):
        from types import SimpleNamespace as NS
        from manager.manager import BotManager
        self.assertEqual(BotManager.turned_away(NS()), "")
        self.assertEqual(BotManager.turned_away(NS(link=NS(host_closed=None))), "")
        self.assertTrue(BotManager.turned_away(NS(link=NS(host_closed=1794890000.0))))
        # neither the Type10 byte nor an "early" flag is a sign any more (late joins on the cloud
        # rig were turned away 16 times in a row by FTB194's reading of them)
        self.assertEqual(BotManager.turned_away(NS(host_not_ready=123.0, host_early=True,
                                                   link=NS(host_closed=None))), "")
        import manager.bot as B
        self.assertFalse(hasattr(B, "host_not_ready"))

    def test_stuck_in_arbitrate_starts_over(self):
        """Live, 2026-11-16 20:37: the host dropped the first bot's connection, the bot re-sent
        ArbitrateJoin every 5 s (the library renews its own stamp each time) and was never
        given up. The manager's clock looks at real state changes only."""
        import tempfile
        from types import SimpleNamespace as NS
        from manager.manager import BotManager, Slot, ARBITRATE_PATIENCE
        with tempfile.TemporaryDirectory() as tmp:
            m = BotManager(S.load("nonexistent.json", log_dir=tmp, join_timeout=40), on_log=lambda t: None)
            scout = Slot(1, m.free_index(), SEAL, None, bytes(6), None, 5)
            scout.adopted = t0 = scout.started
            scout.bot = NS(state="connected", t_state=t0)
            self.assertFalse(m.join_overdue(scout, t0 + 1.0))
            scout.bot.state = "arbitrate"
            self.assertFalse(m.join_overdue(scout, t0 + 6.0))      # ArbitrateJoin sent at 6 s
            for k in range(1, 4):                                  # "ArbitrateJoin again" at 11, 16, 21 s
                scout.bot.t_state = t0 + 6.0 + 5.0 * k
                late = m.join_overdue(scout, t0 + 6.0 + 5.0 * k + 0.5)
                self.assertEqual(late, 5.0 * k + 0.5 > ARBITRATE_PATIENCE)
            self.assertTrue(m.join_overdue(scout, t0 + 6.0 + ARBITRATE_PATIENCE + 0.1))


class PaceTest(unittest.TestCase):
    """The loop runs at the full rate only while somebody joins or a match is on."""

    def test_pace(self):
        import tempfile
        from types import SimpleNamespace as NS
        from manager.manager import BotManager, Slot, LOBBY_TICK
        with tempfile.TemporaryDirectory() as tmp:
            m = BotManager(S.load("nonexistent.json", log_dir=tmp, tick=0.033), on_log=lambda t: None)
            self.assertEqual(m.pace(), LOBBY_TICK)                 # nobody in yet: waiting for a room

            def add(obj_base, phase):
                slot = Slot(len(m.slots) + 1, m.free_index(), SEAL, None, bytes(6), None, 5)
                slot.state = "active"
                slot.bot = NS(obj_base=obj_base, game_phase=phase)
                m.slots.append(slot)
                return slot

            a = add(100, 1)
            b = add(200, 1)
            self.assertEqual(m.pace(), LOBBY_TICK)                 # everybody seated in the lobby
            c = add(None, None)
            self.assertEqual(m.pace(), 0.033)                      # one is still joining
            c.bot.obj_base, c.bot.game_phase = 300, 1
            self.assertEqual(m.pace(), LOBBY_TICK)
            for phase in (2, 3, 4):                                # loading, in play, round over
                b.bot.game_phase = phase
                self.assertEqual(m.pace(), 0.033)
            b.bot.game_phase = 1
            a.state = "left"
            a.bot.game_phase = 3                                   # a bot that left does not count
            self.assertEqual(m.pace(), LOBBY_TICK)


class KillTimeTest(unittest.TestCase):
    """Time to kill: first hit of the fight to the kill credit; a stray hit long before the
    fight does not count, and the median stands beside the mean."""

    def test_stray_hit_does_not_stretch_a_fight(self):
        from types import SimpleNamespace as NS
        from manager import stats as ST
        slot = NS(number=1, name="a", team="seal",
                  identity=NS(persona=NS(key="rusher"), skill=NS(level=0.5)))
        fs = ST.FleetStats("poppy-field")
        clock = [1000.0]
        real = ST.time.time
        ST.time.time = lambda: clock[0]
        try:
            hit = "hit 302 at 12.0 m (body)"
            self.assertIsNotNone(ST.HIT_RE.match(hit), "the test's hit line must match the bots' own")
            fs.on_say(slot, None, hit)                # a stray hit ...
            clock[0] += 60.0                          # ... a minute before the real fight
            fs.on_say(slot, None, hit)
            clock[0] += 1.5
            fs.on_say(slot, None, hit)
            clock[0] += 0.5
            fs.on_kill(slot, 302)
            self.assertEqual([round(t, 2) for t in fs.of(slot).ttk], [2.0])
            fs.on_say(slot, None, "hit 402 at 30.0 m (body)")
            clock[0] += 9.0                           # kill credit long after our last hit: not our fight
            fs.on_kill(slot, 402)
            self.assertEqual(len(fs.of(slot).ttk), 1)
            for seconds in (1.0, 21.0):
                fs.on_say(slot, None, "hit 502 at 8.0 m (head)")
                for _ in range(int(seconds / 0.5)):
                    clock[0] += 0.5
                    fs.on_say(slot, None, "hit 502 at 8.0 m (head)")
                fs.on_kill(slot, 502)
            totals = fs.summary()["totals"]
            self.assertEqual(totals["ttk_n"], 3)
            self.assertEqual(totals["ttk_median_s"], 2.0)
            self.assertEqual(totals["ttk_avg_s"], 8.0)
        finally:
            ST.time.time = real

if __name__ == "__main__":
    unittest.main()
