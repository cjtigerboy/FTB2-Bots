"""FTB224 guards: climbs, vaults and falls send the body states a real client sends, at its timing
(switch climb_states).

From a player's own soldier in five rooms (player report, 2026-11-16):

* a climb is state 22. Its arg is 0 under 1.34 m and grows by 30 for every unit (0.1 m) over that:
  12 for 13.8 units, 36 for 14.6, 140 for 18;
* a ledge of 1.34 m or more: the start record, the body up in steps over 1.1 s, an end record with
  arg 0 and the start record's counter at 1.2 s, the stance record at 1.4 s;
* a lower ledge: one record, the stance back at 0.63 s;
* a fall is state 13 when the feet leave the edge and the stance record at the landing; a fall of
  2.75 m or more lands with state 14 (arg 2) and the stance comes back half a second later;
* a marked ledge is not climbed down: the body goes off the edge and falls;
* the stance record waits while a move with states runs, and goes out again when it ends;
* an end record is left out when another record went out since the start (a hit reaction);
* ladders have no captured states and keep their timed move; with the switch off nothing changes.
"""
import math
import os
import unittest

from runner import bot_runner as R  # noqa: F401  (puts work/bots on the path)
from runner import climb as C
from runner import soldier_wire as SW
from runner.tests import test_replay as T
from runner.tests.test_climb import Grid, LEDGE, UP, bot as plain_bot
from runner.tests.test_off_grid import bot_on
from brain import switches


def bot(nav, pos, path):
    """A climb test bot with the record sender of a runner bot."""
    b = plain_bot(nav, pos, path)
    b.rec = SW.Record()
    b.sent = {"stance": "stand"}
    b.records = []

    def body_record(state, arg=0, bump=True):
        b.records.append((round(b.now, 2), bytes(b.rec.make(state, arg, bump=bump))[:3]))
    b.body_record = body_record
    b.now = 0.0
    return b


def run(b, start=0.0, step=0.05):
    """Advance until the move is over; returns (seconds it took, positions seen)."""
    now, seen = start, []
    while getattr(b, 'climb', None) is not None:
        now += step
        b.now = now - start
        assert C.advance(b, now, step)
        seen.append(b.pos)
        assert now - start < 5.0
    return now - start, seen


