"""Guard: nothing is asked of the bomb outside a live round (FTB177, switch live_requests).

Cloud runs 012633 (Getaway) and 015213 (Rockslide): carriers standing at the site when the match
ended kept counting down and sent 27 plant requests after the round or the match had ended; the host answered none and the
cards read them as refused plants. Own scene, no map: one carrier at its plant spot.
"""
import random
import unittest

from runner import bot_runner as R  # noqa: F401  (puts work/bots on the path for the brain package)
from runner import objectives as O

SPOT = (-100.0, 0.0, 0.0)


def carrier():
    sites = O.Sites("test-map", (0.0, 0.0, 0.0), {0: [(100.0, 0.0, 0.0)], 1: [SPOT]},
                    tents={0: (100.0, 0.0, 0.0), 1: SPOT})
    d = O.Demolition(102, O.SEAL_MASK, sites, rng=random.Random(1))
    d.on_bomb_state({0: (0.0, 0.0, 0.0), 1: O.CARRIED, 2: 102}, 0.0, full=True)
    d.spot = SPOT
    return d


def run(d, t0, t1, step=0.1):
    """Stand on the spot from t0 to t1; returns the bomb requests sent and the last goal."""
    sent, g, t = [], None, t0
    while t <= t1 + 1e-9:
        g = d.goal(t, SPOT, {})
        sent += [(round(t, 1), o.request) for o in d.messages(t) if o.kind == "bomb"]
        t += step
    return sent, g


class LiveRequestTests(unittest.TestCase):
    def setUp(self):
        from brain import switches
        switches._values = dict(switches.DEFAULTS, live_requests=True)

    def tearDown(self):
        from brain import switches
        switches._values = None

    def test_live_round_plants_after_the_countdown(self):
        d = carrier()
        sent, g = run(d, 1.0, 7.0)
        self.assertEqual([r for _, r in sent][:1], [O.REQ_PLANT])
        self.assertGreaterEqual(sent[0][0], 1.0 + O.PLANT_TIME - 0.11)

    def test_round_over_drops_the_countdown_and_asks_nothing(self):
        d = carrier()
        sent, g = run(d, 1.0, 4.0)                     # 3 s into the 5 s hold
        self.assertEqual(sent, [])
        self.assertEqual(g.kind, "plant")
        d.set_live(False, 4.0)
        self.assertTrue(any(o.kind == "note" and "round not in play" in o.text for o in d.outbox))
        sent, g = run(d, 4.1, 20.0)
        self.assertEqual(sent, [], "no request outside a live round")
        self.assertEqual(g.kind, "none")
        self.assertFalse(g.busy)
        self.assertIsNone(d.action)

    def test_a_request_waiting_for_its_answer_is_not_repeated(self):
        d = carrier()
        sent, _ = run(d, 1.0, 6.2)                     # the first request went out at about 6.0
        self.assertEqual(len(sent), 1)
        d.set_live(False, 6.3)
        self.assertIsNone(d.pending)
        sent, _ = run(d, 6.3, 15.0)
        self.assertEqual(sent, [], "no retry into the lobby")

    def test_a_request_queued_in_the_last_tick_is_not_sent(self):
        d = carrier()
        t = 1.0
        while not any(o.kind == "bomb" for o in d.outbox):
            d.goal(t, SPOT, {})
            t += 0.1
            self.assertLess(t, 8.0)
        d.set_live(False, t)
        self.assertEqual([o for o in d.messages(t) if o.kind == "bomb"], [])

    def test_the_next_live_round_counts_down_from_zero(self):
        d = carrier()
        run(d, 1.0, 5.5)
        d.set_live(False, 5.5)
        run(d, 5.6, 9.0)
        d.set_live(True, 9.0)
        sent, _ = run(d, 9.0, 13.5)
        self.assertEqual(sent, [], "the old countdown does not carry over")
        sent, _ = run(d, 13.6, 15.0)
        self.assertEqual([r for _, r in sent][:1], [O.REQ_PLANT])

    def test_no_pickup_asked_outside_a_live_round(self):
        d = carrier()
        d.on_bomb_state({0: SPOT, 1: O.GROUND, 2: 0}, 1.0)
        d.role = "carrier"
        d.set_live(False, 1.0)
        sent, g = run(d, 1.0, 5.0)
        self.assertEqual(sent, [])
        d.set_live(True, 5.0)
        sent, g = run(d, 5.0, 5.3)
        self.assertEqual([r for _, r in sent][:1], [O.REQ_PICKUP])

    def test_a_dying_carrier_still_drops_the_bomb(self):
        d = carrier()
        out = d.on_death(SPOT, 2.0)
        self.assertEqual([o.request for o in out], [O.REQ_DROP])

    def test_switch_off_keeps_the_old_behaviour(self):
        from brain import switches
        switches._values = dict(switches.DEFAULTS, live_requests=False)
        d = carrier()
        run(d, 1.0, 4.0)
        d.set_live(False, 4.0)
        sent, _ = run(d, 4.1, 8.0)
        self.assertEqual([r for _, r in sent][:1], [O.REQ_PLANT])


if __name__ == "__main__":
    unittest.main()
