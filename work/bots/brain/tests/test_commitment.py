"""Batch A guards for the hunt state's commitment (Clayton's session 12:50: a new destination
every 2.4 s after each refused step, and stalls of 1-2 minutes in one spot).

* a lost path keeps the destination; only two spells without a path drop it, and a dropped
  destination is kept out of picks for BAD_DEST_S;
* no bot idles within STALL_M of one spot longer than STALL_S[1] outside a fight;
* switches.json turns a change off.
"""
import json
import os
import random
import tempfile
import unittest

from brain import switches
from brain.interface import Vec3
from brain.states import hunt as H


class Nav:
    def __init__(self):
        self.goal = Vec3(10.0, 0.0, 0.0)
        self.path = False

    def has_path(self):
        return self.path


class Me:
    def __init__(self):
        self.pos = Vec3(0.0, 0.0, 0.0)


class Ctx:
    def __init__(self):
        self.nav, self.me, self.rng, self.now = Nav(), Me(), random.Random(1), 0.0


class CommitmentTests(unittest.TestCase):
    def test_lost_path_keeps_destination_until_two_failures(self):
        s, c = H.HuntState(), Ctx()
        s.dest = Vec3(10.0, 0.0, 0.0)
        drops = []
        t = 0.0
        while t < 10.0:
            drops.append((round(t, 1), s._path_lost(c, t)))
            t += 0.1
        first = next(t for t, d in drops if d)
        self.assertGreaterEqual(first, 2 * H.NO_PATH_S, 'dropped after %.1f s, before two failures' % first)
        self.assertTrue(any(b.dist2d(s.dest) < 0.1 for b, _ in s.bad))

    def test_path_back_resets(self):
        s, c = H.HuntState(), Ctx()
        s.dest = Vec3(10.0, 0.0, 0.0)
        for i in range(15):
            s._path_lost(c, i * 0.1)
        c.nav.path = True
        self.assertFalse(s._path_lost(c, 2.0))
        self.assertIsNone(s.nopath_since)

    def test_no_stall_past_the_limit(self):
        s, c = H.HuntState(), Ctx()
        t, moved_on = 0.0, None
        while t < 60.0:
            c.me.pos = Vec3(0.5 * (int(t) % 3), 0.0, 0.0)      # shuffling inside 3 m
            if s._stalled(c, t):
                moved_on = t
                break
            t += 0.5
        self.assertIsNotNone(moved_on)
        self.assertLessEqual(moved_on, H.STALL_S[1] + 0.5)

    def test_walking_is_not_a_stall(self):
        s, c = H.HuntState(), Ctx()
        for i in range(200):
            c.me.pos = Vec3(i * 0.5, 0.0, 0.0)
            self.assertFalse(s._stalled(c, i * 0.5))

    def test_switch_file(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, 'switches.json')
            json.dump({'wall_slide': False, 'nonsense': False}, open(p, 'w'))
            os.environ['FTB2_SWITCHES'] = p
            switches._values = None
            try:
                self.assertFalse(switches.on('wall_slide'))
                self.assertTrue(switches.on('range_gate'))
                self.assertIn('wall_slide', switches.summary())
            finally:
                del os.environ['FTB2_SWITCHES']
                switches._values = None
        self.assertTrue(switches.on('wall_slide'))


if __name__ == '__main__':
    unittest.main()