class StateTests(unittest.TestCase):
    def setUp(self):
        switches.on('climb_states')
        self.was = switches._values.get('climb_states')
        switches._values['climb_states'] = True

    def tearDown(self):
        switches._values['climb_states'] = self.was

    def test_the_arg_follows_the_captures(self):
        self.assertEqual(C.climb_arg(9.1), 0)
        self.assertEqual(C.climb_arg(13.8), 12)
        self.assertEqual(C.climb_arg(14.6), 36)
        self.assertAlmostEqual(C.climb_arg(18.0), 140, delta=3)
        self.assertEqual(C.climb_arg(26.5), 255)
        self.assertEqual(C.climb_arg(13.41), 1, 'a climb over the low height never sends 0 at its start')

    def test_a_climb_as_the_real_client_does_it(self):
        g = Grid({0: (0.0, 1), 1: (0.0, 6), 2: (17.8, 6), 3: (17.8, 1)})
        b = bot(g, (18.0, 0.0, 5.0), [(2.5, 0.5, 1.78), (3.5, 0.5, 1.78)])
        self.assertTrue(C.begin(b, 0.0, 21.0, 5.0))
        self.assertTrue(C.holds_record(b))
        took, seen = run(b)
        self.assertAlmostEqual(took, 1.4, delta=0.051)
        arg = C.climb_arg(17.8)
        self.assertEqual([r for _, r in b.records], [bytes((22, arg, 1)), bytes((22, 0, 1))])
        self.assertAlmostEqual(b.records[0][0], 0.05, delta=0.051)
        self.assertAlmostEqual(b.records[1][0], 1.2, delta=0.051)
        self.assertIsNone(b.sent["stance"], 'the stance record goes out again')
        self.assertFalse(C.holds_record(b))
        self.assertEqual(b.pos, (25.0, 17.8, 5.0))
        at = dict((round(0.05 * (i + 1), 2), p) for i, p in enumerate(seen))
        self.assertEqual(at[0.2][1], 0.0, 'at the foot of the ledge for the first fifth of a second')
        self.assertAlmostEqual(at[0.3][1], 3.5, delta=0.5)
        self.assertAlmostEqual(at[0.55][1], 11.0, delta=0.6)
        self.assertAlmostEqual(at[0.85][1], 14.3, delta=0.6)
        self.assertAlmostEqual(at[1.1][1], 17.8, delta=0.1)
        self.assertEqual(at[0.8][0], 18.0, 'up first, then onto the ledge')
        for p, q in zip(seen, seen[1:]):
            self.assertLess(abs(q[1] - p[1]), 2.5)
            self.assertLess(abs(q[0] - p[0]), 2.5)

    def test_a_low_ledge_is_one_record(self):
        g = Grid({0: (0.0, 1), 1: (0.0, 6), 2: (9.0, 6), 3: (9.0, 1)})
        b = bot(g, (18.0, 0.0, 5.0), [(2.5, 0.5, 0.9), (3.5, 0.5, 0.9)])
        self.assertTrue(C.begin(b, 0.0, 21.0, 5.0))
        took, _ = run(b)
        self.assertAlmostEqual(took, 0.63, delta=0.051)
        self.assertEqual([r for _, r in b.records], [bytes((22, 0, 1))])
        self.assertIsNone(b.sent["stance"])

    def test_a_fall(self):
        g = Grid({0: (18.0, 1), 1: (0.0, 1)}, one_way=[(0, 1)])
        b = bot(g, (8.0, 18.0, 5.0), [(1.5, 0.5, 0.0)])
        self.assertTrue(C.begin(b, 0.0, 11.0, 5.0))
        took, seen = run(b, step=0.02)
        self.assertAlmostEqual(took, 0.1 + math.sqrt(36.0 / 235.0), delta=0.021)
        self.assertEqual([r for _, r in b.records], [bytes((13, 0, 1))])
        self.assertIsNone(b.sent["stance"])
        self.assertEqual(b.pos, (15.0, 0.0, 5.0))
        ys = [p[1] for p in seen]
        self.assertEqual(ys, sorted(ys, reverse=True), 'down all the way')
        self.assertEqual(ys[3], 18.0, 'off the edge first')
        self.assertLess(ys[7] - ys[8], ys[-4] - ys[-3], 'faster and faster')

    def test_a_long_fall_lands_hard(self):
        g = Grid({0: (30.0, 1), 1: (0.0, 1)}, one_way=[(0, 1)])
        b = bot(g, (8.0, 30.0, 5.0), [(1.5, 0.5, 0.0)])
        self.assertTrue(C.begin(b, 0.0, 11.0, 5.0))
        took, seen = run(b, step=0.02)
        land = 0.1 + math.sqrt(60.0 / 235.0)
        self.assertAlmostEqual(took, land + 0.5, delta=0.021)
        self.assertEqual([r for _, r in b.records], [bytes((13, 0, 1)), bytes((14, 2, 2))])
        self.assertAlmostEqual(b.records[1][0], land, delta=0.021)
        down = [i for i, p in enumerate(seen) if p[1] <= 0.001][0]
        self.assertAlmostEqual((down + 1) * 0.02, land, delta=0.041, msg='on the ground at the landing record')
        self.assertTrue(all(p == seen[-1] for p in seen[down + 1:]), 'still while the landing plays')

    def test_a_marked_ledge_is_not_climbed_down(self):
        b = bot(LEDGE, (22.0, 20.0, 5.0), [(1.5, 0.5, 0.0), (0.5, 0.5, 0.0)])
        self.assertTrue(C.begin(b, 0.0, 19.0, 5.0))
        took, _ = run(b, step=0.02)
        self.assertEqual(bytes(b.records[0][1])[0], 13)
        self.assertAlmostEqual(took, 0.1 + math.sqrt(40.0 / 235.0), delta=0.021)
        self.assertEqual(b.pos, (15.0, 0.0, 5.0))

    def test_over_a_parapet_at_its_height(self):
        plan = C.wire_plan('climb', 15.0, 22.0, top=30.0)        # Frosty's Revenge, the platform
        self.assertEqual(plan['recs'][0][1:3], (22, C.climb_arg(15.0)))
        h0, h1 = plan['across']
        for t, y in plan['yk']:
            if h0 <= t <= h1:
                self.assertAlmostEqual(y, 30.0, places=6, msg='across at the crest')
        self.assertEqual(plan['yk'][-1][1], 22.0)
        low = C.wire_plan('climb', 0.0, 6.3, top=13.4)           # the captured vault
        self.assertAlmostEqual(low['seconds'], 0.88, places=6)
        self.assertEqual(low['recs'], [(0.0, 22, 1, True), (0.68, 22, 0, False)])

    def test_another_record_in_between_drops_the_end_record(self):
        g = Grid({0: (0.0, 1), 1: (0.0, 6), 2: (17.8, 6), 3: (17.8, 1)})
        b = bot(g, (18.0, 0.0, 5.0), [(2.5, 0.5, 1.78), (3.5, 0.5, 1.78)])
        C.begin(b, 0.0, 21.0, 5.0)
        C.advance(b, 0.05, 0.05)
        b.rec.make(25, 3)                                        # a hit reaction
        b.pos = b.climb['at']
        took, _ = run(b, start=0.05)
        self.assertEqual(len(b.records), 1)
        self.assertIsNone(b.sent["stance"])

    def test_death_ends_it_and_frees_the_stance_record(self):
        g = Grid({0: (0.0, 1), 1: (0.0, 6), 2: (17.8, 6), 3: (17.8, 1)})
        b = bot(g, (18.0, 0.0, 5.0), [(2.5, 0.5, 1.78), (3.5, 0.5, 1.78)])
        C.begin(b, 0.0, 21.0, 5.0)
        C.advance(b, 0.3, 0.05)
        b.alive = False
        self.assertFalse(C.advance(b, 0.35, 0.05))
        self.assertFalse(C.holds_record(b))
        self.assertEqual(len(b.records), 1)

    def test_a_ladder_keeps_its_timed_move(self):
        self.assertIsNone(C.wire_plan('ladder', 0.0, 60.0))

    def test_a_bot_without_a_sender_still_moves(self):
        b = plain_bot(LEDGE, (18.0, 0.0, 5.0), UP)
        self.assertTrue(C.begin(b, 0.0, 21.0, 5.0))
        now = 0.0
        while b.climb is not None:
            now += 0.05
            C.advance(b, now, 0.05)
        self.assertEqual(b.pos, (25.0, 20.0, 5.0))

    def test_off_is_the_timed_move(self):
        switches._values['climb_states'] = False
        b = bot(LEDGE, (18.0, 0.0, 5.0), UP)
        self.assertTrue(C.begin(b, 0.0, 21.0, 5.0))
        self.assertFalse(C.holds_record(b))
        self.assertAlmostEqual(b.climb['t1'], C.climb_seconds(20.0), places=6)
        run(b)
        self.assertEqual(b.records, [])
        self.assertEqual(b.sent["stance"], "stand")


