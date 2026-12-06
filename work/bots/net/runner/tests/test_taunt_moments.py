"""taunt_moments (FTB241): the game's own taunt lines after a round or match win, after a kill,
now and then early in a round or after breaking off an encounter. Alive only, never typed, never
on top of another taunt. Off: the kill taunt of FTB076 alone."""
import random
import unittest

from runner import voice as V
from brain import personas, switches


def box(seed, persona='newbie', team='seal', taunter=True):
    b = V.VoiceBox(personas.PERSONAS[persona], team, random.Random(seed))
    b.room = V.RoomTaunts()
    if taunter is not None:
        b.tm_taunter = taunter
    return b


def run(b, t0, t1, alive=True, live=True, dt=0.05, obj=102):
    out, t = [], t0
    while t < t1:
        out += b.tick(t, obj, alive=alive, live=live)
        t += dt
    return out


class TauntMomentsTests(unittest.TestCase):
    def setUp(self):
        switches._values = dict(switches.DEFAULTS, taunt_moments=True)

    def tearDown(self):
        switches._values = None

    def test_lands_off_and_off_never_taunts_at_round_end_or_start(self):
        self.assertIs(switches.DEFAULTS['taunt_moments'], True)       # on since FTB254 (player request)
        switches._values = dict(switches.DEFAULTS, taunt_moments=False)
        for seed in range(40):
            b = box(seed)
            before = b.tm_rng.getstate()
            b.round_start(0.0)
            got = run(b, 0.0, 15.0)
            self.assertFalse([o for o in got if o.line in V.TAUNTS])
            b.round_end(20.0)
            self.assertFalse([o for o in run(b, 20.0, 32.0, live=False) if o.line in V.TAUNTS])
            for k in range(5):
                b.teammates(40.0 + 10 * k, 1, contact=True)
                b.teammates(43.0 + 10 * k, 1, contact=False)
            self.assertEqual(b.tm_rng.getstate(), before)            # not one draw

    def test_after_a_round_win_a_taunt_goes_out_while_standing(self):
        sent = 0
        for seed in range(60):
            b = box(seed)
            b.round_end(10.0)
            got = run(b, 10.0, 25.0, live=False)
            taunts = [o for o in got if o.line in V.TAUNTS]
            for o in taunts:
                self.assertEqual(o.app, V.MESSAGE_APP)
                self.assertEqual(o.scope, V.TO_ALL)
                self.assertTrue(10.0 + V.TM_WIN_DELAY[0] - 0.01 <= o.t <= 10.0 + V.TM_WIN_DELAY[1] + 0.06)
            sent += len(taunts)
        self.assertGreater(sent, 15)
        self.assertLess(sent, 50)

    def test_the_dead_never_taunt(self):
        for seed in range(60):
            b = box(seed)
            b.round_end(10.0)
            self.assertFalse(run(b, 10.0, 25.0, alive=False, live=False))
            b = box(seed)
            b.kill(30.0)
            b.died(31.0)
            self.assertFalse([o for o in run(b, 31.0, 45.0, alive=False) if o.line in V.TAUNTS])

    def test_never_typed(self):
        for seed in range(30):
            b = box(seed, 'noobtuber')
            b.round_start(0.0)
            for k in range(20):
                b.kill(5.0 + 4 * k)
                b.died(6.0 + 4 * k)
                b.round_end(7.0 + 4 * k)
            got = run(b, 0.0, 120.0, alive=False, live=False) + run(b, 120.0, 200.0)
            self.assertFalse([o for o in got if o.app == V.CHAT_APP])

    def test_an_encounter_broken_off_may_draw_a_taunt_a_glimpse_never(self):
        broke = glimpse = 0
        for seed in range(200):
            b = box(seed)
            b.teammates(0.0, 0, contact=True)
            b.teammates(3.0, 0, contact=False)
            broke += len([o for o in run(b, 3.0, 9.0) if o.line in V.TAUNTS])
            g = box(seed + 1000)
            g.teammates(0.0, 0, contact=True)
            g.teammates(V.TM_BREAK_S - 0.3, 0, contact=False)
            glimpse += len([o for o in run(g, 1.0, 9.0) if o.line in V.TAUNTS])
        self.assertGreater(broke, 10)
        self.assertEqual(glimpse, 0)

    def test_one_bot_waits_between_taunts(self):
        b = box(4, 'noobtuber')
        times = []
        t = 0.0
        for k in range(200):
            b.kill(t)
            times += [o.t for o in run(b, t, t + 8.0) if o.line in V.TAUNTS]
            t += 8.0
        self.assertGreater(len(times), 5)
        self.assertGreaterEqual(min(b2 - a2 for a2, b2 in zip(times, times[1:])), V.TM_GAP - 0.01)

    def test_the_room_never_hears_two_at_once(self):
        room = V.RoomTaunts()
        bots = [box(s, 'noobtuber') for s in range(15)]
        for b in bots:
            b.room = room
        times = []
        for k in range(30):
            t = 10.0 * k
            for b in bots:
                b.kill(t)
            tt = t
            while tt < t + 10.0:
                for i, b in enumerate(bots):
                    times += [o.t for o in b.tick(tt, 100 + i) if o.line in V.TAUNTS]
                tt += 0.05
        times.sort()
        self.assertGreaterEqual(len(times), 15)                  # the cap is what holds it back here
        self.assertGreaterEqual(min(b2 - a2 for a2, b2 in zip(times, times[1:])), V.ROOM_TAUNT_GAP - 0.01)
        for i in range(len(times)):
            self.assertLessEqual(sum(1 for x in times if times[i] <= x < times[i] + 60.0), V.ROOM_TAUNTS_A_MINUTE)

    def test_about_half_the_room_taunts_at_all(self):
        keys = list(personas.PERSONAS)
        n = 600
        taunters = sum(box(s, keys[s % len(keys)], taunter=None).tm_taunter for s in range(n))
        self.assertTrue(0.3 * n < taunters < 0.65 * n, taunters)
        self.assertGreater(sum(box(s, 'noobtuber', taunter=None).tm_taunter for s in range(200)),
                           sum(box(s, 'sneaker', taunter=None).tm_taunter for s in range(200)))


if __name__ == '__main__':
    unittest.main()
