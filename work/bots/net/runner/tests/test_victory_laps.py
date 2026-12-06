"""FTB491 guards: victory laps after a round win (switch victory_laps).

* after a sure win, 1-3 of the winners' live bots a round in a room run a little, crouch up and
  down and end standing, all before BREAK_S (the host's reset);
* never the losing side, a dead bot, a bot the dance has, or with the switch off;
* a run ends on a walkable, unblocked cell (mesh_paths masks blocked cells out of the grid) and
  goes through the bot's Steer; no run where there is no free cell: crouch spam only;
* the taunt is one of the game's taunt lines through taunt_moments, and the room's gap holds.
"""
import math
import random
import unittest

from runner import victory_laps as L
from runner import voice as V
from brain import personas, switches

SEAL, MERC = 0x40000001, 0x80000100


class Remote:
    def __init__(self, x, z, team=MERC, life=2):
        self.x, self.y, self.z, self.team_mask, self.life, self.seen = x, 0.0, z, team, life, True


class Nav:
    """10-unit cells over -200..200; cells with x in [`wall_lo`, `wall_hi`) are not walkable."""
    def __init__(self, wall=None):
        self.wall = wall

    def node_at(self, x, y, z):
        if not (-200 <= x < 200 and -200 <= z < 200):
            return None
        if self.wall and self.wall[0] <= x < self.wall[1]:
            return None
        return (int((x + 200) // 10), int((z + 200) // 10))

    def pos(self, n):
        return (n[0] * 10 - 195.0, 0.0, n[1] * 10 - 195.0)

    def clearance(self, n):
        return 5

    def component(self, n):
        return 0


class Steer:
    def __init__(self):
        self.calls = 0

    def direction(self, pos, point, now, radius=0.0):
        self.calls += 1
        dx, dz = point[0] - pos[0], point[2] - pos[2]
        n = math.hypot(dx, dz)
        return None if n <= max(radius, 1.0) else (dx / n, dz / n)


class Bot:
    def __init__(self, remotes, alive=True, nav=None, voice=None):
        self.pos, self.alive, self.team_mask, self.remotes = (0.0, 0.0, 0.0), alive, SEAL, remotes
        self.steer, self.nav, self.voice, self.target_yaw = Steer(), nav or Nav(), voice, 0.5


def win():
    return {1: Remote(80.0, 30.0, life=2), 2: Remote(300.0, 0.0, life=3)}


def play(laps, bot, t0, t1, dt=0.05, speed=58.0):
    out, t = [], t0
    while t < t1:
        s = laps.step(bot, t)
        if s is not None and s[0] == "move":
            bot.pos = (bot.pos[0] + s[1][0] * speed * dt, bot.pos[1], bot.pos[2] + s[1][1] * speed * dt)
        out.append((t, s))
        t += dt
    return out


class LapTests(unittest.TestCase):
    def setUp(self):
        self.old = switches._values
        switches._values = dict(switches.DEFAULTS)
        L._room.clear()

    def tearDown(self):
        switches._values = self.old
        L._room.clear()

    def test_on_by_default(self):
        self.assertIs(switches.DEFAULTS['victory_laps'], True)

    def test_laps_run_spam_and_end_standing_before_the_reset(self):
        picked = ran = 0
        for k in range(300):
            L._room.clear()
            lp = L.VictoryLaps('bot%d' % k)
            bot = Bot(win())
            if not lp.round_end(bot, 10.0, host=k):
                continue
            picked += 1
            got = play(lp, bot, 10.0, 20.0)
            shown = [(t, s) for t, s in got if s is not None]
            self.assertFalse(lp.active())
            self.assertGreaterEqual(shown[0][0], 10.0 + L.START_DELAY[0] - 1e-6)
            self.assertLessEqual(shown[-1][0], 10.0 + L.BREAK_S + 0.1)
            stances = [s[1] for _, s in shown if s[0] == "dance"]
            self.assertEqual(stances[-1], "stand")
            changes = len([1 for a, b in zip(stances, stances[1:]) if a != b])
            self.assertGreaterEqual(changes, L.SPAM_LEAST - 1, stances)
            moves = [s for _, s in shown if s[0] == "move"]
            if moves:
                ran += 1
                self.assertGreater(bot.steer.calls, 0)
                self.assertIsNotNone(bot.nav.node_at(*bot.pos))         # it stops on a walkable cell
        self.assertTrue(90 <= picked <= 200, picked)
        self.assertGreater(ran, picked * 0.8)

    def test_one_to_three_lappers_a_room_a_round(self):
        counts = set()
        for rnd in range(40):
            n = sum(L.VictoryLaps('b%d_%d' % (rnd, k)).round_end(Bot(win()), 100.0 * rnd, host='room')
                    for k in range(8))
            self.assertTrue(0 <= n <= 3, n)
            counts.add(n)
        self.assertTrue({1, 2} <= counts, counts)

    def test_no_laps_for_losers_the_dead_the_dancer_or_switched_off(self):
        for k in range(200):
            L._room.clear()
            lp = L.VictoryLaps('bot%d' % k)
            self.assertFalse(lp.round_end(Bot({1: Remote(50.0, 0.0), 2: Remote(400.0, 0.0, life=1)}), 1.0, k))
            self.assertFalse(lp.round_end(Bot({}), 1.0, k))                     # nothing known: unsure
            self.assertFalse(lp.round_end(Bot(win(), alive=False), 1.0, k))
            b = Bot(win())
            b.dance = type('D', (), {'active': lambda self: True})()
            self.assertFalse(lp.round_end(b, 1.0, k))
        switches._values['victory_laps'] = False
        for k in range(200):
            L._room.clear()
            self.assertFalse(L.VictoryLaps('bot%d' % k).round_end(Bot(win()), 1.0, k))

    def test_bomb_wins_and_losses(self):
        from runner import objectives as OBJ

        class Sites:
            def centre(self, side):
                return (-150.0, 0.0, 0.0) if side == 0 else (150.0, 0.0, 0.0)

        class Demo:
            side, sites = 0, Sites()

        alive_enemy = {1: Remote(80.0, 0.0, life=1)}
        b = Bot(alive_enemy)
        b.demo = Demo()
        b.demo.state, b.demo.pos = OBJ.EXPLODED, (140.0, 0.0, 0.0)
        self.assertTrue(L.won(b))                     # ours blew their base
        b.demo.pos = (-140.0, 0.0, 0.0)
        self.assertFalse(L.won(b))                    # theirs blew ours
        b.demo.state = OBJ.DEFUSED
        self.assertTrue(L.won(b))                     # defused at our base
        b.demo.state = OBJ.PLANTED
        self.assertFalse(L.won(b))

    def test_runs_end_on_free_cells_only_and_spam_alone_without_one(self):
        for k in range(100):
            lp = L.VictoryLaps('w%d' % k)
            bot = Bot(win(), nav=Nav(wall=(-1000.0, 1000.0)))       # nothing walkable around
            self.assertIsNone(lp.pick_dest(bot))
            lp.plan(bot, 0.0)
            self.assertEqual([s[0] for s in lp.segs], ["spam"])
            nav = Nav(wall=(20.0, 1000.0))                           # blocked east of x = 20
            d = L.VictoryLaps('w%d' % k).pick_dest(Bot(win(), nav=nav))
            if d is not None:
                self.assertIsNotNone(nav.node_at(*d))
                self.assertLess(d[0], 20.0)
                self.assertTrue(L.RUN_DIST[0] - 8 <= math.hypot(d[0], d[2]) <= L.RUN_DIST[1] + 8)

    def test_no_fire_shape_only_moves_and_stances(self):
        L._room.clear()
        for k in range(60):
            L._room.clear()
            lp = L.VictoryLaps('s%d' % k)
            bot = Bot(win())
            if lp.round_end(bot, 0.0, host=k):
                for _, s in play(lp, bot, 0.0, 6.0):
                    if s is not None:
                        self.assertIn(s[0], ("move", "dance"))
                        if s[0] == "dance":
                            self.assertIn(s[1], ("stand", "crouch"))

    def test_taunt_through_taunt_moments_inside_the_break_and_room_gap(self):
        room = V.RoomTaunts()
        sent = []
        for k in range(3):
            v = V.VoiceBox(personas.PERSONAS['newbie'], 'seal', random.Random(k))
            v.room, v.tm_taunter, v.taunts = room, True, 1.0
            v.round_end(10.0)
            lp = L.VictoryLaps('t%d' % k)
            lp.taunt(Bot(win(), voice=v), 10.0)
            self.assertIsNotNone(v.pending)
            self.assertIn(v.pending[1], V.TAUNTS)
            self.assertLessEqual(v.pending[0], 10.0 + L.TAUNT_DELAY[1] + 1e-6)
            t = 10.0
            while t < 15.0:
                sent += [(t, o.line) for o in v.tick(t, 102, alive=True, live=False)]
                t += 0.05
        self.assertTrue(sent)
        self.assertTrue(all(line in V.TAUNTS for _, line in sent))
        ts = sorted(t for t, _ in sent)
        self.assertTrue(all(b - a >= V.ROOM_TAUNT_GAP - 1e-6 for a, b in zip(ts, ts[1:])), ts)


if __name__ == '__main__':
    unittest.main()