def records(msgs):
    """Field 36 records (first three bytes) of the soldier in a list of reliable messages."""
    from ftb2proto.messages import parse_messages
    out = []
    for raw in msgs:
        for m in parse_messages(raw):
            d = m.decoded
            if d is not None and getattr(d, 'cls', None) == 0:
                out.extend(bytes(v)[:3] for i, v in d.fields if i == 36)
    return out


@unittest.skipUnless(os.path.isfile(T.HUNT), 'live hunt log not present')
class WireTests(unittest.TestCase):
    def tearDown(self):
        switches._values = None

    def test_a_runner_bot_sends_them_in_order_and_the_stance_last(self):
        start = (-343.3, 80.0, 535.1)                           # Surge: a ledge the player climbed
        b, _ = bot_on("dam", start, secs=0.05)
        b.pos, b.climb, b.stance = start, None, "stand"
        t = b.clock()
        for _ in range(30):                                     # the stance record of the spawn is out
            t += 0.01
            b.clock = (lambda v: (lambda: v))(t)
            b.send_state(t)
        got = []
        b.link.send_reliable = lambda msgs: got.extend((round(b.clock() - t0, 2), r) for r in records(msgs))
        t0 = t
        C._start(b, t, "climb", (-346.3, 97.1, 551.4), 0.0)
        b.stance = "crouch"                                     # pressed during the climb: it waits
        counter = b.rec.counter
        for _ in range(170):
            t += 0.01
            b.clock = (lambda v: (lambda: v))(t)
            C.advance(b, t, 0.01)
            b.send_state(t)
        arg = C.climb_arg(17.1)
        nxt = (counter + 1) & 3
        self.assertEqual([r for _, r in got], [bytes((22, arg, nxt)), bytes((22, 0, nxt)), bytes((1, 0, (nxt + 1) & 3))])
        self.assertAlmostEqual(got[1][0], 1.2, delta=0.03)
        self.assertAlmostEqual(got[2][0], 1.4, delta=0.03)
        self.assertEqual(b.pos, (-346.3, 97.1, 551.4))


class RunnerTests(unittest.TestCase):
    def test_the_runner_has_the_sender_and_the_states(self):
        self.assertEqual((SW.FALLING, SW.LANDING, SW.CLIMBING), (13, 14, 22))
        self.assertTrue(callable(getattr(R.HuntBot, 'body_record', None)))
        for s in (SW.FALLING, SW.LANDING, SW.CLIMBING):
            self.assertNotIn(s, SW.STATE_STANCE, 'never read as a stance')


if __name__ == '__main__':
    unittest.main()
