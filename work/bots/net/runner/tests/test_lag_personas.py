"""FTB490 lag_personas: how a weak link lags (choppy, spiky, bursty)."""

import random
import unittest

from runner import bot_runner as R  # noqa: F401  (puts the brain on the path)
from runner import laggy_link as LAG
from runner import lag_personas as LP
from brain.tests.roles_rig import switched

NAMES = ["player%d" % i for i in range(300)]


def run(link, minutes=30.0, dt=0.01, alive=True, life_t0=None):
    """Seconds stalled a minute, stalls a minute, the longest stall."""
    t, total, stalls, run_s, longest, was = 0.0, 0.0, 0, 0.0, 0.0, False
    while t < minutes * 60.0:
        s = link.stalled(t, alive, life_t0)
        if s:
            total += dt
            run_s += dt
        elif was:
            stalls += 1
            longest = max(longest, run_s)
            run_s = 0.0
        was = s
        t += dt
    return total / minutes, stalls / minutes, longest


def weak_link(name, personas):
    with switched(lag_personas=personas, laggy_weak=False):
        link = LAG.Link(name)
    if personas and link.persona is None:
        link.persona = LP.Persona(name)
    link.weak = True
    return link


class PersonaTests(unittest.TestCase):
    def test_each_name_keeps_its_persona_and_all_three_occur(self):
        kinds = [LP.pick(n) for n in NAMES]
        self.assertEqual(kinds, [LP.pick(n.upper()) for n in NAMES])
        for k in LP.PERSONAS:
            self.assertGreater(kinds.count(k), len(NAMES) * 0.2)

    def test_the_weak_share_does_not_change(self):
        with switched(lag_personas=True, laggy_weak=False):
            on = [LAG.Link(n).weak for n in NAMES]
        with switched(lag_personas=False, laggy_weak=False):
            off = [LAG.Link(n).weak for n in NAMES]
        self.assertEqual(on, off)
        with switched(lag_personas=True, laggy_weak=True):
            self.assertEqual([LAG.Link(n, s).weak for n, s in zip(NAMES, (0.1, 0.5) * 150)], [True, False] * 150)

    def test_a_good_link_has_no_persona_and_off_means_as_before(self):
        good = [n for n in NAMES if not LAG.laggy(n)][0]
        with switched(lag_personas=True, laggy_weak=False):
            self.assertIsNone(LAG.Link(good).persona)
        name = [n for n in NAMES if LAG.laggy(n)][0]
        a, b = weak_link(name, False), LAG.Link(name)
        b.weak, b.persona = True, None
        self.assertEqual([a.stalled(t * 0.05) for t in range(20000)], [b.stalled(t * 0.05) for t in range(20000)])

    def test_stall_time_a_minute_stays_in_the_old_ballpark(self):
        old = [run(weak_link(n, False))[0] for n in NAMES[:20]]
        old_mean = sum(old) / len(old)
        self.assertGreater(old_mean, 1.5)
        self.assertLess(old_mean, 2.6)
        by = {k: [] for k in LP.PERSONAS}
        for n in NAMES[:90]:
            link = weak_link(n, True)
            by[link.persona.kind].append(run(link))
        for kind, rows in by.items():
            self.assertTrue(rows, kind)
            per_min = sum(r[0] for r in rows) / len(rows)
            self.assertGreater(per_min, old_mean * 0.75, kind)
            self.assertLess(per_min, old_mean * 1.25, kind)
            for r in rows:
                self.assertLess(r[0], 3.2, kind)             # no bot far over: small and occasional
                self.assertLessEqual(r[2], LP.SPIKE_S[1] + 0.02, kind)

    def test_the_personas_feel_different(self):
        by = {}
        for n in NAMES[:60]:
            link = weak_link(n, True)
            by.setdefault(link.persona.kind, []).append(run(link, minutes=20.0))
        mean = {k: (sum(r[1] for r in v) / len(v), max(r[2] for r in v)) for k, v in by.items()}
        self.assertGreater(mean["choppy"][0], 2 * mean["spiky"][0])     # more often
        self.assertLess(mean["choppy"][1], LP.CHOPPY_S[1] + 0.02)        # and tiny
        self.assertGreater(mean["spiky"][1], LP.CHOPPY_S[1] + 0.2)       # the rare long hang

    def test_spike_then_snap_and_bursts_cluster(self):
        p = LP.Persona("x")
        p.kind = "spiky"
        p.gap()                                  # schedules the first spike
        g1 = p.gap()                             # the spike starts now; the hitch is next
        spike = p.length()
        self.assertGreaterEqual(spike, LP.SPIKE_S[0])
        self.assertGreater(g1, spike + LP.SNAP_AFTER_S[0] - 1e-9)
        self.assertLess(g1, spike + LP.SNAP_AFTER_S[1] + 1e-9)
        p.gap()
        self.assertLessEqual(p.length(), LP.SNAP_S[1])
        b = LP.Persona("y")
        b.kind = "bursty"
        gaps = [b.gap() for _ in range(200)]
        short = [g for g in gaps if g <= LP.BURST_GAP_S[1]]
        self.assertGreater(len(short), len(gaps) * 0.6)
        self.assertTrue(all(g <= LP.BURST_GAP_S[1] or g >= LP.CLEAN_S[0] for g in gaps))

    def test_never_while_dead_or_just_spawned(self):
        for n in NAMES[:30]:
            link = weak_link(n, True)
            self.assertFalse(any(link.stalled(t * 0.05, alive=False) for t in range(20000)))
            link = weak_link(n, True)
            self.assertFalse(any(link.stalled(t * 0.01, True, 0.0) for t in range(int(LAG.SPAWN_GRACE_S * 100))))

    def test_own_random_streams(self):
        name = [n for n in NAMES if LAG.laggy(n)][0]
        state = random.getstate()
        a = weak_link(name, True)
        run(a, minutes=2.0)
        self.assertEqual(random.getstate(), state)
        b = weak_link(name, False)
        self.assertEqual(a.rng.getstate(), b.rng.getstate())   # laggy_link's own stream untouched


if __name__ == "__main__":
    unittest.main()
