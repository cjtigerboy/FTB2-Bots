"""rig/state_watch.py on the 2-player save states: finds both soldiers' SealState copies and
bodies in the host's and the client's RAM, decodes them, and the death/respawn checks."""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', '..', 'rig'))
import state_watch as W  # noqa: E402

STATES = os.path.join(HERE, '..', '..', '..', '..', 're', 'capture', 'states')


@unittest.skipUnless(os.path.isfile(os.path.join(STATES, 'match-2p-host.ppst')), 'save states not present')
class StateWatchTests(unittest.TestCase):
    def test_finds_both_soldiers(self):
        for side in ('host', 'client'):
            mem = W.Offline(os.path.join(STATES, 'match-2p-%s.ppst' % side))
            reps = W.find_replicas(mem.read(W.HEAP[0], W.HEAP[1] - W.HEAP[0]))
            self.assertEqual(sorted(reps), [4, 102])
            s = {o: W.summary(W.decode(mem.read(a[0], W.SIZE))) for o, a in reps.items()}
            self.assertEqual((s[4]['team'], s[4]['unit'], s[4]['type']), ('seal', 36, 'seal_heavy_mp'))
            self.assertEqual((s[102]['team'], s[102]['unit'], s[102]['type']), ('terr', 134, 'terr_light_mp'))
            b = W.bodies(mem)
            self.assertEqual(sorted(b), [4, 102])
            for o in (4, 102):
                self.assertAlmostEqual(b[o][1][0], s[o]['pos'][0], delta=1.0)

    def test_checks(self):
        good = dict(recs=['020000ffff', '0b5001ffff'], hp=[0, 0], item=255, mode=0, killer=102, weapon=58, drift=0.5)
        crouch_code_standing = dict(good, recs=['020000ffff', '0b4a01ffff'])
        self.assertTrue(W.check_death(crouch_code_standing))
        self.assertEqual(W.check_death(good), [])
        frozen = dict(good, recs=['020000ffff'])
        self.assertTrue(W.check_death(frozen))
        falling = dict(good, recs=['0d0001ffff', '0b4a01ffff'])
        self.assertTrue(W.check_death(falling))


if __name__ == '__main__':
    unittest.main()
